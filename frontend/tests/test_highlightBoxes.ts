// Born-test for RULING_20261220p item 1: the viewer draws, and scrolls to,
// only column-wide highlight rectangles.
//
// Run it:
//
//   node --experimental-strip-types frontend/tests/test_highlightBoxes.ts
//
// Same shape as test_viewerFocus.ts and for the same reasons (no node_modules,
// no test runner, executed but not typechecked): named test_* functions, a
// collected count derived from this file's own source and pinned, one
// try/catch per test, a non-zero exit when anything fails.
//
// WHERE THE EXPECTATIONS COME FROM
//
// The Luke 8:11 rectangles are the stored ones for that passage (vol. 7, file
// page 603), copied from the alignment the site ingested: a 19 x 32 box on a
// running-head ";" and the passage's 1465 x 449 block. Coordinates only. The
// scroll fixture is the geometry test_viewerFocus.ts uses (a leaf about 1200 px
// tall in an 800 px viewport), so the old and new scroll targets are computed
// from one fixture, the old one inline from the same inputs.
//
// WHAT THIS SUITE DOES NOT ESTABLISH
//
//   - That 1024 is right for every page. It is the census boundary the ruling
//     counted at; see highlightBoxes.ts for what it drops and keeps wrongly.
//   - Anything about the DOM or the canvas. App.tsx is checked by reading its
//     source (comment-stripped), not by rendering it.

import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import { MIN_HIGHLIGHT_WIDTH, columnWideBoxes, type HighlightRect } from '../src/highlightBoxes.ts';
import { chooseScrollTop, pagesBlockingScroll, type Span } from '../src/viewerFocus.ts';

const EXPECTED_TEST_COUNT = 10;

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, '..', 'src');

const LUKE_8_11: HighlightRect[] = [
    { x: 1037, y: 732, w: 19, h: 32 },
    { x: 1634, y: 4314, w: 1465, h: 449 },
];

// Scroll fixture, as in test_viewerFocus.ts: three leaves, the cited one in
// the middle. Scan height 5400 (both volumes); rendered leaf 1200 px tall.
const LEAF_H = 1200;
const GAP = 40;
const VIEWPORT = 800;
const SCROLL_HEIGHT = 3 * (LEAF_H + GAP);
const CITED_TOP = LEAF_H + GAP;
const SCAN_H = 5400;

function eq(a: unknown, b: unknown, what: string): void {
    const ja = JSON.stringify(a);
    const jb = JSON.stringify(b);
    if (ja !== jb) throw new Error(what + ': got ' + ja + ', want ' + jb);
}

function ok(cond: boolean, what: string): void {
    if (!cond) throw new Error(what);
}

/** The union span ScanGallery computes, in container coordinates. */
function unionSpan(boxes: HighlightRect[]): Span | null {
    if (boxes.length === 0) return null;
    const s = LEAF_H / SCAN_H;
    let top = Infinity;
    let bottom = -Infinity;
    for (const b of boxes) {
        top = Math.min(top, CITED_TOP + b.y * s);
        bottom = Math.max(bottom, CITED_TOP + (b.y + b.h) * s);
    }
    return { top, bottom };
}

function scrollFor(boxes: HighlightRect[]) {
    return chooseScrollTop({
        citedPageTop: CITED_TOP,
        highlight: unionSpan(boxes),
        viewportHeight: VIEWPORT,
        scrollHeight: SCROLL_HEIGHT,
    });
}

