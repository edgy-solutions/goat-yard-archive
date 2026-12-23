// What a visitor sees: the verse tooltip over a Bible reference ("Rom. i. 4") is placed as if it were always 320 px
// wide and 150 px tall.  On a screen narrower than 352 px it starts off the left edge, so the start of every line is
// cut off.  A short verse makes a narrower box, and near an edge its arrow can point from empty space beside it.  A
// long verse is taller than 150 px, so close to the top of the screen it runs off the top.
// The test shows the verse over references at the left and right of the text and near the top, middle and bottom
// of the visible text, with a short and a long verse, on a 320 px phone, a 390 px phone and a desktop.  Each time the box
// must lie wholly on screen, not cover the reference, and have its arrow inside it, on the side facing the reference,
// within a few px of the reference's centre.  References are pressed only where a visitor can see and press them.
// Three more tests: a long verse over a reference near the top of the answer, a little more than 150 px down; a verse
// that arrives while its box shows "Loading..." (the box is placed again, at the verse's width); and text taller than
// the room either side of the reference (the box covers the reference then, but stays on screen).
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/tooltip-fits-screen.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const SHORT = 'Jesus wept.';
const LONG = ('Then were the king\'s scribes called at that time in the third month, that is, the month Sivan, on the ' +
    'three and twentieth day thereof; and it was written according to all that Mordecai commanded unto the Jews, and ' +
    'to the lieutenants, and the deputies and rulers of the provinces which are from India unto Ethiopia, an hundred ' +
    'twenty and seven provinces, unto every province according to the writing thereof, and unto every people after ' +
    'their language, and to the Jews according to their writing, and according to their language.');
const SMALL_PHONE = { width: 320, height: 568, mobile: true };

const api = (verse) => new Proxy({ ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] }, {
    get: (t, k) => (typeof k === 'string' && k.startsWith('/api/verse/')) ? () => [200, { ref: 'X 1:1', text: verse }] : t[k],
});
const done = async (s) => { await s.sleep(500); await s.close(); };

// Every visible "Rom. i. 4" trigger (the focusable span), with its index among all of them.
const REFS = `[...document.querySelectorAll('span[tabindex="0"]')].filter(e=>/^Rom\\. i\\. 4/.test(e.textContent.trim()))`;
// Scroll reference i to `block` and return its box, or null when it has no box.
const place = (i, block) => `(()=>{const e=${REFS}[${i}];if(!e)return null;if(${JSON.stringify(block)}!=='none')e.scrollIntoView({block:${JSON.stringify(block)},behavior:'instant'});
    const r=e.getBoundingClientRect();return r.width&&r.height?{x:r.left+r.width/2,y:r.top+r.height/2,left:r.left,right:r.right,top:r.top,bottom:r.bottom}:null})()`;
const BOX = `(()=>{const t=document.querySelector('body > div[role="tooltip"]');if(!t)return null;const r=t.getBoundingClientRect();
    const a=t.lastElementChild.getBoundingClientRect();return {text:t.firstChild?t.firstChild.textContent:'',left:r.left,right:r.right,
    top:r.top,bottom:r.bottom,ax:a.left+a.width/2,ay:a.top+a.height/2,vw:document.documentElement.clientWidth,vh:window.innerHeight}})()`;

// Scroll reference i to `block`, then measure until it holds still: the page runs smooth scrolls of its own.
// What is under the centre of reference i: true when it is the reference itself, else a short description.
const HIT = (i) => `(()=>{const e=${REFS}[${i}];if(!e)return 'gone';const r=e.getBoundingClientRect();
    const h=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);if(h&&(h===e||e.contains(h)))return true;
    return h?(h.tagName+'.'+String(h.className).slice(0,60)):'nothing'})()`;
