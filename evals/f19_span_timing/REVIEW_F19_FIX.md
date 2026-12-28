# F19 fix: what it changes, how it was checked, cold review CC

Ruling 20261223a, Lane A1 item 3: "F19 is first for 0.4.0: draft the fix, prove the search results are unchanged,
and measure the time saved on B4, not on E or F."

## The fault (F19)

`expand_query` (backend/query_expansion.py) embeds every 2- and 3-word span of the question one call after another.
A 24-word question makes 46 embedding calls in a row before the search starts. The fault check is F19 in
backend/test_answer_path_faults_bx.py on PR #40 (commit 1fb3b40).

## The fix

Every span's embedding starts at once, as one task per span. Each task keeps its own outcome
(`_embed_span_outcome`: returned, raised an Exception, or raised another BaseException). The outcomes are read
one by one in the old span order, under the old rules, so the matches, the degraded flag and the lines printed
are the same as before. When every key has matched, or a raise ends the loop, the spans not yet read are cancelled
and not waited for. The old loop never asked for them.

## Checks

1. **The F19 fault check (#40 at 1fb3b40) on the fix:** exit 0. All 7 preconditions pass, and so do F19-a
   (2 rounds, 46 texts) and F19-b (2 rounds, 44 texts, degraded flag set). On release-0.4.0 F19-a and F19-b fail.
2. **Offline equivalence (`equiv_offline.py`, old = release-0.4.0, new = this branch, 20,000 cases):**
   20,000 identical, 0 different.
   - Each case compares the outcome (the four return values, or the exception type and text, or "hung") and the
     printed lines.
   - It also checks that every text the old version embedded is embedded by the new one, and that no embedder
     call is still running after the new version returns.
   - Covered: 4,206 cases with a span match, 1,012 with every key matched, 7,549 degraded. Ten embedder
     behaviours: returns; some calls fail; the whole question fails; every span fails; KeyboardInterrupt;
     SystemExit; CancelledError; a hang; a synchronous raise; an exception object returned. Each of the six
     triggered behaviours was seen both where the old loop reached it and where it did not.
3. **Mutants of the fix (1,000 cases each), all but one caught:**

   | mutant | what it breaks | result |
   |---|---|---|
   | v1 of this fix (`asyncio.gather` of every span) | waits for spans the old loop never reached; a synchronous raise escapes; BaseException after the break | caught: 294 differ, 80 cases where it did not embed what old embedded |
   | reversed reading order | order | caught: 308 differ |
   | no `break` | stopping point | caught: 23 differ |
   | degraded flag not set | flag | caught: 256 differ |
   | BaseException swallowed | SystemExit/KeyboardInterrupt | caught: 183 differ |
   | no cancel of unread spans | cancelled spans left behind | caught: 4 cases with calls still running |
   | matched_span lower-cased | match record | caught: 98 differ |
   | wait for every span before reading | the wait | caught: 4 differ, 99 with calls still running |
   | the `except CancelledError: raise` clause deleted | none visible | not caught: equivalent, because a captured CancelledError is raised again at the same point |

4. **The timing script, offline against a fake Ollama on loopback** (inside `unshare -rn`; harness in
   `offline_harness/`):
   - Refusals, exit 2: the lock not committed; --old not at the base commit; no witness strings; no server; a
     canary under the floor; the model missing.
   - The call-cap abort exits 2. A server version change voids the run, exit 2.
   - A clean fake: exit 0. Every old/new pair is the same, and old/old and new/new differ 0. 27.1 s old, 4.7 s new.
   - Every 4th call failing: exit 1, degraded on both arms. The old/old and new/new differences (16, 17) show that
     the old/new differences (36) come from the server, not the fix.
   - **A fake server with an accept backlog of 5 (Python's default):** exit 1. 533 ReadErrors, 103 degraded runs
     on the new arm, and the new arm is slower (132 s vs 27 s). This is the burst in "Does NOT solve" below, made
     real. The script reports it instead of a speed-up.
   - To rerun: `sh offline_harness/setup.sh <worktree> <new dir>`, then
     `env -i PATH=/usr/bin:/bin HOME=$HOME unshare -rn sh offline_harness/cases.sh <worktree>/.venv/bin/python <new dir> offline_harness/fake_ollama.py`.

## Cold review CC (on v1 of the fix, the first offline script, the timing script and the lock)

| # | finding | disposition |
|---|---|---|
| 1 | a hang after the break point now blocks the return | fixed: unread spans are cancelled, not awaited (check 2, "hang") |
| 2 | SystemExit/KeyboardInterrupt from a span old never reached now kills the loop | fixed: each task keeps its BaseException; it is raised only when the old loop would have reached that span |
| 3 | a synchronous raise from embed_fn escaped | fixed: the call is inside the task's try (check 2, "sync") |
| 4 | up to 39 concurrent calls to the proxy, with no cap | stated below; measured offline (backlog-5 case); the B4 run counts degraded runs and error types |
| 5 | an exception object returned (not raised) | now the same as old: it reaches `_cosine_distance` and raises TypeError there (check 2, "retexc") |
| 6 | the rest holds | — |
| (a)–(h) | the offline script missed BaseException, hang, sync raise, case of matched_span, weak break coverage, unasserted call totals, no coverage gate, usage name | all added (check 2). Call totals are checked as "old's texts are a subset of new's" |
| 7 | degraded runs not counted | counted per arm. Exit 1 if any run is degraded or any old/new pair differs |
| 8 | pooled median | replaced by a per-question table: span count, median and range per arm, old/new ratio |
| 9 | the call-cap abort escaped as SystemExit from a task | the embedder raises an Exception and sets a flag; main aborts with exit 2 on the flag |
| 10 | --old and --new not tied to commits | --old must be the base commit's blob, --new HEAD's blob; HEAD and dirty files recorded |
| 11 | the call-count basis left out whole-question calls | basis now 8,556 + 432 + 5 + 4 = 8,997 (cap 12,000) |
| 12 | the rate floor compared generation with embedding; checked only at start and end | basis restated as uncalibrated; a canary after every replicate must reach the floor and at least half the first canary's rate |
| 13 | the witness is self-attested; contention not detected | the record says self-attested; loaded models recorded at every canary and compared start/end |
| 14 | B4 direct, not the production path | stated in the script and in the summary |
| 15 | run.json stored the B4 address | run.json now writes the id, not the address. This did not stop the address leaking: cold review CD found it in the abort text and on stdout (CD-1, CD-2, below) |

## Cold review CD (on the changes made after CC; review in `cold_review_CD.md`)

CD found no blocker. It found the fix equivalent: the offline F19 check exited 0, the equivalence script gave
20,000 of 20,000 the same, and its own probes (a swallowed cancellation, a raise during cleanup, a hang, a late
exception, an outer cancel) showed no difference between old and new. Its 6 mutants were all caught.

| # | finding | disposition |
|---|---|---|
| 1 | an abort message can carry the B4 URL | fixed: a failed request is reported by type and HTTP status only, and every abort message is redacted (base URL and host:port become `<B4>`) |
| 2 | stdout carries the URL: expand_query prints `str(e)`, and httpx puts the URL in that text (2,247 lines in the fail_embeds case) | fixed: the embedder raises its own `EmbedFailed` with the type and status, never the httpx text. Every harness case now counts the fake server's address in its log and output; the count is 0 in all 15 cases. The script as it was at 5fe0804 gives 2,247 on fail_embeds, so the count can see a leak |
| 3 | a canary that crosses the call cap ends in a traceback, exit 1 | fixed: the cap is caught in main and exits 2 (new case cap_in_canary) |
| 4a | exit 1 even when only the null pairs differ | kept on purpose: any difference or degraded run gives exit 1, which is the conservative reading. The summary separates old/new from old/old and new/new |
| 4b | times are printed for degraded runs | the per-question table now has a degraded_runs column, and the summary has a times_note saying times from degraded runs are not a clean measure |
| 4c | changed tracked files are recorded, not refused | fixed: the script refuses, exit 2 (new case dirty) |
| 4d | contention is seen only through the canary | stated: the canary and the loaded-model list are the only contention checks |
| 5 | blind spots of the equivalence script | listed below; not closed |

New harness cases after CD: tags_500 (/api/tags returns 500), canary_500 (a canary returns 500), cap_in_canary
and dirty, each exit 2. All 15 cases give the expected exit code.

The equivalence script cannot see:
- a fix that starts the spans one after another (the same results, no time saved: only the B4 timing shows this);
- outer cancellation of expand_query itself;
- an embedder that swallows its cancellation;
- an embedder with state shared between calls;
- the embedder's own prints;
- a leftover-task check after only two loop steps.

The backlog-5 numbers vary from run to run: 533 ReadErrors, 103 degraded, 132 s in my run; 476, 101 and 128 s in
CD's. The finding (more failures and a slower new arm) is the same in both.

The changes made after CD go into the next joint cold review with the other 0.4.0 changes, before the B4 run.

## Cold review CF (on 7129b87, the changes made after CD; review in `cold_review_CF.md`, Part B)

CF found no blocker. It reran all 15 cases with the expected exit codes and a leak count of 0, and reproduced the
2,247 figure on the 5fe0804 script.

| # | finding | disposition |
|---|---|---|
| B1 | the leak count has no positive control and looks for one literal (host:port) | fixed: the count looks for the bare host and the bare port (with word boundaries) separately, and a positive control, leak_control, gives the count a fixed text holding a URL, a split `('127.0.0.1', 18934)` pair and two numbers that only contain the port: it must give host 2, port 2, and does. Every other case counts 0 and 0. Not done: a case where the script itself leaks through an embedder (CF's suggestion); echo_addr is the nearest, and there the redaction holds |
| B2 | strings the server sends back (model names, details) are written unredacted to run.json, summary.json and stdout | fixed: run.json, summary.json and the printed summary pass through `redact`, which now also replaces the bare host. New case echo_addr: the fake server puts its address in a model name and a details field; exit 0, count 0 |
| B3 | a failed `git status` counts as a clean tree; the advice is wrong for a phantom "M" | fixed: a failed status refuses ("the tree's state is unknown"); the dirty refusal names `git update-index --refresh`. Untracked files are still not refused, only recorded by sha256 |
| B4 | an empty address from the guard would make `redact` insert its label between every character | fixed: an empty address or hostname refuses (new case empty_guard, exit 2) |
| B5 | a cap hit during key initialisation is reported as "did not all load" | fixed: the abort names the cap (new case cap_in_init, exit 2, "over the lock's max_embed_calls (3)") |
| B6 | `times_note` is printed on clean runs | fixed: printed only when a run is degraded |
| B7 | "Does NOT solve" should say what the redaction covers | added below |

Harness after CF: 19 cases. The ones that should refuse do, exit 2 for the right reason: uncommitted, wrong_old,
no_witness, dirty, empty_guard, no_server, cap, slow_canary, drop_digest, tags_500, canary_500, cap_in_canary,
cap_in_init and change_version. ok and echo_addr exit 0, and ok_backlog5 and fail_embeds exit 1. leak_control is
the positive control. The changes made after CF go to one more cold review before the B4 run.

## Cold review CX (of 5c49701), and the last review before the run

CX reviewed the script and harness at 5c49701 from the code, not from this record. One should-fix, six notes.
Under Chris's ruling of 23 Dec (one cold review, then one check of the fixes; more only for a fault that could
reach published text, live or a secret), CX is the check after CF. Its should-fix is an exit code, not a leak,
so no further review follows: the fixes below are committed and the B4 run goes ahead.

| # | CX finding | Done |
|---|---|---|
| 1 | should-fix: only HTTP, EmbedFailed and CapReached errors exit 2. A server answering /api/version with HTML, a list from /api/tags or the canary, a string `total_duration`, or an existing `--out` folder crashes with a traceback and exit 1, which the docstring says means "ran, but degraded" | fixed: any other exception aborts as "run fault (not a measurement): <type name>", exit 2, at two levels (inside `main`, so the record is written, and around it). The message carries the type name only. New cases version_not_json, duration_str and out_exists each exit 2 with a leak count of 0/0 |
| 2 | note: `redact` is a substring replace of the bare host; a short hostname would rewrite hex in digests and shas | not changed: B4 is a dotted address in the guard. Stated below |
| 3 | note: split and re-encoded address forms are not replaced | already stated below; CX's runs agree |
| 4 | note: no case for a failed `git status`, a `--new` that differs from HEAD, or a thesaurus-key mismatch | not added; these rest on reading the code |
| 5 | note: the timing script's own bytes are not recorded; any guard path is accepted | fixed for the script: the record now carries `script_sha256`. The guard path is not pinned; stated below |
| 6 | note: the dirty refusal misfires only on tracked changes, and names the remedy | no change |
| 7 | note: this record's claims match the runs | no change |

Harness after CX: 22 lines, i.e. 21 cases and the leak control. Expected exit codes, all seen: 0 for ok and
echo_addr; 1 for ok_backlog5 and fail_embeds; 2 for the other 17. Leak count host=0 port=0 in all 21 cases;
the control shows host=2 port=2. (cases.sh itself ends with exit 143: that is `wait` on the fake server it has
just stopped, not a case.)

## Does NOT solve

- **What the redaction covers.** The address is replaced where it appears whole: the base URL, host:port and the
  bare host. A form that splits or re-encodes it (an IPv6 form, a different case, a percent-encoded host) is not
  replaced. The bare port is not replaced, since it would also hit counts and times. The harness counts host and
  port separately, so a split form in the fake server's own address would show.

- **The burst.** A question of 24 words now sends up to 46 embedding requests at once (39 for the longest
  question in the lock). A server or proxy that refuses or times out under that burst turns a span call that used
  to succeed into a failure. That sets the degraded flag, which turns off the boost. The offline backlog-5 case
  shows this can happen. Whether the LiteLLM proxy and E/F do it is not measured; B4 is measured instead (ruling
  23a). Sending all spans in one embedding request (the API takes a list) would remove the burst, but it changes
  the embedder's interface and is not done here.
- **Extra calls.** Spans after the point where every key has matched are started, then cancelled. The server may
  already have done the work. Offline: 391,515 old calls vs 564,197 new.
- **The production embedder's own print.** `_get_embedding` prints a `[TIMING]` line per call. More calls start,
  and their lines come in finishing order, not span order.
- **A short host name.** If the guard ever gave a short bare hostname, `redact` would also replace it inside
  hex digests and shas in the record. B4's address is a dotted one, so this does not arise on the B4 run.
- **The guard file is not pinned.** The run records which guard it imported and the address role "B4", but
  any guard path is accepted.
- **B4 is not production.** The saving measured on B4 is what B4's own parallelism gives. E/F behind the LiteLLM
  proxy may give more or less.
