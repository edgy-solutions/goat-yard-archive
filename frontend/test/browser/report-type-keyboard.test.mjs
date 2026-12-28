// What a visitor saw: the feedback form ("Write to us") asks "What's wrong?" with five choices shown as buttons.  The
// choices were radio buttons hidden with display:none, so a keyboard could not reach them (Tab went from the form's
// close button straight to the message box) and a screen reader was not told they exist.  A visitor without a mouse
// could only send the choice the form started on.
// These tests open the form as a visitor would and check that Tab reaches the choices, that an arrow key changes the
// choice and the change is what is sent, that the focused choice shows a ring, and that a screen reader is given the
// five choices under the question.
//   npx --no-install vite build --outDir <dist> && DIST=<dist> env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/report-type-keyboard.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const FORM = '.fixed.inset-0.z-\\[200\\]';
const LABELS = ["The site isn't working", "A mistake in Gill's text", 'A wrong or odd answer', 'A question, or just to say hello', 'Other'];
const api = () => ({ ...BOOKS, '/api/search': () => [200, cannedAnswer(3)], '/api/feedback': () => [202, { status: 'received' }] });
const RING = 'rgb(141, 110, 99)';
const done = async (s) => { await s.sleep(500); await s.close(); };

async function key(s, name, code, shift = false) {
    for (const type of ['rawKeyDown', 'keyUp'])
        await s.send('Input.dispatchKeyEvent', { type, key: name, code: name, windowsVirtualKeyCode: code, nativeVirtualKeyCode: code, modifiers: shift ? 8 : 0 });
    await s.sleep(60);
}
const focused = (s) => s.ev(`(()=>{const a=document.activeElement;return a?{tag:a.tagName,type:a.type||'',value:a.value||'',text:(a.closest('label')||a).textContent.trim().slice(0,40)}:null})()`);
const checked = (s) => s.ev(`(()=>{const r=document.querySelector(${JSON.stringify(FORM + ' input[type=radio]:checked')});return r?r.value:null})()`);

async function openForm(s) {
    await askAndWait(s, 'who is blessed');
    const c = await s.centreOf('footer button', 'Write to us');
    assert.ok(c, 'no visible "Write to us" button');
    await s.press(c);
    await s.sleep(500);
    assert.ok(await s.ev(`!!document.querySelector(${JSON.stringify(FORM)})`), '"Write to us" did not open the feedback form');
}

/** Tab from where focus is, up to `max` times, until a choice has focus; returns the Tabs taken, or 0. */
async function tabToChoice(s, max = 6) {
    for (let k = 1; k <= max; k++) {
        await key(s, 'Tab', 9);
        const f = await focused(s);
        if (f && f.type === 'radio') return k;
    }
    return 0;
}

test('desktop: Tab reaches the feedback form\'s choices, an arrow key changes the choice, and the new choice is what is sent', async () => {
    const s = await openSite({ size: DESKTOP, api: api() });
    try {
        await openForm(s);
        const before = await checked(s);
        const tabs = await tabToChoice(s);
        assert.ok(tabs > 0, `6 Tabs in the feedback form never reached its "What's wrong?" choices; focus ended on: ${JSON.stringify(await focused(s))}`);
        const f = await focused(s);
        assert.equal(f.value, before, 'Tab reached a choice other than the one selected');
        await key(s, 'ArrowDown', 40);
        const after = await checked(s);
        assert.notEqual(after, before, 'ArrowDown on the selected choice did not change the choice');
        assert.equal((await focused(s)).value, after, 'after ArrowDown, focus is not on the newly selected choice');
        // The selected look follows the choice: the new one is drawn as selected and the old one is not.
        const look = await s.ev(`(()=>{const l=[...document.querySelectorAll(${JSON.stringify(FORM + ' label')})].filter(x=>x.querySelector('input[type=radio]'));
          return l.map(x=>({v:x.querySelector('input').value,bg:getComputedStyle(x).backgroundColor}))})()`);
        const bg = (v) => look.find((x) => x.v === v).bg;
        assert.notEqual(bg(after), bg(before), 'the newly selected choice is not drawn differently from the one before');
        // Send from the keyboard: Tab on to Send and press Enter (the textarea and email are optional).
        for (let k = 0; k < 6 && (await focused(s)).text !== 'Send'; k++) await key(s, 'Tab', 9);
        assert.equal((await focused(s)).text, 'Send', 'Tab from the choices never reached Send');
        await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13, text: '\r', unmodifiedText: '\r' });
        await s.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13 });
        await s.sleep(800);
        const sent = s.apiCalls.filter((c) => c.path === '/api/feedback');
        assert.equal(sent.length, 1, `expected one message sent, saw ${sent.length}`);
        assert.equal(JSON.parse(sent[0].body).issue_type, after, 'the message was sent with a different choice from the one the visitor picked');
    } finally { await done(s); }
});

test('desktop: the choice that has keyboard focus shows a ring', async () => {
    const s = await openSite({ size: DESKTOP, api: api() });
    try {
        await openForm(s);
        const ring = () => s.ev(`(()=>{const a=document.activeElement;const l=a&&a.closest('label');return l?getComputedStyle(l).boxShadow:null})()`);
        assert.ok(await tabToChoice(s) > 0, 'Tab never reached the choices');
        // The ring is drawn in #8D6E63; the selected choice also carries an ordinary shadow, so look for the ring's colour.
        await s.sleep(400); // the label's transition
        const on = await ring();
        assert.ok(on && on.includes(RING), `the focused choice shows no ring (box-shadow: ${on})`);
        await key(s, 'Tab', 9);
        await s.sleep(400);
        const off = await s.ev(`(()=>{const l=document.querySelector(${JSON.stringify(FORM + ' input[type=radio]:checked')}).closest('label');return getComputedStyle(l).boxShadow})()`);
        assert.ok(!off.includes(RING), `the choice still shows a ring after focus left it (box-shadow: ${off})`);
    } finally { await done(s); }
});

test('desktop: a screen reader is given the five choices, named, under "What\'s wrong?"', async () => {
    const s = await openSite({ size: DESKTOP, api: api() });
    try {
        await openForm(s);
        await s.send('Accessibility.enable');
        const { nodes } = await s.send('Accessibility.getFullAXTree');
        const live = nodes.filter((n) => !n.ignored);
        const radios = live.filter((n) => n.role && n.role.value === 'radio').map((n) => n.name && n.name.value);
        assert.deepEqual(radios, LABELS, `a screen reader is given these choices: ${JSON.stringify(radios)}`);
        const group = live.find((n) => n.role && n.role.value === 'radiogroup');
        assert.ok(group, 'the choices are not given as a group');
        // The heading is shown in capitals (CSS), and Chrome passes the capitals on; the words are what matter.
        assert.equal((group.name && group.name.value || '').toLowerCase(), "what's wrong?", `the group is named ${JSON.stringify(group.name && group.name.value)}`);
    } finally { await done(s); }
});
