// What a visitor saw: on a desktop, About, Who We Are, Privacy, Terms and the feedback form ("Write to us") open over the
// page, but keyboard focus stayed on the button that opened them.  A keyboard visitor's Tab went on through the page
// behind the dimmed backdrop (the search box, the footer) before, if ever, reaching the overlay, and after Close focus
// fell to the top of the page, so the visitor had to Tab back from the start to where they were.
// Each test opens an overlay with the button a visitor would use and checks that focus is then inside it, that 25 Tabs
// and 5 Shift+Tabs never take focus out of it, that the Tabs go round every place in it a keyboard can stop (so Tab
// does not stick on one control), and that after Close focus is back on the button that opened it.  Two more check Tab
// when focus is off the overlay's controls while it is open: after a click on the dimmed backdrop (focus on the page),
// and while a report is sending (Send is disabled; this Chrome then moves focus to the page, other browsers may leave
// it on the disabled button).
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

/** The keyboard controls in overlay `sel`, in order. */
const STOP_LIST = (sel) => `[...document.querySelector(${JSON.stringify(sel)}).querySelectorAll('a[href],button:not([disabled]),textarea:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),[tabindex]:not([tabindex="-1"])')].filter(e=>e.getClientRects().length>0)`;
/** How many places in `sel` a keyboard can stop: a radio group counts once (Tab enters a group once, arrows move in it). */
const STOPS = (sel) => `new Set(${STOP_LIST(sel)}.map(e=>e.type==='radio'&&e.name?'radio:'+e.name:e)).size`;
/** Which stop of `sel` has focus, counted from 1 (0: none of them), and how many there are. */
const STOP_AT = (sel) => `(()=>{const l=${STOP_LIST(sel)};return {at:l.indexOf(document.activeElement)+1,n:l.length}})()`;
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
    ['Who We Are', 'nav button', 'Who We Are', PAGE, 'Close'],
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

// Ported from main's "the feedback form opened from Who We Are holds focus over Who We Are".  Who We Are has no form that
// opens over it, so the second layer is the Declaration its "Read the Declaration." button swaps in (same overlay,
// a different page); closing it gives focus back to the header's "Who We Are" (spec_p11_port_contact_tests.md).
test('desktop: the Declaration opened from Who We Are holds focus inside the overlay; Close gives focus back to "Who We Are"', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await opener(s, 'nav button', 'Who We Are'));
        await s.sleep(500);
        await heldIn(s, PAGE, 'Who We Are');
        await s.press(await opener(s, `${PAGE} button`, 'Read the Declaration.'));
        await s.sleep(500);
        assert.equal(await s.ev(`document.querySelector(${JSON.stringify(PAGE)})?.querySelector('[role=dialog]')?.getAttribute('aria-label')`), 'Declaration', '"Read the Declaration." did not show the Declaration');
        await heldIn(s, PAGE, 'the Declaration over Who We Are');
        const c = await closer(s, PAGE, 'Close');
        assert.ok(c, 'no "Close" button in the Declaration');
        await s.press(c);
        await s.sleep(500);
        assert.equal(await s.ev(`!!document.querySelector(${JSON.stringify(PAGE)})`), false, 'Close did not close the Declaration');
        assert.equal(await onOpener(s, 'Who We Are'), true, `after Close, focus is not back on "Who We Are" but on: ${await focusIn(s, 'none')}`);
    } finally { await done(s); }
});

