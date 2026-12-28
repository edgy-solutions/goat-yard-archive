# Cold review: the hand resolution of #83 in the 0.4.0 rehearsal (7834d38)

Lane A1, 2026-12-24. Reviewer: helper GD (cold, given the code and D-009, not the merger's reasoning).
Scope: 7834d38's hand-resolved files, frontend/src/App.tsx, frontend/src/components/ScanGallery.tsx
and frontend/src/components/TextWithVerses.tsx. The browser tests were not run.

## Verdict: 1 blocker, 1 should-fix, 1 nit

**Blocker, taken.** ScanGallery.tsx records a loaded scan by its URL (#83's side: another volume's page
with the same number is a different scan). The scroll gate `pagesBlockingScroll` (the rehearsal's side,
D-008) reads that record by file page. Read by page, the URL record finds nothing loaded. So the cited leaf
always blocks, the auto-scroll never runs, and the viewer opens at the top, on the leaf before the citation:
D-008's witnessed failure, brought back. Neither side had the defect alone; the merge made it. GD showed it
by calling `pagesBlockingScroll` with a URL-keyed record: it returned `[106]`. No node test caught it.

Fix: `loadedByPage(pages, loadedByUrl)` in viewerFocus.ts is the one place the two keys meet. A page counts
as loaded only when the scan at its current URL has loaded, so #83's guard against another volume's page
stays. ScanGallery passes `loadedByPage(pages, imagesLoaded)`.

**Should-fix, taken.** ScanGallery.tsx kept a `useEffect` that cleared `failed` on a URL change (the
rehearsal's side), next to #83's reset done while rendering. If an error event came before the effect, the
effect undid it: a broken image with no "scan not available" note. The effect is deleted; #83's reset stays.

**Nit, not taken.** After a scan fails, the ResizeObserver may keep watching the removed image until
`draw` changes. GD calls it harmless.

GD found no visitor-visible text loss. No file page number reaches a visitor. A failed scan leaves no stale
boxes. App.tsx has no dangling references. TextWithVerses.tsx equals #83's except the BOOKS and regex lines.

## Tests added (frontend/tests/test_viewerFocus.ts, 28 to 29)

- `test_a_scan_loaded_by_url_counts_for_its_page` checks four things:
  - the defect itself: a URL record read by page blocks [105, 106];
  - the translation;
  - the cited leaf ready once the record is translated;
  - a loaded scan of another volume still blocking.
- The wiring test requires `[url]: true` and `citedPage, loadedByPage(pages, imagesLoaded))`, and forbids
  `citedPage, imagesLoaded)`.
- Mutants, run on a throwaway copy:
  - the call put back to the raw record: 28/29, the wiring test fails;
  - `loadedByPage` reading by page: 28/29, the new test fails.

## Does NOT show

- That the viewer scrolls in a real browser. That needs Lane B's browser tests on the pushed head, and they
  were not run here.
- That the deleted effect's race was ever seen in a browser. The fault was found by reading the code.
- Anything about files outside the three hand-resolved ones.
