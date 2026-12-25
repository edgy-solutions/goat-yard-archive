# Cold review GC: the rehearsal's F7, F8 and F9 merges and two test follow-ups, 2026-12-24

Reviewed on the trial head 151fe3f, read only, with mutants on a copy. The reviewer got the code and the intent, not
my conclusions. Review limit (ruling 20261223o): one cold review, then one check of the fixes.

| commit | what | verdict |
|---|---|---|
| ec91c24 | merge of F7 (#115) into the F22 grouped-citation code, bot.py, resolved by hand | correct; SHOULD-FIX: no test uses a group |
| fa1f546 | merge of F8 (#117), App.tsx and visibleText.ts, resolved by hand | no defect; 2 NIT |
| b1ba788 | merge of F9 (#114) over F10's (#90) key client, no textual conflict | no defect |
| e8311ef | the page register's render copy follows Lane B's underscore rule | 2 SHOULD-FIX |
| 151fe3f | test_answer_key counts the visitor decision in the function that calls the bot | sound; 1 NIT |

No blocker.

## Should-fix, and what was done

1. **ec91c24: no test exercises a group.** GC's mutants passed every named test: taint only the first label of a
   group (M1), and mark only the first label as quoted (M2). Done: backend/test_scripture_quote_group_f7_f22.py, 7
   checks on free text `"..." [A, B]` with test_scripture_quote_sid_f7.py's fixtures (a control on one label; a
   verbatim KJV group; repaired and failing groups; a verbatim Gill group; a KJV quote then a failing group; one
   label exempt of two). 7/7 on the trial tree. Mutants of bot.py, each restored: M1 4/7, M2 6/7, taint removed 3/7.
2. **e8311ef: the copy's hiding direction was untested.** A source rule wrapped in another test
   (`if (rawContent === '@@') { ... }`) kept the line, so the copy still hid ids while the page showed them. Done:
   the source is read without comments and white space, and the rule counts only as one sequence, straight after
   the pill block closes and straight before the prose return. F1 also asserts that `[GENESIS_1_End_S00]` and
   `[MATTHEW_5_s02, in spirit]` are not shown.
3. **e8311ef: the copy's hasMatch was not tied to the source.** `ids.some` changed to `ids.every` passed. Done:
   a PRECONDITION requires the source's ids and hasMatch lines, flattened, exactly once.

Check of fixes 2 and 3 (mine): 12/12 on the trial tree. Mutants of App.tsx, each restored: the wrapped rule fails
F1 (11/1); `every` fails the PRECONDITION and F1 (10/2); `.filter(Boolean)` dropped fails both (10/2); the rule
deleted fails F1 (11/1). PR #40's older App.tsx fails only F tests (F1, F3, F5) and no PRECONDITION.

## Nits, not taken

- fa1f546: `role="alert"` on the limit banner is asserted only by Lane B's browser test, not run here.
- fa1f546: test_rateLimitSentence.ts checks the 429 wiring by its text; a `limitWord = null` added after the read
  passes it.
- 151fe3f: two copies of the decision inside custom_rate_limit_handler would pass. Harmless.

## Does NOT show

- That the page behaves so in a browser: the register reads App.tsx as text and mirrors its render. The copy
  still omits flatMap(expandSentenceIdRange), which the PRECONDITION pins in the source.
- Anything about answers from a real model: the model call is stubbed.
