// FAULT REGISTER, page half (F12, F14, F15, F16, F17, F18): faults found in a read-through of the answer path.
// F17 judges App.tsx's fixed sizes against a hand-measured table; it reads the size the page scales by, not a drawn box.
//   node --test test/answerPathFaultsBC.test.mjs   (from frontend/; Node 22.18+ strips the TypeScript types)
//
// Ruling 20261222b: "Each finding gets a failing offline test and a note of what a visitor would see.
// No fixes outside 0.4.0 drafts."
//
// Every F test asserts the CORRECT behaviour, so it FAILS on a tree that still has the fault. It fails
// until the fix lands. Backend half (F9, F10, F11, F13): backend/test_answer_path_faults_bc.py.
//
// Tests named "PRECONDITION ..." must pass: they show the source lines this file reads still exist, so an
// F test cannot pass (or fail) on nothing. node --test has no "could not judge" exit: a red PRECONDITION
// means this file could not judge, and its F lines are not read. The page regex is rebuilt from the source
// text of src/components/TextWithVerses.tsx; nothing is imported from npm. F12 reads the regex only: a fix
// made in the component's split code instead is not seen (cold review BF-6).
// F16 judges a COPY of the component's split, not a render: what Markdown then shows for an unpaired `*` is
// not run here (no npm packages offline). The component's whole render region (from `export const
// TextWithVerses` to the end of the `if (renderMarkdown)` block) is pinned by its sha256, so ANY change there, a fix included,
// turns the first F16 precondition red ("cannot judge"). F16 therefore never turns green on its own: whoever
// fixes F16 updates the copy and the pinned digest in the same commit, and the reviewer judges the copy
// (cold review BI-2). F16 assumes renderMarkdown={true}; every call site passes it today (BI-6, not tested).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import * as nodeModule from 'node:module';

const src = readFileSync(new URL('../src/components/TextWithVerses.tsx', import.meta.url), 'utf8');

