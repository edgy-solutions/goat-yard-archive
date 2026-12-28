// Born-test for prod report B7 (ruling 20261221h item 2): an answer's footnote
// tooltip shows the note of the passage the quote comes from.
//
// Run it:
//
//   node --experimental-strip-types frontend/tests/test_answerFootnotes.ts
//
// Same shape as test_highlightBoxes.ts (no node_modules, no test runner,
// executed but not typechecked): named test_* functions, a collected count
// derived from this file's own source and pinned, one try/catch per test, a
// non-zero exit when anything fails.
//
// THE FIXTURE. Two passages that both have a note 4, with different text. The
// old rule (one list merged over every passage, first match wins) is computed
// inline from the same fixture, so the suite shows that the fixture can see
// the fault: under the old rule a quote from the second passage gets the first
// passage's note.
//
// WHAT THIS SUITE DOES NOT ESTABLISH
//
//   - Anything about the DOM. App.tsx is checked by reading its source
//     (comment-stripped), not by rendering it.
//   - The click-to-scroll target, which is unchanged (see answerFootnotes.ts).

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import { citedAfter, footnotesForProse, footnoteNumber, type FootnoteSource } from '../src/answerFootnotes.ts';

const EXPECTED_TEST_COUNT = 8;

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, '..', 'src');

const NOTE_A = '[4] Note four of the first passage.';
const NOTE_B = '[4] Note four of the second passage.';
const NOTE_7 = '[7] The only note seven.';
const A: FootnoteSource = { sentence_data: [{ sentence_id: 'GENESIS_1_1_S01' }], footnotes: [NOTE_A, NOTE_7] };
const B: FootnoteSource = { sentence_data: [{ sentence_id: 'GENESIS_1_2_S01' }, { sentence_id: 'GENESIS_1_2_S02' }], footnotes: [NOTE_B] };
const EVIDENCE = [A, B];

// The App.tsx split pattern and id expansion, the parts a line becomes.
const SPLIT = /(\[[A-Za-z0-9_, -]+\])/g;
const toIds = (p: string) => p.replace(/^\[+|\]+$/g, '').split(',').map(s => s.trim()).filter(Boolean)
    .flatMap(id => {
        const m = id.match(/^(.+_S)(\d+)-S(\d+)$/);
        if (!m) return [id];
        const out: string[] = [];
        for (let n = parseInt(m[2], 10); n <= parseInt(m[3], 10); n++) out.push(m[1] + String(n).padStart(m[2].length, '0'));
        return out;
    });

// The rule before this change, as App.tsx and TextWithVerses applied it.
function oldTooltip(n: string): string {
    const merged = Array.from(new Set(EVIDENCE.flatMap(ev => ev.footnotes || [])));
    return merged.find(f => f.startsWith(`[${n}]`)) || 'Footnote content not found.';
}

function tooltip(defs: string[], n: string): string {
    return defs.find(f => f.startsWith(`[${n}]`)) || 'Footnote content not found.';
}

function eq(a: unknown, b: unknown, what: string): void {
    if (JSON.stringify(a) !== JSON.stringify(b)) {
        throw new Error(what + ': got ' + JSON.stringify(a) + ', expected ' + JSON.stringify(b));
    }
}

function code(path: string): string {
    return readFileSync(path, 'utf8')
        .replace(/\/\*[\s\S]*?\*\//g, '')
        .replace(/^\s*\/\/.*$/gm, '');
}

function test_the_fixture_shows_the_old_fault(): void {
    eq(oldTooltip('4'), NOTE_A, 'old rule, quote from the second passage');
}

function test_a_quote_cited_to_the_second_passage_gets_its_note(): void {
    const parts = 'He says "a thing[^4]." [GENESIS_1_2_S01]'.split(SPLIT);
    eq(tooltip(footnotesForProse(citedAfter(parts, 0, toIds), EVIDENCE), '4'), NOTE_B, 'cited to B');
}

function test_a_quote_cited_to_the_first_passage_gets_its_note(): void {
    const parts = 'He says "a thing[^4]." [GENESIS_1_1_S01]'.split(SPLIT);
    eq(tooltip(footnotesForProse(citedAfter(parts, 0, toIds), EVIDENCE), '4'), NOTE_A, 'cited to A');
}

function test_uncited_prose_shows_no_note_rather_than_a_wrong_one(): void {
    const defs = footnotesForProse([], EVIDENCE);
    eq(tooltip(defs, '4'), 'Footnote content not found.', 'ambiguous note 4');
    eq(tooltip(defs, '7'), NOTE_7, 'unambiguous note 7');
}

function test_two_citations_and_a_range_after_one_quote(): void {
    const parts = '"x[^4]" [GENESIS_1_1_S01] [GENESIS_1_2_S01-S02] then more.'.split(SPLIT);
    eq(citedAfter(parts, 0, toIds), ['GENESIS_1_1_S01', 'GENESIS_1_2_S01', 'GENESIS_1_2_S02'], 'ids');
}

function test_prose_between_stops_the_lookahead(): void {
    const parts = 'first[^4] and then second [GENESIS_1_2_S01]'.split(SPLIT);
    // "first ... second" is one part here; split it the way two quotes would be.
    const two = ['first[^4]', ' and ', 'second', '[GENESIS_1_2_S01]', ''];
    eq(citedAfter(two, 0, toIds), [], 'prose before the citation');
    eq(citedAfter(parts, 0, toIds), ['GENESIS_1_2_S01'], 'one part, one citation');
}

function test_footnote_number_reads_the_leading_mark_only(): void {
    eq([footnoteNumber('[12] x'), footnoteNumber('x [4]'), footnoteNumber('[^4] x')], ['12', null, null], 'numbers');
}

function test_app_passes_per_part_footnotes_and_merges_none(): void {
    const app = code(join(SRC, 'App.tsx'));
    const i = app.indexOf('const citationIds');
    const j = app.indexOf('<TextWithVerses text={stripSentenceIds(part)}');
    if (i < 0 || j < 0) throw new Error('the answer block was not found in App.tsx');
    const block = app.slice(i, j + 300);
    if (block.indexOf('footnotesForProse(citedAfter(parts, partIdx, citationIds)') < 0) {
        throw new Error('the answer prose is not given per-part footnotes');
    }
    if (/flatMap\(\s*ev\s*=>\s*ev\.footnotes/.test(app)) {
        throw new Error('App.tsx still merges every passage\'s footnotes');
    }
}

const TESTS: Array<() => void> = [
    test_the_fixture_shows_the_old_fault,
    test_a_quote_cited_to_the_second_passage_gets_its_note,
    test_a_quote_cited_to_the_first_passage_gets_its_note,
    test_uncited_prose_shows_no_note_rather_than_a_wrong_one,
    test_two_citations_and_a_range_after_one_quote,
    test_prose_between_stops_the_lookahead,
    test_footnote_number_reads_the_leading_mark_only,
    test_app_passes_per_part_footnotes_and_merges_none,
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
