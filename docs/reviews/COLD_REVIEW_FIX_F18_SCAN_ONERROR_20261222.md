# Cold review BN: fix for F18 (a page scan that fails to load stops the scroll)

Lane A1, 22 December 2026. Fault F18 is described in
`docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md` (PR #40). It is tested by test 16 of
`frontend/test/answerPathFaultsBC.test.mjs` on that branch.

The fix was written by implementer BM, with one change by Lane A1: the class string uses either `hidden` or
`block`, never both. Cold reviewer BN read it without having seen it written. BN read
ScanGallery.tsx and viewerFocus.ts in full and ran the #40 test file against a copy of the tree.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BN-1 | IMPORTANT, confirmed by reading | A failed page with boxes still fed the scroll's box union. Its hidden image has height 0, so each box added the page's top. With one failed page and one loaded page carrying boxes, the scroll could centre on a span that was never highlighted. | Fixed: the union loop skips a page whose image has `clientHeight === 0`. |
| BN-2 | IMPORTANT, confirmed by reading | `failed` was never cleared. The page's key is its page number, not its address, so a new address for the same page kept the image hidden and the note shown even after it loaded. | Fixed: `handleLoad` clears `failed`, and an effect on `page.url` clears it for a fresh try. |
| BN-3 | NIT | A failed scan settles the scroll for pages at or before the cited one, and for later pages with boxes. Settling twice, or an error followed by a load, is harmless. | None needed. |
| BN-4 | NIT, plausible | The note sits in a shrink-to-fit wrapper. It has no width of its own, so it would render narrow, and 200px is far shorter than a page. | Fixed: the note is `w-[36rem] max-w-full aspect-[3424/5400]`, roughly page-shaped. |
| BN-5 | NIT | There is no retry. The page label still shows. | Left as is: a retry is a feature, not this fix. |

What held, per BN: the scroll is released on failure for both groups of pages. Nothing throws or divides
by zero. No highlight is drawn on a failed page, because `loaded` stays false and the draw returns. The hook
order, the JSX and the Tailwind classes are right.

The dispositions of BN-1, BN-2 and BN-4 were made after the review. The joint cold review BV, below, reviewed
them.

## Checks run after the dispositions

- `#40` test file against a copy of this tree, offline (`unshare -rn`): tests 14 and 15 (preconditions) and 16
  (F18) pass. Tests 4, 5, 6, 10 and 13 still fail. They are F12, F14, F15, F16 and F17, which have separate fixes.
- `tsc --noEmit -p tsconfig.json`, offline, with node_modules from an identical lockfile: 0 errors, both on this
  tree and on its base a617c64.
- No non-ASCII in added lines. No saved secrets in the changed file.

## Joint cold review BV (ruling 20261222h)

Chris's ruling of 22 December: "The changes made after cold review (#51, #55, #56, #59) get one cold review together
before any of them is marked ready." Cold reviewer BV read this PR at 8348093, without having seen it written, as
part A of that joint review. BV walked each state by reading ScanGallery.tsx and viewerFocus.ts: a page loads, a
page fails, every page fails, a page fails and then gets a new address, and a page fails while it has boxes. No DOM
library is installed, so nothing was run in a browser.

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BV-1 | NIT, confirmed by reading | A citation can span two pages. If the cited page fails and its neighbour has boxes, the scroll centres on the neighbour's boxes, and the cited page's note can be off screen. The clamp only stops the scroll from going above the cited page. | Left as is. It is rare, and the note is there when the reader scrolls. |
| BV-2 | NIT, plausible | `loaded` is not reset when a page fails. Take a page that has loaded and then gets a new address that fails: the old boxes can stay drawn over the note. | Left as is. It needs a page that has already loaded to get a new address. The fix is small (`setLoaded(false)` in `onError` and in the address effect), but any change now would need its own review. |
| BV-3 | NIT, confirmed | The scroll's fallback height `3800` is out of date: the scans are 5400 high. It predates this PR and is never reached in practice. | Left as is in this PR. On the stack, #52 replaces it with `naturalHeight \|\| 5400`. |

What held, per BV: in every state, the reader sees either the image or a note, and the scroll lands on the cited
page. When the page fails and nothing on the page has a highlight, the scroll goes to the top of the cited page. A
new address clears `failed`. The view is never blank or stuck. The note is page-shaped on desktop and fits the
screen width on a phone.

The changes made after BN are now reviewed. No code changed after BV. The full BV report is kept with Lane A1's
records. Lane B has been asked to check this fix in a browser at desktop and phone width.

## Does NOT solve

- Test 16 reads source text. It cannot see BN-1 or BN-2, and no test here runs the page in a browser.
- The note's look and width were judged by reading the classes, not by rendering.
- There is no retry, and nothing tells the reader why the scan failed.
- The `imagesLoaded` map is not reset when the page list changes. That predates this fix (BN-3).
