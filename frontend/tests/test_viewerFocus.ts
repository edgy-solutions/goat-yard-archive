// Born-test for D-008: where the viewer scrolls, and which leaf its caption
// names.
//
// Run it:
//
//   node --experimental-strip-types frontend/tests/test_viewerFocus.ts
//
// No node_modules, no test framework, no transpile step. The repo has no
// frontend test runner and `frontend/node_modules` does not exist, so a suite
// that needed one would be a suite only the gate run could execute -- which is
// to say, not a born-test. Node 22's type stripping executes the TypeScript
// directly, and the shape below follows the backend convention: named test_*
// functions, a collected count derived from this file's own source and pinned,
// one try/catch per test so a throw cannot end the run silently, and a
// non-zero exit when anything fails.
//
// It lives in frontend/tests/ rather than frontend/src/ for one reason:
// tsconfig.json includes "src", and `npm run build` runs `tsc` over it. This
// file imports node:fs, and the frontend has no @types/node, so a copy under
// src/ would fail the production build. The cost is stated in the D-008 entry:
// this suite is EXECUTED but not TYPECHECKED.
//
// WHERE THE EXPECTATIONS COME FROM
//
// The two fixtures are rendered-page geometry, not recorded readings: a scan
// leaf renders about 1200 px tall in an 800 px viewport, with a 40 px gap.
// Nothing here is a measurement of the real DOM, and the suite does not claim
// to be. What it pins is the arithmetic -- including, for both branches, the
// number the OLD rule produced at the same geometry, computed inline from the
// same inputs so that the defect and the fix are scored against one fixture
// rather than against two stories.
//
// The page mapping fixture uses a SYNTHETIC offset (100), not volume 1's 88 or
// volume 7's 26. Two reasons: the badge must get its offset from the server's
// mapping and from nowhere else, and a synthetic value is the only way to
// prove that rather than agree with a constant by coincidence. D-009 pins the
// real offsets against recorded readings; that is not this suite's job.
//
// WHAT THIS SUITE DOES NOT ESTABLISH
//
//   - Nothing about the DOM. The three decisions are pure functions over
//     measurements, and the measurements themselves (offsetTop,
//     intersectionRect.height, clientHeight) are taken in ScanGallery.tsx,
//     which this suite does not execute. A wrong measurement feeding a right
//     function is still a wrong scroll, and only a browser can catch that.
//   - Nothing about smooth-scroll timing, or about an observer callback that
//     fires mid-animation. The hysteresis is tested as a comparison, not as a
//     sequence of real callbacks.
//   - Not typechecked. See above.

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import {
    HYSTERESIS_SHARE_OF_VIEWPORT,
    SCROLL_PAD,
    captionTarget,
    chooseScrollTop,
    loadedByPage,
    pagesBlockingScroll,
    pickMostVisible,
    shareOfViewport,
    type CaptionBasis,
    type GalleryLeaf,
    type Span,
    type VisibleEntry,
} from '../src/viewerFocus.ts';
import { viewerBadgeLabel, type PageMappings } from '../src/printedPages.ts';

const EXPECTED_TEST_COUNT = 29;

// --- the fixture geometry ------------------------------------------------

const LEAF_H = 1200;
const GAP = 40;
const VIEWPORT = 800;
const SCROLL_HEIGHT = 3 * (LEAF_H + GAP);
const MAX_TOP = SCROLL_HEIGHT - VIEWPORT; // 2920

/** The gallery renders one leaf either side of the citation. */
const FILE_PAGES = [105, 106, 107];
const CITED = 106;

const leafTop = (filePage: number): number => (filePage - FILE_PAGES[0]) * (LEAF_H + GAP);
const leafSpan = (filePage: number): Span => ({
    top: leafTop(filePage),
    bottom: leafTop(filePage) + LEAF_H,
});

const CITED_TOP = leafTop(CITED); // 1240
const FLOOR = CITED_TOP - SCROLL_PAD; // 1220

