// FAULT REGISTER, page half (F12, F14, F15, F16, F17): faults found in a read-through of the answer path.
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
// TextWithVerses` to the end of `parts.map`) is pinned by its sha256, so ANY change there, a fix included,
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

// sha256 of TextWithVerses.tsx lines 144-225 (LF, no final newline) at the commit the copy below was made from.
const RENDER_REGION_SHA256 = 'd688dfb830c9fc9c4a18ce03eb8016aa7aa90b4d45f7a5f84a9cf2453d3690f8';

// COPY of TextWithVerses.tsx split (lines 156-158, 162-205): split by COMBINED, drop undefined and '',
// classify each part (reference, footnote mark, plain); plain parts are trimmed and the empty ones dropped.
// Returns the trimmed plain pieces in order: what each gets as its own ReactMarkdown.
function markdownPieces(text) {
    if (!combined) return [];
    const parts = text.split(combined).filter((part) => part !== undefined && part !== '');
    const pieces = [];
    for (const part of parts) {
        if (part.match(new RegExp(`^${re.source}$`))) continue; // reference
        if (part.match(/^\[\^(\d+)\]$/)) continue; // footnote mark
        const trimmed = part.trim();
        if (trimmed) pieces.push(trimmed);
    }
    return pieces;
}

test('PRECONDITION the component still splits with the COMBINED regex this file copies', () => {
    assert.ok(footLine, 'const FOOTNOTE_REF_REGEX line not found');
    assert.ok(combined instanceof RegExp);
    const a = "const COMBINED_REGEX = new RegExp(`(${GILL_REF_REGEX.source})|(${FOOTNOTE_REF_REGEX.source})`, 'g');";
    const b = "text.split(COMBINED_REGEX).filter(part => part !== undefined && part !== '')";
    assert.ok(src.includes(a), 'COMBINED_REGEX line changed: this file cannot judge');
    assert.ok(src.includes(b), 'split/filter line changed: this file cannot judge');
    // The render region, byte for byte as copied: a render-time fix (cold review BI-2, mutant M2) changes it.
    const lines = src.split('\n').map((l) => l.replace(/\r$/, ''));
    const start = lines.findIndex((l) => l.startsWith('export const TextWithVerses: React.FC<TextWithVersesProps> = '));
    assert.ok(start >= 0, 'TextWithVerses declaration line not found: this file cannot judge');
    let end = -1;
    for (let i = start + 1; i < lines.length; i++) if (lines[i] === '            })}') { end = i; break; }
    assert.ok(end > start, 'end of parts.map not found: this file cannot judge');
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

test('PRECONDITION control: a reference inside text really splits it into two pieces', () => {
    const pieces = markdownPieces('*as in Matt. v. 3 and elsewhere*');
    assert.equal(pieces.length, 2, JSON.stringify(pieces));
    assert.ok(!pieces.some((p) => p.includes('Matt. v. 3')), JSON.stringify(pieces));
});

// F16. An italic run that holds a reference or a footnote mark is cut into plain parts, each with one
// unpaired `*`, and each part goes to its own ReactMarkdown after trim().
// Visitor sees: bare asterisks around the reference, and the words no longer in italics.
test('F16 an italic run holding a reference or a footnote mark keeps its asterisks paired', () => {
    const inputs = [
        '*as in Matt. v. 3 and elsewhere*',
        'see *Isa. liii. 5* there',
        '*his words[^3] here*',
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
    const line = 'const sourceW = (originalDims ? originalDims.w : img.naturalWidth) || 2500;';
    const msg = "the viewers' source-size line changed: this file cannot judge F17; judge it by hand";
    assert.ok(viewerSrc.includes(line), 'ScanViewer.tsx: ' + msg);
    assert.ok(gallerySrc.includes(line), 'ScanGallery.tsx: ' + msg);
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
