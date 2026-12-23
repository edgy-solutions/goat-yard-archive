// What a visitor saw: a screen-reader visitor pressed Search and heard nothing: not that the search had started, not
// that the answer had arrived, not that it had failed.  The loading line, the three error banners and the answer
// appeared with no live region, role="status" or role="alert", so nothing was spoken.  Now one always-present,
// visually hidden polite status region says "Consulting the Expositor." and then "Answer ready.", and each error
// banner is role="alert" (the status region stays empty on errors so the banner is not read twice).
//   npm run build && node --test --test-concurrency=1 test/browser/search-live-region.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS, SEARCH_BOX, cannedAnswer } from './harness.mjs';

const REGION = '[role=status][aria-live=polite]';
const SENTENCE = { // the banner text per reply (see src/visibleText.ts SEARCH_ERROR_SENTENCE)
    429: 'exhausted your daily allowance',
    503: 'temporarily unavailable',
    400: 'That search did not go through. Please try again, or write to us if it keeps happening.',
};

const regionText = (s) => s.ev(`(()=>{const e=document.querySelector(${JSON.stringify(REGION)}); return e ? e.textContent : null})()`);
const until = async (s, expr, what, ms = 20000) => {
    for (let t = 0; t < ms; t += 100) { if (await s.ev(expr)) return; await s.sleep(100); }
    throw new Error(`timed out (${ms} ms) waiting for ${what}`);
};
const untilRegion = (s, re, what) => until(s, `(()=>{const e=document.querySelector(${JSON.stringify(REGION)}); return !!e && ${re}.test(e.textContent)})()`, what);
const ask = async (s, q) => {
    await s.press(await s.centreOf(SEARCH_BOX));
    await s.type(q);
    await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
};
const holdable = () => {
    let release; const held = new Promise((r) => { release = r; });
    return { held, release };
};

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    test(`${name}: on load one empty, visually hidden polite status region exists`, async () => {
        const s = await openSite({ size, api: { ...BOOKS } });
        await s.sleep(1000); // let the page's own start-up requests finish before the check and the close
        try {
            const r = await s.ev(`(()=>{const l=[...document.querySelectorAll(${JSON.stringify(REGION)})];
                const b=l[0]&&l[0].getBoundingClientRect();
                return {n:l.length, text:l[0]&&l[0].textContent, w:b&&b.width, h:b&&b.height}})()`);
            assert.equal(r.n, 1, 'exactly one status region');
            assert.equal(r.text, '');
            assert.ok(r.w <= 1 && r.h <= 1, `region is visually hidden, got ${r.w} x ${r.h}`);
        } finally { await s.close(); }
    });
}

test('desktop: the region says it is consulting while the reply is held, then that the answer is ready', async () => {
    const { held, release } = holdable();
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => held } });
    try {
        await s.ev('(window.__liveRegion = document.querySelector("[role=status][aria-live=polite]"), !!window.__liveRegion)');
        await ask(s, 'What is grace?');
        await untilRegion(s, '/Consulting the Expositor/', 'the loading announcement');
        release([200, cannedAnswer()]);
        await until(s, '!!document.querySelector(".answer-pane-responsive")', 'the answer');
        await untilRegion(s, '/^Answer ready\\.$/', 'the answer announcement');
        assert.equal(await s.ev('document.querySelector("[role=status][aria-live=polite]") === window.__liveRegion'), true, 'same element throughout');
    } finally { await s.close(); }
});

for (const status of [429, 503, 400]) {
    test(`desktop: a ${status} reply shows a role=alert banner and leaves the status region empty`, async () => {
        const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => [status, { detail: 'x' }] } });
        try {
            await ask(s, 'What is grace?');
            const want = JSON.stringify(SENTENCE[status]);
            await until(s, `[...document.querySelectorAll('[role=alert]')].some(e => e.textContent.includes(${want}))`, `the ${status} alert`);
            assert.equal((await regionText(s)) ?? '', '', 'the status region does not repeat the banner');
        } finally { await s.close(); }
    });
}

test('desktop: a second search goes back through consulting to answer ready', async () => {
    let calls = 0; const second = holdable();
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => (++calls === 1 ? [200, cannedAnswer()] : second.held) } });
    try {
        await ask(s, 'What is grace?');
        await untilRegion(s, '/^Answer ready\\.$/', 'the first answer announcement');
        await ask(s, ' And mercy?');
        await untilRegion(s, '/Consulting the Expositor/', 'the second loading announcement');
        second.release([200, cannedAnswer()]);
        await untilRegion(s, '/^Answer ready\\.$/', 'the second answer announcement');
        assert.equal(calls, 2);
    } finally { await s.close(); }
});
