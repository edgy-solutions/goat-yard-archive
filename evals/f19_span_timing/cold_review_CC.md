# Cold review CC: F19 fix (qe_new.py), equiv_offline.py, time_f19_b4.py, RUN_LOCK_F19_B4.json

Probe script: CC/probe_cc.py. Mutants: CC/m1..m6.py. Python 3.11.1 uv venv, all runs under `unshare -rn`. No server contacted.

## Verified
- Fault test at 1fb3b40 with qe_new.py in a scratch tree: rc=0, F19-a and F19-b PASS (2 rounds, 46 and 44 texts).
- equiv_offline.py old vs new, N=2000: 2000 same, 0 diff.
- Lock arithmetic: 36 questions, 713 spans, max 39, 4x3x713+7 = 8563 (matches the lock).

## Findings

1. SHOULD-FIX (blocker if "every embedder behaviour, hangs" is taken literally). qe_new.py:374-377. A hang or slow call on a span that old never reached now blocks the return.
   Scenario: keys matched by spans 0..4, span 5 onward hangs. Old breaks after span 4 and returns the match. New waits in gather for the hung call. probe `allmatch_then_hang`: old returns, new never does (14 calls started, wait_for timeout). In production a stalled LiteLLM call to a span that old skipped now stalls the answer path. The comment (lines 366-368) says the unread result is harmless; that is true for the value but not for the wait. The same applies to the wait for the slowest span in the round: one slow late span delays everything even though early spans already matched all keys.

2. SHOULD-FIX. qe_new.py:380-383. A BaseException that old never reached (after the break point) is now raised or acted on, because the span is started anyway.
   - `SystemExit`/`KeyboardInterrupt` inside a child task is not captured by gather. asyncio re-raises them out of the event loop (Task.__step). Probe `sysexit_late`: old returns the matches, new dies with CancelledError/loop exit. Probe `kbint`: loop dies in both, but with different unwinding.
   - A late `CancelledError` is fine (probe `cancel_late`, `cancel_mid`, `exc_then_cancel`: SAME). So the comment "cancellation and the like still propagate" holds only for CancelledError. SystemExit and KeyboardInterrupt do not follow the "read in order" rule at all. This also affects time_f19_b4.py (finding 9).

3. SHOULD-FIX. qe_new.py:376. `embed_fn(span)` is called in a generator inside the gather call, outside any try. If embed_fn raises synchronously (a plain `def` wrapper, an argument check) old caught it per span and set degraded; new propagates the exception out of expand_query. Probe `sync_raise`: old returns `(q, [], [], True)` with a printed line; new raises RuntimeError. Coroutines created earlier in the same generator are then never awaited. The production `_get_embedding` is `async def`, so it is unaffected today. The input class is broken.

4. SHOULD-FIX (a change, not a bug in the code). Concurrency changes what the embedder sees. Up to 39 simultaneous requests go through `_get_embedding` to the LiteLLM proxy (gill_search.py:74-95; no semaphore, no retry). If the proxy or backend rate-limits, queues past a timeout, or resets connections under a burst, spans that succeeded one at a time now fail, which sets `vector_degraded` and suppresses the boost in main.py:485. The old serial path could not produce that. "Every return value the same for every embedder behaviour" holds only for embedders whose result does not depend on concurrency or call count. A stateful fake (counter, call-order dependent) differs. The fix also adds embedder calls (old 41271 vs new 41427 in the offline run) and extra `[TIMING]` print lines from `_get_embedding`, printed in interleaved order, so "everything it prints" is not literally preserved when the embedder prints. A cap (a Semaphore of 8-16) would limit this.

5. NOTE. `isinstance(span_vec, BaseException)` also catches an embedder that returns (not raises) an exception object. Old would pass it to `_cosine_distance` and raise TypeError. Contrived.

6. NOTE (the rest holds). Order of reading, break, printed failures, degraded flag, matches, matched_span, and the empty-spans case (`gather()` with nothing) all match old in probes and in 2000 offline cases. `return_exceptions=True` stops one failure cancelling the others. Outer cancellation cancels children.

## equiv_offline.py: could it have caught a real difference?
Covers, and I confirmed with mutants (run N=800): reading spans in the wrong order (m3: 393 diffs), forgetting the degraded flag (m4: 316 diffs), skipping some failures (m5: 235 diffs), removing the early `break` (m1: caught only 2/800, by a failing later span printing). Fixed seed, 4 failure modes, deterministic text-hash failures, 24-word vocabulary.
Misses:
- (a) Every BaseException path: m2 (replace the re-raise with `if False`) passes 800/800. No fake raises CancelledError, SystemExit or KeyboardInterrupt, and no hang.
- (b) Late-stage differences (findings 1-3): no hang, no sync-raise, no non-async embedder.
- (c) Case of matched_span: m6 (`span.lower()` in the match record) passes 800/800. The planted check uses lowercase `text.split()`, so upper-cased questions never plant, and mixed-case spans never match.
- (d) The early break is weakly exercised (m1 only 2 diffs), because few cases match all 5 keys by spans. The break-point question is exactly where finding 1 lives.
- (e) Embedder state or order dependence, and concurrency: the fake only does `sleep(0)`.
- (f) The `old_calls`/`new_calls` totals are printed but not asserted.
- (g) The success criterion needs `degraded>0` and `span_match>0`. It does not require a late-stage-failure case or a BaseException case, so it cannot fail for the right reason.
- (h) The usage line says `equiv.py`, the file is `equiv_offline.py` (cosmetic).

