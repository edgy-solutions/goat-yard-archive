// What a visitor sees: they open "Write to us" before asking anything, choose "A question, or just to say hello"
// (or "Other"), leave the message empty and press Send.  The form says "Your message did not reach us. Please try
// again in a moment."  Trying again can never work: the server refuses an empty message for those two choices
// when there is no search or answer to point at (worker/feedback.js NEEDS_WORDS), and the form showed every
// refusal as a failed delivery.  The form now asks for a few words and sends nothing until there are some.
// The canned /api/feedback below answers as the server's rule does.
//   npm run build && node --test --test-concurrency=1 test/browser/write-to-us-empty.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const NEEDS_WORDS = ['question_or_hello', 'other'];
const feedback = (text) => {
    const b = JSON.parse(text);
    if ((b.comment ?? '').trim() === '' && NEEDS_WORDS.includes(b.issue_type) && !b.query && !b.trace_id) return [400, { error: 'invalid' }];
    return [202, { status: 'received' }];
};
const api = { ...BOOKS, '/api/feedback': feedback, '/api/search': () => [200, cannedAnswer(2)] };
const FORM = '.fixed.inset-0';
const formText = (s) => s.ev(`(()=>{const f=document.querySelector(${JSON.stringify(FORM)});return f?f.textContent:null})()`);
const sent = (s) => s.apiCalls.filter(c => c.path === '/api/feedback').map(c => JSON.parse(c.body));

test('before a search, an empty "A question, or just to say hello" asks for words instead of saying it did not reach us', async () => {
    const s = await openSite({ size: DESKTOP, api });
    try {
        await s.press(await s.centreOf('footer button', 'Write to us'));
        await s.press(await s.centreOf(`${FORM} label`, 'A question, or just to say hello'));
        await s.press(await s.centreOf(`${FORM} button`, 'Send'));
        await s.sleep(800);
        const text = await formText(s);
        assert.ok(text, 'the form closed');
        assert.ok(!text.includes('did not reach us'), 'the form says the message did not reach us');
        assert.ok(text.includes('Please write a few words'), 'the form does not ask for words');
        assert.equal(sent(s).length, 0, 'an empty message was sent');
        // With words it goes, and the form closes.
        await s.press(await s.centreOf(`${FORM} textarea`));
        await s.type('Hello');
        await s.press(await s.centreOf(`${FORM} button`, 'Send'));
        for (let k = 0; k < 50 && (await formText(s)) !== null; k++) await s.sleep(100);
        assert.equal(await formText(s), null, 'the form did not close after a message with words was received');
        assert.deepEqual(sent(s).map(b => [b.issue_type, b.comment]), [['question_or_hello', 'Hello']]);
    } finally {
        await s.close();
    }
});

// The control: from an answer the server takes an empty "Other" (it has the search to point at), so the form
// must not demand words there.
test('from an answer, an empty "Other" is sent without asking for words', async () => {
    const s = await openSite({ size: DESKTOP, api });
    try {
        await askAndWait(s, 'dogs');
        await s.ev(`document.querySelector('button[title="Report an issue with this answer"]').scrollIntoView({block:'center'})`);
        await s.press(await s.centreOf('button[title="Report an issue with this answer"]'));
        await s.press(await s.centreOf(`${FORM} label`, 'Other'));
        await s.press(await s.centreOf(`${FORM} button`, 'Send'));
        for (let k = 0; k < 50 && (await formText(s)) !== null; k++) await s.sleep(100);
        assert.equal(await formText(s), null, 'the form did not close');
        assert.deepEqual(sent(s).map(b => [b.issue_type, b.comment, b.query]), [['other', '', 'dogs']]);
    } finally {
        await s.close();
    }
});
