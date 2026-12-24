// Born-test for F23: the page's expansion of range citations such as
// [MATTHEW_24_45_S02-S04] must match the backend rule (backend/bot.py
// expand_cite_labels) and must be bounded.
//
// Run it:
//
//   node --experimental-strip-types frontend/tests/test_citationRange.ts
//
// Same shape as test_viewerFocus.ts: named test_* functions, a count derived
// from this file's own source and pinned, one try/catch per test, and a
// non-zero exit when anything fails. No framework, no node_modules.

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { MAX_CITE_RANGE, expandSentenceIdRange } from '../src/citationRange.ts';

const EXPECTED_TEST_COUNT = 17;

const APP_SRC = readFileSync(fileURLToPath(new URL('../src/App.tsx', import.meta.url)), 'utf8');

function eq(actual: unknown, expected: unknown, what: string): void {
    const a = JSON.stringify(actual);
    const e = JSON.stringify(expected);
    if (a !== e) throw new Error(what + ': got ' + a + ', expected ' + e);
}

function test_two_digit_range_expands(): void {
    eq(expandSentenceIdRange('X_S01-S03'), ['X_S01', 'X_S02', 'X_S03'], 'X_S01-S03');
}

function test_one_digit_range_pads_to_two(): void {
    eq(expandSentenceIdRange('X_S1-S3'), ['X_S01', 'X_S02', 'X_S03'], 'X_S1-S3');
}

function test_range_crossing_into_two_digits(): void {
    eq(expandSentenceIdRange('X_S9-S11'), ['X_S09', 'X_S10', 'X_S11'], 'X_S9-S11');
}

function test_end_without_s_is_accepted(): void {
    eq(expandSentenceIdRange('X_S01-03'), ['X_S01', 'X_S02', 'X_S03'], 'X_S01-03');
}

function test_three_digit_range_keeps_its_width(): void {
    eq(expandSentenceIdRange('X_S100-S102'), ['X_S100', 'X_S101', 'X_S102'], 'X_S100-S102');
}

function test_a_single_label_is_unchanged(): void {
    eq(expandSentenceIdRange('X_S01'), ['X_S01'], 'X_S01');
}

function test_a_reversed_range_is_unchanged(): void {
    eq(expandSentenceIdRange('X_S03-S01'), ['X_S03-S01'], 'X_S03-S01');
}

function test_a_range_of_exactly_the_cap_expands(): void {
    const out = expandSentenceIdRange('X_S01-S50');
    eq(out.length, 50, 'length');
    eq(out[0], 'X_S01', 'first');
    eq(out[49], 'X_S50', 'last');
}

function test_a_range_one_over_the_cap_is_unchanged(): void {
    eq(expandSentenceIdRange('X_S01-S51'), ['X_S01-S51'], 'X_S01-S51');
}

function test_a_huge_range_is_refused_fast(): void {
    const t0 = Date.now();
    eq(expandSentenceIdRange('X_S01-S999999999'), ['X_S01-S999999999'], 'huge');
    if (Date.now() - t0 >= 1000) throw new Error('took ' + (Date.now() - t0) + ' ms');
}

function test_a_ten_digit_end_is_unchanged(): void {
    eq(expandSentenceIdRange('X_S01-S1234567890'), ['X_S01-S1234567890'], '10 digits');
}

// The cap alone refuses the two cases above. These are inside the cap, or test the
// digit limit where the cap would not be reached first, so each needs \d{1,9}.
function test_ten_digit_numbers_within_the_cap_are_unchanged(): void {
    eq(expandSentenceIdRange('X_S1234567890-S1234567891'), ['X_S1234567890-S1234567891'], '10-digit pair');
    eq(expandSentenceIdRange('X_S1-S12345678901234567890'), ['X_S1-S12345678901234567890'], '20-digit end');
}

// bot.py's prefix class is [A-Za-z0-9_]+; the page's bracket class also admits a
// space and a hyphen, which no stored label holds.
function test_a_prefix_with_a_space_or_hyphen_is_unchanged(): void {
    eq(expandSentenceIdRange('A B_S01-S03'), ['A B_S01-S03'], 'space');
    eq(expandSentenceIdRange('A-B_S01-S03'), ['A-B_S01-S03'], 'hyphen');
}

function test_a_mixed_case_chapter_end_range_expands(): void {
    eq(expandSentenceIdRange('NUMBERS_10_End_S01-S02'), ['NUMBERS_10_End_S01', 'NUMBERS_10_End_S02'], 'End');
}

function test_the_cap_is_fifty(): void {
    eq(MAX_CITE_RANGE, 50, 'MAX_CITE_RANGE');
}

function test_app_imports_the_function_and_does_not_define_it(): void {
    if (/function\s+expandSentenceIdRange/.test(APP_SRC)) {
        throw new Error('App.tsx still defines expandSentenceIdRange');
    }
    const imports = APP_SRC.match(
        /^import \{ expandSentenceIdRange \} from '\.\/citationRange';$/gm,
    ) || [];
    eq(imports.length, 1, 'import lines');
    const anyImportFrom = APP_SRC.match(/from '\.\/citationRange'/g) || [];
    eq(anyImportFrom.length, 1, 'imports from ./citationRange');
}

function test_every_use_in_app_is_a_wired_flatmap(): void {
    const all = APP_SRC.match(/expandSentenceIdRange/g) || [];
    const wired = APP_SRC.match(/\.flatMap\(expandSentenceIdRange\)/g) || [];
    // total = 1 (the import) + the wired callers; anything else is a stray use
    eq(all.length, 1 + wired.length, 'uses of the name other than the import and flatMap');
    // At least one, not a pinned number: this base has 2 callers and a later PR adds a
    // third. So a caller that stops using the name altogether is NOT caught here.
    if (wired.length < 1) throw new Error('no caller uses expandSentenceIdRange');
}

const TESTS: Array<() => void> = [
    test_two_digit_range_expands,
    test_one_digit_range_pads_to_two,
    test_range_crossing_into_two_digits,
    test_end_without_s_is_accepted,
    test_three_digit_range_keeps_its_width,
    test_a_single_label_is_unchanged,
    test_a_reversed_range_is_unchanged,
    test_a_range_of_exactly_the_cap_expands,
    test_a_range_one_over_the_cap_is_unchanged,
    test_a_huge_range_is_refused_fast,
    test_a_ten_digit_end_is_unchanged,
    test_ten_digit_numbers_within_the_cap_are_unchanged,
    test_a_prefix_with_a_space_or_hyphen_is_unchanged,
    test_a_mixed_case_chapter_end_range_expands,
    test_the_cap_is_fifty,
    test_app_imports_the_function_and_does_not_define_it,
    test_every_use_in_app_is_a_wired_flatmap,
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
    }
}
console.log(`${TESTS.length - failed}/${TESTS.length} passed`);
if (failed > 0) throw new Error(failed + ' test(s) failed');