// The part of reference i's scroller a visitor can see and press: the longest run of heights, down the reference's
// centre line where the topmost thing painted is inside the scroller (the header and the floating search bar cover the
// rest; the bar's backdrop lets a tap through but hides what is under it, so every element counts while measuring).
// Reference i is scrolled so its centre sits near the top, middle or bottom of that run.
const INBAND = (i, frac) => `(()=>{const e=${REFS}[${i}];let p=e.parentElement;while(p&&!(p.scrollHeight>p.clientHeight&&/(auto|scroll)/.test(getComputedStyle(p).overflowY)))p=p.parentElement;
    p=p||document.scrollingElement;const st=document.createElement('style');st.textContent='*{pointer-events:auto!important}';document.head.appendChild(st);const r=e.getBoundingClientRect(),pr=p.getBoundingClientRect(),x=r.left+r.width/2;
    let best=[0,-1],a=null;for(let y=Math.max(0,pr.top);y<=Math.min(innerHeight-1,pr.bottom)+2;y+=2){const h=y<=Math.min(innerHeight-1,pr.bottom)?document.elementFromPoint(x,y):null;
      const ok=h&&p.contains(h);if(ok&&a===null)a=y;if(!ok&&a!==null){if(y-2-a>best[1]-best[0])best=[a,y-2];a=null}}
    st.remove();const m=r.height,lo=best[0]+m,hi=best[1]-m;if(hi<=lo)return {band:best,dy:null};
    const target=lo+(hi-lo)*${frac};const dy=(r.top+r.height/2)-target;p.scrollBy({top:dy,behavior:'instant'});return {band:best,dy}})()`;
const FRAC = { start: 0, center: 0.5, end: 1 };
/** Reference i scrolled to the top, middle or bottom of the part of its scroller a visitor can press. */
async function reachable(s, i, block) {
    const where = await s.ev(INBAND(i, FRAC[block]));
    const t = await settle(s, i, 'none'), hit = await s.ev(HIT(i));
    return { t, hit, band: where && where.band };
}
async function settle(s, i, block) {
    let t = await s.ev(place(i, block));
    for (let k = 0; k < 20; k++) {
        await s.sleep(150);
        const u = await s.ev(place(i, 'none'));
        if (!t || !u) return u;
        if (Math.abs(u.x - t.x) < 0.5 && Math.abs(u.y - t.y) < 0.5) return u;
        t = u;
    }
    return null;
}
async function show(s, size, at) {
    if (size.mobile) await s.press({ x: at.x, y: at.y });
    else { await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: at.x, y: at.y }); await s.sleep(150); }
    let b = null;
    for (let k = 0; k < 40 && !(b && !/Loading/.test(b.text)); k++) { await s.sleep(100); b = await s.ev(BOX); }
    return b;
}
async function hide(s, size) {
    if (size.mobile) await s.ev('document.activeElement && document.activeElement.blur()');
    else await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: 1, y: 1 });
    for (let k = 0; k < 20 && (await s.ev(BOX)); k++) await s.sleep(50);
}

/** What is wrong with box b shown for trigger t, or [] if nothing is. */
function faults(b, t) {
    const f = [], r = (v) => Math.round(v);
    if (b.left < 0 || b.right > b.vw) f.push(`box runs off the side (${r(b.left)}..${r(b.right)} of ${b.vw})`);
    if (b.top < 0 || b.bottom > b.vh) f.push(`box runs off the top or bottom (${r(b.top)}..${r(b.bottom)} of ${b.vh})`);
    const above = b.bottom <= t.top + 1, below = b.top >= t.bottom - 1;
    if (!above && !below) f.push(`box covers the reference (box ${r(b.top)}..${r(b.bottom)}, ref ${r(t.top)}..${r(t.bottom)})`);
    if (b.ax < b.left + 4 || b.ax > b.right - 4) f.push(`arrow outside the box (arrow x ${r(b.ax)}, box ${r(b.left)}..${r(b.right)})`);
    else if (Math.abs(b.ax - t.x) > 4) f.push(`arrow ${r(b.ax - t.x)} px from the reference's centre`);
    if (above && b.ay < b.bottom - 8) f.push('box is above but its arrow is not at its bottom');
    if (below && b.ay > b.top + 8) f.push('box is below but its arrow is not at its top');
    return f;
}

