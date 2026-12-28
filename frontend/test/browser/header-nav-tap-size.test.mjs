// What a visitor saw: the header's About and Who We Are buttons were bare text in a 12 px font with no padding, about
// 16 px tall, so on a phone a thumb often missed them or hit the wrong one.  They are now at least 24 px tall (the
// WCAG 2.2 minimum target size) and still no taller than the title block, so a one-row header bar does not grow.
// Checked on a phone and a desktop.  The keyboard focus ring already showed on main (Chrome's own); its test guards
// that the fix keeps it.  Not seen here: the Sign In button, because the harness refuses the sign-in script, so
// nothing below compares the buttons with Sign In or checks the right-hand group's width.
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/header-nav-tap-size.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS } from './harness.mjs';

const MIN = 24; // px, WCAG 2.2 success criterion 2.5.8 (target size, minimum)
const NAMES = ['About', 'Who We Are'];

const box = (s, name) => s.ev(`(()=>{for(const b of document.querySelectorAll('.header-container button')){
    if(b.textContent.trim()!==${JSON.stringify(name)})continue;const r=b.getBoundingClientRect();
    if(r.width===0||r.height===0)continue;return {w:r.width,h:r.height,top:r.top,bottom:r.bottom};}return null})()`);

// The title block on the left sets the bar's height; a nav button taller than it would make the whole bar taller.
// Heights, not positions: on a narrow phone the right-hand group may sit on a second row (draft #48).
const titleBlock = (s) => s.ev(`(()=>{const r=document.querySelector('.header-left').getBoundingClientRect();return {top:r.top,bottom:r.bottom}})()`);

// Let the page finish its own requests before the browser closes; a request answered after close fails the next test.
const done = async (s) => { await s.sleep(500); await s.close(); };

// A colour with alpha 0 draws nothing: Tailwind's focus:outline-none is a 2 px TRANSPARENT outline.
const visible = (c) => { const m = /rgba?\(([^)]*)\)/.exec(c || ''); if (!m) return c !== 'transparent'; const p = m[1].split(/[ ,\/]+/).filter(Boolean); return p.length < 4 || parseFloat(p[3]) > 0; };
// A box-shadow string is not a ring by being there: focus:ring-0 leaves "0px 0px 0px 0px" shadows that draw nothing.
// A shadow draws something only with a visible colour and a blur, a spread or an offset above zero.
const shadowShows = (sh) => {
    if (!sh || sh === 'none') return false;
    const parts = []; let depth = 0, cur = '';
    for (const ch of sh) { if (ch === '(') depth++; if (ch === ')') depth--; if (ch === ',' && depth === 0) { parts.push(cur); cur = ''; } else cur += ch; }
    parts.push(cur);
    return parts.some((p) => {
        const colour = (/(rgba?\([^)]*\))/.exec(p) || [])[1] || 'rgb(0, 0, 0)';
        const lengths = p.replace(/rgba?\([^)]*\)/, '').match(/-?[\d.]+px/g) || [];
        return visible(colour) && lengths.some((l) => Math.abs(parseFloat(l)) > 0);
    });
};

const tab = async (s) => {
    for (const type of ['rawKeyDown', 'keyUp'])
        await s.send('Input.dispatchKeyEvent', { type, key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9 });
    await s.sleep(30);
};

for (const [label, size] of [['phone', PHONE], ['desktop', DESKTOP]]) {
    test(`${label}: About and Who We Are are at least ${MIN} px in each direction`, async () => {
        const s = await openSite({ size, api: { ...BOOKS } });
        try {
            let checked = 0;
            for (const name of NAMES) {
                const b = await box(s, name);
                assert.ok(b, `${label}: no visible "${name}" button in the header`);
                assert.ok(b.h >= MIN, `${label}: "${name}" is ${b.h.toFixed(1)} px tall, under ${MIN}`);
                assert.ok(b.w >= MIN, `${label}: "${name}" is ${b.w.toFixed(1)} px wide, under ${MIN}`);
                const t = await titleBlock(s);
                assert.ok(b.h <= t.bottom - t.top + 0.5, `${label}: "${name}" is ${b.h.toFixed(1)} px tall, taller than the title block (${(t.bottom - t.top).toFixed(1)} px), so the header bar grows`);
                checked++;
            }
            assert.equal(checked, NAMES.length, 'not every button was measured');
        } finally { await done(s); }
    });

    test(`${label}: the keyboard focus ring shows on About and Who We Are`, async () => {
        const s = await openSite({ size, api: { ...BOOKS } });
        try {
            const seen = {};
            for (let k = 0; k < 25 && Object.keys(seen).length < NAMES.length; k++) {
                await tab(s);
                const f = await s.ev(`(()=>{const e=document.activeElement;if(!e||!e.closest('.header-container'))return null;
                    const c=getComputedStyle(e);return {t:e.textContent.trim(),o:c.outlineStyle,ow:c.outlineWidth,oc:c.outlineColor,sh:c.boxShadow}})()`);
                if (f && NAMES.includes(f.t)) seen[f.t] = f;
            }
            for (const name of NAMES) {
                const f = seen[name];
                assert.ok(f, `${label}: Tab never reached "${name}"`);
                const ring = (f.o !== 'none' && parseFloat(f.ow) > 0 && visible(f.oc)) || shadowShows(f.sh);
                assert.ok(ring, `${label}: "${name}" shows no focus ring when reached with Tab (${JSON.stringify(f)})`);
            }
        } finally { await done(s); }
    });
}
