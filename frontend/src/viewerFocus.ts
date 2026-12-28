// Where the scan viewer scrolls, and which leaf its caption names. D-008.
//
// Every decision here is pure arithmetic over measurements taken by the
// caller: no DOM, no React, no side effects, no imports. That is the point.
// D-008 was two defects in geometry that nothing could test, because the
// geometry lived inside a useEffect closure beside the scrollTo call. Moving
// the arithmetic out is what makes test_viewerFocus.ts possible, and that
// suite runs under `node --experimental-strip-types` with no node_modules.
//
// The two defects, both witnessed or code-read in docs/defects/D-008:
//
//   Branch A, NAVIGATION. The auto-scroll effect returned early whenever no
//   leaf carried a highlight rectangle, leaving the container at scrollTop 0.
//   The gallery renders one leaf either side of the citation, so scrollTop 0
//   is the leaf BEFORE the cited page -- a page the system never claimed. A
//   citation with no coordinates is still a citation. Here that path has a
//   scroll target of its own: chooseScrollTop returns 'cited-page-top'.
//
//   Branch B, LABEL. The caption named whichever leaf an IntersectionObserver
//   reported as most visible, and the hysteresis that stopped it flip-flopping
//   compared `intersectionRatio` values against a 0.25 threshold.
//   intersectionRatio is the visible fraction OF THE ELEMENT. A rendered page
//   is taller than the viewport, so that fraction cannot exceed
//   viewportHeight / pageHeight -- often under 0.5, and on a tall leaf under
//   0.2. A threshold of 0.25 in element-fraction is a different quantity from
//   a quarter of the screen, and a control scored in different units from the
//   thing it gates has gated nothing. pickMostVisible takes the intersection
//   HEIGHT and compares shares of the VIEWPORT, which is the unit the
//   threshold is written in.
//
// A note on the one number here that is not derived: HYSTERESIS_SHARE_OF_
// VIEWPORT = 0.25 is a chosen design constant, in the new unit, and no
// measurement supports that value. It is not the old 0.25 carried across --
// carrying a number from element-fraction into viewport-share would be the
// same unit error with a new label. Re-choosing it in the correct unit is the
// most that can be claimed for it.

/** A vertical span in the scroll container's own coordinates. */
export interface Span {
    top: number;
    bottom: number;
}

export type ScrollBasis =
    /** The highlight block fits on screen and was centred. */
    | 'highlight-centered'
    /** The highlight block is taller than the viewport, so its top was aligned. */
    | 'highlight-top-aligned'
    /**
     * Centring the highlight would have put the previous leaf on screen above
     * the cited page, so the target was raised to the cited page's own top.
     * This is branch B's other half: the reader must not be shown the leaf
     * before the citation as though it were the citation.
     */
    | 'clamped-to-cited-page-top'
    /** No highlight rectangle anywhere: scroll to the cited leaf. Branch A. */
    | 'cited-page-top'
    /** The cited leaf is not in the page list. Nothing to scroll to; say so. */
    | 'cited-page-absent'
    /** The container reported no height yet. Refuse to do arithmetic on it. */
    | 'viewport-unmeasured';

export interface ScrollDecision {
    top: number;
    basis: ScrollBasis;
}

export interface ScrollInput {
    /** offsetTop of the cited leaf's element, or null if it has none. */
    citedPageTop: number | null;
    /** Union of every highlight rectangle, container coordinates, or null. */
    highlight: Span | null;
    /** clientHeight of the scroll container. */
    viewportHeight: number;
    /** scrollHeight of the scroll container. */
    scrollHeight: number;
    /** Breathing room above the target. */
    pad?: number;
}

export const SCROLL_PAD = 20;

/**
 * A highlight block taller than this share of the viewport is top-aligned
 * rather than centred, because centring something taller than the screen puts
 * its start off the top.
 */
export const TOP_ALIGN_ABOVE_SHARE = 0.9;