/** Source with whole-line // comments and block comments removed. */
function code(path: string): string {
    return readFileSync(path, 'utf8')
        .replace(/\/\*[\s\S]*?\*\//g, '')
        .split('\n')
        .filter(l => !l.trim().startsWith('//'))
        .join('\n');
}

// --- the rule ------------------------------------------------------------

function test_luke_8_11_keeps_only_its_block(): void {
    eq(columnWideBoxes(LUKE_8_11), [LUKE_8_11[1]], 'Luke 8:11');
}

function test_the_boundary_is_1024_inclusive(): void {
    eq(MIN_HIGHLIGHT_WIDTH, 1024, 'the census boundary');
    const at = (w: number) => columnWideBoxes([{ x: 0, y: 0, w, h: 40 }]).length;
    eq([at(1023), at(1024), at(1470), at(2048), at(3000)], [0, 1, 1, 1, 1], 'kept at width');
}

function test_order_and_extra_fields_are_kept(): void {
    const boxes = [
        { x: 1, y: 10, w: 1500, h: 40, tag: 'a' },
        { x: 2, y: 20, w: 30, h: 40, tag: 'b' },
        { x: 3, y: 30, w: 1480, h: 40, tag: 'c' },
    ];
    eq(columnWideBoxes(boxes).map(b => b.tag), ['a', 'c'], 'order');
}

function test_no_boxes_is_an_empty_list(): void {
    eq(columnWideBoxes(null), [], 'null');
    eq(columnWideBoxes(undefined), [], 'undefined');
    eq(columnWideBoxes([]), [], 'empty');
}

function test_a_malformed_width_is_not_drawn(): void {
    const bad = [NaN, Infinity, -Infinity].map(w => ({ x: 0, y: 0, w, h: 40 }));
    eq(columnWideBoxes(bad), [], 'non-finite widths');
}

// --- what the reader sees ------------------------------------------------

function test_luke_8_11_scrolls_to_its_block_not_the_running_head(): void {
    const s = LEAF_H / SCAN_H;
    const blockMid = CITED_TOP + (4314 + 449 / 2) * s;
    const now = scrollFor(columnWideBoxes(LUKE_8_11));
    eq(now.basis, 'highlight-centered', 'new basis');
    ok(Math.abs(now.top + VIEWPORT / 2 - blockMid) < 1, 'the block is centred: ' + now.top);
    // The old rule, same fixture: the union ran from the running head to the
    // foot, taller than the screen, so its TOP (the stray) was aligned.
    const old = scrollFor(LUKE_8_11);
    eq(old.basis, 'highlight-top-aligned', 'old basis');
    ok(old.top + VIEWPORT < CITED_TOP + 4314 * s,
        'the old target put the block off screen: ' + old.top);
}

function test_a_passage_with_no_column_wide_box_opens_its_page_unhighlighted(): void {
    // Shaped like one of the 9 (GENESIS 36:11 in vol. 1): two short pieces.
    const kept = columnWideBoxes([{ x: 520, y: 4511, w: 144, h: 34 }, { x: 2286, y: 4382, w: 999, h: 65 }]);
    eq(kept, [], 'nothing drawn');
    eq(scrollFor(kept).basis, 'cited-page-top', 'opens on the cited leaf');
    // And the scroll is not left waiting for a highlighted leaf that has none.
    const blocking = pagesBlockingScroll(
        [{ page: 1, hasBoxes: false }, { page: 2, hasBoxes: kept.length > 0 }, { page: 3, hasBoxes: false }],
        2, { 1: true, 2: true });
    eq(blocking, [], 'ready once the cited leaf and those above it load');
}

// --- where the rule is applied -------------------------------------------

function test_app_filters_the_boxes_where_the_gallery_pages_are_built(): void {
    // The page builder lives in galleryPages.ts (moved out of App.tsx in the
    // read-through 21 fix); App.tsx must build the gallery through it.
    const gp = code(join(SRC, 'galleryPages.ts'));
    const app = code(join(SRC, 'App.tsx'));
    ok(/import\s*\{\s*columnWideBoxes\s*\}\s*from\s*'\.\/highlightBoxes(\.ts)?'/.test(gp), 'galleryPages.ts imports columnWideBoxes');
    ok(gp.indexOf('boxes: h ? columnWideBoxes(h.boxes) : []') !== -1,
        'galleryPages gives each leaf the filtered set');
    eq((gp.match(/h\.boxes/g) || []).length, 1, 'h.boxes is read once, through the filter');
    // Other names may share the import (main's #83 added emptyViewerMessage to it),
    // but galleryPages must itself be an imported name, never only an alias.
    ok(/import\s*\{(?:[^}]*,)?\s*galleryPages\b(?:\s+as\s+\w+)?\s*(?:,[^}]*)?\}\s*from\s*'\.\/galleryPages(\.ts)?'/.test(app), 'App.tsx imports galleryPages');
    eq((app.match(/h\.boxes/g) || []).length, 0, 'App.tsx reads no raw h.boxes');
    eq((app.match(/columnWideBoxes|\.scan\b/g) || []).length, 0, 'App.tsx builds no boxes of its own');
}

