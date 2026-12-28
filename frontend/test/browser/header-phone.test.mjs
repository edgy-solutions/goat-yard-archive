// What a visitor sees: on a phone the top bar is wider than the screen, so its right end is cut off: the Sign In
// button shows only its first letters at the screen's edge (or not at all on a narrow phone), and once signed in
// the account picture is clipped the same way.  On phones the title block and the About/Who We Are/Sign In group are
// both forbidden to shrink and the title may not wrap (frontend/src/index.css, "RESPONSIVE HEADER STYLES"), and the
// page's outer frame hides whatever sticks out, so nothing scrolls into view either.
//
// The Sign In button comes from Clerk, whose script the test site does not load, so each test puts a stand-in into
// the same slot: a <button> with the className read from Header.tsx, which is what Clerk's SignInButton renders.
// Widths depend on the font.  The test machine's fallback fonts are wide; with Arial-sized fonts the button still
// ends at about 408 px on a 390 px screen.  The checks below hold under any font: the bar's content must fit inside
// the bar, and the stand-in must be on screen.
//   npm run build && node --test --test-concurrency=1 test/browser/header-phone.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { openSite, PHONE, DESKTOP, BOOKS } from './harness.mjs';

const here = fileURLToPath(new URL('.', import.meta.url));
const header = readFileSync(`${here}../../src/components/Header.tsx`, 'utf8');
const m = header.match(/<SignInButton[^]*?<button className="([^"]+)"/);
assert.ok(m, 'Header.tsx: the Sign In button was not found');
const SIGN_IN_CLASS = m[1];

const measure = (s) => s.ev(`(()=>{
    const bar=document.querySelector('.header-container'); if(!bar) return null;
    const slot=document.querySelector('.header-separator').nextElementSibling;
    const b=document.createElement('button'); b.className=${JSON.stringify(SIGN_IN_CLASS)}; b.textContent='Sign In'; slot.appendChild(b);
    const R=e=>{const x=e.getBoundingClientRect();return {l:x.left,r:x.right,t:x.top,b:x.bottom}};
    const pr=parseFloat(getComputedStyle(bar).paddingRight);
    return {iw:innerWidth, sw:bar.scrollWidth, cw:bar.clientWidth, inner:bar.getBoundingClientRect().right-pr, h:bar.getBoundingClientRect().height, signIn:R(b), title:R(document.querySelector('.header-title')),
            nav:R(document.querySelector('.header-nav')), left:R(document.querySelector('.header-left')), right:R(document.querySelector('.header-right'))};
})()`);
const overlap = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;

for (const width of [320, 360, 390]) {
    test(`phone ${width} px: the top bar fits the screen and Sign In is wholly on it`, async () => {
        const s = await openSite({ size: { ...PHONE, width }, api: BOOKS });
        try {
            await s.sleep(400);
            const g = await measure(s);
            assert.ok(g, 'no top bar');
            assert.ok(g.sw <= g.cw + 1, `the top bar's content is ${g.sw} px wide in a ${g.cw} px bar`);
            assert.ok(g.signIn.r <= g.iw && g.signIn.l >= 0, `Sign In spans ${Math.round(g.signIn.l)}-${Math.round(g.signIn.r)} px on a ${g.iw} px screen`);
            assert.ok(!overlap(g.title, g.nav) && !overlap(g.title, g.signIn), 'the title runs into About/Who We Are or Sign In');
            assert.ok(g.inner - g.signIn.r <= 2, `Sign In ends ${Math.round(g.inner - g.signIn.r)} px short of the bar's right edge`);
            console.log(`# phone ${width}: top bar ${Math.round(g.h)} px tall`);
        } finally {
            await s.close();
        }
    });
}

// The control: on a desktop the bar stays one row, title on the left and the group on the right.
test('desktop: the top bar stays one row', async () => {
    const s = await openSite({ size: DESKTOP, api: BOOKS });
    try {
        await s.sleep(400);
        const g = await measure(s);
        assert.ok(g.right.t < g.left.b && g.left.t < g.right.b, 'the right-hand group has dropped below the title');
        assert.ok(g.signIn.r <= g.iw / 2 + 1, 'Sign In is not in the left pane');
        assert.ok(g.sw <= g.cw + 1, `the top bar's content is ${g.sw} px wide in a ${g.cw} px bar`);
    } finally {
        await s.close();
    }
});
