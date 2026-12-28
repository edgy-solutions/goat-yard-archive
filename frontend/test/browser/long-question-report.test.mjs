// What a visitor sees: they ask a long question (the search box takes any length), get an answer, then write to us
// about it.  The page sends the question along with their message, and the server refuses a report whose question
// is over 1,000 characters, so the visitor is told "Your message did not reach us" for a message they kept short,
// and it is lost.  Here /api/feedback is answered by the worker's own validate() (worker/feedback.js), so the test
// holds the page to the worker's real limit, not to a copy of it.
//   npx vite build --outDir <dist> && DIST=<dist> node --test --test-concurrency=1 test/browser/long-question-report.test.mjs
//   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS, SEARCH_BOX, cannedAnswer } from './harness.mjs';
import { validate, LIMITS } from '../../../worker/feedback.js';

const FORM = '.fixed.inset-0';

/** Ask `question`, write to us about the answer, and return what the server got and what the visitor saw. */
async function reportAfterAsking(question) {
    const got = [];
    const feedback = (body) => {
        const sent = JSON.parse(body);
        const r = validate(sent);
        got.push({ sent, r });
        return r.ok ? [202, { status: 'received' }] : [r.status, { error: r.error }];
    };
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(3)], '/api/feedback': feedback } });
    try {
        await s.press(await s.centreOf(SEARCH_BOX));
        await s.type(question);
        const typed = await s.ev(`document.querySelector(${JSON.stringify(SEARCH_BOX)}).value`);
        assert.equal(typed, question, 'the search box does not hold the whole question');
        await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
        for (let k = 0; k < 200 && !(await s.ev('!!document.querySelector(".answer-pane-responsive")')); k++) await s.sleep(100);
        assert.ok(await s.ev('!!document.querySelector(".answer-pane-responsive")'), 'no answer showed within 20 s');
        const searched = s.apiCalls.filter(c => c.path === '/api/search').map(c => JSON.parse(c.body).query);
        assert.deepEqual(searched, [question], 'the search did not send the question as typed');

        await s.ev(`[...document.querySelectorAll('footer button')].find(b=>b.textContent.trim()==='Write to us').scrollIntoView({block:'center'})`);
        await s.sleep(300);
        const open = await s.centreOf('footer button', 'Write to us');
        assert.ok(open, 'no "Write to us" button in the footer');
        await s.press(open);
        const box = await s.centreOf(`${FORM} textarea`);
        assert.ok(box, 'the form did not open');
        await s.press(box);
        await s.type('The second paragraph is wrong');
        await s.press(await s.centreOf(`${FORM} button`, 'Send'));
        const seen = () => s.ev(`(()=>{const f=document.querySelector(${JSON.stringify(FORM)});return f?{failed:f.textContent.includes('did not reach us')}:null})()`);
        let st = await seen();
        for (let k = 0; k < 50 && st && !st.failed; k++) { await s.sleep(100); st = await seen(); }
        assert.equal(got.length, 1, `the page sent ${got.length} reports, not 1`);
        return { ...got[0], shown: st };
    } finally {
        await s.sleep(500);  // let late requests finish before the browser goes
        await s.close();
    }
}

const received = ({ r, shown }) => {
    assert.deepEqual(shown, null, `the visitor saw ${JSON.stringify(shown)} (the server said ${JSON.stringify(r.ok ? 'received' : r)})`);
    assert.equal(r.ok, true, `the server refused the report: ${JSON.stringify(r)}`);
};

test('a report after a 1,200-character question is received, carrying the question cut to the limit and marked', async () => {
    const question = ('What does Gill say of the multitudes that followed him up into the mountain, and why? ').repeat(14).slice(0, 1200);
    assert.equal(question.length, 1200);
    const out = await reportAfterAsking(question);
    received(out);
    const q = out.sent.query;
    assert.equal(q.length, LIMITS.query, `the question went as ${q.length} characters`);
    assert.ok(q.endsWith('…'), 'a cut question does not end in "…"');
    assert.equal(q.slice(0, -1), question.slice(0, LIMITS.query - 1), 'the question sent is not the start of the one asked');
    assert.equal(out.sent.comment, 'The second paragraph is wrong');
});

test('a question of exactly 1,000 characters goes whole, with no mark', async () => {
    const question = ('Why did the multitudes follow him? ').repeat(30).slice(0, 1000);
    const out = await reportAfterAsking(question);
    received(out);
    assert.equal(out.sent.query, question);
});

test('a cut never leaves half of a character that takes two units', async () => {
    // Units 998 and 999 are one emoji; a cut at 999 units would keep only its first half.
    const question = 'a'.repeat(998) + '\u{1F600}' + 'b'.repeat(40);
    const out = await reportAfterAsking(question);
    received(out);
    assert.ok(out.sent.query.isWellFormed(), 'the question sent holds half a character');
    assert.equal(out.sent.query, 'a'.repeat(998) + '…');
});

test('control: a short question goes whole and the report is received', async () => {
    const question = 'What does Gill say about the multitudes?';
    const out = await reportAfterAsking(question);
    received(out);
    assert.equal(out.sent.query, question);
});
