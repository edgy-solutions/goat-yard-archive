// What a visitor saw: a Bible reference in an answer or its evidence ("Rom. i. 4") shows the verse in a tooltip, but
// only under a mouse pointer.  A visitor using the keyboard could not reach the reference with Tab at all, so they
// could never read the verse.  Footnote markers use the same tooltip and had the same fault.
// What they see now: Tab stops on the reference and the verse shows; Escape hides it; moving focus away hides it.
// A screen reader is told the tooltip describes the reference (aria-describedby -> role="tooltip").
// Phone taps and mouse hover still work as before.
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/verse-tooltip-keyboard.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const VERSE = 'Declared to be the Son of God with power.';
// The component asks /api/verse/<encodeURIComponent(reference)>; answer any /api/verse/ path with the verse.
const API = () => new Proxy({ ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] }, {
    get: (t, k) => (typeof k === 'string' && k.startsWith('/api/verse/')) ? () => [200, { ref: 'ROMANS 1:4', text: VERSE }] : t[k],
});
const TOOLTIP = `(()=>{const t=document.querySelector('body > div.pointer-events-none');return t?t.textContent.trim():null})()`;
// The focused element, if it is (or sits inside) the tooltip trigger around a "Rom. i. 4" reference.
const FOCUSED_REF = `(()=>{const a=document.activeElement;if(!a||a===document.body)return null;
    return /Rom\\. i\\. 4/.test(a.textContent)&&a.textContent.length<40?a.textContent.trim():null})()`;

// A spot of plain text: the start of the first sentence of the visible evidence ("Sentence 1 of the passage"), away
// from any reference or button.  Scrolled into view first.
const PLAIN = `(()=>{const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
    while((n=w.nextNode())){const i=n.data.indexOf('Sentence 1 of the passage');if(i<0)continue;const p=n.parentElement;
        if(!p||p.closest('button,a,[tabindex]'))continue;const r0=p.getBoundingClientRect();if(!r0.width||!r0.height)continue;
        p.scrollIntoView({block:'center'});const g=document.createRange();g.setStart(n,i);g.setEnd(n,i+8);
        const r=g.getBoundingClientRect();if(r.width&&r.height)return {x:r.left+r.width/2,y:r.top+r.height/2};}return null})()`;

async function key(s, k, code, vk, mods = 0) {
    for (const type of ['rawKeyDown', 'keyUp'])
        await s.send('Input.dispatchKeyEvent', { type, key: k, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk, modifiers: mods });
}
const tab = (s) => key(s, 'Tab', 'Tab', 9);
// Let the page finish its own requests before the browser closes; a request answered after close fails the next test.
const done = async (s) => { await s.sleep(500); await s.close(); };

async function waitTooltip(s) {
    let text = null;
    for (let k = 0; k < 40 && (text === null || /Loading/.test(text)); k++) { await s.sleep(100); text = await s.ev(TOOLTIP); }
    return text;
}

/** Tab from the top of the page until focus lands on a "Rom. i. 4" reference; null if it never does. */
async function tabToReference(s, max = 120) {
    await s.ev('document.activeElement && document.activeElement.blur()');
    for (let k = 0; k < max; k++) {
        await tab(s);
        const f = await s.ev(FOCUSED_REF);
        if (f) return { presses: k + 1, text: f };
    }
    return null;
}

test('desktop: Tab reaches a verse reference and the verse shows; Escape hides it; focus leaving hides it', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'the multitudes');
        const onPage = await s.ev(`[...document.querySelectorAll('span.text-amber-700')].some(e => /Rom\\. i\\. 4/.test(e.textContent))`);
        assert.equal(onPage, true, 'no "Rom. i. 4" reference on the page, so this test checks nothing');
        const hit = await tabToReference(s);
        assert.ok(hit, 'Tab never stopped on a verse reference (120 presses): a keyboard visitor cannot read the verse');
        const shown = await waitTooltip(s);
        assert.equal(shown, VERSE, `focusing the reference with Tab did not show the verse (tooltip: ${JSON.stringify(shown)})`);
        const described = await s.ev(`(()=>{const a=document.activeElement;const id=a&&a.getAttribute('aria-describedby');
            const t=id&&document.getElementById(id);return t?(t.getAttribute('role')+':'+t.textContent.trim()):null})()`);
        assert.equal(described, 'tooltip:' + VERSE, `the focused reference is not described by the tooltip for a screen reader (${described})`);
        await key(s, 'Escape', 'Escape', 27);
        await s.sleep(200);
        assert.equal(await s.ev(TOOLTIP), null, 'Escape did not hide the verse tooltip');
        assert.ok(await s.ev(FOCUSED_REF), 'Escape moved focus off the reference');
        // Show it again, then move focus away with a click on plain answer text: the tooltip must go with the focus.
        await tab(s); await key(s, 'Tab', 'Tab', 9, 8);   // Tab then Shift+Tab: back on a reference, focus event again
        assert.ok(await s.ev(FOCUSED_REF), 'Tab then Shift+Tab did not come back to a reference');
        assert.equal(await waitTooltip(s), VERSE, 'coming back to the reference with Shift+Tab did not show the verse');
        const plain = await s.ev(PLAIN);
        assert.ok(plain, 'no plain answer text to click');
        await s.press(plain);
        await s.sleep(300);
        assert.equal(await s.ev(FOCUSED_REF), null, 'clicking plain text left focus on the reference');
        assert.equal(await s.ev(TOOLTIP), null, 'the tooltip stayed open after focus left the reference');
    } finally { await done(s); }
});

test('desktop: mouse hover still shows the verse and leaving hides it (control)', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'the multitudes');
        const pos = await s.ev(`(()=>{for(const e of document.querySelectorAll('span.text-amber-700')){
            if(!/Rom\\. i\\. 4/.test(e.textContent))continue;e.scrollIntoView({block:'center'});
            const r=e.getBoundingClientRect();if(r.width&&r.height)return {x:r.left+r.width/2,y:r.top+r.height/2};}return null})()`);
        assert.ok(pos, 'no "Rom. i. 4" reference to hover');
        await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: pos.x, y: pos.y });
        assert.equal(await waitTooltip(s), VERSE, 'hovering the reference did not show the verse');
        await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: 2, y: 2 });
        await s.sleep(200);
        assert.equal(await s.ev(TOOLTIP), null, 'moving the mouse away did not hide the verse');
    } finally { await done(s); }
});

test('phone: tapping a reference shows the verse; tapping plain text hides it (control)', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'the multitudes');
        await s.press(await s.centreOf('button[title^="View Source"], button[title^="Open:"]'));
        await s.sleep(400);
        const pos = await s.ev(`(()=>{for(const e of document.querySelectorAll('span.text-amber-700')){
            if(!/Rom\\. i\\. 4/.test(e.textContent))continue;e.scrollIntoView({block:'center'});
            const r=e.getBoundingClientRect();if(r.width&&r.height)return {x:r.left+r.width/2,y:r.top+r.height/2};}return null})()`);
        assert.ok(pos, 'no "Rom. i. 4" reference to tap on the phone after opening the citation');
        await s.press(pos);
        assert.equal(await waitTooltip(s), VERSE, 'tapping the reference did not show the verse');
        const plain = await s.ev(PLAIN);
        assert.ok(plain, 'no plain answer text to tap');
        await s.press(plain);
        await s.sleep(300);
        assert.equal(await s.ev(TOOLTIP), null, 'tapping plain text did not hide the verse');
    } finally { await done(s); }
});
