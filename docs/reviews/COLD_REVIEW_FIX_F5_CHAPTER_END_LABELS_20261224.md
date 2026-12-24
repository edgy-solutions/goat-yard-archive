# Cold review EK: F5, chapter-end labels read in the answer and the reasoning (2026-12-24)

Lane A1. Reviewer: helper EK (cold: given the code and the purpose, not the author's conclusions).
Tree reviewed: branch laneA1/fix-f5-chapter-end-refused-040-20261224 on 61ca47a, uncommitted, the same files as this commit:
backend/main.py, frontend/src/App.tsx, backend/test_chapter_end_in_answer_f5.py, frontend/test/reasoningLabelsF5.test.mjs.

## Verdict

The change does what it says. No blocker, no should-fix.

## Runs (offline, unshare -rn, the uv venv)

- test_chapter_end_in_answer_f5.py: 13 checks, 0 failures.
- node --test frontend/test/reasoningLabelsF5.test.mjs: 5 tests, 0 failures.

## Notes (no change made)

1. main.py:18. With the wider pattern, any bracketed `[word_S<digits>]` in the answer counts as a label, mixed case
   included. Author's check of bot.py: a label in the model's citation field is extracted in any case
   (bot.py `extract_ids`, `[a-zA-Z0-9_]+_S\d+`) and checked against the context. If it is not found, the answer becomes
   "Verification Failed ... Missing: ['...']". There the quote mark after the bracket keeps main.py's pattern from
   matching, so that answer is still marked refused. A label that appears only in the answer text, with an empty citation
   field, passes bot.py unchecked. main.py then marks the answer not refused, so the "considered" pills are not shown and
   the trace score is 1. An upper-case label already behaved this way before the change, so this is not new; it is named
   in the PR's "Does NOT solve". The partial-match list (main.py ~1099) still keeps only labels that were retrieved.
2. bot.py (86, 203, 495, 611) and structured_answer.py:51 keep their upper-case patterns on purpose. Verification runs
   on the upper-case spelling, and the stored spelling is written back afterwards. main.py and the page are the readers that
   see the stored mixed-case spelling, and those are what this change widens.
3. Grouped labels `[A_S01, B_S02]` and range labels `[X_S02-S04]` are not read, before or after the change. The test pins
   the grouped case; the range case is not pinned. An answer whose only citations are grouped is marked refused: a
   register candidate, not fixed here.
4. test_chapter_end_in_answer_f5.py:52. The precondition counts lines that begin with `_SID_IN_ANSWER_RE = `, so an
   indented second definition would not be seen. The test runs main.py's own definition line, but it reads the
   refused decision from the source text rather than running it.
5. The page test finds exactly one reasoning split and its match. Its OLD COPY arm shows the test can see the fault.

## Author's runs on the same tree

- The F5 register checks (backend/test_answer_path_faults.py, frontend register test) are run after the merge into the
  rehearsal, with every suite (ruling 22h).

No check of fixes: the review found nothing to fix (ruling 20261223o, precedent R17).


## Addendum 2026-12-24T05:27Z: follow-up R19 (cold review EL)

evals/accept_0_3_3.py keeps its own copy of main.py's label pattern (`SID_RE`). Its test,
evals/test_accept_0_3_3.py, asserts that the copy equals main.py's pattern. After this fix it did not (65/66 on the
rehearsal). The copy is now main.py's mixed-case pattern.

Cold review EL: no blocker. One minor should-fix: there was no witness_draw case with a chapter-end label. Two checks
are added for it (66 -> 68 checks). An answer citing only [NUMBERS_10_End_S1] is a clean draw, and that label is
recorded as cited. With the old upper-case pattern restored on a copy, the run gives 65/68: the pattern-equality check
and both new checks fail.

Behaviour change, as EL describes it, and intended: an answer citing only chapter-end labels no longer fails
witness_draw with "cites no sentence id". It goes on to the orphan and verified checks. A fully lower-case label is now
read too, and becomes an orphan, because context labels are stored verbatim.

Every suite was run in place on this tree with the change: 21 of 21 passed, before the two checks were added. The
eval test was re-run after: 68/68.

Does NOT solve: evals/run_eval.py:93 `SID_FORMAT_RE` (and RANGE_RE, line 94) still admit upper case only, on purpose
according to their comment. So run_eval drops chapter-end labels and undercounts their citations. This is listed
as a register candidate, not fixed here.