/** Pixels of `span` inside a viewport of VIEWPORT height at `scrollTop`. */
function overlap(span: Span, scrollTop: number, viewportHeight = VIEWPORT): number {
    const lo = Math.max(span.top, scrollTop);
    const hi = Math.min(span.bottom, scrollTop + viewportHeight);
    return Math.max(0, hi - lo);
}

/** What the observer would report at a given scroll position. */
function entriesAt(scrollTop: number, viewportHeight = VIEWPORT): VisibleEntry[] {
    const out: VisibleEntry[] = [];
    for (const p of FILE_PAGES) {
        const h = overlap(leafSpan(p), scrollTop, viewportHeight);
        if (h > 0) out.push({ page: p, intersectionHeight: h });
    }
    return out;
}

/**
 * The rule D-008 reports as the defect, computed from the same geometry:
 * intersectionRatio is the visible fraction OF THE ELEMENT, and the 0.25
 * threshold was compared against differences of those fractions.
 */
function oldRatioRulePicks(
    scrollTop: number,
    current: number,
    elementHeights: Record<number, number> = {},
): number {
    let bestPage = current;
    let bestRatio = 0;
    let currentRatio = 0;
    for (const p of FILE_PAGES) {
        const h = elementHeights[p] === undefined ? LEAF_H : elementHeights[p];
        const ratio = overlap({ top: leafTop(p), bottom: leafTop(p) + h }, scrollTop) / h;
        if (p === current) currentRatio = ratio;
        if (ratio > bestRatio) {
            bestRatio = ratio;
            bestPage = p;
        }
    }
    const shouldSwitch = currentRatio === 0 || bestRatio - currentRatio > 0.25;
    return shouldSwitch ? bestPage : current;
}

// A mapping with a SYNTHETIC offset: file 105/106/107 -> printed 5/6/7.
const MAPPINGS: PageMappings = {
    '1': { offset: 100, file_page_first: 102, file_page_last: 900 },
};

// --- branch A: a citation with no coordinates ---------------------------
//
// Witnessed. No leaf carries a rectangle, the auto-scroll effect returned
// before scrolling, and the container stayed at scrollTop 0 -- which is the
// leaf BEFORE the citation.

