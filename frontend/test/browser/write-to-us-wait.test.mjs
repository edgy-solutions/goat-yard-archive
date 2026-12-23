// What a visitor sees: they write a message in "Write to us" and press Send.  If the server never answers, the
// button says "Sending…" for good: nothing tells them the message did not go, and they cannot send it again.
// The canned /api/feedback below never answers.  The form must give up within a bounded time (App.tsx
// FEEDBACK_TIMEOUT_MS, 15 s), say the message did not reach us, and let them press Send again.
//   npm run build && node --test --test-concurrency=1 test/browser/write-to-us-wait.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS } from './harness.mjs';

const LIMIT_MS = 15_000;  // App.tsx FEEDBACK_TIMEOUT_MS
const FORM = '.fixed.inset-0';

test('a message whose server never answers ends in "did not reach us", not "Sending…" for good', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/feedback': () => new Promise(() => {}) } });
    const state = () => s.ev(`(()=>{const f=document.querySelector(${JSON.stringify(FORM)});if(!f)return null;
        const b=[...f.querySelectorAll('button[type=submit]')][0];
        return {button:b?b.textContent.trim():null,disabled:b?b.disabled:null,failed:f.textContent.includes('did not reach us')}})()`);
    try {
        await s.press(await s.centreOf('footer button', 'Write to us'));
        await s.press(await s.centreOf(`${FORM} textarea`));
        await s.type('The scan does not load');
        await s.press(await s.centreOf(`${FORM} button`, 'Send'));
        const started = Date.now();
        assert.deepEqual(await state(), { button: 'Sending…', disabled: true, failed: false }, 'the form is not sending');
        assert.equal(s.apiCalls.filter(c => c.path === '/api/feedback').length, 1, 'the message was not sent');
        let st = await state();
        while (Date.now() - started < LIMIT_MS + 5000 && !(st && st.failed)) { await s.sleep(250); st = await state(); }
        assert.deepEqual(st, { button: 'Send', disabled: false, failed: true },
            `${Math.round((Date.now() - started) / 1000)} s after Send the form still shows ${JSON.stringify(st)}`);
    } finally {
        await s.close();
    }
});
