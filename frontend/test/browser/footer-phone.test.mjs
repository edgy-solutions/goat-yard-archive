// What a visitor sees: on a phone, tapping "Privacy", "Terms" or "Write to us" under the search box does nothing.
// The three buttons sit inside the floating search bar's wrapper, which is `pointer-events-none` so the answer
// behind it can be scrolled; only the search pill turns pointer events back on, so a tap on the footer passes
// through to the page behind.  On a desktop the same three buttons are in the scan pane's footer and work.
//   npm run build && node --test --test-concurrency=1 test/browser/footer-phone.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS } from './harness.mjs';

const OPENS = [
    ['Privacy', 'Privacy Policy'],
    ['Terms', 'Terms of Use'],
    ['Write to us', 'Write to us'],
];
// The heading of whatever overlay is showing (the Privacy and Terms pages, or the Write to us form).
const OVERLAY_HEADING = `(()=>{const h=document.querySelector('.fixed.inset-0 h1, .fixed.inset-0 h3');return h?h.textContent.trim():null})()`;

for (const size of [PHONE, DESKTOP]) {
    const where = size.mobile ? 'phone' : 'desktop';
    for (const [label, heading] of OPENS) {
        test(`${where}: a tap on the footer's "${label}" lands on it and opens ${heading}`, async () => {
            const s = await openSite({ size, api: { ...BOOKS } });
            try {
                const c = await s.centreOf('footer button', label);
                assert.ok(c, `"${label}" is not visible in a footer`);
                const hit = await s.ev(`(()=>{const e=document.elementFromPoint(${c.x},${c.y});return e?e.textContent.trim():null})()`);
                assert.equal(hit, label, `the element under the centre of "${label}" is not the button`);
                assert.equal(await s.ev(OVERLAY_HEADING), null, 'an overlay was showing before the tap');
                await s.press(c);
                assert.equal(await s.ev(OVERLAY_HEADING), heading, `a tap on "${label}" did not open ${heading}`);
            } finally {
                await s.close();
            }
        });
    }
}

// The fix turns pointer events back on for the footer's buttons only: the rest of the strip, between and around
// them, must still let a touch through to the answer behind, as the bar around it always did.
test('phone: the footer strip outside its buttons still lets a touch through', async () => {
    const s = await openSite({ size: PHONE, api: { ...BOOKS } });
    try {
        const r = await s.ev(`(()=>{const f=[...document.querySelectorAll('footer')].find(f=>{const r=f.getBoundingClientRect();
            return r.width>0&&r.height>0});if(!f)return null;const r=f.getBoundingClientRect();
            return {x:r.left+3,y:r.top+r.height/2,buttons:f.querySelectorAll('button').length}})()`);
        assert.ok(r, 'no footer is showing at phone width');
        assert.equal(r.buttons, 4, 'the footer showing is not the one with Privacy, Terms, Write to us and Email updates');
        const inFooter = await s.ev(`(()=>{const e=document.elementFromPoint(${r.x},${r.y});return e?!!e.closest('footer'):'nothing there'})()`);
        assert.equal(inFooter, false, 'a touch on the footer strip beside its buttons is caught by the footer');
    } finally {
        await s.close();
    }
});
