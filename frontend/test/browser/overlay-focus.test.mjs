// What a visitor saw: on a desktop, About, Contact, Privacy, Terms and the feedback form ("Write to us") open over the
// page, but keyboard focus stayed on the button that opened them.  A keyboard visitor's Tab went on through the page
// behind the dimmed backdrop (the search box, the footer) before, if ever, reaching the overlay, and after Close focus
// fell to the top of the page, so the visitor had to Tab back from the start to where they were.
// Each test opens an overlay with the button a visitor would use and checks that focus is then inside it, that 25 Tabs
// and 5 Shift+Tabs never take focus out of it, that the Tabs go round every place in it a keyboard can stop (so Tab
// does not stick on one control), and that after Close focus is back on the button that opened it.
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/overlay-focus.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const API = () => ({ ...BOOKS, '/api/search': () => [200, cannedAnswer(3)] });
const PAGE = '.fixed.inset-0.z-\\[100\\]';
const FORM = '.fixed.inset-0.z-\\[200\\]';
const done = async (s) => { await s.sleep(500); await s.close(); };

/** Where focus is: inside the overlay `sel`, or a short description of the element outside it. */
const focusIn = (s, sel) => s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(sel)});const a=document.activeElement;
  if(o&&a&&o.contains(a))return true;return a?(a.tagName+' '+(a.textContent||a.getAttribute('placeholder')||'').trim().slice(0,30)):'nothing'})()`);

/** One press of a key, as a keyboard sends it. */
async function key(s, name, code, shift = false) {
    for (const type of ['rawKeyDown', 'keyUp'])
        await s.send('Input.dispatchKeyEvent', { type, key: name, code: name, windowsVirtualKeyCode: code, nativeVirtualKeyCode: code, modifiers: shift ? 8 : 0 });
    await s.sleep(40);
}

/** Mark the visible element matching `sel` with text `text` as the opener, bring it into view, and return its centre. */
async function opener(s, sel, text) {
    await s.ev(`(()=>{const e=[...document.querySelectorAll(${JSON.stringify(sel)})].find(b=>b.textContent.trim()===${JSON.stringify(text)}&&b.getBoundingClientRect().width>0);
      if(e){e.setAttribute('data-opener',${JSON.stringify(text)});e.scrollIntoView({block:'center'});}})()`);
    const c = await s.centreOf(sel, text);
    assert.ok(c, `no visible "${text}" button`);
    return c;
}
const onOpener = (s, text) => s.ev(`document.activeElement&&document.activeElement.getAttribute('data-opener')===${JSON.stringify(text)}`);
/** The centre of the visible button in `overlay` that reads `label` or is titled `label` (Privacy and Terms show "✕" titled "Close"). */
const closer = (s, overlay, label) => s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(overlay)});const e=o&&[...o.querySelectorAll('button')].find(b=>(b.textContent.trim()===${JSON.stringify(label)}||b.title===${JSON.stringify(label)})&&b.getBoundingClientRect().width>0);
  if(!e)return null;const r=e.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);

/** The keyboard stops in overlay `sel`: visible controls, a radio group counting once (Tab enters a group once). */
const STOPS = (sel) => `(()=>{const o=document.querySelector(${JSON.stringify(sel)});
  const els=[...o.querySelectorAll('a[href],button:not([disabled]),textarea:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),[tabindex]:not([tabindex="-1"])')].filter(e=>e.getClientRects().length>0);
  return new Set(els.map(e=>e.type==='radio'&&e.name?'radio:'+e.name:e)).size})()`;
/** A name for the focused stop that is the same on every visit (a radio group by its name). */
const STOP_NOW = `(()=>{const a=document.activeElement;if(a.type==='radio'&&a.name)return 'radio:'+a.name;
  if(!a.dataset.tabStop)a.dataset.tabStop=String(document.querySelectorAll('[data-tab-stop]').length+1);return a.dataset.tabStop})()`;

/** Focus is inside `sel` now and after each of 25 Tabs and 5 Shift+Tabs, and the Tabs go round every stop in it. */
async function heldIn(s, sel, what) {
    let where = await focusIn(s, sel);
    assert.equal(where, true, `${what} opened, but focus is outside it, on: ${where}`);
    const stops = await s.ev(STOPS(sel)), seen = new Set();
    for (let k = 1; k <= 25; k++) {
        await key(s, 'Tab', 9);
        where = await focusIn(s, sel);
        assert.equal(where, true, `Tab ${k} took focus out of ${what}, to: ${where}`);
        seen.add(await s.ev(STOP_NOW));
    }
    // Tab must move on, not stick: 25 Tabs reach every stop (each overlay has fewer than 25).
    assert.ok(stops < 25, `${what} has ${stops} stops; the round check needs fewer than 25`);
    assert.equal(seen.size, stops, `25 Tabs reached ${seen.size} of the ${stops} places in ${what} a keyboard can stop`);
    for (let k = 1; k <= 5; k++) {
        await key(s, 'Tab', 9, true);
        where = await focusIn(s, sel);
        assert.equal(where, true, `Shift+Tab ${k} took focus out of ${what}, to: ${where}`);
    }
}

const CASES = [
    ['About', 'nav button', 'About', PAGE, 'Close'],
    ['Contact', 'nav button', 'Contact', PAGE, 'Close'],
    ['Privacy', 'footer button', 'Privacy', PAGE, 'Close'],
    ['Terms', 'footer button', 'Terms', PAGE, 'Close'],
    ['the feedback form', 'footer button', 'Write to us', FORM, 'Cancel'],
];
for (const [what, sel, text, overlay, close] of CASES) {
    test(`desktop: ${what} takes keyboard focus, holds it, and gives it back to "${text}" on ${close}`, async () => {
        const s = await openSite({ size: DESKTOP, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            await s.press(await opener(s, sel, text));
            await s.sleep(500);
            assert.ok(await s.ev(`!!document.querySelector(${JSON.stringify(overlay)})`), `"${text}" did not open ${what}`);
            await heldIn(s, overlay, what);
            const c = await closer(s, overlay, close);
            assert.ok(c, `no "${close}" button in ${what}`);
            await s.press(c);
            await s.sleep(500);
            assert.equal(await s.ev(`!!document.querySelector(${JSON.stringify(overlay)})`), false, `${close} did not close ${what}`);
            assert.equal(await onOpener(s, text), true, `after ${close}, focus is not back on "${text}" but on: ${await focusIn(s, 'none')}`);
        } finally { await done(s); }
    });
}

test('desktop: the feedback form opened from Contact holds focus over Contact; closing each gives focus back in turn', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await opener(s, 'nav button', 'Contact'));
        await s.sleep(500);
        await s.press(await opener(s, `${PAGE} button`, 'Submit Feedback'));
        await s.sleep(500);
        assert.ok(await s.ev(`!!document.querySelector(${JSON.stringify(FORM)})`), '"Submit Feedback" did not open the feedback form');
        await heldIn(s, FORM, 'the feedback form over Contact');
        await s.press(await closer(s, FORM, 'Cancel'));
        await s.sleep(500);
        assert.equal(await onOpener(s, 'Submit Feedback'), true, `after Cancel, focus is not back on "Submit Feedback" but on: ${await focusIn(s, 'none')}`);
        await heldIn(s, PAGE, 'Contact, after the form closed');
        await s.press(await closer(s, PAGE, 'Close'));
        await s.sleep(500);
        assert.equal(await onOpener(s, 'Contact'), true, `after Close, focus is not back on "Contact" but on: ${await focusIn(s, 'none')}`);
    } finally { await done(s); }
});

test('desktop: following Privacy\'s link to Contact keeps focus inside the overlay', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await opener(s, 'footer button', 'Privacy'));
        await s.sleep(500);
        const link = await s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(PAGE)});const e=o&&[...o.querySelectorAll('button,a')].find(b=>/contact/i.test(b.textContent)&&b.getBoundingClientRect().width>0);
          if(!e)return null;e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2,t:e.textContent.trim()}})()`);
        assert.ok(link, 'Privacy has no visible link to Contact');
        await s.press(link);
        await s.sleep(500);
        assert.ok(await s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(PAGE)});return !!o&&/Submit Feedback/.test(o.textContent)})()`), `"${link.t}" did not open Contact`);
        await heldIn(s, PAGE, 'Contact, opened from Privacy');
    } finally { await done(s); }
});
