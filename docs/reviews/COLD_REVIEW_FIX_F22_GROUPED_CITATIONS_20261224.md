# Cold review EY, fixes EZ, check of fixes FA: F22, grouped and range citations (2026-12-24)

(The 0.3.3 eval follow-up has its own review record below: FB, FC, FD, FE.)

Lane A1. Cold reviewer: helper EY (given the code and its purpose, not the author's conclusions). Implementer of the
fixes: helper EZ. Check of the fixes: helper FA (ruling 20261223o: one cold review, then one check of the fixes).
Tree: branch laneA1/fix-f22-grouped-citations-040-20261224 on a617c64, uncommitted, the same files as this commit:
backend/bot.py, backend/main.py, backend/test_quote_cite_grouped_f22.py.

## The fault

A quote cited by a group, `[A_S01, B_S02]`, or by a range, `[A_S01-S03]`, was never compared with Gill's text. The
quote pattern read a single label only. A visitor would see an invented quote under "Verified Source", and an answer
cited only by groups was marked refused, because main.py found no label in it.

## Cold review EY

One blocker, three should-fixes, three nits.

- **Blocker:** the main.py hunk does not merge onto the 0.4.0 rehearsal. The rehearsal's pattern reads mixed-case
  chapter-end labels (125ecaf), and the first draft read upper case only. The bot.py `cited_sids` hunk also conflicts there.
- **Should-fix 2:** a padded bracket, `[ A_1_1_S01 ]`, hid an invented quote. The page shows that bracket as a citation.
- **Should-fix 3:** a range with thousands of digits raised ValueError in `expand_cite_labels`, and nothing caught it.
- **Should-fix 4:** an exact mixed-case `[NUMBERS_10_End_S01]` was newly recorded as unreadable_citation.
- **Nits:** a quote found in one label of a group credits every label in it (by design). `_LAST_SID_RE` and
  `_QUOTE_AFTER_MATCH_RE` still read single labels only (old behaviour). main.py's pattern was stricter than bot's.
- **Checked with no fault:** spaces without a comma, duplicate, nested, adjacent and cross-book brackets, and reversed
  or oversized ranges all fail safe. A differential fuzz of 4000 single-label answers found 0 differences. Regex time
  on 20 kB adversarial strings was at most 5 ms.

## Fixes EZ

- **Case rule:** `_CITE_LABEL`, `_CITE_LABEL_PARSE_RE` and main's `_SID_LABEL` take the prefix class `[A-Za-z0-9_]+`.
  `_S` stays upper case.
- **Padding:** `QUOTE_WITH_CITE_RE` and `_SID_IN_ANSWER_RE` allow `\s*` just inside the brackets. The captured text
  excludes the padding.
- **Huge numbers:** the parse pattern takes `\d{1,9}`, and `int()` is wrapped, so a bad number gives None
  (unreadable_citation).
- **Tests:** test_quote_cite_grouped_f22 has 43 of 43 checks, up from 34. test_quote_cite_pairing is 14/14 and
  test_structured_answer 24/24, both unchanged.
- **Mutants:** each mutant fails its named checks. The mutants were an upper-case-only prefix, no padding, `\d+`
  without the try, and EY's first-label-only check.

## Check of fixes FA

All four fixed, and no new fault that reaches published text.

- No invented quote passes that failed before, and no real quote newly fails. In a differential of 28 probe cases,
  every difference is either a closed hole or a new unreadable_citation.
- **Fail-safe, by design:** a prose bracket that names a label, such as "[see ZZ_1_S01 above]", now records
  unreadable_citation. Before, such a bracket passed silently.
- Timing was 0.002 s or less on 16-21 kB strings.
- **Mutants:**
  - a reverted prefix class fails 3 checks;
  - with the padding removed, 3 fail;
  - with the digit cap raised, the huge-number check fails.
  - The MAX_CITE_RANGE bound and the main.py partial-match change have checks but were not run against a mutant.
- **On a hand-merged rehearsal copy:**
  - the register is 9/9, and f22 is 43/43;
  - f11, scripture_marks, pairing and structured_answer are unchanged;
  - answer_status is 17/19 before and after; the 2 failures need the network.
  - Two rehearsal tests differ. test_chapter_end_labels MUT-WRITE-BACK-FIRST pinned the old hole and now fails
    because the hole is closed. test_chapter_end_in_answer_f5 execs the single `_SID_IN_ANSWER_RE` line, which is
    now several lines, so it aborts. Both are changed in the rehearsal merge, not here: those tests are not on this base.

Review reports are kept in Lane A1's private data, review_reports_20261224 (EY, EZ, FA, FB, FC, FD, FE).

## Follow-up: the 0.3.3 acceptance eval (implementer FB, cold review FC, fixes FD, check of fixes FE)

Every suite was run on the fix tree before this follow-up. One differed from its base:
- evals/test_accept_0_3_3.py was 65/66. evals/accept_0_3_3.py holds a copy of main.py's label pattern, because it
  runs from an operator's shell without the backend. The copy was the old one-label pattern.
- So its witness draw would have missed a group or range citation.
- This follow-up is like 33d3d78 (R19) for F5.

- FB copied main.py's _SID_LABEL and SID_RE, and bot.py's MAX_CITE_RANGE, _CITE_LABEL_PARSE_RE and
  expand_cite_labels. It added cited_labels(), which keeps an unreadable bracket's own text, so the draw is
  faulty, never clean. The drift checks read each source by ast; each is asserted found exactly once.
  - FB also changed one line it did not report (`NS = "gya-frontend"` lost a space). Lane A1 found it in the diff
    and restored it before any suite ran.
- FC (cold review), two should-fix:
  1. A bracket bot.py's faithfulness pass reads as a citation but main.py's pattern does not, e.g.
     "[ABC_S01 XYZ_S09]" next to one good citation, drew clean.
  2. Source mutants nothing caught: bot.py's _ANY_CITE_RE narrowed, _CITE_SIGN_RE to two digits, and main.py's
     _labels_in_brackets keeping an unreadable bracket.
     - Lane A1 ran FC's six mutants against backend/test_quote_cite_grouped_f22.py itself. It caught three
       (upper-case _CITE_LABEL, the semicolon separator, the inverted sign test) and missed those three.
- FD (fixes):
  - The eval copies _ANY_CITE_RE and _CITE_SIGN_RE and walks them as bot.py does, with 4 drift checks and
    6 behaviour checks (96 in all).
  - test_quote_cite_grouped_f22.py gains a mixed-case unreadable bracket, one-digit S-numbers, and main.py's
    _labels_in_brackets read by ast (47 in all).
  - Mutants: each of the three now fails a check, and dropping the eval's new walk fails 5.
- FE (check of fixes): both findings fixed. No new check passes on nothing; three mutants on cited_labels were each
  caught. No blocker, no should-fix. Note: an unreadable bracket is caught because its raw text is not a context
  label.
- Every suite on the fix tree, against the same run before the follow-up, is the same except
  test_quote_cite_grouped_f22 (43 to 47 checks) and test_accept_0_3_3 (65/66 to 96/96).

## Does NOT solve

- A group credits every label in it with a quote found in any one of them.
- `[X_S1-S2]` expands to S01 and S02. Stored labels are written `S%02d`, so this matches ingest, but an unpadded
  stored label would read as not in context.
- `_LAST_SID_RE` and `_QUOTE_AFTER_MATCH_RE` still read single labels: prose after a group is not stripped.
- Reach on live is unconfirmed: it is not measured how often the model writes a group or a range.
- The page expands a range on its own (frontend/src/App.tsx expandSentenceIdRange). It pads to the first number's
  width, needs "-S" before the end, and has no cap. So a range with a one-digit start, or of the form "S01-03", is
  checked here but its markers find no passage on the page. A huge range is expanded in full in the visitor's
  browser. That is F23, a separate fix.
