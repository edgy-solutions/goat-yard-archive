# D-008 — the viewer opens on the page before the citation, and the caption can name a page the citation does not

**Status**: fixed on branch `release-0.3.4`, 2026-11-22 (unreleased, not
deployed, frontend not yet built -- see *What this fix does NOT solve*).
Originally scheduled for 0.3.4 by ruling (Chris, 2026-11-15), as
[§4 of the 0.3.4 scope](../releases/0.3.4.md), alongside
[D-009](D-009-every-user-visible-page-number-is-the-scan-file-page.md).
**Found**: 2026-11-15, from Chris's own use of the public site — the evidence
panel read `Vol 1, p. 106` for Genesis 2:15 beside a viewer labelled page
**105**.
**Affects**: 0.3.0, 0.3.2 and 0.3.3 identically. `frontend/` is byte-identical
from tag `0.3.0` to `release-0.3.3` (`git diff --stat 0.3.0 release-0.3.3 --
frontend/` is empty), so this is **pre-existing on production and is not a
0.3.3 regression**. It rode to prod unfixed with the 0.3.3 ship.
**User-visible**: yes, on the ordinary answer path, with no flag set and no
debug channel open. This is the defect a reader meets first.

## Two mechanisms produce the same symptom

The gallery always renders three pages, `[cited-1, cited, cited+1]`
(`App.tsx` `getGalleryPages`: `startPage = Math.max(1, minPage - 1)`), so the
**first page in the DOM is always the page before the cited one**. Which of the
two defects below is firing is decided by one observable: **was a highlight
rectangle drawn?**

### Branch A — NAVIGATION (the one witnessed)

With `pages.filter(p => p.boxes.length > 0)` empty, or the cited page's image
not yet loaded, the auto-scroll effect **returns before scrolling**. The
container stays at `scrollTop 0` — which is page `cited-1`. The viewer really
does open on the page before the citation.

**Witnessed**: Chris's screenshot, 2026-11-15 — the viewer showed page 105
(Gen 2:10-12) with **no highlight rectangle**, while the panel cited Gen 2:15.
On this branch the caption is telling the truth about where the viewer is; the
*scroll* is what is wrong.

### Branch B — LABEL (mechanism read from code, not witnessed)

`ScanGallery`'s auto-scroll centres the **highlight boxes** in the viewport,
not the top of the cited page, so with a box near the top of 106 a large part
of 105 is on screen. The label is `visiblePage`, chosen by
`IntersectionObserver` as the page with the highest `intersectionRatio`, and
hysteresis then **locks it**: a rival must beat the current page by `0.25`
*absolute ratio* (`maxRatio - currentRatio > 0.25`).

`intersectionRatio` is the fraction of the **element** that is visible, and a
page element is taller than the viewport, so the maximum ratio any page can
attain is `viewportH / pageH` — often under 0.5. The threshold is expressed in
element-fraction; the question being asked is share-of-viewport. **A control
scored in different units from the thing it gates has gated nothing.** Once 105
is current, 106 can lose while holding the highlight: the viewer is on the
cited content and the caption is not.

Both branches can be live at once. Chris can settle it by scrolling: if 106
carries a highlight that was simply off-screen, branch B is also firing.

## Why the two branches must not be collapsed into one fix

They fail in opposite directions. Branch A puts the viewport on a page the
system never claimed; branch B puts a correct viewport under a caption that
contradicts the citation. A fix that only re-centres the scroll leaves the unit
mismatch in place for every page that *does* have boxes, and a fix that only
pins the caption to the cited page leaves the no-boxes citation opening on the
wrong page in silence.

## What the fix has to satisfy (stated in the 0.3.4 scope, repeated here)

- The caption must name what it is computed from, or fall back to the cited
  page when the most-visible page is not the page carrying the highlight. **One
  record must not carry a true and a false statement about one citation.**
- The hysteresis threshold must be expressed in the same unit as the quantity
  it compares — share of the viewport, not fraction of the element.
- The no-boxes path must scroll to the cited page rather than return. A
  citation with no coordinates is still a citation; `scrollTop 0` is a page the
  system never claimed.
- A fixture for **each** branch, asserting the caption against the cited page.

## What this entry does NOT establish

- **Not** that branch B has ever fired in production. Its mechanism is read
  from the code; the screenshot shows branch A. A unit mismatch that is real in
  the source is not the same as an observed wrong caption, and this entry does
  not claim one.
- **Not** a frequency for branch A. How often a cited page arrives with no
  boxes — alignment gaps, a slow image — is unmeasured. The population is every
  citation whose highlight boxes are empty or late, which is wider than the one
  query witnessed.
- **Not** that the page *number* shown is correct once the viewer is on the
  right page. It is not: every number on this screen is a scan-file page, which
  is [D-009](D-009-every-user-visible-page-number-is-the-scan-file-page.md). A
  reader looking at the Genesis 2:15 panel today meets both defects at once,
  and fixing this one alone leaves them on the right scan under the wrong
  printed number.

## Fixed in 0.3.4 — what was decided

Both branches are fixed, and the fix is shaped by why they survived: all three
decisions lived inside `useEffect` closures in `ScanGallery.tsx` and `App.tsx`,
where nothing could call them. They now live in `frontend/src/viewerFocus.ts`,
a module with no DOM, no React, no side effects and no imports. The components
**measure and apply**; they decide nothing.