for (const [name, size] of [['320 px phone', SMALL_PHONE], ['390 px phone', PHONE], ['desktop', DESKTOP]]) {
    for (const [vname, verse] of [['short', SHORT], ['long', LONG]]) {
        test(`${name}, ${vname} verse: the tooltip lies on screen with its arrow on the reference`, async () => {
            const s = await openSite({ size, api: api(verse) });
            try {
                await askAndWait(s, 'the multitudes');
                if (size.mobile) {
                    const open = await s.centreOf('button[title^="View Source"], button[title^="Open:"]');
                    assert.ok(open, 'no citation button to open the evidence on the phone');
                    await s.press(open);
                    await s.sleep(400);
                }
                // The leftmost and rightmost references (by centre, each measured scrolled to the middle).
                const n = await s.ev(`${REFS}.length`);
                assert.ok(n >= 10, `only ${n} references on the page`);
                const xs = [];
                for (let i = 0; i < n; i++) { const p = await settle(s, i, 'center'); if (p) xs.push([p.x, i]); }
                xs.sort((a, b) => a[0] - b[0]);
                const picks = [...new Set([xs[0][1], xs[xs.length - 1][1]])];
                const seen = [];
                for (const i of picks) for (const block of ['start', 'center', 'end']) {
                    const { t, hit, band } = await reachable(s, i, block);
                    assert.ok(t, `reference ${i} has no box, or never held still`);
                    assert.equal(hit, true, `reference ${i} (${block}) is under ${hit}, so it cannot be pressed (pressable band ${band})`);
                    const b = await show(s, size, t);
                    assert.ok(b, `no tooltip over reference ${i} (${block})`);
                    assert.equal(b.text, verse, `the tooltip over reference ${i} does not show the verse`);
                    const f = faults(b, t);
                    if (f.length) seen.push(`ref ${i} at ${Math.round(t.x)},${Math.round(t.y)} (${block}): ${f.join('; ')}`);
                    await hide(s, size);
                }
                assert.deepEqual(seen, [], seen.join('\n'));
            } finally { await done(s); }
        });
    }
}

// The answer pane sits just under the header.  A long verse over a reference there, a little more than 150 px from
// the top, was put above it and ran off the top of the screen.  Each paragraph of this answer cites "Rom. i. 4".
const ANS_REFS = `${REFS}.filter(e=>e.closest('.answer-pane-responsive'))`;
const apiAnswer = (verse) => new Proxy({ ...BOOKS, '/api/search': () => {
    const a = cannedAnswer(6);
    return [200, { ...a, answer: a.answer.replace(/mountain\./g, 'mountain, as in Rom. i. 4.') }];
} }, { get: (t, k) => (typeof k === 'string' && k.startsWith('/api/verse/')) ? () => [200, { ref: 'X 1:1', text: verse }] : t[k] });
// Scroll answer reference i so its top is at y (as near as the pane allows); return its box once it holds still.
const TO_Y = (i, y) => `(()=>{const e=${ANS_REFS}[${i}];if(!e)return null;const p=e.closest('.answer-pane-responsive');
    p.scrollBy({top:e.getBoundingClientRect().top-${y},behavior:'instant'});return true})()`;
const ansAt = (i) => `(()=>{const e=${ANS_REFS}[${i}];if(!e)return null;const r=e.getBoundingClientRect();
    const h=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);return {x:r.left+r.width/2,y:r.top+r.height/2,left:r.left,
    right:r.right,top:r.top,bottom:r.bottom,hit:!!h&&(h===e||e.contains(h))}})()`;

for (const [name, size] of [['320 px phone', SMALL_PHONE], ['390 px phone', PHONE], ['desktop', DESKTOP]]) {
    test(`${name}, long verse over a reference near the top of the answer: the tooltip lies on screen`, async () => {
        const s = await openSite({ size, api: apiAnswer(LONG) });
        try {
            await askAndWait(s, 'the multitudes');
            const n = await s.ev(`${ANS_REFS}.length`);
            assert.ok(n >= 3, `only ${n} references in the answer`);
            const seen = [];
            let tried = 0;
            for (let i = 0; i < n; i++) {
                await s.ev(TO_Y(i, 165));
                let t = null;
                for (let k = 0; k < 20; k++) {
                    await s.sleep(150);
                    const u = await s.ev(ansAt(i));
                    if (t && u && Math.abs(u.top - t.top) < 0.5) { t = u; break; }
                    t = u;
                }
                // Only a reference a visitor can press, a little more than 150 px from the top, is the case in hand.
                if (!t || !t.hit || t.top < 152 || t.top > 200) continue;
                tried++;
                const b = await show(s, size, t);
                assert.ok(b, `no tooltip over answer reference ${i}`);
                assert.equal(b.text, LONG, `the tooltip over answer reference ${i} does not show the verse`);
                const f = faults(b, t);
                if (f.length) seen.push(`answer ref ${i} at ${Math.round(t.x)},${Math.round(t.y)}: ${f.join('; ')}`);
                await hide(s, size);
            }
            assert.ok(tried >= 1, 'no answer reference could be placed 152..200 px from the top where it can be pressed');
            assert.deepEqual(seen, [], seen.join('\n'));
        } finally { await done(s); }
    });
}

