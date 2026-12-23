# Cold review BP: fix for F12 (a verse list took the number of the next reference)

Lane A1, 22 December 2026. Fault F12 is described in
`docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md` (PR #40). It is tested by test 4 of
`frontend/test/answerPathFaultsBC.test.mjs` on that branch, with preconditions 1, 2 and 7.

Lane A1 wrote the fix. Cold reviewer BP read it without having seen it written. BP read TextWithVerses.tsx and
backend/bible_api.py, probed the regex in node, timed it on adversarial strings, compared old and new matches over
the Gill markdown of volumes 1 and 7 (1841 files) with its own script, and ran the #40 test file on a copy of the tree.

## What a visitor sees

Volume 1, page 781 prints "1 Sam. xiv. 13, 14, 2 Sam. xxiii. 8".

- Before: two underlines, "1 Sam. xiv. 13, 14, 2" and " Sam. xxiii. 8". The first hover shows 1 Samuel 14:13,
  14:14 and 14:2. The second has lost its "2", so `normalize_reference` reads bare "sam" as 1 Samuel and shows
  1 Samuel 23:8, a verse from the wrong book.
- After: "1 Sam. xiv. 13, 14" shows 1 Samuel 14:13-14, and "2 Sam. xxiii. 8" shows 2 Samuel 23:8.

Over volumes 1 and 7 this is the only place where the matches differ: 5894 before, 5894 after.

## Findings and what was done

BP reviewed the first version of the fix. That version stopped a verse list before any number followed by
something that began like a book name.

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BP-1 | NIT, confirmed | A verse number of more than one digit before a book was cut inside the number: "Matt. v. 3, 12 Cor. iv. 6" gave "Matt. v. 3, 1" and "2 Cor. iv. 6". | Changed (see below). The list now stops only before a lone 1, 2 or 3, so no number is cut. "3, 12 Cor." reads as it did before the fix: it is malformed, and neither reading is certain. |
| BP-2 | NIT, confirmed | The stop was a prefix test on the next word, so a capitalised word that only began like a book ("3, 4 Job was", "2 Markets") lost the verse before it. | Changed. The stop now needs a whole reference to follow (book, then chapter, then "." or ":"), with the number in the 1-3 range the next reference itself can claim. |
| Probe found by Lane A1 while fixing BP-2 | - | A first rewrite that only added the whole-reference test still dropped verse 4 from "Matt. v. 3, 4 Joel ii. 28", which the old regex read correctly. | Fixed by the 1-3 rule above. "3, 4 Joel ii. 28" now gives "Matt. v. 3, 4" and "Joel ii. 28". |
| Test reach | NIT | BP: test 4 checks two single-digit strings against the regex built from the source text. It cannot see multi-digit verses, prefix words, no-break spaces, the component's split, or the hover request. | Recorded under "Does NOT solve". |

**The changes after review are not reviewed.** Lane A1 checked them: the probe strings above, the
corpus comparison (still exactly the one page 781 change), test 4 and preconditions 1, 2 and 7 ok, and tsc
with 0 errors.

What held, per BP:
- There is no catastrophic backtracking: strings of 2k to 16k characters ran in 0.0 to 2.4 ms, the same as the
  old regex.
- The template string escapes to the intended pattern.
- The group is non-capturing, so the component's split is unchanged.
- "2 Cor", "2Cor", "1 Sam", "1Sam", a no-break space before the book, a list that ends the text, and a list
  ending in "." before a book all behave correctly.

## Does NOT solve

- "2 Joel ii. 28" after a verse list still ends the list, because the next reference claims the 2. Gill prints
  no number before a one-book name, so this is not expected in the text.
- Nothing is rendered in a browser. The test reads source text.
- The hover's own handling of a three-verse list is unchanged.
