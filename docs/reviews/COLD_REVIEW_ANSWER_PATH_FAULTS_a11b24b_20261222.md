# Cold review of a11b24b (answer path fault register)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Recorded 2026-12-22T14:52Z (Tue Dec 22 08:52:49 CST 2026).

A fresh agent wrote this review. It had not seen the code being written, and was given the commit and the questions, not Lane A1's conclusions (ruling 20261222b: "every piece of code gets a cold review by a fresh agent that has not seen it written, recorded with the commit"). Its text follows unchanged, with a demoted top heading. The disposition is at the end.

## Cold review of a11b24b (fault register)

Lane H / cold review. Both suites run offline: backend 13 PRE-PASS, 12/12 FAIL, exit 1 (as designed); frontend 3 precondition ok, 6 F not ok. Each failure message matches the reason the file names (read from the printed details).

## Findings (most severe first)

1. IMPORTANT. F2 halves are not independently fixable. backend/test_answer_path_faults.py:166-168 asserts on bot.forward()'s answer, but main.py:1260 post-processes the answer after bot (it already special-cases "Verification Failed:"). A fix in main.py (replace the text before SearchResponse) leaves both backend F2 checks red though the visitor is fixed; their name says "the answer sent to a visitor". Conversely frontend/test/answerPathFaults.test.mjs:94 hard-codes the bot's old text, so a backend fix leaves the page F2 red forever, and a page-only fix leaves backend F2 red. Scenario: a correct fix on either side cannot turn the register fully green. The doc (F2 "Tests") does not say that one half is expected to be retired.

2. IMPORTANT. Doc claim "a precondition fails if the copied source line is gone" (doc line 103) is false for two copies.
   - F6: make_label (py:147-148) is compared only to GEN_LABEL, a constant in the same file (py:151). That is a tautology. Nothing reads pipeline/scripts/ingest.py:342/394. If ingest changes its rule (e.g. stops using "?" or changes S%02d), the F6 checks keep failing on a label that is no longer stored.
   - F3 badge: the mirror `badge` (mjs:120-121) is static. The precondition (mjs:57-62) only checks that strings exist in App.tsx, not the branch order.
   Also the doc F3 says "a fix on either side moves it" (doc line 58). Only a main.py fix moves it. A page-side fix (e.g. no green badge when evidence is empty) keeps the test red, because the test reads `verified` from main.py and runs the copy of the badge rule. Fixing in App.tsx at 708 breaks the 'response.verified ?' precondition instead.

3. IMPORTANT. F3 "reads field" tests (mjs:114-118) can go green vacuously. They pass on any occurrence of the field name in frontend/src/**/*.ts(x), including the SearchResponse interface declaration, a comment or a test-helper. The natural first edit to a fix, adding `answer_unavailable?: boolean` to the response type, turns them green with nothing read. They go red only because the page has no mention today. The naming ("reads") is stronger than the assertion.

4. NIT. F1/F2 render mirror (mjs:40-49) omits `.flatMap(expandSentenceIdRange)` (App.tsx:97-111, 750). Range labels like `_S02-S04` are not expanded, so the mirror can differ from the page for ranges. The F1 and F2 inputs do not use ranges, so the checks are unaffected. The COPY note should say so. The mirror also drops the `unverifiedSet` pill logic, which is fine.

5. NIT. F5 checks (py:193-203) re-implement `refused = len(answer_sids) == 0` locally. A fix that changes how main.py computes `refused` (not the regex) leaves the check red, and a fix that renames the regex fails a precondition. The doc says only the regex fix was shown to pass. That is true but narrow.

6. NIT. F4 second check per spelling (py:181-182) requires the answer to carry the stored label. A fix that verifies the quote but leaves the model's spelling in the text is sensible and stays red. The doc says the stored label is expected, but this is a design choice, not the fault.

7. NIT. F6 check 1 (py:216-217) demands `_norm_sid` return exactly `[GENESIS_1_?_S00]`. A reader-side fix that normalizes "?" differently stays red. The file does flag a source-side fix as replacing these checks.

8. NIT. F8 (py:241-246) `uses_context` is satisfied by any use of the names `state`, `limit`, `getenv`, `environ`, `detail`, `user_id` in the handler, including `exc.detail` used trivially, with the fixed text unchanged. The `or not (both phrases)` arm is also a green path with no differentiation (e.g. dropping both phrases for everyone). Accepted as a permissive rule; it could go green with the fault only half-fixed. The checks do not tie to the 100/day case.

9. NIT. mjs:64 `indexOf('"No relevant commentary found."')` hits the comment at main.py:895 first, not the return at 898. It works only because the 700-char window reaches the return. If that comment is reworded, it is fine. If the return text moves more than 700 chars from the comment, the precondition would fail loudly. The failure is safe, but the reason the check works is accidental.