function test_the_gallery_draws_and_scrolls_from_page_boxes_only(): void {
    // ScanGallery has no other source of rectangles: it draws page.boxes and
    // scrolls to p.boxes, so the one filter in App.tsx covers both.
    const g = code(join(SRC, 'components', 'ScanGallery.tsx'));
    ok(g.indexOf('page.boxes.forEach') !== -1, 'draws page.boxes');
    ok(g.indexOf('p.boxes.forEach') !== -1, 'scrolls to p.boxes');
    // A read of the raw field, not the word: words a visitor sees, such as
    // "This page scan could not be loaded.", are page text, not a read.
    // Caught: x.scan and x?.scan; the key as a whole string literal, so
    // x['scan'], 'scan' in x, hasOwnProperty('scan'), Reflect.get(x, 'scan')
    // and a key held in a variable set from 'scan'; { scan }, { scan: y } and
    // { scan = d }; and a scan={...} prop written with no spaces.
    // Not caught: a key built from pieces or found by a prefix, and a prop
    // written scan = {...} with spaces. Fails closed (a false alarm, never a
    // miss) on: any string that is exactly scan; ".scan" anywhere; "scan"
    // after a comma or { and before , } : or =, which includes a local { scan };
    // and a comment after code on the same line (code() drops only lines that
    // are wholly comment).
    const readsScan = /\.\s*scan\b|['"`]scan['"`]|[{,]\s*scan\s*[,}:=]|\sscan=\{/;
    ok(!readsScan.test(g), 'the gallery does not read the raw scan field (for a false alarm, see the comment above readsScan)');
}

function test_the_threshold_has_exactly_one_home(): void {
    const files: string[] = [];
    const walk = (d: string) => {
        for (const e of readdirSync(d, { withFileTypes: true })) {
            const p = join(d, e.name);
            if (e.isDirectory()) walk(p);
            else if (/\.(ts|tsx)$/.test(e.name)) files.push(p);
        }
    };
    walk(SRC);
    const homes = files.filter(f => /MIN_HIGHLIGHT_WIDTH\s*=/.test(code(f)));
    eq(homes.map(f => f.slice(SRC.length + 1)), ['highlightBoxes.ts'], 'defined once');
    const literal = files.filter(f => !f.endsWith('highlightBoxes.ts') && /\b1024\b/.test(code(f)));
    eq(literal, [], 'no copy of the number elsewhere');
}

const TESTS: Array<() => void> = [
    test_luke_8_11_keeps_only_its_block,
    test_the_boundary_is_1024_inclusive,
    test_order_and_extra_fields_are_kept,
    test_no_boxes_is_an_empty_list,
    test_a_malformed_width_is_not_drawn,
    test_luke_8_11_scrolls_to_its_block_not_the_running_head,
    test_a_passage_with_no_column_wide_box_opens_its_page_unhighlighted,
    test_app_filters_the_boxes_where_the_gallery_pages_are_built,
    test_the_gallery_draws_and_scrolls_from_page_boxes_only,
    test_the_threshold_has_exactly_one_home,
];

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