**Branch A — the no-boxes early return is gone.** `chooseScrollTop()` always
has a target: `citedPageTop - SCROLL_PAD`, measured from the cited leaf's own
`offsetTop`. A citation with no coordinates scrolls to its leaf and the caption
names that leaf. The old `return` is not replaced by a boolean, either:
`pagesBlockingScroll()` returns the **list** of leaves the target depends on
(every leaf at or above the cited one, plus any leaf carrying a rectangle), so
"not ready yet" and "nothing to scroll to" are no longer the same answer from
outside. They were indistinguishable before, which is how branch A stayed
invisible.

**Branch B — the threshold is now in the unit of the thing it gates.** The
observer records `entry.intersectionRect.height`, and `pickMostVisible()`
compares **shares of the viewport**, not fractions of the element. At the
fixture geometry the old rule is shown holding on the previous leaf —
element-fractions 0.2 against 0.433, a difference of 0.233, under a threshold
of 0.25 — while the cited leaf filled 65% of the screen and the previous one
30%. The suite computes the old rule inline from the same inputs, so the defect
and the fix are scored against one fixture rather than against a story.

**The threshold was re-chosen in the new unit, not carried across.**
`HYSTERESIS_SHARE_OF_VIEWPORT = 0.25` happens to be the same number as the old
element-fraction constant. Carrying a number across a unit change because it
reads the same would be the original error with a new label. It is a chosen
design constant — a quarter of the screen of advantage before the caption moves
— and there is **no measurement behind it**. If the caption is later found to
flicker or to stick, that number is where to look, and nothing in this fix
tells you which way to move it.

**The caption names what it is computed from.** `captionTarget()` returns
`page`, `citedPage` and a `basis` of `cited-page`, `cited-page-visible` or
`reader-scrolled-away`; `viewerBadgeLabel()` appends `· cited: Page N` only in
the third case. An unconditional fallback to the cited page was considered and
**rejected**: it trades "you are on page 17" for "you are on page 18 while 17
fills the screen", which is the same defect pointed the other way. The badge
now has no form in which it gives a number without saying what the number is.
One record no longer carries a true and a false statement about one citation.

**Born-test.** `frontend/tests/test_viewerFocus.ts`, 28 tests, run with
`node --experimental-strip-types frontend/tests/test_viewerFocus.ts` — no
`npm install`, no `node_modules`, so it is executable **now** and not only by
the gate run. It has a fixture per branch asserting the caption against the
cited page, and three tests that read the component sources with comments
stripped first (this file's own prose names `intersectionRatio` and 0.25
repeatedly, so an unstripped check would be furniture). The suite derives its
own collected count from its source, cross-checks the registry both ways, and
pins the total, so a test defined and never run aborts the run before anything
executes.

**Mutation run.** `frontend/mutate_d008_born_test.py`, 25 mutations, each
declaring what it must do: 22 caught by a named test, 2 by a pre-run check, and
**1 uncaught and declared blind** (below). Every file restored and the
restoration verified by sha256; suite green before the first mutation and after
the last. Node caches no bytecode on disk, so the stale-`.pyc` trap that
corrupted a row of the D-009 harness does not apply here — stated rather than
assumed.

## What this fix does NOT solve

- **Nothing about the DOM.** The suite proves arithmetic over fixture
  geometry. It does not prove that `offsetTop`, `intersectionRect.height` or
  `scrollHeight` are read correctly, that the observer fires when it should, or
  that a smooth scroll lands where it was told. A callback arriving mid-animation
  is untested. The fix moved the decisions somewhere testable; the measurements
  stayed where they were.
- **The frontend is still not built, typechecked or seen in a browser.**
  `frontend/node_modules` does not exist in this worktree. The born-test is
  **executed but not typechecked**: it lives in `frontend/tests/` rather than
  `frontend/src/` because `tsconfig.json` has `include: ["src"]` and the suite
  imports `node:fs` while the frontend has no `@types/node` — a copy under
  `src/` would fail `npm run build`. The 0.3.4 gate run must build the frontend
  image and look at a real scroll and a real badge.
- **One mutation is uncaught, and it is the one that matters most.** The three
  component-source tests match the **old text** of each removed rule, so they
  catch a revert and they do not catch a re-implementation in different words.
  Re-adding branch A's early return as
  `if (pages.filter(p => p.boxes.length > 0).length === 0) return;` leaves the
  suite green at 28/28. It is listed in the harness as mode `blind`, run, and
  asserted inert, because scoring it as caught would be false and leaving it
  out would hide the hole. Closing it needs a test that executes the component,
  which needs a DOM, which needs `node_modules`.
- **Branch B is still unwitnessed.** The unit mismatch was real in the source
  and is demonstrated at the fixture geometry, but no screenshot of a wrong
  caption exists. The fix is correct arithmetic either way; the frequency with
  which it mattered is unmeasured and this entry does not invent one.
- **No frequency for branch A, still.** How often a cited page arrives with no
  boxes is unmeasured. The fix removes the consequence; it does not count the
  population.
- **`HYSTERESIS_SHARE_OF_VIEWPORT = 0.25` rests on nothing measured** (above).
- **Ties go to the lower file page** so that identical geometry gives an
  identical answer rather than depending on observer callback order. That is a
  determinism choice, not evidence about which leaf a reader would say they are
  on.
- **D-009's numbers are a separate fix.** This one puts the reader on the right
  leaf; the printed number on that leaf comes from
  [D-009](D-009-every-user-visible-page-number-is-the-scan-file-page.md), landed
  in the same release. `viewerBadgeLabel()` routes through that mapping, and the
  born-test's fixtures use a **synthetic offset of 100** rather than the real 88
  or 26 — both because D-009's guard scans `frontend/src` for those constants,
  and because an offset no code could have hardcoded proves the badge takes its
  offset from the server's mapping rather than agreeing with a constant by
  coincidence.
