// What a visitor sees: they send a message from "Write to us" and the server refuses it.  While the message
// was sending, Send was disabled, so the browser took focus off it and put it on the page body.  The form shows
// its red line, but nothing points the visitor at what to do.  After a refused address, focus must be on the
// email field; after "did not reach us", on Send so they can try again.  A reply that lands after the form was
// closed or reopened must move no focus.  The test holds each /api/feedback reply until it lets it go.
// Cases (at DESKTOP and PHONE): R1 failed (503) -> focus on Send; R2 bad email (400 invalid_reply_email) -> focus
// on the email field; R3 closed while sending, then 503 (control: no form, focus not in a removed node);
// R4 reopened while sending, then 503 (control: focus does not move to the new form's Send or email);
// R5 received (control: the form closes).
//   npm run build && node --test --test-concurrency=1 test/browser/report-refused-focus.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS } from './harness.mjs';

const FORM = '.fixed.inset-0';
const WORDS = 'The scan does not load';

// A feedback endpoint whose replies the test releases by hand.
const held = () => {
    const gates = [];
    const handler = () => new Promise(r => gates.push(r));
    const release = (i, status, body) => gates[i]([status, body]);
    return { handler, release, count: () => gates.length };
};

const formOpen = (s) => s.ev(`!!document.querySelector(${JSON.stringify(FORM)})`);
const where = (s) => s.ev(`(()=>{const a=document.activeElement;const f=document.querySelector(${JSON.stringify(FORM)});
    const send=f?[...f.querySelectorAll('button[type=submit]')][0]:null;
    return {tag:a?a.tagName:null,id:a?a.id:null,type:a?a.getAttribute('type'):null,text:a?(a.textContent||'').trim().slice(0,30):null,
        connected:!!a&&a.isConnected,inForm:!!(f&&a&&f.contains(a)),isSend:!!(send&&a===send),sendDisabled:send?send.disabled:null,
        isEmail:!!(a&&a.id==='report-reply-email'),formOpen:!!f}})()`);
const waitFor = async (s, expr, what) => {
    for (let k = 0; k < 100; k++) { if (await s.ev(expr)) return; await s.sleep(100); }
    throw new Error('did not appear: ' + what);
};
const alertShows = (s, text) => waitFor(s, `[...document.querySelectorAll('${FORM} [role=alert]')].some(e=>e.textContent.includes(${JSON.stringify(text)}))`, text);

const openForm = async (s) => s.press(await s.centreOf('footer button', 'Write to us'));
const typeWords = async (s) => { await s.press(await s.centreOf(`${FORM} textarea`)); await s.type(WORDS); };
const typeEmail = async (s, addr) => { await s.press(await s.centreOf(`${FORM} #report-reply-email`)); await s.type(addr); };
// The visitor scrolls Send into sight before pressing it.  On a 390x844 phone, once the red line shows, the form's
// own scroll box (a short-screen fix) is taller than the screen and Send's centre is below its bottom edge, so a
// press at that point would land on the backdrop.  scrollIntoView stands in for the visitor's scroll.
const sendIt = async (s) => {
    await s.ev(`document.querySelector(${JSON.stringify(FORM + ' button[type=submit]')}).scrollIntoView({block:'nearest'})`);
    return s.press(await s.centreOf(`${FORM} button[type=submit]`));
};
const closeIt = async (s) => s.press(await s.centreOf(`${FORM} button[aria-label=Close]`));

