# Cold review BK of F18 (page half) and its disposition

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Written 2026-12-22T21:03 CST.

**What was reviewed:** the F18 addition to `frontend/test/answerPathFaultsBC.test.mjs` (tests 14, 15 and 16), before its first commit (the branch was at dd5e0ec).

**Who reviewed:** a fresh agent that had not seen the block written. It was given the code and what the check is for, not Lane A1's conclusions. It ran mutants on scratch copies only. It states that it used no system Python, deleted nothing and used no heredoc.

**Where the F18 code came from:** implementer BJ wrote it from a written spec. BJ states that it used no system Python, deleted nothing and used no heredoc. Lane A1 then changed the block in the disposition below.

**The fault, confirmed by the reviewer:** the page's single `<img>` in `ScanPage` (ScanGallery.tsx:128) has `onLoad={handleLoad}` and no `onError`. `handleLoad` is the only caller of `onLoaded`, which is the only way a page is marked loaded. `pagesBlockingScroll` (src/viewerFocus.ts:281) blocks while any page at or before the cited one, or any page with boxes, is not loaded, and the scroll effect (ScanGallery.tsx:246-249) returns while anything blocks. A page that fails to load blocks the scroll for good.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BK-1 | IMPORTANT, confirmed | F18 went green on `onError={() => {}}`, which settles nothing, and on `data-note="onError=todo"`: it looked for the text `onError=` anywhere in the tag. | Fixed. F18 now finds an `onError={...}` attribute by its own pattern, takes its whole braced expression, and requires it to be `handleLoad` or to call `handleLoad(` or `onLoaded(` (an optional call `?.(` included). Precondition 15 now also checks that `handleLoad` calls `onLoaded`, so `onError={handleLoad}` cannot pass on a `handleLoad` that settles nothing. |
| BK-2 | IMPORTANT, confirmed | A fix of another shape is not recognised. A fix in `pagesBlockingScroll` or in the scroll effect turns precondition 14 red ("cannot judge"). A handler passed through a spread leaves F18 red. | Stated, not changed. The test comment and the read-through say F18 expects one shape of fix, and that both cases are judged by hand. |
| BK-3 | NIT, plausible | The element text was cut at the first `/>`, so a `/>` inside an earlier attribute would hide a real `onError`. | Fixed. The element ends at the first `/>` outside braces. |
| BK-4 | NIT, plausible | The component was found with `indexOf` on plain text, so a comment naming it could shift the span. | Fixed. Both markers are found only at the start of a line, as a declaration (`^const ScanPage: React.FC`, `^const ScanGallery: React.FC`). |
| BK-5 | NIT, plausible | The comment said the gate blocks on pages up to the cited one; it also blocks on later pages with boxes. | Fixed in the comment and the read-through. |
| BK-6 | NIT, plausible, not run | The plain fix `onError={handleLoad}` also marks the page loaded, so the canvas draws the boxes over a broken image. | Stated in the read-through as a cost of the plain fix; F18 does not tell the two apart. |

## What held
- The preconditions check real things. `viewerFocus.ts` is imported, not copied; its two controls (all pages loaded blocks nothing; an earlier page not loaded blocks) run on the real gate; the two gallery lines are pinned. A changed gate or effect turns precondition 14 red.
- The one-`<img>` count and the `onLoad` check fail loud on a second image or a removed `onLoad`.
- F18 is red on the unmodified source. The run is offline.

## Runs after the disposition (network off, `unshare -rn`)
- Page file, plain run: exit 1, 16 tests, 10 pass and 6 fail. Tests 1, 2, 3, 7, 8, 9, 11, 12, 14 and 15 pass; 4 (F12), 5 (F14), 6 (F15), 10 (F16), 13 (F17) and 16 (F18) fail.
- Mutants, each on a scratch copy of the files the test reads:

| Mutant | Change | 14 | 15 | 16 F18 |
|---|---|---|---|---|
| K0 | none | ok | ok | fail |
| K1 | `onError={handleLoad}` | ok | ok | **ok** |
| K2 | `onError={() => {}}` (BK-1) | ok | ok | fail |
| K3 | `data-note="onError=todo"` (BK-1) | ok | ok | fail |
| K4 | a block handler that calls `onLoaded` | ok | ok | ok |
| K5 | `onLoaded?.()` | ok | ok | ok |
| K6 | `title={'a/>b'}` before `onError={handleLoad}` (BK-3) | ok | ok | ok |
| K7 | `onError` through a spread (BK-2) | ok | ok | fail (stated) |
| K8 | a comment `// const ScanGallery: React.FC` before the page component (BK-4) | ok | ok | fail (correct: no fix) |
| K9 | gate blocks only on the cited page (BK-2) | **fail** | ok | fail (stated: cannot judge) |
| K10 | `handleLoad` no longer calls `onLoaded`, plus `onError={handleLoad}` | ok | **fail** | ok (read as cannot judge) |

## Does NOT solve
- F18 expects one shape of fix: an `onError` on the page's `<img>`. A fix in the gate or the scroll effect reads as "cannot judge"; a spread reads as not fixed.
- F18 checks that the handler is present and calls the settle function. It does not run it: a handler that calls it only on some path passes, so a green F18 is judged with a reading of the handler.
- The render, the browser's image loading and the scroll are not run (no npm packages offline).
- Whether drawing the boxes over a broken image is acceptable (BK-6) is not decided here.
- The disposition was not cold-reviewed again (ruling 20261222e).
