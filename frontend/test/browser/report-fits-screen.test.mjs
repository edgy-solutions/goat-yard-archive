// What a visitor sees: on a small phone (375x667), or a phone held sideways (844x390), they press "Write to us" in the
// footer.  The form is taller than the screen and cannot be scrolled, so its title is cut off above the screen and the
// Send button below it; they can never send.  The form's box now scrolls (max-h-full overflow-y-auto), so Send can be
// reached.  A 390x844 phone, where it all fits, is the control.
// Scrolling is done by setting scrollTop on the element that scrolls (scrollIntoView does not count: it can scroll a
// container no visitor can).  The canned /api/feedback answers 202.
//   npm run build && node --test --test-concurrency=1 test/browser/report-fits-screen.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, BOOKS } from './harness.mjs';

const SMALL_PHONE = { width: 375, height: 667, mobile: true };
const SIDEWAYS = { width: 844, height: 390, mobile: true };
const api = { ...BOOKS, '/api/feedback': () => [202, { status: 'received' }] };
const FORM = '.fixed.inset-0';
const formText = (s) => s.ev(`(()=>{const f=document.querySelector(${JSON.stringify(FORM)});return f?f.textContent:null})()`);
const sent = (s) => s.apiCalls.filter(c => c.path === '/api/feedback').map(c => JSON.parse(c.body));
const top = (s, sel) => s.ev(`(()=>{const e=[...document.querySelectorAll(${JSON.stringify(sel)})][0];return e?e.getBoundingClientRect().top:null})()`);
const SEND = `(()=>[...document.querySelectorAll('${FORM} button')].find(b=>b.textContent.trim()==='Send'))()`;
const sendRect = (s) => s.ev(`(()=>{const e=${SEND};if(!e)return null;const r=e.getBoundingClientRect();return {top:r.top,bottom:r.bottom,h:innerHeight}})()`);

// Bring an element on screen by setting scrollTop on every ancestor that really scrolls (overflow-y auto/scroll and
// content taller than its box).  Returns how many ancestors scrolled.
const bringIntoView = (s, expr) => s.ev(`(()=>{
    const e=${expr}; if(!e) return -1; let n=0;
    for (let p=e.parentElement; p; p=p.parentElement) {
        const oy=getComputedStyle(p).overflowY;
        if ((oy==='auto'||oy==='scroll') && p.scrollHeight>p.clientHeight) {
            const r=e.getBoundingClientRect(), pr=p.getBoundingClientRect();
            p.scrollTop += (r.top+r.bottom)/2 - (pr.top+pr.bottom)/2; n++;
        }
    }
    return n;})()`);
const LABEL = `(()=>[...document.querySelectorAll('${FORM} label')].find(l=>l.textContent.includes('A question, or just to say hello')))()`;
const AREA = `document.querySelector('${FORM} textarea')`;

async function run(size, title) {
    const s = await openSite({ size, api });
    try {
        await s.press(await s.centreOf('footer button', 'Write to us'));
        await s.sleep(500);
        if (title) { const t = await top(s, "#report-modal-title");
        assert.ok(t !== null && t >= 0, `the title's top is ${t} when the form opens (off screen)`); return; }
        // Send, brought on screen by scrolling the box's scroll container.
        await bringIntoView(s, SEND);
        await s.sleep(200);
        let r = await sendRect(s);
        assert.ok(r && r.top >= 0 && r.bottom <= r.h, `Send cannot be brought on screen: top ${r && r.top}, bottom ${r && r.bottom}, screen ${r && r.h}`);
        // A choice, words, then Send.
        await bringIntoView(s, LABEL); await s.sleep(100);
        await s.press(await s.centreOf(`${FORM} label`, 'A question, or just to say hello'));
        await bringIntoView(s, AREA); await s.sleep(100);
        await s.press(await s.centreOf(`${FORM} textarea`));
        await s.type('Hello');
        await bringIntoView(s, SEND); await s.sleep(200);
        r = await sendRect(s);
        assert.ok(r && r.top >= 0 && r.bottom <= r.h, `Send is off screen after typing: top ${r && r.top}, bottom ${r && r.bottom}`);
        await s.press(await s.centreOf(`${FORM} button`, 'Send'));
        for (let k = 0; k < 50 && (await formText(s)) !== null; k++) await s.sleep(100);
        assert.equal(await formText(s), null, 'the form did not close');
        assert.deepEqual(sent(s).map(b => [b.issue_type, b.comment]), [['question_or_hello', 'Hello']]);
    } finally {
        await s.close();
    }
}

test('375x667: T-title the title is on screen when the form opens', () => run(SMALL_PHONE, true));
test('375x667: T-send Send can be reached by scrolling the box, and pressed', () => run(SMALL_PHONE, false));
test('844x390 (held sideways): T-title the title is on screen when the form opens', () => run(SIDEWAYS, true));
test('844x390 (held sideways): T-send Send can be reached by scrolling the box, and pressed', () => run(SIDEWAYS, false));
test('390x844 (control): T-title', () => run(PHONE, true));
test('390x844 (control): T-send', () => run(PHONE, false));
