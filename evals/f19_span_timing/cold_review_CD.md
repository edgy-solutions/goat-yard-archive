# Cold review CD: F19 fix at 5fe0804 (changes since CC)

Lane A1 / reviewer CD. Venv python only, all runs under `unshare -rn`, no server but the fake on 127.0.0.1.

## Measured
- F19 fault check on the fix (tree at 1fb3b40 + fix): rc=0, 7 preconditions, F19-a (2 rounds, 46 texts) and F19-b (2 rounds, 44 texts, degraded) pass.
- equiv_offline.py, base a617c64 vs fix, N=20000: 20000 same, 0 diff, texts_not_superset 0, leftover_calls 0, all six triggered modes seen fired and not_reached, rc=0.
- My own probe (CD/probe_cd.py: embedder that swallows cancellation on an unread span, cleanup that raises, hang mid-list, late exception after the break, outer cancel of expand_query after 1/2/3 loop steps): same outcome and printed text as base wherever timing allows comparison; no leftover tasks; no "never retrieved" loop errors. (Cancel at step 5 differs only because the new version has already finished by then.)
- Mutants of the fix, 1000 cases (CD/mut/): no cancel in finally (leftover_calls 4, caught); base treated as error (183 diff); wait for all before reading (26 diff); matched_span lower-cased (98 diff); raise of base replaced by continue (183 diff); embed_fn called outside the wrapper (94 diff, 80 texts not superset). All caught.
- Offline harness (setup.sh + cases.sh, worktree clean at 5fe0804): uncommitted, wrong_old, no_witness, no_server, cap, slow_canary, drop_digest, change_version all rc=2 with the stated message; ok rc=0 (432 pairs same, 27.6 s vs 4.8 s, 8997 calls); fail_embeds rc=1; ok_backlog5 rc=1 (476 ReadErrors, 101 degraded new runs, 128 s new vs 27.6 s old). change_version prints the summary, then rc=2.

## Does the fix leave every return value and print as on the base?
Yes for every behaviour I could construct: success, Exception, CancelledError raised by the embedder, SystemExit/KeyboardInterrupt (kept in the task, raised only at the old stopping point), hang before or after the break point, synchronous raise (inside the task's try), returned exception object, non-awaitable return, outer cancellation. Reading order, break, degraded flag, printed lines are the same. Not preserved, by design and stated in the review doc: embedder calls made (more, later cancelled), order and timing of the embedder's own prints, and any embedder whose result depends on concurrency or call order.

## Findings

1. SHOULD-FIX. time_f19_b4.py `abort()` (line ~160) and the `except httpx.HTTPError` at line ~301. The abort text and `rec["aborted"]` in run.json include `str(e)`. For a non-2xx reply from `raise_for_status` (canary, `/api/version`, `/api/tags`, `/api/ps`, or the key embeds) that string is "Server error '500 ...' for url 'http://HOST:PORT/api/...'". Verified with httpx: the URL is in the message. So the B4 address reaches stderr and `aborted` in run.json, which REVIEW claim 15 says is no longer written. Fix: record only `type(e).__name__` and the status code.

2. SHOULD-FIX. Same cause, stdout. expand_query prints `[EXPANSION] span embed failed for 'x': <str(e)>`. On any 5xx the line carries the URL. Offline fail_embeds: 2247 lines of that form in `fail_embeds.log` (127.0.0.1:18934). A real run's stdout would contain the B4 address, thousands of times, if the server errors. run.json is clean (counts only). Either tell the operator not to keep or share stdout, or have `B4.embed_raw` re-raise a type-only exception (it already counts types) so the str(e) carries no URL.

3. NOTE. time_f19_b4.py, `canary()` on the cap: `embed_raw` raises CapReached, which is not an httpx.HTTPError, so a canary that crosses the cap ends as a traceback with exit 1, not the documented 2 (run.json is still written by the finally). Not reachable at 8997 calls against a cap of 12000; fix by catching CapReached next to HTTPError.

4. NOTE. Exit 1 fires on `old_vs_new_differ` even when the A-A difference is non-zero (fail_embeds: 36 old/new differ, 16 and 17 old/old, new/new). Documented as "read the record". Not a defect; the summary does not say whether the old/new difference exceeds the null.

5. NOTE. Time is still reported, with ratios, when runs were degraded (exit 1 only). In ok_backlog5 the table shows ratios near 1.0 and a total that looks like a slowdown from timeouts and resets, not parallelism. The operator must read degraded_runs first. A degraded run's seconds are not marked.

6. NOTE. check_code records `git_dirty` (tracked files only, `--untracked-files=no`) and does not refuse on it. An untracked or edited time_f19_b4.py, or a changed guard (only a sha256), is recorded or not seen but not gated. Only the lock, --old and --new are tied to commits.

7. NOTE. Contention: `loaded_changed` is reported only, and per-canary `loaded` is recorded but not compared. Another lane loading a model on B4 mid-run is caught only if it halves the canary rate. Canary rate is n/(total-load) over about 200 tokens, so it is noisy and measures the first canary as the reference (a cold first canary makes later ones easy to pass; a lucky fast first makes a false abort). Abort discards the summary; run.json keeps the data.

8. NOTE (equiv_offline.py blind spots). It cannot see: a mutant that starts the tasks one after another (serial) because it never measures overlap; outer cancellation of expand_query; an embedder that swallows CancelledError; stateful or concurrency-dependent embedders; the embedder's own prints (the fake prints nothing); exceptions compared only by type and text. The F19 fault check covers the overlap. The leftover check gives the loop two steps, so a slow-cancelling embedder is not seen. Its mutant table's "wait for all" row is caught only by the hang mode (26 of 1000 here).

9. NOTE. A cancelled-but-unread span's embedding that raises SystemExit in its own cleanup is swallowed (kept as "base", never read). Old never reached it. Consistent with the stated rule.

## REVIEW_F19_FIX.md claims checked
- Claim 15 (address no longer written) is overstated: see findings 1 and 2.
- "Exit 2 for the call-cap abort": true for expand_query paths; not for a canary (finding 3).
- Backlog-5 numbers (533 ReadErrors, 103 degraded, 132 s) did not reproduce exactly (476, 101, 128 s). The case is timing-dependent; the direction holds. The 36/16/17 and 27.1/4.7 s figures reproduce (27.6/4.8 s for the clean case).
- "Loaded models recorded at every canary and compared start/end": true, but informational only; nothing aborts on it.
- 20,000/0 diff, 4,206/1,012/7,549 counts, 8,997 call basis, and the equivalent ninth mutant: all reproduced or sound.
- "No embedder call still running after return" is checked after two loop steps only.

Used system Python: no. Deleted anything: no. Used a heredoc: no (all files via Write; no here-strings, no `&` typed by me).