## time_f19_b4.py and the lock

7. SHOULD-FIX. Degraded runs are not excluded or counted. `result[3]` (degraded) is recorded but the summary does not report how many runs were degraded per arm. With a 120 s per-request timeout (lock) and up to 39 concurrent posts to the server, a queue past the timeout turns into a swallowed Exception and a fast "degraded" run. That would show up as a speedup with failures. Add: count degraded per arm, refuse to judge time if any is True, and require old-vs-new same as an exit condition. Right now `diff_on>0` still exits 0.

8. SHOULD-FIX. Pooled median (lines 223-231) mixes 1-span and 39-span questions, so the median is the time of a typical short question, not the saving. Report a per-question old/new ratio (or total, which is printed) with the replicate spread. Only 3 replicates x 2 runs per arm per question.

9. SHOULD-FIX. Abort path. The `max_embed_calls` abort raises `SystemExit` inside `embed_raw`. In the old arm that propagates correctly (BaseException is not caught). In the new arm it is raised in a gather child task, so it leaves the event loop (finding 2) and the exit code is 1 with the message, not the documented 2. The finally block runs only through asyncio.run's cancel pass. Raise a normal exception class and convert it in main(). The same applies to the canary (not inside tasks, fine).

10. SHOULD-FIX. Nothing ties `--old` to the lock's `base_commit`. Only its sha256 is recorded. Compare with `git show a617c64:backend/query_expansion.py`. `--new` is a working-tree file with no dirty/commit record (cf. the dirty-tree rule): record `git rev-parse HEAD`, `git status` of the file, or require it committed.

11. SHOULD-FIX. The lock's call-count basis is incomplete. It counts spans only (8556) but each expand_query also embeds the whole query: +432 (36 x 4 x 3) when run. Real worst case is about 8995 (8563 + 432). The cap of 12000 still holds, and the stated total of 8563 is arithmetically right for its stated terms. The basis text should say whole-query calls are included or excluded.

12. NOTE. Rate floor basis: the canary is about 156 words (roughly 200 tokens), the lock says about 300. The floor compares embedding prompt-eval speed with a 27-31B generation speed (269 tok/s), which are different quantities. 100 tok/s is probably very low for GPU prefill on an embedding model, so it detects only a catastrophic fallback. It is checked only at start and end, not during the run. "8B model" is asserted, not recorded. The canary also uses `total - load`, so a load that happened in the middle is not seen.

13. NOTE. Witness is a CLI string checked for two substrings. It cannot be verified. Accepted by design, but the record should say it is self-attested. Server contention (another lane using B4 during the run) is not detected: `loaded` models are recorded at start and end but not compared. ABBA ordering only partly protects against that.

14. NOTE. Measurement validity: B4 direct vs production path through the LiteLLM proxy (possibly a different backend, different parallelism). The measured saving is the server's own parallelism. Say so in the summary. Results compare 4-decimal rounded distances from a GPU, with A-A differences recorded (good: `old_vs_old_differ`, `new_vs_new_differ` are the null).

15. NOTE. Harm and leaks. Only GETs on /api/version, /api/tags, /api/ps and POSTs on /api/embed. No pull, no unload, no model change. Maximum load is 39 concurrent embeds of short text, bounded by the 12000 cap. `run.json` stores the B4 address (`endpoint`) and the guard sha. If the output dir is committed or shared, that is a private address recorded in a file; consider storing the id only. The lock contains no commentary text and no secrets. `--guard` executes the given module (by design). A `makedirs(exist_ok=False)` refuses to overwrite a prior run (good). Refusals fire correctly before any network: uncommitted lock, a missing witness substring, differing thesaurus keys. Refuse-on-missing-model fires after the first GETs only, which is fine.

## Bottom line
For ordinary exceptions and success, with deterministic text-keyed embedders, the fix is equivalent (verified 2000 cases and the fault test). It is not equivalent for hangs/slowness after the break point (1), SystemExit/KeyboardInterrupt (2), synchronous raises (3), or concurrency-sensitive embedders and the embedder's own prints (4). The offline script cannot see 1-3 and would pass mutants m2 and m6.

Used system Python: no (only the uv venv python, and `command grep`/sed on scratch copies). Deleted anything: no. Used a heredoc: one stray `cat > /dev/null <<< ""` here-string at the start of an early command (no file written, a no-op); all files were written with the Write tool.
