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
  before review. "James" was added after review (BS-4). The joint cold review BV, below, reviewed that one
  change. Lane A1 reran the comparison, the #40 page tests (test 6 and preconditions 1, 2 and 7 ok) and tsc (0 errors).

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

## Joint cold review BV (ruling 20261222h)

Chris's ruling of 22 December: "The changes made after cold review (#51, #55, #56, #59) get one cold review together
before any of them is marked ready." Cold reviewer BV read this PR at 75def0b, without having seen it written, as
part B of that joint review. BV also reviewed it joined with #54 (Kings) in the rehearsal, as part F.

BV's own comparison, old regex against this PR, over four sets (raw OCR pages for volumes 1 and 7, and vision-model
pages for volumes 1 and 7):
- 10 matches gained. All are "James v. N", real references.
- 71 matches lost. BV classified each by reading its context: titles and Latin (about 66) and OCR-garbled book names
  (about 5). BV normalised each lost match's book the way the backend's `normalize_reference` does and looked it up
  in BOOK_MAP. 0 of the 71 had a key, so no hover that worked was lost.
- 2 matches changed extent. BV gives this example: a match that was garbage ("Ruthi. 1. 1") now starts at the
  real reference "1Sam. xvii. 12.". The backend has no key "1sam" (BS-3, above).
- Joined with #54, the rehearsal also gains 288 "Kings" matches. 0 hovers that worked were lost; 284 were gained.

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BV-4 | NIT, confirmed | The old prefix rule underlined the spellings "Hebr.", "Revel.", "Ephes.", "Jerem." and "Thes.". The exact list does not. BOOK_MAP lacks them too, so no hover is lost. 0 of them occur in volumes 1 and 7. | Left, and stated under "Does NOT solve". |
| BV-11 | NIT, confirmed (rehearsal, with #54) | 14 of the gained "Kings" matches have no number before them ("Kings i. 88.") or have it glued on ("2Kings xvi. 9."). BOOK_MAP has "kings" only with 1 or 2, so these underline with "Verse text not found". | Left. It belongs with the glued-number gap (BS-3) in the backend's `normalize_reference`. |

What held, per BV: the exact list loses only matches that were not Bible references, or whose hovers never worked.
"James" is gained.

The "James" change made after BS is now reviewed. No code changed after BV. Lane B has been asked to check this fix
in a browser at desktop and phone width.

## Does NOT solve

- BV-4: the spellings "Hebr.", "Revel.", "Ephes.", "Jerem." and "Thes." are no longer underlined. None
  occurs in volumes 1 and 7, and none has a backend key.
- BS-3: one hover gets worse, on "1Sam." glued by OCR.
- A title of another work that is spelled exactly like a book abbreviation (for example "Acts" of a council) is still
  underlined.
- The list covers spellings seen in volumes 1 and 7. The other volumes have no markdown here, so a spelling used only
  there and not in the list will lose its underline.
- Nothing is rendered in a browser. The test reads source text.
