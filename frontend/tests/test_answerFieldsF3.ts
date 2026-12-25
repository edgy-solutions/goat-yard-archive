// Born-test for register fault F3: the page reads the three SearchResponse fields the backend sets for a
// failed answer, an unserved reference, and a range with verses Gill does not comment on.
//
// Run it:
//
//   unshare -rn node --experimental-strip-types frontend/tests/test_answerFieldsF3.ts
//
// Same shape as test_answerFootnotes.ts (no node_modules, no test runner, executed but not typechecked):
// named test_* functions, a count derived from this file's own source and pinned, one try/catch per test,
// a non-zero exit when anything fails.
//
// THE BADGE RULE is copied below as it stands in App.tsx; the copy is checked against App.tsx's source
// only for the first condition's text. The OLD copy (PR #30's rule) gives "Unverified" for an answer that
// failed but came with passages, so the suite shows that the fixture can see the fault.
//
// WHAT THIS SUITE DOES NOT ESTABLISH
//
//   - Anything about the DOM. App.tsx is read as source (comment-stripped), not rendered.
//   - That the badge chain in App.tsx behaves like the copy beyond its first condition's text.

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import { rangeGapNote } from '../src/visibleText.ts';

const EXPECTED_TEST_COUNT = 8;

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, '..', 'src');

const FIRST_CONDITION = '{response.answer_unavailable || response.unsupported_query || (response.evidence?.length ?? 0) === 0 ? (';
// PR #30's first condition, which this change replaces.
const OLD_FIRST_CONDITION = '{(response.evidence?.length ?? 0) === 0 ? (';

// The badge chain in App.tsx, piece by piece, in the order the copy `badge` below tests it. Each piece must be found
// after the one before it, so a branch of App.tsx that drifts from the copy fails here.
const BADGE_CHAIN = [
    FIRST_CONDITION,
    'No Passage Quoted',
    ') : response.verified ? (',
    'Verified Source',
    ') : response.refused && (response.partial_match_sids?.length ?? 0) > 0 ? (',
    'Partial Coverage',
    ') : (',
    'Unverified',
    ')}',
];

interface R {
    answer_unavailable?: boolean;
    unsupported_query?: string | null;
    evidence?: unknown[];
    verified: boolean;
    refused?: boolean;
    partial_match_sids?: string[];
}

// The badge rule as App.tsx has it after this change.
function badge(r: R): string {
    if (r.answer_unavailable || r.unsupported_query || (r.evidence?.length ?? 0) === 0) return 'No Passage Quoted';
    if (r.verified) return 'Verified Source';
    if (r.refused && (r.partial_match_sids?.length ?? 0) > 0) return 'Partial Coverage';
    return 'Unverified';
}

// The rule before this change (PR #30's head): only an empty evidence list gave "No Passage Quoted".
function oldBadge(r: R): string {
    if ((r.evidence?.length ?? 0) === 0) return 'No Passage Quoted';
    if (r.verified) return 'Verified Source';
    if (r.refused && (r.partial_match_sids?.length ?? 0) > 0) return 'Partial Coverage';
    return 'Unverified';
}

const EV = [{ sentence_id: 'GENESIS_1_1_S01' }];
const F_UNAVAILABLE: R = { answer_unavailable: true, evidence: EV, verified: false };
const F_UNSUPPORTED: R = { unsupported_query: 'Obadiah 1:1', evidence: [], verified: false };
const F_VERIFIED: R = { evidence: EV, verified: true };
const F_PARTIAL: R = { evidence: EV, verified: false, refused: true, partial_match_sids: ['GENESIS_1_1_S01'] };
const F_UNVERIFIED: R = { evidence: EV, verified: false };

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

function count(hay: string, needle: string): number {
    return hay.split(needle).length - 1;
}

function test_range_gap_note_is_null_for_nothing(): void {
    eq(rangeGapNote(undefined), null, 'undefined');
    eq(rangeGapNote(null), null, 'null');
    eq(rangeGapNote([]), null, 'empty list');
    eq(rangeGapNote(['', ' ']), null, 'blank entries');
}

function test_range_gap_note_wording(): void {
    eq(rangeGapNote(['Genesis 1:3']), "No commentary on Genesis 1:3 was found in the volumes on this site.", 'one ref');
    eq(rangeGapNote(['Genesis 1:3', 'Genesis 1:5']), "No commentary on Genesis 1:3, Genesis 1:5 was found in the volumes on this site.", 'two refs');
    eq(rangeGapNote(['  Genesis 1:3 ', '', ' Genesis 1:5']), "No commentary on Genesis 1:3, Genesis 1:5 was found in the volumes on this site.", 'trimmed');
}

