# Cold review: F11, a quote whose Hebrew points or Greek accents differ from Gill's no longer verifies unchanged

Lane A1, 2026-12-24. Ruling 23o: one cold review (helper EE), then one check of the fixes (helper EF).

## The fault (F11 in the answer-path register, PR #40)

`_normalize_for_quote_match` in `backend/bot.py` turned every character outside `[\w\s]` into a space. Combining
marks (Unicode category M) are outside that class. So Hebrew vowel points and cantillation, and Greek accents in
decomposed text, became spaces on both sides. A quote whose points or accents differed from Gill's printed text
matched the source and was shown to the visitor as verified, with no repair. The register's F11 check fails on
release-0.4.0 at a617c64.

## The change

- `_normalize_for_quote_match` applies NFD, then a new helper, `_punctuation_to_space`, in place of
  `_NON_WORD_RE.sub(" ", s)`.
- The helper keeps a combining mark when the character before it was a kept letter, digit or mark. A mark after a
  space or punctuation becomes a space, as before. Every other character is treated as `_NON_WORD_RE` treats it.
- NFD on both sides means a precomposed and a decomposed spelling of the same text still match.
- Hebrew maqaf is punctuation (category Pd), so it still becomes a space.
- No new non-ASCII bytes in `bot.py`. The test file is ASCII only: every Hebrew and Greek string is built from
  code points with `chr()`. No real Hebrew or Greek text from the commentary is in the test.

## Tests: `backend/test_quote_marks_f11.py` (9, run offline under `unshare -rn`)

1. An identical pointed quote verifies unchanged.
2. Changed or dropped Hebrew points no longer match directly.
3. A quote with one changed point is repaired to Gill's spelling: one repair, no failures, and Gill's form is in
   the answer.
4. A changed or dropped Greek accent in decomposed text no longer matches (acute, grave and bare cases).
5. Precomposed and decomposed forms still match.
6. A mark is kept after a letter or a digit and dropped after a space or punctuation.
7. Hebrew maqaf still counts as punctuation.
8. Each code point that is not a mark, taken alone, is treated as before. All 0x110000 code points go through the
   helper alone, not through NFD and not with marks in context.
9. A plain English quote normalizes as before.

Results: 9/9. On an archive of the fix tree with the register file copied in, the register's F11 check passes.
test_quote_cite_pairing passes 14/14, and test_structured_answer passes 24/24.

## Mutants (each on a throwaway copy; all caught)

| Mutant | Tests failing |
|---|---|
| marks become spaces again | 4 |
| no NFD | 1 |
| unattached marks kept | 1 |
| old regex restored | 4 |
| underscore treated as punctuation in the helper | 1 |
| (EF) U+0301 dropped in the mark-keeping branch | 2 (Greek, mark-kept) |
| (EF) U+0301 replaced by a space | 1 |
| (EF) mark after a digit not kept | 3 |
| (EF) mark kept after a space | 1 |

## Review EE (cold) and its disposition

No blocker. The change fixes the fault, and EE found no new way for a quote to verify.

| Finding | Severity | Disposition |
|---|---|---|
| 1. Marks that differ only in order verify unchanged. The answer keeps the model's byte order. | note | Kept as a limit (below). |
| 2. The docstring said the strings were escapes, but the file held literal Hebrew bytes. | note | Fixed. The file is rebuilt from `chr()` code points, and a byte grep finds 0 non-ASCII bytes. |
| 3. `or fails` made the repair test weaker than its name. | should-fix | Fixed. The test asserts the repair, no failures, and Gill's form in the output. |
| 4. The code-point test covers characters only one at a time. | note | Fixed by narrowing the claim in the docstring and the comment. |
| 5. The Greek test survived a mutant that drops only U+0301, and no test named a mark after a digit. | note | Fixed: grave and bare cases, and a named digit case. Meteg, cantillation, ellipsis and bracket tests were not added. |

## Check of fixes EF

All 4 fixes confirmed, and nothing new broke. The test passes 9/9. Its four mutants are caught; the U+0301-drop
mutant that EE saw survive is now caught by two tests. No further review is needed under ruling 23o.

## Does NOT

- Canonically equivalent marks in a different order verify. The answer shows the model's byte order, not Gill's.
- There is no measure at the operating point. The recorded eval answers are not on this machine, so how often real
  answers now get an extra repair is not known.
- When the model drops points, each such quote costs one more LLM repair call.
- There are no named tests for meteg, cantillation, or the ellipsis and bracket repair paths with marks. EE probed
  those paths by hand and found no fault.
- F9 and the page-file faults F1, F3 and F5 are not touched.
