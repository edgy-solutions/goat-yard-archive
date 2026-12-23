# Cold review BQ: fix for F13 (Gill's book spellings missing from the verse lookup)

Lane A1, 22 December 2026. Fault F13 is described in
`docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md` (PR #40). It is tested by check F13 of
`backend/test_answer_path_faults_bc.py` on that branch, and by test 3 of
`frontend/test/answerPathFaultsBC.test.mjs`, which shows that the page underlines these spellings.

Lane A1 wrote the fix. Cold reviewer BQ read it without having seen it written. BQ:
- read backend/bible_api.py and TextWithVerses.tsx;
- traced `normalize_reference` on each new spelling;
- made its own census of the spellings Gill prints over volumes 1 and 7;
- ran the backend test under `unshare -rn` on a copy of the tree.

## What a visitor sees

The page already underlines "1 Chron. xvi. 34", "Levit. xi. 44", "Esth. iv. 14", "Hagg. ii. 7", "Eccles. xii. 1",
"Nehem.", "Matth." and "Philem.". The hover looks the book up exactly.

- Before: none of these spellings is a key, so the hover says the verse text was not found.
- After: the hover shows the verse.

Over volumes 1 and 7, BQ counts 177 underlined references that now resolve. Every added key is printed by Gill:

| Spelling | Count |
|---|---|
| 1 Chron | 75 |
| 2 Chron | 45 |
| Chron | 18 |
| Levit | 13 |
| Esth | 12 |
| Hagg | 7 |
| Eccles | 4 |
| Nehem, Matth, Philem | 1 each |

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BQ-1 | NIT, confirmed | A number glued to the book ("2Chron." x4, "2Cor." x4, "2Sam." x2, "1Cor." x1, "2Tim," x1) is underlined but has no key. Only "2Chron." is new to this fix's scope. The others were already unresolved. | Left. The right fix is to put a space after the number in `normalize_reference`, not to add more keys. Recorded under "Does NOT solve". |
| BQ-2 | NIT | What is left unresolved is OCR damage or other works ("Habbechira", "Gentes", "3 Rom."). | None. Fault F15 (its own PR) stops underlining the other works. |
| BQ-3 | NIT, plausible | "Eccles." now maps to Ecclesiastes. Gill's one "Hist. Eccles. l. 3" (Eusebius) would ask for Ecclesiastes 50:3, which does not exist, so it still says not found. "Eccl." already had the same exposure. | Left. Recorded. |
| BQ-4 | NIT, confirmed | Check F13 lists eight references. It does not cover "Matth.", the trailing "." or "," forms, or bare "Chron.". It loads no verse text, so it proves the book code only, not that the verse data holds it. | Recorded under "Does NOT solve". |

What held, per BQ:
- Every target code matches its neighbours and USFM.
- No added key collides with or shadows an existing one.
- Each key resolves with "1 ", "2 ", "1", no number, and a trailing "." or ",".
- Nothing that resolved before resolves differently.
- PRE checks pass, F13 passes, and F9-F11 still fail, as expected (they are other faults).

## Does NOT solve

- Bare "Chron." maps to 1 Chronicles. This follows the file's existing rule ("sam" to 1 Samuel, "cor" to
  1 Corinthians). Where OCR lost the "2", as in "g Chron. xxxv. 3", the hover asks for the wrong book. Here
  1 Chronicles has no chapter 35, so it says not found; another chapter could show a wrong verse.
- Glued numbers (BQ-1).
- Whether the verse data holds each code: the test loads no verses.
