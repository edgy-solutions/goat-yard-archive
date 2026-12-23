# Cold review BS: fix for F15 (titles of other works underlined as Bible books)

Lane A1, 22 December 2026. Fault F15 is described in
`docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md` (PR #40). It is tested by test 6 of
`frontend/test/answerPathFaultsBC.test.mjs` on that branch, with preconditions 1, 2 and 7.

Lane A1 wrote the fix. Cold reviewer BS read it without having seen it written. BS:
- read TextWithVerses.tsx and backend/bible_api.py;
- made its own census and its own old-versus-new comparison over the Gill markdown of volumes 1 and 7 (1841 files);
- ran the #40 test file on a copy of the tree.

## What a visitor sees

The book part was a prefix: a listed abbreviation followed by any letters. Gill's citations of other works
("Habbechira, c. 7.", "Galba, c. 18.", "Corona, c. 1.", "Gentes, l. 1.") look like a reference, because "c" and "l"
are Roman numerals.

- Before: these were underlined as Bible references. The hover asked for, say, book "HABBECHIRA" chapter 100 and
  said "Verse text not found".
- After: they are plain text. The book part must now be one exact spelling from the list. The list holds every Bible
  spelling the old prefix matched in the text, plus the full names.

Over volumes 1 and 7 there were 5894 matches before and 5863 after: 37 lost and 6 gained. The gains are five
"James" references (see BS-4) and the "1Sam." of BS-3.
- Every lost match is another work or OCR damage ("Joshi.", "Jonab", "Ruthi.", "Lamm.", "Psiai.").
- None of the lost hovers worked before, because none of those words is a lookup key.
- Lane A1's first version also dropped "Psa." (Psalm). It was found by the same comparison and added to the list
  before review. "James" was added after review (BS-4). That one change is not reviewed. Lane A1 reran the
  comparison, the #40 page tests (test 6 and preconditions 1, 2 and 7 ok) and tsc (0 errors).

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BS-1 | held | The exact-list form is correct. The lookahead after the list makes the engine try the longer spellings, so their order does not matter. The number prefix, "." or ",", and no-break space behave as before. | None. |
| BS-2 | held | No real loss. Every lost match is another work or OCR damage, and none of their hovers worked. | None. |
| BS-3 | NIT, confirmed | One hover gets worse. Volume 7, page 524 has the OCR run-together "Ruthi. 1. 1Sam. xvii. 12.". The old regex matched "Sam. xvii. 12." and the hover worked by luck: bare "sam" is 1 Samuel, which is right here. The new regex matches "1Sam. xvii. 12.", and "1sam" is not a key, so the hover says not found. | Left, and recorded. Number glued to the book is one gap. F13's review (BQ-1) and F14's (BR-2) found it too, and its fix belongs in the backend's `normalize_reference`, not here. It is listed as a candidate new fault. |
| BS-4 | IMPORTANT, outside this fix | On this branch alone, "1 Chron", "2 Chron", "Levit", "Esth", "Hagg", "Eccles", "Nehem", "Philem" and "Matth" are underlined but have no backend key. BOOK_MAP keys "act", "ex", "jn", "mk", "mt", "song" and others are not in the list. | The first group is fault F13. Its own PR adds those keys. The second group was never underlined (the old prefix list lacked them too). Lane A1 counted them before a chapter in volumes 1 and 7: "James" 5, "Ezr" 1, "Luk" 1, "Mat" 1, the rest 0. "James" was added to the list after review, because the list is meant to hold the full names and had left it out. The 5 now underline and resolve (key "james"). "Ezr", "Luk" and "Mat" stay plain, as before. |
| BS-5 | outside this fix | "Kings" is not in the list, so test 5 fails here. | Fault F14, which has its own PR. When the branches are joined, the list takes "Kings". |
| Test reach | NIT | Test 6 checks four hand-picked titles. It cannot see a lost Bible book, a lost working hover, or titles that are not in its list. | Recorded under "Does NOT solve". The corpus comparison above is the wider check, and it was not committed. |

What held, per BS: BS-1 and BS-2 above. Test 3 (the F13 spellings stay underlined) and test 6 are ok, and so are
preconditions 1, 2 and 7.

## Does NOT solve

- BS-3: one hover gets worse, on "1Sam." glued by OCR.
- A title of another work that is spelled exactly like a book abbreviation (for example "Acts" of a council) is still
  underlined.
- The list covers spellings seen in volumes 1 and 7. The other volumes have no markdown here, so a spelling used only
  there and not in the list will lose its underline.
- Nothing is rendered in a browser. The test reads source text.
