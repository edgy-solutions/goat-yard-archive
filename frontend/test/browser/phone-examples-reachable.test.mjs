// What a visitor sees: before asking anything, the page offers three example questions as large cards.  On a phone the
// cards are stacked, so they reach well below the search bar, and the area they sit in does not scroll.  On a
// 320 x 568 phone every card is under the search bar or below the screen; on a 390 x 844 phone the third is.  A
// visitor cannot swipe them into view, so the cards that are cut off cannot be read or tapped.
// Each test swipes up over the opening screen, as a visitor would (a finger drag made of touch events on a phone; the
// mouse wheel on a desktop), until the last example card is wholly between the header and the search bar, then taps it
// and checks that its question is the one searched for.  Input.synthesizeScrollGesture with touch is not used: in
// headless Chrome it scrolled nothing even where a finger drag scrolled 178 px, so a test built on it fails on the fix.
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/phone-examples-reachable.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS, cannedAnswer } from './harness.mjs';

const SMALL = { width: 320, height: 568, mobile: true };
const SAFARI = { width: 390, height: 664, mobile: true }; // a 390 x 844 phone less the browser's own bars
const LAST_Q = 'What does Gill say about the Garden?';
const done = async (s) => { await s.sleep(500); await s.close(); };

// The last example card against the header's bottom and the search bar's top (its fade included).
const GEOM = `(()=>{const c=[...document.querySelectorAll('.content-wrapper-responsive button')].find(b=>b.textContent.includes(${JSON.stringify(LAST_Q)}));
  const bar=document.querySelector('div.absolute.bottom-0.pointer-events-none.z-20');const hd=document.querySelector('.header-container');
  if(!c||!bar||!hd)return null;const r=c.getBoundingClientRect();
  return {top:Math.round(r.top),bottom:Math.round(r.bottom),x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),
    bar:Math.round(bar.getBoundingClientRect().top),header:Math.round(hd.getBoundingClientRect().bottom)}})()`;
const inView = (g) => g.top >= g.header - 1 && g.bottom <= g.bar + 1;

// One upward swipe of 120 px starting at (x, y).
const swipe = async (s, mobile, x, y) => {
    if (!mobile) return s.send('Input.dispatchMouseEvent', { type: 'mouseWheel', x, y, deltaX: 0, deltaY: 120 });
    await s.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y: y + 60 }] });
    for (let k = 1; k <= 12; k++) { await s.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y: y + 60 - 10 * k }] }); await s.sleep(16); }
    await s.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
};

for (const [name, size] of [['320 x 568 phone', SMALL], ['390 x 664 phone', SAFARI], ['390 x 844 phone', PHONE], ['desktop', DESKTOP]]) {
    test(`${name}: the last example question can be brought into view and tapped`, async () => {
        const s = await openSite({ size, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] } });
        try {
            let g = null;
            for (let k = 0; k < 30 && !g; k++) { await s.sleep(100); g = await s.ev(GEOM); }
            assert.ok(g, `${name}: the example questions are not on the page`);
            const first = g;
            // The top of the opening screen (its heading) must not be cut off either: scrolling cannot reach content pushed
            // above the top of a scroll box, as centring with justify-center does when the content is taller than the box.
            const h2 = await s.ev(`(()=>{const h=[...document.querySelectorAll('.content-wrapper-responsive h2')].find(e=>e.textContent.includes('The Library is Open'));return h?Math.round(h.getBoundingClientRect().top):null})()`);
            assert.ok(h2 !== null, `${name}: the opening heading is not on the page`);
            assert.ok(h2 >= g.header - 1, `${name}: the opening heading starts at ${h2}, above the header's bottom at ${g.header}`);
            // Where the opening screen fits (a desktop), it stays centred in its room, as it was: the room runs from the top
            // of its box to the top of the search bar; the block runs from its first line to the bottom of the cards.
            const c = await s.ev(`(()=>{const h=[...document.querySelectorAll('.content-wrapper-responsive h2')].find(e=>e.textContent.includes('The Library is Open'));
              const inner=h.parentElement;const box=h.closest('.overflow-y-auto')||inner;const bar=document.querySelector('div.absolute.bottom-0.pointer-events-none.z-20');
              const top=inner.firstElementChild.getBoundingClientRect().top,bottom=inner.lastElementChild.getBoundingClientRect().bottom;
              const rt=box.getBoundingClientRect().top,rb=bar.getBoundingClientRect().top;
              return {fits:bottom-top<=rb-rt,block:Math.round((top+bottom)/2),room:Math.round((rt+rb)/2),top:Math.round(top),bottom:Math.round(bottom),rt:Math.round(rt),rb:Math.round(rb)}})()`);
            if (c.fits) assert.ok(Math.abs(c.block - c.room) <= 2, `${name}: the opening screen (${c.top}..${c.bottom}) is not centred in its room (${c.rt}..${c.rb}): centre ${c.block}, room centre ${c.room}`);
            if (!size.mobile) assert.ok(c.fits, `${name}: the opening screen (${c.top}..${c.bottom}) does not fit its room (${c.rt}..${c.rb}), so its centring was not checked`);
            // The room starts where it always did below the header (the centring above cannot see its top move): 52 px on a
            // phone and 56 on a desktop, the gap measured on the parent commit 4b9ab8e at these four sizes.
            const gap = size.mobile ? 52 : 56;
            assert.ok(Math.abs(c.rt - g.header - gap) <= 1, `${name}: the opening screen's room starts ${c.rt - g.header} px below the header, not ${gap} as before`);
            // Swipe up over the middle of the opening screen, as a visitor would, until the card is in view.
            for (let k = 0; k < 8 && !inView(g); k++) {
                const x = Math.round(size.width / 2), y = Math.round((g.header + g.bar) / 2);
                await swipe(s, size.mobile, x, y);
                await s.sleep(250);
                g = await s.ev(GEOM);
            }
            assert.ok(inView(g), `${name}: the last example card stays at ${g.top}..${g.bottom} (it was at ${first.top}..${first.bottom}); the header ends at ${g.header} and the search bar starts at ${g.bar}`);
            await s.press({ x: g.x, y: g.y });
            let call = null;
            for (let k = 0; k < 100 && !call; k++) { await s.sleep(100); call = s.apiCalls.find((c) => c.path === '/api/search'); }
            assert.ok(call, `${name}: tapping the last example card searched for nothing`);
            assert.ok(String(call.body).includes(LAST_Q), `${name}: tapping the last example card searched for ${call.body}`);
        } finally { await done(s); }
    });
}