function test_app_badge_first_condition_is_exact_once_and_first(): void {
    const app = code(join(SRC, 'App.tsx'));
    eq(count(app, FIRST_CONDITION), 1, 'occurrences of the first condition');
    const i = app.indexOf(FIRST_CONDITION);
    const j = app.indexOf('No Passage Quoted');
    if (j < 0) throw new Error('"No Passage Quoted" not found in App.tsx');
    if (!(i < j)) throw new Error('the first condition does not come before "No Passage Quoted"');
    eq(count(app, 'No Passage Quoted'), 1, 'occurrences of "No Passage Quoted"');
}

function test_app_interface_has_the_three_fields(): void {
    const app = code(join(SRC, 'App.tsx'));
    const i = app.indexOf('interface SearchResponse');
    if (i < 0) throw new Error('interface SearchResponse not found');
    const body = app.slice(i, app.indexOf('\n}', i));
    for (const f of ['answer_unavailable?: boolean;', 'unsupported_query?: string | null;', 'range_verses_without_commentary?: string[];']) {
        if (body.indexOf(f) < 0) throw new Error('the interface lacks ' + f);
    }
}

function test_app_note_reads_the_field_through_rangeGapNote_when_evidence_came_back(): void {
    const app = code(join(SRC, 'App.tsx'));
    if (app.indexOf('.range_verses_without_commentary') < 0) throw new Error('App.tsx never reads .range_verses_without_commentary');
    if (!/import \{[^}]*\brangeGapNote\b[^}]*\} from '\.\/visibleText\.ts'/.test(app)) throw new Error('rangeGapNote is not imported');
    if (!/\(response\.evidence\?\.length \?\? 0\) > 0 && rangeGapNote\(response\.range_verses_without_commentary\) !== null/.test(app)) {
        throw new Error('the note is not guarded by the evidence length and a non-null rangeGapNote');
    }
}

function test_app_badge_chain_is_the_copy_in_order(): void {
    const app = code(join(SRC, 'App.tsx'));
    let at = app.indexOf(FIRST_CONDITION);
    if (at < 0) throw new Error('the first condition is not in App.tsx');
    for (let k = 1; k < BADGE_CHAIN.length; k++) {
        const next = app.indexOf(BADGE_CHAIN[k], at + BADGE_CHAIN[k - 1].length);
        if (next < 0) throw new Error('badge piece ' + k + ' not found after piece ' + (k - 1) + ': ' + BADGE_CHAIN[k]);
        // Nothing but markup between two pieces: no other condition (a "?" followed by "(") may sit between them.
        const gap = app.slice(at + BADGE_CHAIN[k - 1].length, next);
        if (/\?\s*\(\s*$|\)\s*:\s*[A-Za-z(]/.test(gap)) throw new Error('another branch sits between badge pieces ' + (k - 1) + ' and ' + k);
        at = next;
    }
}

function test_badge_rule_over_five_fixtures(): void {
    eq(badge(F_UNAVAILABLE), 'No Passage Quoted', 'answer_unavailable with evidence');
    eq(badge(F_UNSUPPORTED), 'No Passage Quoted', 'unsupported_query, no evidence');
    eq(badge(F_VERIFIED), 'Verified Source', 'verified');
    eq(badge(F_PARTIAL), 'Partial Coverage', 'refused with partial matches');
    eq(badge(F_UNVERIFIED), 'Unverified', 'unverified');
}

function test_the_fixture_shows_the_old_fault(): void {
    eq(oldBadge(F_UNAVAILABLE), 'Unverified', 'old rule, failed answer with passages');
    eq(oldBadge(F_VERIFIED), 'Verified Source', 'old rule agrees where nothing changed');
    eq(count(code(join(SRC, 'App.tsx')), OLD_FIRST_CONDITION), 0, "App.tsx no longer has #30's first condition");
}

const TESTS: Array<() => void> = [
    test_range_gap_note_is_null_for_nothing,
    test_range_gap_note_wording,
    test_app_badge_first_condition_is_exact_once_and_first,
    test_app_interface_has_the_three_fields,
    test_app_note_reads_the_field_through_rangeGapNote_when_evidence_came_back,
    test_app_badge_chain_is_the_copy_in_order,
    test_badge_rule_over_five_fixtures,
    test_the_fixture_shows_the_old_fault,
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
