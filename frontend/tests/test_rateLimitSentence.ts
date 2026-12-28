// Born-test for F8: the page shows the signed-in 429 sentence only when the server says the limit was
// the signed-in one.
//
//   node --experimental-strip-types frontend/tests/test_rateLimitSentence.ts
//
// Same shape as test_viewerFocus.ts: no framework, named test_* functions, a pinned count, one
// try/catch per test, non-zero exit on failure. It lives in frontend/tests/ (not src/) because it
// imports node:fs and the frontend has no @types/node.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
    rateLimitSentence, RATE_LIMIT_SENTENCE_SIGNED_IN, SEARCH_ERROR_SENTENCE,
} from '../src/visibleText.ts';

const SOURCE = readFileSync(fileURLToPath(import.meta.url), 'utf8');
const APP = readFileSync(fileURLToPath(new URL('../src/App.tsx', import.meta.url)), 'utf8');
const EXPECTED_TEST_COUNT = 5; // unchanged: the chain test replaced the substring test

function check(cond: boolean, msg: string): void {
    if (!cond) throw new Error(msg);
}

function test_signed_in_gets_the_signed_in_sentence(): void {
    check(rateLimitSentence('signed_in') === RATE_LIMIT_SENTENCE_SIGNED_IN, 'signed_in did not give the signed-in sentence');
    check(RATE_LIMIT_SENTENCE_SIGNED_IN !== SEARCH_ERROR_SENTENCE.rate_limit, 'the two sentences are the same');
}

function test_anything_else_gets_the_anonymous_sentence(): void {
    const others: unknown[] = [undefined, null, 'anonymous', 'SIGNED_IN', 1, '', 'signed_in ', {}, true];
    for (const o of others) {
        check(rateLimitSentence(o) === SEARCH_ERROR_SENTENCE.rate_limit, 'not anonymous for ' + JSON.stringify(o));
    }
}

function test_signed_in_sentence_has_no_number_and_no_sign_in_ask(): void {
    const s = RATE_LIMIT_SENTENCE_SIGNED_IN;
    check(!/\d/.test(s) && !/\bten\b/i.test(s) && !/sign/i.test(s), 'signed-in sentence: ' + s);
}

// The chain, read from App.tsx's own names: useState line -> [state, setter]; the body's `.limit` is read into a
// variable; the 429 branch passes THAT variable to the setter; the banner renders rateLimitSentence(state).
function test_app_chain_body_limit_to_state_to_banner(): void {
    const st = APP.match(/const \[(\w+), (set\w+)\] = useState<unknown>\(null\);/);
    check(st !== null, 'App.tsx: no `const [x, setX] = useState<unknown>(null);` line for the limit state');
    const [, state, setter] = st as RegExpMatchArray;
    const rd = APP.match(/(\w+) = errorJson\?\.limit;/);
    check(rd !== null, 'App.tsx does not read errorJson?.limit');
    const word = (rd as RegExpMatchArray)[1];
    const at = APP.indexOf('res.status === 429');
    check(at >= 0, 'App.tsx: no 429 branch');
    const branch = APP.slice(at, APP.indexOf('throw', at));
    check(branch.includes(`${setter}(${word});`), `the 429 branch does not call ${setter}(${word});`);
    check(new RegExp(`\\{rateLimitSentence\\(${state}\\)\\}`).test(APP), `the banner does not render {rateLimitSentence(${state})}`);
    check(APP.indexOf(`${setter}(null);`) >= 0 && APP.indexOf(`${setter}(null);`) < at, `${setter}(null) reset is missing before the search`);
}

function test_app_no_longer_renders_the_anonymous_sentence_directly(): void {
    check(!/\{\s*SEARCH_ERROR_SENTENCE\.rate_limit\s*\}/.test(APP), 'App.tsx still renders SEARCH_ERROR_SENTENCE.rate_limit');
    check(!/SEARCH_ERROR_SENTENCE\[\s*'rate_limit'\s*\]/.test(APP), "App.tsx indexes SEARCH_ERROR_SENTENCE['rate_limit']");
}

const TESTS: Array<() => void> = [
    test_signed_in_gets_the_signed_in_sentence,
    test_anything_else_gets_the_anonymous_sentence,
    test_signed_in_sentence_has_no_number_and_no_sign_in_ask,
    test_app_chain_body_limit_to_state_to_banner,
    test_app_no_longer_renders_the_anonymous_sentence_directly,
];

const declared = (SOURCE.match(/^function (test_\w+)/gm) || []).map(s => s.slice(9));
const registered = TESTS.map(t => t.name);
if (declared.length !== EXPECTED_TEST_COUNT || registered.length !== EXPECTED_TEST_COUNT
    || declared.some(n => registered.indexOf(n) === -1)) {
    throw new Error('the test list and the test functions disagree');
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
