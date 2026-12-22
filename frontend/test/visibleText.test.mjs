// node --test frontend/test/visibleText.test.mjs   (Node 22.18 or later strips the TypeScript types)
// What a visitor may see (Chris, 2026-12-20): no raw sentence IDs, no server error text.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
    stripSentenceIds, citationLabel, SEARCH_ERROR_SENTENCE, errorDetailForReport, ERROR_DETAIL_MAX,
} from '../src/visibleText.ts';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const ANY_ID = /[A-Za-z0-9]_S\d/;

test('sentence IDs are removed in every form the model writes', () => {
    const cases = [
        ['Gill says so [MATTHEW_24_45_S02].', 'Gill says so.'],
        ['See [MATTHEW_24_45_S02-S04] here.', 'See here.'],
        ['Both [ROMANS_8_28_S01, ROMANS_8_28_S03] agree.', 'Both agree.'],
        ['Odd form [GENESIS_1_End_S00] too.', 'Odd form too.'],
        ['Bare MATTHEW_24_45_S02 in prose, and (JOHN_3_16_S1) too.', 'Bare in prose, and too.'],
        ['[XXX_S12]', ''],
    ];
    for (const [given, want] of cases) {
        const got = stripSentenceIds(given);
        assert.equal(got, want, given);
        assert.doesNotMatch(got, ANY_ID, given);
    }
});

test('text with no sentence ID is returned unchanged, byte for byte', () => {
    for (const t of [
        'In the beginning God created the heaven and the earth.',
        'Gill, Vol. 1, p. 287 — "the Word" [^3] and [1] and [a]',
        'snake_case words, S12, _S, A_S and spacing  kept  as  is',
        'Ps. 119:105; cf. [Rom 8:28].',
    ]) {
        assert.equal(stripSentenceIds(t), t);
    }
});

test('a citation label is never an ID', () => {
    assert.equal(citationLabel('Matthew 24:45', 'Vol. 7, p. 300'), 'MATTHEW 24:45');
    assert.equal(citationLabel(null, 'Vol. 7, p. 300'), 'Vol. 7, p. 300');
    assert.equal(citationLabel('', ''), 'Source');
    assert.equal(citationLabel(undefined, undefined), 'Source');
    assert.equal(citationLabel('MATTHEW_24_45_S02', 'ROMANS_8_28_S01'), 'Source');
});

test('every search error kind has a plain sentence, and none carries server text', () => {
    const kinds = Object.keys(SEARCH_ERROR_SENTENCE).sort();
    assert.deepEqual(kinds, ['backend_unavailable', 'bad_request', 'other', 'rate_limit']);
    for (const k of kinds) {
        const s = SEARCH_ERROR_SENTENCE[k];
        assert.ok(s.length > 20, k);
        assert.doesNotMatch(s, /Server Error|Error:|not initialized|\d{3}/, k);
    }
});

test("the rate-limit sentence is the backend's own 429 wording", () => {
    const py = readFileSync(here('../../backend/main.py'), 'utf8');
    const i = py.indexOf('async def custom_rate_limit_handler');
    assert.ok(i >= 0, 'handler not found');
    const block = py.slice(i, py.indexOf(')\n', py.indexOf('"detail"', i)));
    const pieces = [...block.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map(m => m[1]).filter(s => s !== 'detail');
    assert.ok(pieces.length >= 2, 'no wording found');
    assert.equal(SEARCH_ERROR_SENTENCE.rate_limit, pieces.join(''));
});

test('the error detail for a report is one line and bounded', () => {
    assert.equal(errorDetailForReport(null), null);
    assert.equal(errorDetailForReport('   '), null);
    assert.equal(errorDetailForReport('Server Error: 500\n  Search Engine not initialized'),
        'Server Error: 500 Search Engine not initialized');
    assert.equal(errorDetailForReport('x'.repeat(900)).length, ERROR_DETAIL_MAX);
});

test('the site source renders neither raw error text nor a raw sentence ID', () => {
    // Over source with comments removed: a comment naming the old code must not satisfy or fail this.
    const strip = (s) => s.replace(/\{\/\*[\s\S]*?\*\/\}/g, '').replace(/\/\*[\s\S]*?\*\//g, '')
        .replace(/(^|[^:])\/\/.*$/gm, '$1');
    const app = strip(readFileSync(here('../src/App.tsx'), 'utf8'));
    const hc = strip(readFileSync(here('../src/components/HighlightedContent.tsx'), 'utf8'));
    for (const literal of ['{error}', 'Technical detail', '<strong>Error:</strong>', 'github.com']) {
        assert.ok(!app.includes(literal), `App.tsx still has ${literal}`);
    }
    // Every place that used to fall back to the ID now goes through citationLabel.
    assert.ok(!/\?\s*[\w.]*verse_ref\.toUpperCase\(\)\s*:\s*(id|sid)\b/.test(app), 'ID fallback on a label');
    assert.ok(!/<span key=\{idx\}>\{part\}<\/span>/.test(app), 'reasoning part rendered raw');
    assert.ok(app.includes('stripSentenceIds('), 'stripSentenceIds not used in App.tsx');
    assert.ok(!/title=\{id\}/.test(hc), 'HighlightedContent shows the ID as a tooltip');
});
