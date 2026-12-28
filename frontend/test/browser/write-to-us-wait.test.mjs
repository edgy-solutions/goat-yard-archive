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
        // Not too soon either: a slow server still gets its full time.
        const waited = Date.now() - started;
        assert.ok(waited >= LIMIT_MS - 2000, `the form gave up after only ${Math.round(waited / 1000)} s`);
    } finally {
        await s.close();
    }
});

// The control: a server that answers slowly but well, inside the limit, still closes the form as received.
test('a message the server takes 8 s to receive still closes the form, with no "did not reach us"', async () => {
    const slow = () => new Promise(r => setTimeout(() => r([202, { status: 'received' }]), 8000));
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/feedback': slow } });
    const open = () => s.ev(`(()=>{const f=document.querySelector(${JSON.stringify(FORM)});return f?{failed:f.textContent.includes('did not reach us')}:null})()`);
    try {
        await s.press(await s.centreOf('footer button', 'Write to us'));
        await s.press(await s.centreOf(`${FORM} textarea`));
        await s.type('The scan does not load');
        await s.press(await s.centreOf(`${FORM} button`, 'Send'));
        const started = Date.now();
        let st = await open();
        while (Date.now() - started < 12_000 && st && !st.failed) { await s.sleep(250); st = await open(); }
        assert.equal(st, null, `${Math.round((Date.now() - started) / 1000)} s after Send the form shows ${JSON.stringify(st)}`);
        assert.ok(Date.now() - started >= 7000, 'the form closed before the server answered');
    } finally {
        await s.close();
    }
});
