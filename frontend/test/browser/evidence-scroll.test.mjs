// What a visitor sees: after clicking a citation in an answer and scrolling down the "Primary Source Evidence"
// pane to read on, the pane jumps back up to the cited sentence as soon as they type a letter of a new question
// (or anything else makes the page draw again).  HighlightedContent scrolls to the cited sentence whenever its
// `activeIds` prop changes, and App passes a new array (`[focusedSentenceId]`) on every render, so every render
// counts as a change.
//   npm run build && node --test --test-concurrency=1 test/browser/evidence-scroll.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS, SEARCH_BOX, cannedAnswer, askAndWait } from './harness.mjs';

const PANE = 'document.getElementById("evidence-scroll-container")';

// Two ways a visitor makes the page draw again after scrolling the pane: typing in the search box, and opening and
// closing the "Write to us" form from the answer.
const AFTER = {
    'typing a letter of a new question': async (s) => {
        await s.press(await s.centreOf(SEARCH_BOX));
        await s.type('w');
    },
    'opening and closing "Write to us" from the answer': async (s) => {
        await s.ev(`document.querySelector('button[title="Report an issue with this answer"]').scrollIntoView({block:'center'})`);
        await s.press(await s.centreOf('button[title="Report an issue with this answer"]'));
        await s.sleep(400);
        await s.press(await s.centreOf('.fixed.inset-0 button', '\u2715'));
    },
};

for (const size of [PHONE, DESKTOP]) for (const [doing, act] of Object.entries(AFTER)) {
    const where = size.mobile ? 'phone' : 'desktop';
    test(`${where}: ${doing} leaves the evidence pane where the visitor scrolled it`, async () => {
        const s = await openSite({ size, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(6)] } });
        try {
            await askAndWait(s, 'dogs');
            // Click the third citation, as a visitor does; the pane scrolls to that sentence.
            const pill = await s.ev(`(()=>{const b=[...document.querySelectorAll('.answer-pane-responsive button')]
                .filter(b=>b.className.includes('cursor-pointer'))[2];if(!b)return null;b.scrollIntoView({block:'center'});
                const r=b.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
            assert.ok(pill, 'the answer has no third citation to click');
            await s.press(pill);
            await s.sleep(1200); // the pane's own smooth scroll to the sentence
            const focusedTop = await s.ev(`${PANE}.scrollTop`);
            // The visitor scrolls the pane to the end to read on.
            const end = await s.ev(`(()=>{const p=${PANE};p.scrollTop=p.scrollHeight;return p.scrollTop})()`);
            assert.ok(end > focusedTop + 200, `the pane cannot be scrolled away from the cited sentence (${focusedTop} -> ${end})`);
            await s.sleep(300);
            await act(s);
            await s.sleep(1200);
            const after = await s.ev(`${PANE}.scrollTop`);
            assert.ok(Math.abs(after - end) <= 2, `the evidence pane moved from ${end} to ${after} after ${doing}`);
        } finally {
            await s.close();
        }
    });
}

// The control: a click on a citation must still bring its sentence into view in the pane.
for (const size of [PHONE, DESKTOP]) {
    const where = size.mobile ? 'phone' : 'desktop';
    test(`${where}: clicking a citation still scrolls the evidence pane to its sentence`, async () => {
        const s = await openSite({ size, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(6)] } });
        try {
            await askAndWait(s, 'dogs');
            const pillAt = (k) => s.ev(`(()=>{const b=[...document.querySelectorAll('.answer-pane-responsive button')]
                .filter(b=>b.className.includes('cursor-pointer'))[${k}];if(!b)return null;b.scrollIntoView({block:'center'});
                const r=b.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
            await s.press(await pillAt(0));
            await s.sleep(1200);
            await s.ev(`(()=>{const p=${PANE};p.scrollTop=p.scrollHeight})()`);
            await s.sleep(300);
            await s.press(await pillAt(5));
            await s.sleep(1500);
            const inView = await s.ev(`(()=>{const p=${PANE};const e=document.getElementById('MATTHEW_5_1_S06');if(!e)return 'no sentence element';
                const a=p.getBoundingClientRect(),b=e.getBoundingClientRect();return b.top>=a.top-1&&b.top<a.bottom})()`);
            assert.equal(inView, true, 'the sixth cited sentence is not in view in the pane after its citation was clicked');
        } finally {
            await s.close();
        }
    });
}

// The second control: the visitor clicks a citation, scrolls the pane away, and clicks the same citation again to
// get back to its sentence.  The fix must not key the scroll on the sentence's id alone, or this click does nothing.
for (const size of [PHONE, DESKTOP]) {
    const where = size.mobile ? 'phone' : 'desktop';
    test(`${where}: clicking the same citation again brings its sentence back into view`, async () => {
        const s = await openSite({ size, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(6)] } });
        try {
            await askAndWait(s, 'dogs');
            const pillAt = (k) => s.ev(`(()=>{const b=[...document.querySelectorAll('.answer-pane-responsive button')]
                .filter(b=>b.className.includes('cursor-pointer'))[${k}];if(!b)return null;b.scrollIntoView({block:'center'});
                const r=b.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
            const inView = () => s.ev(`(()=>{const p=${PANE};const e=document.getElementById('MATTHEW_5_1_S03');if(!e)return 'no sentence element';
                const a=p.getBoundingClientRect(),b=e.getBoundingClientRect();return b.top>=a.top-1&&b.top<a.bottom})()`);
            await s.press(await pillAt(2));
            await s.sleep(1200);
            assert.equal(await inView(), true, 'the third cited sentence is not in view after its citation was first clicked');
            await s.ev(`(()=>{const p=${PANE};p.scrollTop=p.scrollHeight})()`);
            await s.sleep(300);
            assert.equal(await inView(), false, 'scrolling the pane to the end did not take the sentence out of view');
            await s.press(await pillAt(2));
            await s.sleep(1500);
            assert.equal(await inView(), true, 'the third cited sentence is not back in view after its citation was clicked again');
        } finally {
            await s.close();
        }
    });
}