// "Tell us." swaps Who We Are for the feedback form.  Focus is held inside the form (as the old Contact test checked);
// after Cancel it is on a visible, focusable control, never the page body.  The name "Who We Are" pins CURRENT behaviour:
// the overlay's cleanup focuses the header's "Who We Are" in the same commit in which the form mounts, so that is the
// form's opener.  If the opener is deliberately changed, update the name here.
test('desktop: the feedback form opened by "Tell us." holds focus; Cancel leaves focus on a visible control (currently the header "Who We Are"), not the page body', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await opener(s, 'nav button', 'Who We Are'));
        await s.sleep(500);
        assert.equal(await s.ev(`!!document.querySelector(${JSON.stringify(PAGE)})`), true, 'Who We Are did not open');
        await s.press(await opener(s, `${PAGE} button`, 'Tell us.'));
        await s.sleep(600);
        assert.equal(await s.ev(`!!document.querySelector(${JSON.stringify(FORM)})`), true, '"Tell us." did not open the feedback form');
        assert.equal(await s.ev(`!!document.querySelector(${JSON.stringify(PAGE)})`), false, 'Who We Are stayed open behind the feedback form');
        await heldIn(s, FORM, 'the feedback form opened by "Tell us."');
        const c = await closer(s, FORM, 'Cancel');
        assert.ok(c, 'no "Cancel" button in the feedback form');
        await s.press(c);
        await s.sleep(500);
        assert.equal(await s.ev(`!!document.querySelector(${JSON.stringify(FORM)})`), false, 'Cancel did not close the feedback form');
        const f = await s.ev(`(()=>{const a=document.activeElement;if(!a||a===document.body||a===document.documentElement)return null;
          const r=a.getBoundingClientRect();return {tag:a.tagName,name:(a.getAttribute('aria-label')||a.textContent||'').trim(),visible:r.width>0&&r.height>0&&getComputedStyle(a).visibility!=='hidden',
            focusable:a.tabIndex>=0&&!a.disabled}})()`);
        assert.ok(f, 'after Cancel, focus fell to the page body');
        assert.equal(f.visible, true, `after Cancel, focus is on an element that cannot be seen: ${JSON.stringify(f)}`);
        assert.equal(f.focusable, true, `after Cancel, focus is on an element a keyboard cannot use: ${JSON.stringify(f)}`);
        assert.equal(f.name, 'Who We Are', `after Cancel, focus is on "${f.name}", not the header's "Who We Are" (pins current behaviour)`);
    } finally { await done(s); }
});

test('desktop: following Privacy\'s link to Who We Are keeps focus inside the overlay', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await opener(s, 'footer button', 'Privacy'));
        await s.sleep(500);
        const link = await s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(PAGE)});const e=o&&[...o.querySelectorAll('button,a')].find(b=>/who we are/i.test(b.textContent)&&b.getBoundingClientRect().width>0);
          if(!e)return null;e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2,t:e.textContent.trim()}})()`);
        assert.ok(link, 'Privacy has no visible link to Who We Are');
        await s.press(link);
        await s.sleep(500);
        assert.ok(await s.ev(`(()=>{const o=document.querySelector(${JSON.stringify(PAGE)});return !!o&&/Tell us\./.test(o.textContent)})()`), `"${link.t}" did not open Who We Are`);
        await heldIn(s, PAGE, 'Who We Are, opened from Privacy');
    } finally { await done(s); }
});

test('desktop: with About open but focus off it (a click on the dimmed backdrop does this), Tab goes to About\'s first control and Shift+Tab to its last', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await opener(s, 'nav button', 'About'));
        await s.sleep(500);
        for (const [shift, press, want] of [[false, 'Tab', 'first'], [true, 'Shift+Tab', 'last']]) {
            await s.ev('document.activeElement&&document.activeElement.blur()');
            assert.notEqual(await focusIn(s, PAGE), true, 'focus could not be taken off About for the test');
            await key(s, 'Tab', 9, shift);
            const where = await focusIn(s, PAGE);
            assert.equal(where, true, `with focus off About, ${press} took focus to the page behind: ${where}`);
            const { at, n } = await s.ev(STOP_AT(PAGE));
            assert.equal(at, want === 'first' ? 1 : n, `with focus off About, ${press} went to stop ${at} of ${n}, not the ${want}`);
        }
    } finally { await done(s); }
});

test('desktop: while a report is sending, Tab from the disabled Send button stays in the feedback form', async () => {
    let release = () => {};
    const held = new Promise((r) => { release = r; });
    const api = { ...API(), '/api/feedback': async () => { await held; return [500, {}]; } };
    const s = await openSite({ size: DESKTOP, api });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await opener(s, 'footer button', 'Write to us'));
        await s.sleep(500);
        await s.ev(`document.querySelector(${JSON.stringify(FORM + ' textarea')}).focus()`);
        await s.type('The page would not load.');
        const send = await s.centreOf(`${FORM} button`, 'Send');
        assert.ok(send, 'no visible Send button in the feedback form');
        await s.press(send);
        await s.sleep(300);
        assert.ok(await s.ev(`[...document.querySelectorAll(${JSON.stringify(FORM + ' button')})].some(b=>b.disabled&&b.textContent.trim()==='Sending…')`), 'Send did not start sending');
        for (let k = 1; k <= 3; k++) {
            await key(s, 'Tab', 9);
            const where = await focusIn(s, FORM);
            assert.equal(where, true, `while sending, Tab ${k} took focus out of the feedback form, to: ${where}`);
        }
    } finally { release(); await done(s); }
});
