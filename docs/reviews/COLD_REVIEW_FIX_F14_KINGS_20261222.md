# Cold review BR: fix for F14 ("1 Kings" and "2 Kings" never underlined)

Lane A1, 22 December 2026. Fault F14 is described in
`docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md` (PR #40). It is tested by test 5 of
`frontend/test/answerPathFaultsBC.test.mjs` on that branch, with preconditions 1, 2 and 7.

Lane A1 wrote the fix. Cold reviewer BR read it without having seen it written. BR:
- read TextWithVerses.tsx and backend/bible_api.py;
- traced `normalize_reference` on the new matches;
- compared old and new matches over the Gill markdown of volumes 1 and 7 (1841 files) with its own script;
- ran the #40 test file on a copy of the tree.

## What a visitor sees

The book list had "Kgs" but not "Kings". Gill prints "1 Kings xi. 7.", so the pattern never matched.

- Before: "1 Kings xi. 7." and every other Kings reference is plain text, with no underline and no hover.
- After: it is underlined, and the hover shows 1 Kings 11:7.

Over volumes 1 and 7 there were 5894 matches before and 6029 after: 0 lost and 135 gained.
- 124 gains are numbered Kings references, which now resolve.
- 11 are references where OCR read the "2" as "9" ("9 Kings xvii. 24, 30"). The underline starts at "Kings",
  and the hover says the verse text was not found.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BR-1 | IMPORTANT, confirmed | The 11 OCR-damaged references ("9 Kings ...") now underline, but there is no key for bare "kings", so their hover says not found. Before, they were plain text. | Left as is, and recorded. A bare "kings" key would have to choose a book. The file's rule for bare names is book 1, and these are 2 Kings, so the hover would show a wrong verse. "Not found" is the honest result for a damaged reference, and it is what the page already does for other OCR damage. |
| BR-2 | NIT, confirmed | "1Kings" with no space underlines, but the hover asks for book "1KINGS" and finds nothing. It does not occur in volumes 1 and 7. | Left. This is the same glued-number gap as F13's review (BQ-1), and it belongs in `normalize_reference`. |
| BR-3 | NIT, plausible | The letters allowed after a book name let "Kingsley i. 3" or "Kingship x. 2" underline. There are 0 such cases in the text. | Left. Fault F15 (its own PR) replaces the letters-after rule with an exact list. |
| BR-4 | NIT, confirmed | 20 "1 Kings" / "2 Kings" with no chapter and verse stay plain. | By design: the pattern needs a verse. |
| Test reach | NIT | Test 5 checks only that "1 Kings iii. 5" matches whole. It cannot see "2 Kings", no-break space, glued forms, the hover, or over-matching. | Recorded under "Does NOT solve". |

What held, per BR:
- "1 Kings xi. 7.", "2 Kings iv. 1.", the no-break-space form and the verse-list form all underline, and they
  map to 1KI and 2KI.
- No match was lost.
- Test 5 and preconditions 1, 2 and 7 are ok.

## Does NOT solve

- BR-1: 11 OCR-damaged Kings references underline with a "not found" hover.
- Glued "1Kings" (BR-2).
- Nothing is rendered in a browser. The test reads source text.