async function openEvidence(s, size) {
    if (!size.mobile) return;
    const open = await s.centreOf('button[title^="View Source"], button[title^="Open:"]');
    assert.ok(open, 'no citation button to open the evidence on the phone');
    await s.press(open);
    await s.sleep(400);
}
const RIGHTMOST = `(()=>{const a=${REFS};let k=-1,x=-1;a.forEach((e,i)=>{const r=e.getBoundingClientRect();if(r.width&&r.left+r.width/2>x){x=r.left+r.width/2;k=i}});return k})()`;

// The verse arrives while its box already shows "Loading...": the box must be placed again for the verse, at the width
// the verse needs, not left where the short "Loading..." box was put (it then grew down over the reference).
for (const [name, size] of [['390 px phone', PHONE], ['desktop', DESKTOP]]) {
    test(`${name}, long verse arriving while the box shows Loading: the box is placed again for the verse`, async () => {
        let release;
        const gate = new Promise((r) => { release = r; });
        const slow = new Proxy({ ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] }, {
            get: (t, k) => (typeof k === 'string' && k.startsWith('/api/verse/'))
                ? async () => { await gate; return [200, { ref: 'X 1:1', text: LONG }]; } : t[k],
        });
        const s = await openSite({ size, api: slow });
        try {
            await askAndWait(s, 'the multitudes');
            await openEvidence(s, size);
            const i = await s.ev(RIGHTMOST);
            assert.ok(i >= 0, 'no reference on the page');
            await settle(s, i, 'center'); // the evidence may still be sliding in
            const { t, hit } = await reachable(s, i, 'center');
            assert.ok(t && hit === true, `reference ${i} cannot be pressed (${hit})`);
            if (size.mobile) await s.press({ x: t.x, y: t.y });
            else await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: t.x, y: t.y });
            let b = null;
            for (let k = 0; k < 40 && !(b && /Loading/.test(b.text)); k++) { await s.sleep(100); b = await s.ev(BOX); }
            assert.ok(b && /Loading/.test(b.text), 'the box never showed Loading');
            release();
            for (let k = 0; k < 40 && !(b && b.text === LONG); k++) { await s.sleep(100); b = await s.ev(BOX); }
            assert.ok(b && b.text === LONG, 'the verse never reached the box');
            await s.sleep(100);
            b = await s.ev(BOX);
            const f = faults(b, t);
            const want = Math.min(320, b.vw - 32), got = b.right - b.left;
            if (Math.abs(got - want) > 1) f.push(`box ${Math.round(got)} px wide; the verse needs the full ${want}`);
            assert.deepEqual(f, [], f.join('\n'));
        } finally { release(); await done(s); }
    });
}

// Text taller than the room above and below the reference (longer than any verse; a long note can be): the box
// cannot help covering the reference, but it stays on the screen.
test('320 px phone, text taller than the room either side: the box stays on screen', async () => {
    const TALL = [LONG, LONG, LONG].join(' ');
    const s = await openSite({ size: SMALL_PHONE, api: api(TALL) });
    try {
        await askAndWait(s, 'the multitudes');
        await openEvidence(s, SMALL_PHONE);
        const i = await s.ev(RIGHTMOST);
        await settle(s, i, 'center'); // the evidence may still be sliding in
        const { t, hit } = await reachable(s, i, 'center');
        assert.ok(t && hit === true, `reference ${i} cannot be pressed (${hit})`);
        const b = await show(s, SMALL_PHONE, t);
        assert.ok(b && b.text === TALL, 'the box does not show the text');
        assert.ok(b.bottom - b.top > Math.max(t.top, b.vh - t.bottom), `the text is not taller than the room (${b.bottom - b.top} px)`);
        const r = Math.round;
        assert.ok(b.left >= 0 && b.right <= b.vw && b.top >= 0 && b.bottom <= b.vh,
            `box ${r(b.left)}..${r(b.right)} x ${r(b.top)}..${r(b.bottom)} is not on the ${b.vw} x ${b.vh} screen`);
    } finally { await done(s); }
});
