// What a visitor sees: with a passage open, the passage pane runs on under the search bar at the bottom of the
// screen.  The page sets aside a fixed 96 px for that bar, but the bar (search box, the "Library Index" line and, on a
// phone, the copyright/Privacy/Terms footer) is taller: about 190 px on a phone and 140 px on a desktop.  The passage
// makes up for it with 15rem of empty space at its end, so the last line can still be scrolled clear, but the text in
// the middle of the pane runs under the bar.  On a 320 x 568 phone that leaves about two lines of the passage
// showing between the pane's title and the bar.
// Each test opens the passage and checks that the passage's scroll box ends where the bar begins, so no part of it is
// under the bar, and that the end of the passage's last sentence can still be scrolled into view.
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/evidence-under-search-bar.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const SMALL = { width: 320, height: 568, mobile: true };
const SAFARI = { width: 390, height: 664, mobile: true }; // a 390 x 844 phone less the browser's own bars
const done = async (s) => { await s.sleep(500); await s.close(); };

// The passage's scroll box, the bar's top edge (its fade included), and the passage's last sentence.
const GEOM = `(()=>{const sc=document.getElementById('evidence-scroll-container');
  const bar=document.querySelector('div.absolute.bottom-0.pointer-events-none.z-20');
  if(!sc||!bar)return null;const r=sc.getBoundingClientRect(),b=bar.getBoundingClientRect();
  const last=document.getElementById('MATTHEW_5_1_S40');const l=last?last.getBoundingClientRect():null;
  const lh=parseFloat(getComputedStyle(sc).lineHeight)||20;
  return {top:Math.round(r.top),bottom:Math.round(r.bottom),bar:Math.round(b.top),lh,
    last:l?{top:Math.round(l.top),bottom:Math.round(l.bottom)}:null,
    textTop:Math.round(r.top+parseFloat(getComputedStyle(sc).paddingTop))}})()`;
const TO_END = `(()=>{const sc=document.getElementById('evidence-scroll-container');sc.scrollTop=sc.scrollHeight;return sc.scrollTop})()`;

async function openPassage(s) {
    await askAndWait(s, 'the multitudes');
    const open = await s.centreOf('button[title^="View Source"], button[title^="Open:"]');
    assert.ok(open, 'no button opens the passage');
    await s.press(open);
    for (let k = 0; k < 30 && !(await s.ev(GEOM)); k++) await s.sleep(100);
    await s.sleep(1200); // the passage slides in
}

async function check(s, label) {
    const g = await s.ev(GEOM);
    assert.ok(g, `${label}: the passage or the search bar is not on the page`);
    const shown = Math.max(0, Math.min(g.bottom, g.bar) - g.textTop);
    console.log(`${label}: passage box ${g.top}..${g.bottom}, bar from ${g.bar}; passage text a visitor can see: ${shown} px (${(shown / g.lh).toFixed(1)} lines)`);
    assert.ok(g.bottom <= g.bar + 1,
        `${label}: the passage's scroll box runs ${g.bottom - g.bar} px under the search bar (box ${g.top}..${g.bottom}, bar from ${g.bar})`);
    await s.ev(TO_END);
    await s.sleep(300);
    const e = await s.ev(GEOM);
    assert.ok(e.last, `${label}: the passage's last sentence is not on the page`);
    assert.ok(e.last.bottom <= e.bar + 1 && e.last.bottom <= e.bottom + 1 && e.last.bottom >= e.textTop,
        `${label}: scrolled to the end, the end of the last sentence (${e.last.top}..${e.last.bottom}) is not in view (text from ${e.textTop}, box to ${e.bottom}, bar from ${e.bar})`);
}

for (const [name, size] of [['320 x 568 phone', SMALL], ['390 x 664 phone', SAFARI], ['390 x 844 phone', PHONE], ['desktop', DESKTOP]]) {
    test(`${name}: no part of the open passage is under the search bar, and its end can be scrolled into view`, async () => {
        const s = await openSite({ size, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] } });
        try {
            await openPassage(s);
            await check(s, name);
        } finally { await done(s); }
    });
}

test('turned or resized with the passage open: the passage still ends where the search bar begins', async () => {
    const s = await openSite({ size: PHONE, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] } });
    try {
        await openPassage(s);
        await s.send('Emulation.setDeviceMetricsOverride', { width: SMALL.width, height: SMALL.height, deviceScaleFactor: 1, mobile: true });
        await s.sleep(800);
        await check(s, 'resized 390 x 844 to 320 x 568');
    } finally { await done(s); }
});
