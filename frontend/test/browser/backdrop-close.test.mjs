// What a visitor saw: About, Who We Are, Privacy and Terms open in a box over the page, with the page dimmed around it.
// Clicking (or, on a phone, tapping) the dimmed part did nothing; the only way out was the box's own Close button,
// which on a long page may be scrolled out of sight inside the box.
// These tests open each page as a visitor would, click or tap the dimmed part, and check the box has closed.  The
// rest check what must not close it: a click on the box's own text, a mouse press that starts on the box's text and
// is let go over the dimmed part (selecting text), the reverse, a keyboard Enter on a button in a box opened again
// after a click on the dimmed part had closed it, the same after a right or middle click on the dimmed part, and a
// click around the feedback form, which holds what the visitor has typed (that form keeps its old behaviour, and this test guards it).
//   npx --no-install vite build --outDir <dist> && DIST=<dist> env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/backdrop-close.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const API = () => ({ ...BOOKS, '/api/search': () => [200, cannedAnswer(3)] });
const PAGE = '.fixed.inset-0.z-\\[100\\]';
const FORM = '.fixed.inset-0.z-\\[200\\]';
const done = async (s) => { await s.sleep(500); await s.close(); };
/** The aria-label of the page overlay's dialog, or null when it is not open (Who We Are's "Read the Declaration." swaps it to "Declaration" in the same overlay; this port stands in for main's "Submit Feedback" Enter check, see spec_p11_port_contact_tests.md). */
const dlgLabel = (s) => s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(PAGE)});const d=o&&o.querySelector('[role=dialog]');return d?d.getAttribute('aria-label'):null})()`);
const isOpen = (s, sel) => s.ev(`!!document.querySelector(${JSON.stringify(sel)})`);

/** A point on the dimmed part of overlay `sel` above its box, checked to be the dimmed part itself, or null. */
const dimmed = (s, sel) => s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(sel)});if(!o)return null;
  const b=o.firstElementChild.getBoundingClientRect();const x=Math.round(innerWidth/2),y=Math.round(b.top/2);
  return document.elementFromPoint(x,y)===o?{x,y}:null})()`);