for (const [name, size] of [['DESKTOP', DESKTOP], ['PHONE', PHONE]]) {
    const open = async (h) => openSite({ size, api: { ...BOOKS, '/api/feedback': h.handler } });

    test(`R1 ${name} a failed send puts focus back on Send`, async () => {
        const h = held();
        const s = await open(h);
        try {
            await openForm(s); await typeWords(s); await sendIt(s);
            assert.equal(h.count(), 1, 'the message was not sent');
            h.release(0, 503, { error: 'down' });
            await alertShows(s, 'Your message did not reach us');
            await s.sleep(300);
            const w = await where(s);
            assert.ok(w.isSend && w.inForm && w.sendDisabled === false, 'focus is not on the enabled Send button: ' + JSON.stringify(w));
        } finally { await s.close(); }
    });

    test(`R2 ${name} a refused email puts focus on the email field`, async () => {
        const h = held();
        const s = await open(h);
        try {
            await openForm(s); await typeWords(s); await typeEmail(s, 'x@y') /* passes the browser's own email check; the canned server refuses it */; await sendIt(s);
            assert.equal(h.count(), 1, 'the message was not sent');
            h.release(0, 400, { error: 'invalid_reply_email' });
            await alertShows(s, "doesn't look right");
            await s.sleep(300);
            const w = await where(s);
            assert.ok(w.isEmail, 'focus is not on the email field: ' + JSON.stringify(w));
        } finally { await s.close(); }
    });

    test(`R3 ${name} a refusal after the form was closed moves no focus`, async () => {
        const h = held();
        const s = await open(h);
        try {
            await openForm(s); await typeWords(s); await sendIt(s);
            await closeIt(s);
            h.release(0, 503, { error: 'down' });
            await s.sleep(500);
            const w = await where(s);
            assert.equal(w.formOpen, false, 'a form is open');
            assert.equal(w.connected, true, 'focus is inside a removed node');
        } finally { await s.close(); }
    });

    test(`R4 ${name} a refusal after the form was reopened does not move focus into it`, async () => {
        const h = held();
        const s = await open(h);
        try {
            await openForm(s); await typeWords(s); await sendIt(s);
            await closeIt(s);
            await openForm(s);
            const before = await where(s);
            h.release(0, 503, { error: 'down' });
            await s.sleep(500);
            const w = await where(s);
            console.log(`R4 ${name} focus after: ${JSON.stringify(w)} (before the reply: ${JSON.stringify(before)})`);
            assert.equal(w.formOpen, true, 'the reopened form is gone');
            assert.ok(!w.isSend && !w.isEmail, 'focus moved to the new form: ' + JSON.stringify(w));
        } finally { await s.close(); }
    });

    test(`R5 ${name} a received message closes the form`, async () => {
        const h = held();
        const s = await open(h);
        try {
            await openForm(s); await typeWords(s); await sendIt(s);
            h.release(0, 202, { status: 'received' });
            await waitFor(s, `!document.querySelector(${JSON.stringify(FORM)})`, 'the form closing');
            assert.equal(await formOpen(s), false);
        } finally { await s.close(); }
    });

    test(`R6 ${name} a second failed send in a row puts focus back on Send again`, async () => {
        const h = held();
        const s = await open(h);
        try {
            await openForm(s); await typeWords(s);
            for (let n = 0; n < 2; n++) {
                await sendIt(s);
                assert.equal(h.count(), n + 1, 'send ' + (n + 1) + ' was not sent');
                h.release(n, 503, { error: 'down' });
                await alertShows(s, 'Your message did not reach us');
                await s.sleep(300);
                const w = await where(s);
                assert.ok(w.isSend && w.inForm && w.sendDisabled === false, `refusal ${n + 1}: focus is not on the enabled Send button: ` + JSON.stringify(w));
            }
        } finally { await s.close(); }
    });

    test(`R7 ${name} a second refused email in a row puts focus on the email field again`, async () => {
        const h = held();
        const s = await open(h);
        try {
            await openForm(s); await typeWords(s); await typeEmail(s, 'x@y');
            for (let n = 0; n < 2; n++) {
                await sendIt(s);
                assert.equal(h.count(), n + 1, 'send ' + (n + 1) + ' was not sent');
                h.release(n, 400, { error: 'invalid_reply_email' });
                await alertShows(s, "doesn't look right");
                await s.sleep(300);
                const w = await where(s);
                assert.ok(w.isEmail, `refusal ${n + 1}: focus is not on the email field: ` + JSON.stringify(w));
            }
        } finally { await s.close(); }
    });
}