export function chooseScrollTop(input: ScrollInput): ScrollDecision {
    const pad = input.pad === undefined ? SCROLL_PAD : input.pad;
    const maxTop = Math.max(0, input.scrollHeight - input.viewportHeight);
    const clamp = (v: number): number => Math.min(Math.max(0, v), maxTop);

    if (input.citedPageTop === null) {
        // The pages list and the citation disagree. Holding position is the
        // only honest answer, and the basis records that it is not a scroll.
        return { top: 0, basis: 'cited-page-absent' };
    }
    const floor = clamp(input.citedPageTop - pad);

    if (!(input.viewportHeight > 0)) {
        // An unmeasured container cannot be centred in. Land on the cited
        // leaf, and do not claim a highlight was centred.
        return { top: floor, basis: 'viewport-unmeasured' };
    }

    if (input.highlight === null) {
        return { top: floor, basis: 'cited-page-top' };
    }

    const h = input.highlight.bottom - input.highlight.top;
    let want: number;
    let basis: ScrollBasis;
    if (h > input.viewportHeight * TOP_ALIGN_ABOVE_SHARE) {
        want = input.highlight.top - pad;
        basis = 'highlight-top-aligned';
    } else {
        want = input.highlight.top + h / 2 - input.viewportHeight / 2;
        basis = 'highlight-centered';
    }

    const top = clamp(want);
    if (top < floor) {
        return { top: floor, basis: 'clamped-to-cited-page-top' };
    }
    return { top, basis };
}

/** One intersecting leaf, as the observer measured it. */
export interface VisibleEntry {
    /** The scan FILE page, which is what the element id carries. */
    page: number;
    /**
     * Height of the intersection in pixels -- entry.intersectionRect.height,
     * NOT entry.intersectionRatio. The ratio is the element's own fraction and
     * is the wrong unit; see the header.
     */
    intersectionHeight: number;
}

export type VisibilityReason =
    | 'no-candidate'
    | 'viewport-unmeasured'
    | 'first'
    | 'current-left-view'
    | 'beat-threshold'
    | 'held';

export interface VisibilityDecision {
    page: number | null;
    /** Share of the VIEWPORT the chosen leaf occupies, in [0, 1]. */
    share: number;
    switched: boolean;
    reason: VisibilityReason;
}

/**
 * How much more of the screen a rival leaf must fill before the caption moves
 * to it. Share of the viewport, which is the unit `share` is measured in.
 */
export const HYSTERESIS_SHARE_OF_VIEWPORT = 0.25;

export function shareOfViewport(intersectionHeight: number, viewportHeight: number): number {
    if (!(viewportHeight > 0)) return 0;
    return Math.min(1, Math.max(0, intersectionHeight / viewportHeight));
}

export function pickMostVisible(
    entries: VisibleEntry[],
    viewportHeight: number,
    current: number | null,
    threshold: number = HYSTERESIS_SHARE_OF_VIEWPORT,
): VisibilityDecision {
    if (!(viewportHeight > 0)) {
        return { page: current, share: 0, switched: false, reason: 'viewport-unmeasured' };
    }

    let bestPage: number | null = null;
    let bestShare = 0;
    let currentShare = 0;
    for (const e of entries) {
        const s = shareOfViewport(e.intersectionHeight, viewportHeight);
        if (e.page === current) currentShare = s;
        // Ties go to the lower file page, so the same geometry always gives
        // the same answer rather than depending on observer callback order.
        if (bestPage === null || s > bestShare || (s === bestShare && e.page < bestPage)) {
            bestPage = e.page;
            bestShare = s;
        }
    }

    if (bestPage === null) {
        return { page: current, share: 0, switched: false, reason: 'no-candidate' };
    }
    if (current === null) {
        return { page: bestPage, share: bestShare, switched: true, reason: 'first' };
    }
    if (bestPage === current) {
        return { page: current, share: currentShare, switched: false, reason: 'held' };
    }
    if (currentShare === 0) {
        return { page: bestPage, share: bestShare, switched: true, reason: 'current-left-view' };
    }
    if (bestShare - currentShare > threshold) {
        return { page: bestPage, share: bestShare, switched: true, reason: 'beat-threshold' };
    }
    return { page: current, share: currentShare, switched: false, reason: 'held' };
}