/** A point on the box of overlay `sel` that is its text, not a control, or null. */
const onText = (s, sel) => s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(sel)});if(!o)return null;
  for(const e of o.firstElementChild.querySelectorAll('p')){const r=e.getBoundingClientRect();if(r.width<40||r.height<10)continue;
    const x=Math.round(r.left+10),y=Math.round(r.top+r.height/2);const h=document.elementFromPoint(x,y);
    if(h&&o.firstElementChild.contains(h)&&!h.closest('button,a,input,textarea,select,label'))return {x,y};}
  return null})()`);

async function openFrom(s, sel, text) {
    const c = await s.centreOf(sel, text);
    assert.ok(c, `no visible "${text}" button`);
    await s.press(c);
    await s.sleep(500);
}

const CASES = [
    [DESKTOP, 'desktop', 'About', 'nav button'], [DESKTOP, 'desktop', 'Who We Are', 'nav button'],
    [DESKTOP, 'desktop', 'Privacy', 'footer button'], [DESKTOP, 'desktop', 'Terms', 'footer button'],
    [PHONE, 'phone', 'About', 'nav button'], [PHONE, 'phone', 'Who We Are', 'nav button'],
];
for (const [size, where, text, sel] of CASES) {
    test(`${where}: ${size.mobile ? 'a tap' : 'a click'} on the dimmed page around ${text} closes it`, async () => {
        const s = await openSite({ size, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            await openFrom(s, sel, text);
            assert.ok(await isOpen(s, PAGE), `"${text}" did not open`);
            const p = await dimmed(s, PAGE);
            assert.ok(p, `${text}: found no dimmed point above the box to ${size.mobile ? 'tap' : 'click'}`);
            await s.press(p);
            await s.sleep(500);
            assert.equal(await isOpen(s, PAGE), false, `${text} stayed open after a ${size.mobile ? 'tap' : 'click'} on the dimmed page around it`);
        } finally { await done(s); }
    });
}

test('desktop: a click on About\'s own text does not close it', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await openFrom(s, 'nav button', 'About');
        const t = await onText(s, PAGE);
        assert.ok(t, 'About shows no paragraph to click');
        await s.press(t);
        await s.sleep(500);
        assert.equal(await isOpen(s, PAGE), true, 'a click on About\'s own text closed it');
    } finally { await done(s); }
});

test('desktop: selecting About\'s text with the mouse let go over the dimmed page does not close it', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await openFrom(s, 'nav button', 'About');
        const t = await onText(s, PAGE), p = await dimmed(s, PAGE);
        assert.ok(t && p, `About: no text point (${!!t}) or no dimmed point (${!!p})`);
        const mouse = (type, at, buttons) => s.send('Input.dispatchMouseEvent', { type, x: at.x, y: at.y, button: 'left', buttons, clickCount: 1 });
        await mouse('mouseMoved', t, 0);
        await mouse('mousePressed', t, 1);
        for (let k = 1; k <= 5; k++) await mouse('mouseMoved', { x: t.x + ((p.x - t.x) * k) / 5, y: t.y + ((p.y - t.y) * k) / 5 }, 1);
        await mouse('mouseReleased', p, 0);
        await s.sleep(500);
        assert.equal(await isOpen(s, PAGE), true, 'a text selection let go over the dimmed page closed About');
    } finally { await done(s); }
});

test('desktop: a press on the dimmed page let go over About\'s text does not close it', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await openFrom(s, 'nav button', 'About');
        const t = await onText(s, PAGE), p = await dimmed(s, PAGE);
        assert.ok(t && p, `About: no text point (${!!t}) or no dimmed point (${!!p})`);
        const mouse = (type, at, buttons) => s.send('Input.dispatchMouseEvent', { type, x: at.x, y: at.y, button: 'left', buttons, clickCount: 1 });
        await mouse('mouseMoved', p, 0);
        await mouse('mousePressed', p, 1);
        for (let k = 1; k <= 5; k++) await mouse('mouseMoved', { x: p.x + ((t.x - p.x) * k) / 5, y: p.y + ((t.y - p.y) * k) / 5 }, 1);
        await mouse('mouseReleased', t, 0);
        await s.sleep(500);
        assert.equal(await isOpen(s, PAGE), true, 'a press on the dimmed page let go over About\'s text closed About');
    } finally { await done(s); }
});

test('desktop: after a click on the dimmed page closed Who We Are, Enter on its "Read the Declaration." button, opened again from the keyboard, does not close it', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    const enter = async () => {
        await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13, text: '\r', unmodifiedText: '\r' });
        await s.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13 });
        await s.sleep(500);
    };
    const focusButton = (scope, text) => s.ev(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(scope)})].find(e=>e.textContent.trim()===${JSON.stringify(text)}&&e.getBoundingClientRect().width>0);if(!b)return false;b.focus();return document.activeElement===b})()`);
    try {
        await askAndWait(s, 'who is blessed');
        await openFrom(s, 'nav button', 'Who We Are');
        const p = await dimmed(s, PAGE);
        assert.ok(p, 'Who We Are: found no dimmed point above the box to click');
        await s.press(p);
        await s.sleep(500);
        assert.equal(await isOpen(s, PAGE), false, 'a click on the dimmed page did not close Who We Are');
        assert.ok(await focusButton('nav button', 'Who We Are'), 'could not put focus on the header\'s Who We Are');
        await enter();
        assert.ok(await isOpen(s, PAGE), 'Enter on the header\'s Who We Are did not open it');
        assert.ok(await focusButton(`${PAGE} button`, 'Read the Declaration.'), 'could not put focus on Who We Are\'s "Read the Declaration."');
        await enter();
        assert.equal(await dlgLabel(s), 'Declaration', 'Enter on "Read the Declaration." did not show the Declaration in the overlay');
        assert.equal(await isOpen(s, PAGE), true, 'Enter on "Read the Declaration." also closed Who We Are');
    } finally { await done(s); }
});

