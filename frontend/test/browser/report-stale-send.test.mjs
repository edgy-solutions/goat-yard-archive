// What a visitor sees: they send a message from "Write to us" and, while it is still waiting for the server,
// press Cancel.  They open "Write to us" again and keep adding to the text that is still in the box.  When the
// first send's reply comes back as received, the form emptied the box and closed itself, whichever opening was
// showing, so what they had just typed was lost.  A reply for an earlier opening must not touch a later one:
// it clears only text that is still exactly what was sent, and closes the form only if it is the same opening.
// The canned /api/feedback answers 4 s after the send.
// Cases: S1 received after the form was reopened and added to (the fault); S2 the same with a 500 reply (control:
// the failure message shows and the longer text stays); S3 received with no Cancel (control: closes, box empty
// on the next opening); S4 received while the form is closed (control: box empty on the next opening).
//   npm run build && node --test --test-concurrency=1 test/browser/report-stale-send.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS } from './harness.mjs';

const FORM = '.fixed.inset-0';
const FIRST = 'The scan does not load';
const MORE = ' and the page is blank';
const reply = (status, body) => () => new Promise(r => setTimeout(() => r([status, body]), 4000));
const OK = reply(202, { status: 'received' });
const FAIL = reply(500, { error: 'boom' });

const state = (s) => s.ev(`(()=>{const f=document.querySelector(${JSON.stringify(FORM)});if(!f)return null;
    const b=[...f.querySelectorAll('button[type=submit]')][0];const t=f.querySelector('textarea');
    return {text:t?t.value:null,button:b?b.textContent.trim():null,disabled:b?b.disabled:null,failed:f.textContent.includes('did not reach us')}})()`);
const sentCount = (s) => s.apiCalls.filter(c => c.path === '/api/feedback').length;

const openForm = async (s) => s.press(await s.centreOf('footer button', 'Write to us'));
const sendFirst = async (s) => {
    await openForm(s);
    await s.press(await s.centreOf(`${FORM} textarea`));
    await s.type(FIRST);
    await s.press(await s.centreOf(`${FORM} button`, 'Send'));
    return Date.now();
};
const cancel = async (s) => s.press(await s.centreOf(`${FORM} button`, 'Cancel'));
const waitUntil = async (s, started, ms) => { while (Date.now() - started < ms) await s.sleep(100); };
// Reopen, check the draft was kept, put the caret at the end and add to it.
const reopenAndAdd = async (s) => {
    await openForm(s);
    assert.equal((await state(s)).text, FIRST, 'the draft was not kept when the form was reopened');
    await s.press(await s.centreOf(`${FORM} textarea`));
    await s.ev(`(()=>{const t=document.querySelector(${JSON.stringify(FORM + ' textarea')});t.selectionStart=t.selectionEnd=t.value.length})()`);
    await s.type(MORE);
};

test('S1 a reply for an earlier opening does not empty or close the form opened after it', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/feedback': OK } });
    try {
        const started = await sendFirst(s);
        await cancel(s);
        await reopenAndAdd(s);
        await waitUntil(s, started, 6000);
        const st = await state(s);
        assert.ok(st, 'the form closed when the first reply came');
        assert.equal(st.text, FIRST + MORE, 'what the visitor typed was lost');
        assert.equal(sentCount(s), 1, 'the message was sent more than once');
        assert.equal(st.button, 'Send');
        assert.equal(st.disabled, false);
    } finally {
        await s.close();
    }
});

test('S2 a failed reply after the form was reopened shows its message and keeps the longer text', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/feedback': FAIL } });
    try {
        const started = await sendFirst(s);
        await cancel(s);
        await reopenAndAdd(s);
        await waitUntil(s, started, 6000);
        const st = await state(s);
        assert.ok(st, 'the form closed');
        assert.equal(st.failed, true, 'no "did not reach us"');
        assert.equal(st.text, FIRST + MORE);
        assert.equal(st.disabled, false);
    } finally {
        await s.close();
    }
});

test('S3 a received message with no Cancel closes the form and the next opening is empty', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/feedback': OK } });
    try {
        const started = await sendFirst(s);
        await waitUntil(s, started, 6000);
        assert.equal(await state(s), null, 'the form did not close');
        await openForm(s);
        assert.equal((await state(s)).text, '', 'the box was not emptied');
    } finally {
        await s.close();
    }
});

test('S4 a message received while the form is closed leaves an empty box at the next opening', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/feedback': OK } });
    try {
        const started = await sendFirst(s);
        await cancel(s);
        await waitUntil(s, started, 6000);
        await openForm(s);
        const st = await state(s);
        assert.ok(st, 'the form did not open');
        assert.equal(st.text, '', 'the box was not emptied');
    } finally {
        await s.close();
    }
});