export type CaptionBasis =
    /** Nothing is being tracked yet; the caption names the citation itself. */
    | 'cited-page'
    /** The most-visible leaf IS a leaf the citation claims. */
    | 'cited-page-visible'
    /** The reader is looking at some other leaf. Named as such, not as the citation. */
    | 'reader-scrolled-away';

export interface CaptionTarget {
    /** The leaf the caption's number describes. */
    page: number;
    basis: CaptionBasis;
    /** The leaf the citation claims, always carried so the caption can say both. */
    citedPage: number;
}

/**
 * Which leaf the caption describes, and on what basis.
 *
 * D-008's requirement is that one record must not carry a true and a false
 * statement about one citation. So the caption never shows a page number
 * without saying what that number IS: the cited leaf, or a leaf the reader
 * scrolled to. Falling back to the cited page unconditionally would trade the
 * old false statement ("you are on page 17") for a new one ("you are on page
 * 18" while 17 fills the screen), which is the same defect pointed the other
 * way.
 *
 * `highlightPages` is the set of leaves carrying a rectangle. When it is
 * empty the citation still claims its own leaf -- a citation with no
 * coordinates is still a citation -- so the cited page stands in as the
 * claimed set.
 */
export function captionTarget(
    citedPage: number,
    highlightPages: number[],
    mostVisible: number | null,
): CaptionTarget {
    const claimed = highlightPages.length > 0 ? highlightPages : [citedPage];
    if (mostVisible === null) {
        return { page: citedPage, basis: 'cited-page', citedPage };
    }
    if (claimed.indexOf(mostVisible) !== -1) {
        return { page: mostVisible, basis: 'cited-page-visible', citedPage };
    }
    return { page: mostVisible, basis: 'reader-scrolled-away', citedPage };
}

/**
 * The most-visible page the gallery reported, but only for the evidence it was reported for. The gallery reports
 * on scroll; until it reports again for a new verse, the stored page belongs to the previous verse and must not
 * caption this one. Identity, not equality: two items with equal fields are still two items. Null when nothing
 * was reported for `current`.
 */
export function visiblePageFor<E>(
    stored: { ev: E; page: number } | null,
    current: E | null,
): number | null {
    return stored !== null && stored.ev === current ? stored.page : null;
}

/** One leaf in the gallery, as far as the scroll decision is concerned. */
export interface GalleryLeaf {
    /** The scan FILE page. */
    page: number;
    hasBoxes: boolean;
}

/**
 * The file pages whose images must load before chooseScrollTop's inputs can be
 * measured. Empty means ready.
 *
 * Two populations, and the old code waited on only one of them:
 *
 *   - every leaf AT OR BEFORE the cited page, because an unloaded image above
 *     it has the wrong height and so the cited leaf's offsetTop is wrong;
 *   - every leaf carrying a rectangle, because the box coordinates are scaled
 *     by the rendered image height.
 *
 * It returns the list rather than a boolean so a scroll that never happens can
 * name what it is waiting for, instead of being indistinguishable from a
 * scroll that was never attempted. That indistinguishability is how branch A
 * went unnoticed: `return` and "not ready yet" looked the same from outside.
 */
export function pagesBlockingScroll(
    pages: GalleryLeaf[],
    citedPage: number,
    loaded: Record<number, boolean>,
): number[] {
    const blocking: number[] = [];
    for (const p of pages) {
        const needed = p.page <= citedPage || p.hasBoxes;
        if (needed && !loaded[p.page]) blocking.push(p.page);
    }
    return blocking.sort((a, b) => a - b);
}

/**
 * The gallery records a loaded scan by its URL, because another volume's page
 * with the same number is a different scan. pagesBlockingScroll reads by file
 * page. Passing the URL-keyed record straight through finds no page loaded, so
 * the cited leaf blocks for ever and the viewer never scrolls. This is the one
 * place the two keys meet: a page counts as loaded only when the scan at its
 * current URL has loaded.
 */
export function loadedByPage(
    pages: { page: number; url: string }[],
    loadedByUrl: Record<string, boolean>,
): Record<number, boolean> {
    const out: Record<number, boolean> = {};
    for (const p of pages) out[p.page] = loadedByUrl[p.url] === true;
    return out;
}