// Keyboard path of "Tell us.": Enter on it opens the feedback form alone and it stays open (the old Contact test's
// "does not close Contact behind it"); Escape then closes the form and the page is back at the start view.
test('desktop: Enter on Who We Are\'s "Tell us." opens the feedback form alone and it stays open; Escape returns to the start view', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    const press = async (type, key, code) => s.send('Input.dispatchKeyEvent', { type, key, code: key, windowsVirtualKeyCode: code, nativeVirtualKeyCode: code, ...(type === 'keyDown' ? { text: key === 'Enter' ? '\r' : '', unmodifiedText: key === 'Enter' ? '\r' : '' } : {}) });
    try {
        await askAndWait(s, 'who is blessed');
        await openFrom(s, 'nav button', 'Who We Are');
        assert.ok(await isOpen(s, PAGE), 'Who We Are did not open');
        const got = await s.ev(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(PAGE + ' button')})].find(e=>e.textContent.trim()==='Tell us.'&&e.getBoundingClientRect().width>0);if(!b)return false;b.scrollIntoView({block:'center'});b.focus();return document.activeElement===b})()`);
        assert.ok(got, 'could not put keyboard focus on "Tell us."');
        await press('keyDown', 'Enter', 13);
        await press('keyUp', 'Enter', 13);
        await s.sleep(600);
        assert.equal(await isOpen(s, FORM), true, 'Enter on "Tell us." did not open the feedback form');
        assert.equal(await isOpen(s, PAGE), false, 'Who We Are stayed open behind the feedback form');
        await s.sleep(600);
        assert.equal(await isOpen(s, FORM), true, 'the feedback form closed by itself after Enter on "Tell us."');
        await press('rawKeyDown', 'Escape', 27);
        await press('keyUp', 'Escape', 27);
        await s.sleep(500);
        assert.equal(await isOpen(s, FORM), false, 'Escape did not close the feedback form');
        assert.equal(await isOpen(s, PAGE), false, 'Escape left an overlay open');
        assert.equal(await s.ev(`document.body.textContent.includes('Paragraph 1:')`), true, 'after Escape the answer is not on screen (not the start view)');
    } finally { await done(s); }
});

for (const [button, buttons] of [['right', 2], ['middle', 4]]) {
    test(`desktop: after a ${button} click on the dimmed page around Who We Are, Enter on its "Read the Declaration." button does not close it`, async () => {
        const s = await openSite({ size: DESKTOP, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            await openFrom(s, 'nav button', 'Who We Are');
            const p = await dimmed(s, PAGE);
            assert.ok(p, 'Who We Are: found no dimmed point above the box to click');
            await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: p.x, y: p.y, button: 'none', buttons: 0 });
            await s.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: p.x, y: p.y, button, buttons, clickCount: 1 });
            await s.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: p.x, y: p.y, button, buttons: 0, clickCount: 1 });
            await s.sleep(500);
            assert.equal(await isOpen(s, PAGE), true, `a ${button} click on the dimmed page closed Who We Are`);
            const focused = await s.ev(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(PAGE + ' button')})].find(e=>e.textContent.trim()==='Read the Declaration.'&&e.getBoundingClientRect().width>0);if(!b)return false;b.focus();return document.activeElement===b})()`);
            assert.ok(focused, 'could not put focus on Who We Are\'s "Read the Declaration."');
            await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13, text: '\r', unmodifiedText: '\r' });
            await s.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13 });
            await s.sleep(500);
            assert.equal(await dlgLabel(s), 'Declaration', 'Enter on "Read the Declaration." did not show the Declaration in the overlay');
            assert.equal(await isOpen(s, PAGE), true, `after a ${button} click on the dimmed page, Enter on "Read the Declaration." also closed Who We Are`);
        } finally { await done(s); }
    });
}

test('desktop: a click around the feedback form leaves it open with what was typed (guard: unchanged behaviour)', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await openFrom(s, 'footer button', 'Write to us');
        assert.ok(await isOpen(s, FORM), '"Write to us" did not open the feedback form');
        await s.ev(`document.querySelector(${JSON.stringify(FORM + ' textarea')}).focus()`);
        await s.type('The page would not load.');
        const p = await dimmed(s, FORM);
        assert.ok(p, 'found no dimmed point above the feedback form to click');
        await s.press(p);
        await s.sleep(500);
        assert.equal(await isOpen(s, FORM), true, 'a click around the feedback form closed it');
        assert.equal(await s.ev(`document.querySelector(${JSON.stringify(FORM + ' textarea')}).value`), 'The page would not load.', 'the feedback form lost what was typed');
    } finally { await done(s); }
});