function test_branch_a_no_boxes_scrolls_to_the_cited_leaf(): void {
    const d = chooseScrollTop({
        citedPageTop: CITED_TOP,
        highlight: null,
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
    assertEq(d.basis, 'cited-page-top', 'basis');
    assertEq(d.top, FLOOR, 'top');
    if (d.top === 0) throw new Error('scrollTop 0 is the leaf before the citation');
}

function test_branch_a_the_caption_then_names_the_cited_leaf(): void {
    const d = chooseScrollTop({
        citedPageTop: CITED_TOP,
        highlight: null,
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
    const v = pickMostVisible(entriesAt(d.top), VIEWPORT, null);
    assertEq(v.page, CITED, 'most visible');
    const t = captionTarget(CITED, [], v.page);
    assertEq(t.basis, 'cited-page-visible', 'caption basis');
    assertEq(viewerBadgeLabel(1, t, MAPPINGS), 'Vol. 1 — Page 6', 'badge');
}

function test_branch_a_old_position_would_have_captioned_the_previous_leaf(): void {
    // Same fixture, the old scroll position (0). This is the failure, scored
    // against the same geometry as the fix above rather than against prose.
    const v = pickMostVisible(entriesAt(0), VIEWPORT, null);
    assertEq(v.page, 105, 'old position shows the previous leaf');
    // The caption fix is independent of the scroll fix: even at scrollTop 0
    // the badge cannot claim the reader is on the cited page.
    const t = captionTarget(CITED, [], v.page);
    assertEq(t.basis, 'reader-scrolled-away', 'caption basis');
    assertEq(t.citedPage, CITED, 'cited page carried');
    assertEq(viewerBadgeLabel(1, t, MAPPINGS), 'Vol. 1 — Page 5 · cited: Page 6', 'badge');
}

// --- branch B: the label, and the unit error ----------------------------
//
// Code-read, not witnessed. A box near the top of the cited leaf, centred in
// the viewport, leaves a quarter of the previous leaf on screen; the
// hysteresis then compares element-fractions against a 0.25 threshold and
// holds on the previous leaf.

const HIGHLIGHT_NEAR_TOP: Span = { top: CITED_TOP + 100, bottom: CITED_TOP + 140 };
const OLD_CENTERED_TOP =
    HIGHLIGHT_NEAR_TOP.top +
    (HIGHLIGHT_NEAR_TOP.bottom - HIGHLIGHT_NEAR_TOP.top) / 2 -
    VIEWPORT / 2; // 960

function test_branch_b_centering_is_clamped_to_the_cited_leaf(): void {
    const d = chooseScrollTop({
        citedPageTop: CITED_TOP,
        highlight: HIGHLIGHT_NEAR_TOP,
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
    assertEq(d.basis, 'clamped-to-cited-page-top', 'basis');
    assertEq(d.top, FLOOR, 'top');
    // The unclamped target is what the old code used, and at it the previous
    // leaf really is on screen.
    if (!(OLD_CENTERED_TOP < FLOOR)) throw new Error('fixture does not exercise the clamp');
    if (!(overlap(leafSpan(105), OLD_CENTERED_TOP) > 0)) {
        throw new Error('fixture does not put the previous leaf on screen');
    }
    assertEq(overlap(leafSpan(105), d.top), 0, 'previous leaf after the clamp');
}

function test_branch_b_the_old_ratio_rule_held_on_the_previous_leaf(): void {
    // The defect, at the old scroll position, with the previous leaf already
    // current (it filled the screen during the smooth scroll).
    assertEq(oldRatioRulePicks(OLD_CENTERED_TOP, 105), 105, 'old rule');
    // Element-fractions: 0.2 for the previous leaf, 0.433 for the cited one.
    // The difference is 0.233, under a threshold of 0.25, so it held -- while
    // the cited leaf filled 65% of the screen and the previous one 30%.
    const v = pickMostVisible(entriesAt(OLD_CENTERED_TOP), VIEWPORT, 105);
    assertEq(v.page, CITED, 'share-of-viewport rule');
    assertEq(v.reason, 'beat-threshold', 'reason');
    assertEq(v.switched, true, 'switched');
}

function test_branch_b_the_unit_error_also_ran_the_other_way(): void {
    // A short leaf -- a stub, a plate, the last leaf of a volume -- can be
    // fully visible while occupying a tenth of the screen. Element-fraction
    // 1.0 beats everything, so the old rule handed it the caption.
    const vp = 600;
    const stub = 60;
    const entries: VisibleEntry[] = [
        { page: CITED, intersectionHeight: 400 },
        { page: 107, intersectionHeight: stub },
    ];
    const v = pickMostVisible(entries, vp, CITED);
    assertEq(v.page, CITED, 'share-of-viewport rule holds');
    assertEq(v.reason, 'held', 'reason');
    // Same inputs under the old rule: ratio 1.0 for the stub against 400/1200
    // for the cited leaf, a difference of 0.667, so it switched.
    const stubRatio = stub / stub;
    const citedRatio = 400 / LEAF_H;
    if (!(stubRatio - citedRatio > 0.25)) throw new Error('fixture does not exercise the old rule');
}

function test_the_threshold_is_in_share_of_viewport(): void {
    // A rival must fill a quarter MORE OF THE SCREEN, which on this geometry
    // is 200 px, and the threshold is applied to shares rather than to pixels
    // or to element-fractions.
    assertEq(HYSTERESIS_SHARE_OF_VIEWPORT, 0.25, 'threshold');
    const just_under: VisibleEntry[] = [
        { page: CITED, intersectionHeight: 100 },
        { page: 107, intersectionHeight: 100 + 0.25 * VIEWPORT },
    ];
    assertEq(pickMostVisible(just_under, VIEWPORT, CITED).page, CITED, 'exactly at threshold holds');
    const just_over: VisibleEntry[] = [
        { page: CITED, intersectionHeight: 100 },
        { page: 107, intersectionHeight: 101 + 0.25 * VIEWPORT },
    ];
    assertEq(pickMostVisible(just_over, VIEWPORT, CITED).page, 107, 'one pixel over switches');
}

// --- the rest of the scroll decision ------------------------------------

function test_a_highlight_taller_than_the_viewport_is_top_aligned(): void {
    const tall: Span = { top: CITED_TOP + 100, bottom: CITED_TOP + 900 };
    const d = chooseScrollTop({
        citedPageTop: CITED_TOP,
        highlight: tall,
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
    assertEq(d.basis, 'highlight-top-aligned', 'basis');
    assertEq(d.top, tall.top - SCROLL_PAD, 'top');
}

function test_a_highlight_low_on_the_leaf_is_centered(): void {
    const low: Span = { top: CITED_TOP + 700, bottom: CITED_TOP + 740 };
    const d = chooseScrollTop({
        citedPageTop: CITED_TOP,
        highlight: low,
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
    assertEq(d.basis, 'highlight-centered', 'basis');
    assertEq(d.top, 1560, 'top');
    // Centring is still allowed: the clamp only refuses to show the leaf
    // BEFORE the citation, and here the cited leaf fills the screen.
    assertEq(overlap(leafSpan(105), d.top), 0, 'previous leaf');
    assertEq(overlap(leafSpan(CITED), d.top), VIEWPORT, 'cited leaf fills the viewport');
}

function test_the_target_never_leaves_the_scrollable_range(): void {
    const d = chooseScrollTop({
        citedPageTop: 3600,
        highlight: null,
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
    assertEq(d.top, MAX_TOP, 'clamped to the bottom');
    const short = chooseScrollTop({
        citedPageTop: 40,
        highlight: null,
        viewportHeight: VIEWPORT,
        scrollHeight: 400,
    });
    assertEq(short.top, 0, 'nothing to scroll');
    if (short.top < 0) throw new Error('negative scrollTop');
}

function test_a_cited_leaf_absent_from_the_list_is_named(): void {
    const d = chooseScrollTop({
        citedPageTop: null,
        highlight: HIGHLIGHT_NEAR_TOP,
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
    // It must not quietly centre the highlight: the citation and the page
    // list disagree, and that is a fact about the data, not a scroll position.
    assertEq(d.basis, 'cited-page-absent', 'basis');
    assertEq(d.top, 0, 'holds position');
}

function test_an_unmeasured_viewport_is_named_not_averaged(): void {
    const d = chooseScrollTop({
        citedPageTop: CITED_TOP,
        highlight: HIGHLIGHT_NEAR_TOP,
        viewportHeight: 0,
        scrollHeight: SCROLL_HEIGHT,
    });
    assertEq(d.basis, 'viewport-unmeasured', 'basis');
    assertEq(d.top, FLOOR, 'lands on the cited leaf anyway');
    const v = pickMostVisible(entriesAt(FLOOR), 0, CITED);
    assertEq(v.reason, 'viewport-unmeasured', 'visibility reason');
    assertEq(v.switched, false, 'no switch on an unmeasured viewport');
    assertEq(shareOfViewport(780, 0), 0, 'share of a zero viewport');
}

// --- the visibility decision --------------------------------------------

function test_no_intersecting_leaf_keeps_the_current_one(): void {
    const v = pickMostVisible([], VIEWPORT, CITED);
    assertEq(v.page, CITED, 'page');
    assertEq(v.reason, 'no-candidate', 'reason');
    assertEq(v.switched, false, 'switched');
}

function test_a_current_leaf_that_left_view_is_replaced(): void {
    // The rival fills 100 of 800 px -- a share of 0.125, UNDER the threshold.
    // So the threshold branch cannot be what moves the caption here, and the
    // test is about the branch it names rather than about either branch.
    const rival = 100;
    if (shareOfViewport(rival, VIEWPORT) > HYSTERESIS_SHARE_OF_VIEWPORT) {
        throw new Error('fixture also beats the threshold, so it isolates nothing');
    }
    const v = pickMostVisible([{ page: 107, intersectionHeight: rival }], VIEWPORT, CITED);
    assertEq(v.page, 107, 'page');
    assertEq(v.reason, 'current-left-view', 'reason');
    // Without this branch the caption would name a leaf that is no longer on
    // screen at all, because no rival can beat a difference the current leaf
    // is not there to contribute to.
    assertEq(pickMostVisible([{ page: 107, intersectionHeight: rival }], VIEWPORT, 107).reason,
        'held', 'and it holds once that leaf IS the current one');
}

function test_a_tie_is_broken_by_the_lower_file_page(): void {
    const a = pickMostVisible(
        [{ page: 107, intersectionHeight: 300 }, { page: CITED, intersectionHeight: 300 }],
        VIEWPORT, null);
    const b = pickMostVisible(
        [{ page: CITED, intersectionHeight: 300 }, { page: 107, intersectionHeight: 300 }],
        VIEWPORT, null);
    assertEq(a.page, CITED, 'first order');
    assertEq(b.page, CITED, 'reversed order');
}

function test_the_share_is_clamped_to_one(): void {
    // An intersection taller than the viewport is possible from rounding and
    // from a scroll container with padding. It is one screenful, not 1.1.
    assertEq(shareOfViewport(900, VIEWPORT), 1, 'over a screenful');
    assertEq(shareOfViewport(-5, VIEWPORT), 0, 'negative');
    assertEq(shareOfViewport(200, VIEWPORT), 0.25, 'a quarter');
}

// --- the caption decision ------------------------------------------------

function test_nothing_tracked_yet_names_the_citation(): void {
    const t = captionTarget(CITED, [CITED], null);
    assertEq(t.page, CITED, 'page');
    assertEq(t.basis, 'cited-page', 'basis');
}

function test_a_reader_who_scrolled_away_is_told_so(): void {
    const t = captionTarget(CITED, [CITED], 107);
    assertEq(t.page, 107, 'page');
    assertEq(t.basis, 'reader-scrolled-away', 'basis');
    assertEq(t.citedPage, CITED, 'cited page carried');
}

function test_a_citation_spanning_two_leaves_claims_both(): void {
    const t = captionTarget(CITED, [CITED, 107], 107);
    assertEq(t.basis, 'cited-page-visible', 'basis');
    assertEq(t.page, 107, 'page');
}

function test_a_citation_with_no_coordinates_still_claims_its_leaf(): void {
    assertEq(captionTarget(CITED, [], CITED).basis, 'cited-page-visible', 'on the leaf');
    assertEq(captionTarget(CITED, [], 105).basis, 'reader-scrolled-away', 'off the leaf');
}

// --- the badge -----------------------------------------------------------

function test_the_badge_never_shows_a_file_page(): void {
    const seen: string[] = [];
    const bases: CaptionBasis[] = ['cited-page', 'cited-page-visible', 'reader-scrolled-away'];
    for (const basis of bases) {
        const label = viewerBadgeLabel(1, { page: 105, basis, citedPage: CITED }, MAPPINGS);
        seen.push(label);
        for (const fp of FILE_PAGES) {
            if (label.indexOf(String(fp)) !== -1) {
                throw new Error('badge carries the file page ' + fp + ': ' + label);
            }
        }
    }
    // Exactly one basis names both leaves; the other two name one.
    assertEq(seen.filter(s => s.indexOf('cited:') !== -1).length, 1, 'bases naming both');
}

function test_the_badge_takes_its_offset_from_the_server(): void {
    // The synthetic mapping is the whole point: a badge that agreed with a
    // hardcoded 88 would pass with volume 1's real mapping and be wrong here.
    const t = captionTarget(CITED, [CITED], CITED);
    assertEq(viewerBadgeLabel(1, t, MAPPINGS), 'Vol. 1 — Page 6', 'mapped');
    const moved: PageMappings = {
        '1': { offset: 50, file_page_first: 52, file_page_last: 900 },
    };
    assertEq(viewerBadgeLabel(1, t, moved), 'Vol. 1 — Page 56', 'a different mapping moves it');
}

function test_the_badge_on_an_unmapped_volume_shows_no_number(): void {
    const t = captionTarget(CITED, [CITED], CITED);
    const label = viewerBadgeLabel(9, t, MAPPINGS);
    assertEq(label, 'Vol. 9 — Page not mapped', 'label');
    if (/\d+\s*$/.test(label.replace('Vol. 9', ''))) throw new Error('a number leaked: ' + label);
}

// --- what must load before the scroll can be measured -------------------

function test_the_blocking_set_is_the_leaves_the_target_depends_on(): void {
    const pages: GalleryLeaf[] = FILE_PAGES.map(p => ({ page: p, hasBoxes: false }));
    assertEqJson(pagesBlockingScroll(pages, CITED, {}), [105, 106],
        'nothing loaded: the leaf after the citation does not block');
    assertEqJson(pagesBlockingScroll(pages, CITED, { 105: true, 106: true }), [],
        'ready without the trailing leaf');
    const boxed: GalleryLeaf[] = [
        { page: 105, hasBoxes: false },
        { page: 106, hasBoxes: true },
        { page: 107, hasBoxes: true },
    ];
    assertEqJson(pagesBlockingScroll(boxed, CITED, { 105: true, 106: true }), [107],
        'a boxed leaf after the citation does block: its rects scale by the rendered height');
}

function test_branch_a_becomes_ready_and_therefore_scrolls(): void {
    // Branch A's cause was a gate, not arithmetic: with no boxes anywhere the
    // effect returned, and "not ready" was indistinguishable from "no scroll
    // wanted". Readiness and the target are now separate answers.
    const pages: GalleryLeaf[] = FILE_PAGES.map(p => ({ page: p, hasBoxes: false }));
    const blocking = pagesBlockingScroll(pages, CITED, { 105: true, 106: true });
    assertEqJson(blocking, [], 'ready');
    const d = chooseScrollTop({
        citedPageTop: CITED_TOP,
        highlight: null,
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
    assertEq(d.top, FLOOR, 'and it scrolls');
}

function test_a_scan_loaded_by_url_counts_for_its_page(): void {
    // The gallery keys loaded scans by URL; the blocking set reads by page.
    // The 0.4.0 rehearsal merge once passed the URL record straight through,
    // and the cited leaf then blocked for ever: the viewer never scrolled.
    const scans = FILE_PAGES.map(p => ({ page: p, url: '/scans/volume2/page' + p + '.png' }));
    const leaves: GalleryLeaf[] = FILE_PAGES.map(p => ({ page: p, hasBoxes: false }));
    const byUrl: Record<string, boolean> = {
        '/scans/volume2/page105.png': true,
        '/scans/volume2/page106.png': true,
    };
    assertEqJson(pagesBlockingScroll(leaves, CITED, byUrl as unknown as Record<number, boolean>), [105, 106],
        'the URL record read by page finds nothing loaded (the defect)');
    assertEqJson(loadedByPage(scans, byUrl), { 105: true, 106: true, 107: false }, 'translated');
    assertEqJson(pagesBlockingScroll(leaves, CITED, loadedByPage(scans, byUrl)), [],
        'translated, the cited leaf is ready');
    // Another volume's scan with the same page number does not count.
    const otherVolume = { '/scans/volume1/page105.png': true, '/scans/volume1/page106.png': true };
    assertEqJson(pagesBlockingScroll(leaves, CITED, loadedByPage(scans, otherVolume)), [105, 106],
        'a loaded scan of another volume does not unblock this one');
}

// --- the wiring ----------------------------------------------------------
//
// The three tests below read the component sources. Comments are stripped
// first: this file's own prose says `intersectionRatio` and 0.25 many times
// over, and so does viewerFocus.ts, so a check those words could satisfy
// would be furniture rather than a check. Each negative assertion is paired
// with a positive one, because a pattern that matches nothing passes on
// nothing.

const SRC_DIR = fileURLToPath(new URL('../src/', import.meta.url));

/** Source with // and /* *\/ comments blanked, string literals preserved. */
function tsCode(relPath: string): string {
    const text = readFileSync(SRC_DIR + relPath, 'utf8');
    let out = '';
    let i = 0;
    let quote = '';
    while (i < text.length) {
        const c = text[i];
        const d = text[i + 1];
        if (quote !== '') {
            if (c === '\\') { out += text.slice(i, i + 2); i += 2; continue; }
            if (c === quote) quote = '';
            out += c; i += 1; continue;
        }
        if (c === '"' || c === "'" || c === '`') { quote = c; out += c; i += 1; continue; }
        if (c === '/' && d === '/') {
            while (i < text.length && text[i] !== '\n') i += 1;
            continue;
        }
        if (c === '/' && d === '*') {
            i += 2;
            while (i < text.length && !(text[i] === '*' && text[i + 1] === '/')) i += 1;
            i += 2;
            continue;
        }
        out += c; i += 1;
    }
    return out;
}

function assertHas(code: string, needle: string, what: string): void {
    if (code.indexOf(needle) === -1) throw new Error(what + ': missing ' + JSON.stringify(needle));
}

function assertLacks(code: string, needle: string, what: string): void {
    if (code.indexOf(needle) !== -1) throw new Error(what + ': still contains ' + JSON.stringify(needle));
}

function test_the_gallery_decides_nothing_for_itself(): void {
    const g = tsCode('components/ScanGallery.tsx');
    // The stripper ran and left real code behind.
    if (g.length < 4000) throw new Error('stripped source is too short: ' + g.length);
    assertHas(g, "from '../viewerFocus'", 'gallery import');
    for (const call of ['pickMostVisible(', 'chooseScrollTop(', 'pagesBlockingScroll(']) {
        assertHas(g, call, 'gallery');
    }
    // The loaded record is keyed by URL; the blocking set reads it by page
    // only through loadedByPage, never raw.
    assertHas(g, '[url]: true', 'gallery loaded record keyed by URL');
    assertHas(g, 'citedPage, loadedByPage(pages, imagesLoaded))', 'gallery blocking set');
    assertLacks(g, 'citedPage, imagesLoaded)', 'gallery');
    // The measurement is the right quantity, and the old one is gone from the
    // code (it survives only in the comments the stripper removed).
    assertHas(g, 'entry.intersectionRect.height', 'gallery measurement');
    assertLacks(g, 'intersectionRatio', 'gallery');
    // No second copy of the hysteresis, in any unit.
    assertLacks(g, '0.25', 'gallery');
    // The target is applied, not computed here.
    assertHas(g, 'scrollTo({ top: decision.top', 'gallery scroll');
    // Branch A's early return, by its own text.
    assertLacks(g, 'pagesWithHighlights.length === 0', 'gallery');
    assertLacks(g, 'targetScroll', 'gallery');
}

function test_the_badge_goes_through_the_caption_decision(): void {
    const a = tsCode('App.tsx');
    if (a.length < 20000) throw new Error('stripped source is too short: ' + a.length);
    assertHas(a, "from './viewerFocus'", 'app import');
    assertHas(a, 'captionTarget(shown ? shown.page : activeEvidence.page, highlightPages, visiblePage)', 'app caption');
    assertHas(a, 'viewerBadgeLabel(', 'app badge');
    // The claimed set is the leaves carrying a rectangle. Widening it to every
    // rendered leaf would make 'reader-scrolled-away' unreachable, which is
    // the old defect with the new machinery in place.
    assertHas(a, 'galleryPages.filter(p => p.boxes.length > 0).map(p => p.page)',
        'app highlight pages');
    // The citation's own leaf is handed to the gallery, so the scroll target
    // never has to be guessed from the page list.
    assertHas(a, 'citedPage={shown ? shown.page : null}', 'app prop');
    // The old badge: a bare number from whichever leaf the observer liked,
    // with the cited page as a mere null-fallback.
    assertLacks(a, 'visiblePage || activeEvidence.page', 'app');
    assertLacks(a, 'volumePageLabel(', 'app');
}

function test_the_threshold_has_exactly_one_home(): void {
    const v = tsCode('viewerFocus.ts');
    if (v.length < 3000) throw new Error('stripped source is too short: ' + v.length);
    const assigns = v.match(/HYSTERESIS_SHARE_OF_VIEWPORT\s*=/g) || [];
    if (assigns.length !== 1) throw new Error('threshold assigned ' + assigns.length + ' times');
    // And the module holds no page offsets: D-009's rule applies here too,
    // and this file is new since that suite was written.
    for (const off of ['- 88', '- 26', '+ 88', '+ 26']) assertLacks(v, off, 'viewerFocus');
}

// --- runner --------------------------------------------------------------

function assertEq(got: unknown, want: unknown, what: string): void {
    if (got !== want) {
        throw new Error(what + ': got ' + JSON.stringify(got) + ', want ' + JSON.stringify(want));
    }
}

function assertEqJson(got: unknown, want: unknown, what: string): void {
    const g = JSON.stringify(got);
    const w = JSON.stringify(want);
    if (g !== w) throw new Error(what + ': got ' + g + ', want ' + w);
}

const TESTS: Array<() => void> = [
    test_branch_a_no_boxes_scrolls_to_the_cited_leaf,
    test_branch_a_the_caption_then_names_the_cited_leaf,
    test_branch_a_old_position_would_have_captioned_the_previous_leaf,
    test_branch_b_centering_is_clamped_to_the_cited_leaf,
    test_branch_b_the_old_ratio_rule_held_on_the_previous_leaf,
    test_branch_b_the_unit_error_also_ran_the_other_way,
    test_the_threshold_is_in_share_of_viewport,
    test_a_highlight_taller_than_the_viewport_is_top_aligned,
    test_a_highlight_low_on_the_leaf_is_centered,
    test_the_target_never_leaves_the_scrollable_range,
    test_a_cited_leaf_absent_from_the_list_is_named,
    test_an_unmeasured_viewport_is_named_not_averaged,
    test_no_intersecting_leaf_keeps_the_current_one,
    test_a_current_leaf_that_left_view_is_replaced,
    test_a_tie_is_broken_by_the_lower_file_page,
    test_the_share_is_clamped_to_one,
    test_nothing_tracked_yet_names_the_citation,
    test_a_reader_who_scrolled_away_is_told_so,
    test_a_citation_spanning_two_leaves_claims_both,
    test_a_citation_with_no_coordinates_still_claims_its_leaf,
    test_the_badge_never_shows_a_file_page,
    test_the_badge_takes_its_offset_from_the_server,
    test_the_badge_on_an_unmapped_volume_shows_no_number,
    test_the_blocking_set_is_the_leaves_the_target_depends_on,
    test_branch_a_becomes_ready_and_therefore_scrolls,
    test_a_scan_loaded_by_url_counts_for_its_page,
    test_the_gallery_decides_nothing_for_itself,
    test_the_badge_goes_through_the_caption_decision,
    test_the_threshold_has_exactly_one_home,
];

// The collected count is DERIVED from this file's own source, not just
// pinned: a test function written and never added to the list above would
// otherwise never run, and a test deleted in an edit would shrink the run
// silently. Both are failures here, before any test executes.
const SOURCE = readFileSync(fileURLToPath(import.meta.url), 'utf8');
const declared = (SOURCE.match(/^function (test_\w+)/gm) || []).map(s => s.slice(9));
const registered = TESTS.map(t => t.name);
const missing = declared.filter(n => registered.indexOf(n) === -1);
const unknown = registered.filter(n => declared.indexOf(n) === -1);
if (missing.length > 0 || unknown.length > 0) {
    console.log('declared but not registered: ' + JSON.stringify(missing));
    console.log('registered but not declared: ' + JSON.stringify(unknown));
    throw new Error('the test list and the test functions disagree');
}
if (declared.length !== EXPECTED_TEST_COUNT) {
    throw new Error('collected ' + declared.length + ' tests, expected ' + EXPECTED_TEST_COUNT);
}

let failed = 0;
for (const t of TESTS) {
    try {
        t();
        console.log('PASS ' + t.name);
    } catch (e) {
        failed += 1;
        console.log('FAIL ' + t.name + ': ' + (e instanceof Error ? e.message : String(e)));
        if (e instanceof Error && e.stack) console.log(e.stack);
    }
}
console.log(`${TESTS.length - failed}/${TESTS.length} passed`);
if (failed > 0) throw new Error(failed + ' test(s) failed');