const booksLine = src.match(/^const BOOKS = "([^"]+)";/m);
const regexLine = src.match(/^const GILL_REF_REGEX = new RegExp\(`([^`]+)`, 'g'\);/m);

// The source is a JS template literal: `\\s` there is `\s` in the pattern. Interpret it the same way.
function build() {
    if (!booksLine || !regexLine) return null;
    const template = regexLine[1].replace(/\\\\/g, '\\').replaceAll('${BOOKS}', booksLine[1]);
    if (template.includes('${')) return null; // another interpolation: cannot rebuild it faithfully
    return new RegExp(template, 'g');
}
const re = build();
const matchesOf = (s) => (re ? [...s.matchAll(new RegExp(re.source, 'g'))].map((m) => m[0]) : []);
const wholeMatch = (s) => matchesOf(s).length === 1 && matchesOf(s)[0] === s;

const F13_SPELLINGS = [
    '1 Chron. xvi. 8', '2 Chron. vii. 14', 'Esth. iv. 16', 'Levit. xvi. 8',
    'Hagg. ii. 7', 'Eccles. xii. 1', 'Nehem. i. 1', 'Philem. i. 7',
];

test('PRECONDITION BOOKS and GILL_REF_REGEX are found in the source', () => {
    assert.ok(booksLine, 'const BOOKS line not found');
    assert.ok(regexLine, 'const GILL_REF_REGEX line not found');
    assert.ok(re instanceof RegExp);
});

test('PRECONDITION the rebuilt regex matches Matt. v. 3 and Isa. liii. 5 whole', () => {
    assert.ok(wholeMatch('Matt. v. 3'), JSON.stringify(matchesOf('Matt. v. 3')));
    assert.ok(wholeMatch('Isa. liii. 5'), JSON.stringify(matchesOf('Isa. liii. 5')));
});

// F13 page guard: these spellings are underlined today, which makes backend F13 "underlined but not found".
// It passes today. A fix of F15 that stops underlining them fails it: dropping the underline is not a fix of F13.
test('F13-page the F13 spellings stay underlined', () => {
    const notWhole = F13_SPELLINGS.filter((s) => !wholeMatch(s));
    assert.deepEqual(notWhole, [], 'not underlined whole: ' + notWhole.join(' | '));
});

// F12. A comma-joined next reference loses its book number to the previous one: "Matt. v. 3, 2 Cor. iv. 6"
// splits as "Matt. v. 3, 2" + "Cor. iv. 6". Census: 14 such joins in Gill's text.
// Visitor sees: the first hover adds verse 2, the second shows 1 Corinthians, a hover quoting the wrong passage.
test('F12 a comma-joined next reference keeps its book number', () => {
    const cases = [
        ['Matt. v. 3, 2 Cor. iv. 6', 'Matt. v. 3', '2 Cor'],
        ['Rom. i. 4, 1 Cor. xv. 3.', 'Rom. i. 4', '1 Cor'],
    ];
    const problems = [];
    for (const [text, first, secondStart] of cases) {
        const found = matchesOf(text);
        const head = (found[0] || '').replace(/[,.\s]+$/, '');
        if (found.length !== 2 || !(found[1] || '').startsWith(secondStart) || head !== first) {
            problems.push(`${text} -> ${JSON.stringify(found)}`);
        }
    }
    assert.deepEqual(problems, [], problems.join(' | '));
});

// F14. "1 Kings iii. 5" is never underlined: BOOKS has "Kgs", not "Kings". Census: 577 references.
// (The backend already maps it, so this is a page-only fault; it is not tested from node.)
// Visitor sees: a plain, unclickable reference where its neighbours are underlined.
test('F14 "1 Kings iii. 5" is underlined whole', () => {
    assert.ok(wholeMatch('1 Kings iii. 5'), JSON.stringify(matchesOf('1 Kings iii. 5')));
});

// F15. Non-Bible works are underlined as verses, because a book prefix takes any lower-case tail
// (Hab+bechira, Phil+ocalia, Gen+tes, Gal+ba). Census: Habbechira and kin ~56, Philocalia 17, Gentes 15, Galba 7.
// Visitor sees: an underlined citation of a Jewish or classical work whose hover says "Verse text not found".
test('F15 titles of non-Bible works are not underlined', () => {
    assert.ok(re, 'regex not rebuilt');
    const titles = ['Habbechira, c. 7', 'Philocalia, c. 23', 'Gentes, l. 1', 'Galba, c. 18'];
    const hit = titles.filter((t) => matchesOf(t).length > 0)
        .map((t) => `${t} -> ${JSON.stringify(matchesOf(t))}`);
    assert.deepEqual(hit, [], 'underlined: ' + hit.join(' | '));
});

// F16 machinery. The footnote regex is rebuilt from its source line; COMBINED is built as the component does.
const footLine = src.match(/^const FOOTNOTE_REF_REGEX = \/(.+)\/g;/m);
const footRe = footLine ? new RegExp(footLine[1], 'g') : null;
const combined = re && footRe ? new RegExp(`(${re.source})|(${footRe.source})`, 'g') : null;

// sha256 of TextWithVerses.tsx, from the `export const TextWithVerses` line to the `    }` that closes the
// `if (renderMarkdown) {` block (the first line that is exactly four spaces and `}` after that `if`), lines 240-302
// at the merge of #83 (LF, no final newline); the test below prints the line numbers it finds.
const RENDER_REGION_SHA256 = 'bb965860c06bb89e1f75669050a36d2dcf33cb6491b3057147148f6e5e5a71d8';

// COPY of TextWithVerses.tsx markdown path (the `if (renderMarkdown)` block, lines 254-302), as merged: the text is
// trimmed; each match of COMBINED (reference or footnote mark) becomes a link in ONE Markdown source `marked`:
// `[<ref>](#gill-verse:<encodeURIComponent(match)>)`, or `[\[N\]](#gill-footnote:N)`. The space a reference begins
// with (`lead`) stays outside the link. When there is no such space, the text just before the link is read from its
// end: a `!` (with an even number of backslashes before it) is written `&#33;`, and with no `!` an odd number of
// backslashes makes the last one `&#92;`. Returns [marked] (none if the trimmed text is empty), what ReactMarkdown
// gets. The `code` renderer (restoreInCode: a reference put back inside code) is not copied here.
const ENTITY_BANG = '&#33;';
const ENTITY_SLASH = '&#92;';
function markdownPieces(text) {
    if (!combined) return [];
    const trimmed = text.trim();
    if (!trimmed) return [];
    let marked = '';
    let last = 0;
    for (const m of trimmed.matchAll(combined)) {
        const match = m[0];
        const lead = match.match(/^\s*/)?.[0] || '';
        const start = m.index ?? 0;
        let gap = trimmed.slice(last, start);
        last = start + match.length;
        if (!lead) {
            const bang = gap.endsWith('!');
            let slashes = 0;
            for (let i = gap.length - (bang ? 2 : 1); i >= 0 && gap[i] === '\\'; i--) slashes++;
            if (bang && slashes % 2 === 0) gap = gap.slice(0, -1) + ENTITY_BANG;
            else if (!bang && slashes % 2 === 1) gap = gap.slice(0, -1) + ENTITY_SLASH;
        }
        marked += gap + lead;
        const fn = match.match(/^\[\^(\d+|[a-ik-uw-z])\]$/); // F47: a letter mark is a label too (the component builds this from FOOTNOTE_LABEL)
        marked += fn
            ? `[\\[${fn[1]}\\]](#gill-footnote:${fn[1]})`
            : `[${match.slice(lead.length)}](#gill-verse:${encodeURIComponent(match)})`;
    }
    marked += trimmed.slice(last);
    return [marked];
}

test('PRECONDITION the component still splits with the COMBINED regex this file copies', () => {
    assert.ok(footLine, 'const FOOTNOTE_REF_REGEX line not found');
    assert.ok(combined instanceof RegExp);
    const a = "const COMBINED_REGEX = new RegExp(`(${GILL_REF_REGEX.source})|(${FOOTNOTE_REF_REGEX.source})`, 'g');";
    const b = "text.split(COMBINED_REGEX).filter(part => part !== undefined && part !== '')";
    // The markdown path no longer splits: it walks the matches. This line is the one the copy follows.
    const c = 'for (const m of trimmed.matchAll(COMBINED_REGEX)) {';
    assert.ok(src.includes(a), 'COMBINED_REGEX line changed: this file cannot judge');
    assert.ok(src.includes(b), 'split/filter line changed: this file cannot judge');
    assert.ok(src.includes(c), 'matchAll(COMBINED_REGEX) line changed: this file cannot judge');
    // The copy hardcodes these four values; the component defines them OUTSIDE the pinned region, so pin each line.
    const srcLines = src.split('\n').map((l) => l.replace(/\r$/, '').trim());
    for (const def of ["const ENTITY_BANG = '&#33;';", "const ENTITY_SLASH = '&#92;';", "const VERSE_HREF = '#gill-verse:';", "const FOOTNOTE_HREF = '#gill-footnote:';"]) {
        assert.ok(srcLines.includes(def), def + ' changed or moved: the copy hardcodes it; this file cannot judge');
    }
    // The render region, byte for byte as copied: a render-time fix (cold review BI-2, mutant M2) changes it.
    const lines = src.split('\n').map((l) => l.replace(/\r$/, ''));
    const start = lines.findIndex((l) => l.startsWith('export const TextWithVerses: React.FC<TextWithVersesProps> = '));
    assert.ok(start >= 0, 'TextWithVerses declaration line not found: this file cannot judge');
    const ifLine = lines.findIndex((l, i) => i > start && l === '    if (renderMarkdown) {');
    assert.ok(ifLine > start, 'if (renderMarkdown) line not found: this file cannot judge');
    let end = -1;
    for (let i = ifLine + 1; i < lines.length; i++) if (lines[i] === '    }') { end = i; break; }
    assert.ok(end > ifLine, 'end of the renderMarkdown block not found: this file cannot judge');
    const digest = createHash('sha256').update(lines.slice(start, end + 1).join('\n')).digest('hex');
    assert.equal(
        digest,
        RENDER_REGION_SHA256,
        `TextWithVerses.tsx lines ${start + 1}-${end + 1} changed since the copy was made: this file cannot judge F16; ` +
            'judge the change by hand, then update the copy and RENDER_REGION_SHA256 together',
    );
});

test('PRECONDITION control: text with no reference is one piece, pairing kept', () => {
    assert.deepEqual(markdownPieces('*as in the text*'), ['*as in the text*']);
});

test('PRECONDITION control: a reference inside text really becomes a link, not Markdown text', () => {
    const V = '[Matt. v. 3](#gill-verse:%20Matt.%20v.%203)'; // the space before the reference is in the address, not the words
    const V0 = '[Matt. v. 3](#gill-verse:Matt.%20v.%203)'; // no space before it
    const F = '[\\[2\\]](#gill-footnote:2)';
    assert.deepEqual(markdownPieces('*as in Matt. v. 3 and elsewhere*'), [`*as in ${V} and elsewhere*`]);
    assert.deepEqual(markdownPieces('- Matt. v. 3 first'), [`- ${V} first`]);
    assert.deepEqual(markdownPieces('floor!Matt. v. 3 This'), [`floor&#33;${V0} This`]);
    assert.deepEqual(markdownPieces('floor![^2] This'), [`floor&#33;${F} This`]);
    assert.deepEqual(markdownPieces('floor\\![^2] This'), [`floor\\!${F} This`]);
    assert.deepEqual(markdownPieces('floor\\\\![^2] This'), [`floor\\\\&#33;${F} This`]);
    assert.deepEqual(markdownPieces('back\\[^2] end'), [`back&#92;${F} end`]);
    assert.deepEqual(markdownPieces('two\\\\[^2] end'), [`two\\\\${F} end`]);
});

// F16. An italic run that holds a reference or a footnote mark was cut into plain parts, each with one
// unpaired `*`, and each part went to its own ReactMarkdown after trim(). The merged component writes the whole
// text as ONE Markdown source with each reference or footnote mark as a link, so the `*` stay paired.
// Visitor sees (while open): bare asterisks around the reference, and the words no longer in italics.
test('F16 an italic run holding a reference or a footnote mark keeps its asterisks paired', () => {
    const inputs = [
        '*as in Matt. v. 3 and elsewhere*',
        'see *Isa. liii. 5* there',
        '*his words[^3] here*',
        '**bold as in Matt. v. 3 there**',
    ];
    const problems = [];
    for (const input of inputs) {
        const odd = markdownPieces(input).filter((p) => (p.match(/\*/g) || []).length % 2 !== 0);
        if (odd.length) problems.push(`${JSON.stringify(input)} -> odd pieces ${JSON.stringify(odd)}`);
    }
    assert.deepEqual(problems, [], problems.join(' | '));
});

// F17 machinery.
// MEASURED_PAGE_SIZES: per volume, a list of [width, height, page count]. Measured from the PNG header (IHDR)
// of every page file (page*_image*.png) of the nine volumes, by Lane A1, 2026-12-22. The one 1800x2700 and
// one 553x547 image in each volume are not text pages and are left out. This is ground truth committed by
// hand: if the scans change, it must be measured again.
const MEASURED_PAGE_SIZES = {
    1: [[3584, 5400, 956]],
    2: [[3424, 5400, 849]],
    3: [[3584, 5400, 834]],
    4: [[3424, 5400, 496], [3584, 5400, 200], [3425, 5401, 1]],
    5: [[3424, 5400, 749], [3425, 5401, 2]],
    6: [[3424, 5400, 794]],
    7: [[3360, 5400, 877], [3361, 5401, 1]],
    8: [[3360, 5400, 865], [3424, 5400, 3], [3361, 5401, 1]],
    9: [[3424, 5400, 878]],
};

const appSrc = readFileSync(new URL('../src/App.tsx', import.meta.url), 'utf8');
const viewerSrc = readFileSync(new URL('../src/components/ScanViewer.tsx', import.meta.url), 'utf8');
const gallerySrc = readFileSync(new URL('../src/components/ScanGallery.tsx', import.meta.url), 'utf8');

// Rebuild getOriginalDims from the text of App.tsx: from its first line to the first line that is exactly `    };`.
// TypeScript types are stripped with Node's own stripper first (cold review BI-3), so a typed table inside the
// function builds. A name the function takes from outside itself (a module-level table, say) still cannot be
// built: precondition 1 of F17 then goes red ("cannot judge"), never F17 green.
function buildDims() {
    const startLine = '    const getOriginalDims = (ev: EvidenceItem | null) => {';
    const lines = appSrc.split('\n').map((l) => l.replace(/\r$/, ''));
    const start = lines.indexOf(startLine);
    if (start < 0) return null;
    let end = -1;
    for (let i = start + 1; i < lines.length; i++) {
        if (lines[i] === '    };') { end = i; break; }
    }
    if (end < 0) return null;
    if (typeof nodeModule.stripTypeScriptTypes !== 'function') return null;
    try {
        const js = nodeModule.stripTypeScriptTypes(lines.slice(start, end + 1).join('\n'));
        const fn = new Function('ev', js + '\nreturn getOriginalDims(ev);');
        for (let vol = 1; vol <= 9; vol++) fn({ vol }); // a free name throws here, not inside F17
        return fn;
    } catch {
        return null;
    }
}
const dimsFn = buildDims();
const pageDims = (vol) => (dimsFn ? dimsFn({ vol }) : null);

test('PRECONDITION getOriginalDims was found and built, and answers for volumes 1 to 9', () => {
    assert.ok(dimsFn, 'getOriginalDims was not found in App.tsx or could not be built: this file cannot judge F17');
    for (let vol = 1; vol <= 9; vol++) {
        const d = pageDims(vol);
        assert.ok(
            d === null || d === undefined || (typeof d.w === 'number' && typeof d.h === 'number'),
            `vol ${vol}: ${JSON.stringify(d)}`,
        );
    }
});

test('PRECONDITION both viewers still prefer the fixed size', () => {
    // What changed (merge of #77, "highlight boxes are scaled by each page's own width"): ScanViewer.tsx still has the
    // fixed-size line below. ScanGallery.tsx no longer does: it takes sourceH from originalDims.h (or the image's
    // height) and sourceW from the image's own aspect ratio, falling back to originalDims.w only if the image has no
    // size. F17's verdict logic (getOriginalDims against the measured page sizes) is unchanged; this precondition
    // pins each viewer's actual lines so a further change turns it red ("cannot judge") instead of passing unseen.
    const viewerLine = 'const sourceW = (originalDims ? originalDims.w : img.naturalWidth) || 2500;';
    const galleryLines = [
        'const sourceH = (originalDims ? originalDims.h : img.naturalHeight) || 3800;',
        'const sourceW = (img.naturalWidth && img.naturalHeight)',
        '? img.naturalWidth * sourceH / img.naturalHeight',
        ': ((originalDims ? originalDims.w : 0) || 2500);',
    ];
    const msg = "the viewers' source-size lines changed: this file cannot judge F17; judge it by hand";
    assert.ok(viewerSrc.includes(viewerLine), 'ScanViewer.tsx: ' + msg);
    const galleryTrimmed = gallerySrc.split('\n').map((l) => l.trim());
    const at = galleryTrimmed.indexOf(galleryLines[0]);
    assert.ok(
        at >= 0 && galleryLines.every((l, i) => galleryTrimmed[at + i] === l),
        'ScanGallery.tsx: ' + msg,
    );
});

// F17. App.tsx getOriginalDims gives a fixed scan size and the viewers scale the highlight box by it in
// place of the image's own size. The real scans differ by volume.
// Visitor sees: on volume 3 the box about 6.7% too far right and too wide (about 200 scan pixels at x=3000);
// 1.9% on volumes 2, 5, 6, 9 and most of 4; 6.7% on 200 pages of volume 4; 1.9% on 3 pages of volume 8.
// A volume given no fixed size (null) passes only if the gallery's scroll no longer falls back to a fixed
// height of 3800 (ScanGallery.tsx:272; cold review BI-1): every page measured is 5400 high.
// The guard is that exact line: a replacement by another fixed number is not seen.
const GALLERY_SCROLL_3800 = 'const sourceH = (originalDims ? originalDims.h : 3800); // fallback';
test("F17 highlight boxes are scaled by each volume's real page size", () => {
    const failing = [];
    for (let vol = 1; vol <= 9; vol++) {
        const d = pageDims(vol);
        if (d === null || d === undefined) {
            // the viewers then use the image's own size; the gallery's scroll must too
            if (gallerySrc.includes(GALLERY_SCROLL_3800)) {
                failing.push(`vol ${vol}: no fixed size, but ScanGallery.tsx still scrolls by a fixed height of 3800`);
            }
            continue;
        }
        const off = MEASURED_PAGE_SIZES[vol].filter(([w, h]) => Math.abs(w - d.w) > 1 || Math.abs(h - d.h) > 1);
        if (off.length) {
            failing.push(`vol ${vol}: page uses ${d.w}x${d.h}; measured ${off.map(([w, h, n]) => `${w}x${h}:${n}`).join(', ')}`);
        }
    }
    assert.deepEqual(failing, [], failing.join(' | '));
});

// F18. Each leaf in ScanGallery.tsx is a ScanPage. Its <img> has onLoad and no onError, so a scan that fails to
// load (a 404, say) never reports loaded. pagesBlockingScroll (viewerFocus.ts) keeps blocking on every leaf up to
// the cited page, and on every later leaf that has boxes, until it has loaded; ScanGallery.tsx returns without
// scrolling while anything blocks.
// Visitor sees: the viewer stays at the top of the leaves; the cited lines are never scrolled into view.
// F18 expects ONE shape of fix (cold review BK): an `onError={...}` attribute on the leaf <img> whose expression is
// `handleLoad` or calls `handleLoad(` or `onLoaded(`; a precondition pins that handleLoad calls onLoaded. A handler that
// calls them only on some path still passes: judge a green F18 with a reading of the handler. A named handler
// (`onError={handleError}`) is followed one level: its `const handleError = (...) => {` body in the ScanPage span is
// what settles() judges; a name with no definition there does not settle. A fix made in
// pagesBlockingScroll or in the scroll effect instead turns precondition 14 red ("cannot judge"), and a handler passed
// through a spread (`{...props}`) leaves F18 red: both are judged by hand (BK-2).
let pagesBlockingScroll = null;
let f18ImportError = null;
try {
    ({ pagesBlockingScroll } = await import('../src/viewerFocus.ts'));
} catch (e) {
    f18ImportError = e;
}
// The two component declarations, at the start of a line (a comment or string naming them is not taken; BK-4).
const scanPageStart = gallerySrc.search(/^const ScanPage: React\.FC/m);
const scanGalleryStart = gallerySrc.search(/^const ScanGallery: React\.FC/m);
const scanPageSpan = scanPageStart >= 0 && scanGalleryStart > scanPageStart ? gallerySrc.slice(scanPageStart, scanGalleryStart) : '';
const scanPageImgs = [...scanPageSpan.matchAll(/<img\b/g)];
// From `from` (just after an opening `{`) to its matching `}`; braces inside strings are not told apart.
function braceEnd(text, from) {
    let depth = 1;
    for (let i = from; i < text.length; i++) {
        if (text[i] === '{') depth++;
        else if (text[i] === '}' && --depth === 0) return i;
    }
    return -1;
}
// The <img> element ends at the first `/>` outside any `{...}` (BK-3).
function elementText(text, start) {
    let depth = 0;
    for (let i = start; i < text.length - 1; i++) {
        if (text[i] === '{') depth++;
        else if (text[i] === '}') depth--;
        else if (depth === 0 && text[i] === '/' && text[i + 1] === '>') return text.slice(start, i + 2);
    }
    return '';
}
const scanPageImgText = scanPageImgs.length === 1 ? elementText(scanPageSpan, scanPageImgs[0].index) : '';
// The onError attribute's expression, or null if the element has no `onError={` attribute (BK-1: text elsewhere does not count).
function onErrorExpr(el) {
    const m = el.match(/\sonError=\{/);
    if (!m) return null;
    const from = m.index + m[0].length;
    const end = braceEnd(el, from);
    return end < 0 ? null : el.slice(from, end).trim();
}
const stripComments = (t) => t.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/[^\n]*/g, "");
const settlesText = (expr) => expr === "handleLoad" || /\b(handleLoad|onLoaded)\s*(\?\.)?\s*\(/.test(stripComments(expr));
// The body of `const <name> = (...) => {` inside the ScanPage span, or null if there is no such definition.
function handlerBody(name) {
    const m = scanPageSpan.match(new RegExp(`\\bconst ${name} = \\([^)]*\\) => \\{`));
    if (!m) return null;
    const from = m.index + m[0].length;
    const end = braceEnd(scanPageSpan, from);
    return end < 0 ? null : stripComments(scanPageSpan.slice(from, end));
}
const settles = (expr) => {
    if (/^[A-Za-z_$][\w$]*$/.test(expr) && expr !== 'handleLoad') {
        const body = handlerBody(expr);
        return body !== null && settlesText(body);
    }
    return settlesText(expr);
};

test('PRECONDITION F18: pagesBlockingScroll is the real gate and waits on an unloaded leaf before the cited page', () => {
    assert.ok(!f18ImportError, 'viewerFocus.ts could not be imported: this file cannot judge F18: ' + f18ImportError);
    assert.equal(typeof pagesBlockingScroll, 'function', 'pagesBlockingScroll is not a function: this file cannot judge F18');
    assert.ok(gallerySrc.includes('const blocking = pagesBlockingScroll('), 'ScanGallery.tsx no longer calls pagesBlockingScroll: this file cannot judge F18');
    assert.ok(gallerySrc.includes('if (blocking.length > 0) return;'), 'ScanGallery.tsx no longer returns while blocked: this file cannot judge F18');
    const pages = [{ page: 1, hasBoxes: false }, { page: 2, hasBoxes: true }];
    assert.deepEqual(pagesBlockingScroll(pages, 2, { 1: true, 2: true }), [], 'control A: all loaded should not block');
    assert.deepEqual(pagesBlockingScroll(pages, 2, { 2: true }), [1], 'control B: an unloaded leaf before the cited page should block');
});

test('PRECONDITION F18: ScanPage has exactly one <img> and it has onLoad', () => {
    assert.ok(scanPageStart >= 0 && scanGalleryStart > scanPageStart, 'ScanPage / ScanGallery markers not found: this file cannot judge F18');
    assert.equal(scanPageImgs.length, 1, `ScanPage span holds ${scanPageImgs.length} <img> elements, expected 1: this file cannot judge F18`);
    assert.ok(scanPageImgText, 'the end of the ScanPage <img> element was not found: this file cannot judge F18');
    assert.ok(/\sonLoad=\{handleLoad\}/.test(scanPageImgText), 'the ScanPage <img> no longer has onLoad={handleLoad}: this file cannot judge F18');
    const loadBody = handlerBody('handleLoad');
    assert.ok(loadBody !== null && loadBody.includes('if (onLoaded) onLoaded();'), 'handleLoad no longer calls onLoaded in its own body: this file cannot judge F18');
});

test('F18 a leaf whose scan fails to load does not stop the scroll to the citation', () => {
    const expr = onErrorExpr(scanPageImgText);
    assert.ok(
        expr !== null,
        'ScanPage <img> has onLoad but no onError: a failed scan never settles, and pagesBlockingScroll keeps the gallery from scrolling to the citation',
    );
    assert.ok(
        settles(expr),
        `ScanPage <img> onError={${expr}} neither is handleLoad nor calls handleLoad( or onLoaded(: the failed leaf may never settle`,
    );
});