10. NIT. Doc F2 says the visitor sees "Missing: ['']". Backend detail shows the real text is `Missing: ['[NUMBERS_11_5_S01]']` and the page drops the bracketed label. This is true per the mirror, but the mirror is the only evidence (not run in a browser). Flagged under NOT checked.

11. NIT. py:63-66 `flat()` stubs `bot.answer_deadline.run_bounded` and never restores it, and `bot._try_repair_quote_llm` is stubbed globally. This is fine for a standalone script. Stated for anyone who imports the file in a pytest run (it also exits at import, py:154-156, 254-257).

PRE-EXISTING: main.py:15 is upper-case only while App.tsx:740 accepts lowercase (the comment at App.tsx:736 says so). This is the F5 cause, not a new finding.

## Questions

- Is it intended that the two F2 halves go green only when both sides are changed? If yes, say so in the doc.
- Should F3 "reads field" require a usage (e.g. `response.<field>`) rather than any occurrence?
- Should F6 precondition read ingest.py's label rule (or the F6 doc say the copy is unguarded)?

## Checked and sound

- Doc counts: 13 preconditions, 12 backend checks, 3 precondition + 6 F frontend tests all match the runs.
- Doc line numbers match the source: App.tsx 708-710, 740, 744, 797, 838-839; main.py 15, 453, 454, 816, 893-905, 904, 1081-1082, 1096-97, 1260, 1295, 1304; bot.py 1323; ingest.py 342; visibleText.ts 39-42; align_verses "?" at ~186-192. Badge branch text and regexes in the mirrors match App.tsx 740/744 and main.py:15 (the regex is exec'd from the real line).
- The F2, F4, F5, F7 checks run the real GroundedGillBot.forward; the failures are the named reasons (Verification Failed text; cited_sid_not_in_context; empty answer_sids; no_gill_quote_for_citation). Controls (F4, F6, F7) pass first, so each failure is not a broken fixture.
- F1 verifier claim holds: bot.py:435 strips bracketed insertions like "[work]".
- Check-count guard (py:249-254) and the exit codes work.
- Hygiene: no address, key, token, credential, key path or private URL in the three files. Only a session UUID and a ruling id.

## NOT checked

- No browser render; F1/F2 "what a visitor sees" rest on the mirror.
- No mutation run of the "shown to pass" claims in the doc (F5 case-insensitive regex, F1 regexes, F3 verified=False).
- The `a1-answer-*` waiting-list items and ADR-0009; test_chapter_end_labels.py's ZERO-PAD arm; the "seen but not tested" list (gill_search ~393 only glanced).
- baml_client, .env, endpoint_guard.py (not read, per rules).

---

## Disposition (Lane A1, in the commit that records this review)

Each IMPORTANT finding was checked against the source and found true. Each is fixed, and each fix is proved by a mutation on a scratch copy, never on the branch.

1. **Fixed: F2 halves are now independently fixable.** One fault, either side.
   - Backend: both F2 checks pass if bot stops writing the sentence, or if main.py's `Verification Failed:` block assigns `answer` (read by ast).
   - Page: the F2 test accepts the same two backend fixes (read from source), or a clean page render.
   - Proof: adding `answer = "..."` to that block in a copy of main.py turned both backend F2 checks and the page F2 test green.
2. **Fixed: both copies are now guarded.**
   - F6: the precondition now reads ingest.py's two label lines (342, 394). Proof: changing `S{i:02d}` to `S{i:03d}` in a copy fails it, and the file exits 2.
   - F3 badge: the precondition now checks the branch order (`{response.verified ? (` → Verified Source → the refused/partial branch → Partial Coverage → `) : (` → Unverified), not only that the strings exist. Proof: changing the branch start in a copy fails it.
   - The doc no longer says a fix on either side moves the badge test. It says a main.py fix turns it green, and a page fix fails the precondition and must update the copy.
3. **Fixed: the F3 "reads" tests need a property read.** They strip comments and require `.field` in code.
   - Proof: a type declaration plus a comment mention stays red; `r.answer_unavailable` turns its test green.

**NITs:**
- 4: the copy now says it omits `expandSentenceIdRange` and why that does not matter for these inputs.
- 9: the empty-commentary return is now found by `answer=("No relevant commentary found."`, not the comment.
- 10: the doc now says the "['']" detail comes from the copy of the render, not from a browser.
- 5, 6, 7 and 8 are kept. They are named in the doc's "Some checks expect one shape of fix" list.
- 11 is kept: the file is a standalone script and exits on import, as the review says.

**PRE-EXISTING:** the main.py/App.tsx case mismatch is F5's cause, as the review says.

**Counts after the fixes:** backend 13 preconditions pass, 12 checks fail (exit 1). Page: 3 preconditions pass, 6 tests fail.
