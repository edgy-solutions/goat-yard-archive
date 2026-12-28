// What a visitor could see: the gallery reuses a ScanPage for another volume's scan with the SAME page number
// (vol. 7 page 42 -> vol. 8 page 42).  The highlight canvas fades out over 300 ms (opacity transition) and still
// holds the OLD scan's boxes until draw() runs for the new scan, after the new picture loads.  This test samples
// every animation frame and counts frames where the old box is VISIBLE (computed opacity > 0.05 and alpha > 0 at the
// old box's centre):
//   W1 (fade-out): the 400 ms after the switch, while the new scan is held back: visible-old-box frames where the
//      img shows the new src, or has no decoded picture (naturalWidth 0).
//   W2 (fade-in): from the release of the new scan to 300 ms after its load event: visible-old-box frames where
//      the old box's place is not inside the new box.
//   W3: the new scan fails (404): no canvas over the "not available" note, and no visible old box from the error on.
// The probe asserts it took samples (more than 5): a probe that took none passes on nothing.  A control checks the
// new box is drawn at the end and the old one is gone.
//   npm run build && node --test --test-concurrency=1 test/browser/scan-old-boxes.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import zlib from 'node:zlib';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const crcTable = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc = (b) => { let c = 0xffffffff; for (const x of b) c = crcTable[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
const chunk = (type, data) => {
    const t = Buffer.concat([Buffer.from(type), data]);
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const sum = Buffer.alloc(4); sum.writeUInt32BE(crc(t));
    return Buffer.concat([len, t, sum]);
};
const PNG = (() => {
    // HB 20261224: the real scan size.  The gallery scales boxes by the picture's own natural size (F17), so the
    // boxes below (3360 x 5400 frame) land where intended only on a picture of that size.
    const W = 3360, H = 5400;
    const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(W, 0); ihdr.writeUInt32BE(H, 4); ihdr[8] = 8;
    const raw = Buffer.alloc((W + 1) * H, 255);
    for (let y = 0; y < H; y++) raw[y * (W + 1)] = 0;
    return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
        chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
})();

const CITES = ['Matthew 5:1', 'Mark 1:1'];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const U = (vol, page) => `/scans/vol${vol}_page${page}_image${vol}.png`;
// Scan coordinates are 3360 x 5400.  Clearly different places, not overlapping.
const BOX1 = { x: 300, y: 1000, w: 1200, h: 400 };
const BOX2 = { x: 1900, y: 3200, w: 1200, h: 400 };
const centre = (b) => ({ cx: b.x + b.w / 2, cy: b.y + b.h / 2 });
const inside = (p, b) => p.cx >= b.x && p.cx <= b.x + b.w && p.cy >= b.y && p.cy <= b.y + b.h;

/** vol. 8 page 42 is held back until release(ok) is called; ok=false answers 404. */
function build() {
    const answer = cannedAnswer(2);
    const base = answer.evidence[0];
    const sents = base.sentence_data;
    const boxes = [BOX1, BOX2];
    const vols = [7, 8];
    answer.evidence = [0, 1].map((i) => ({
        ...base, chunk_id: `chunk-${i}`, vol: vols[i], page: 42, verse_ref: CITES[i], citation: CITES[i],
        sentence_data: [sents[i]], content: sents[i].text,
        scan: [{ vol: vols[i], page: 42, boxes: [boxes[i]] }],
    }));
    const reqs = [];
    let gate = null;
    const scans = {};
    for (const vol of vols) for (let p = 41; p <= 43; p++) {
        const url = U(vol, p);
        scans[url] = async () => {
            reqs.push(url);
            if (gate && url === U(8, 42)) { const ok = await gate.promise; return ok ? [200, PNG, 'image/png'] : [404, 'Not Found', 'text/plain']; }
            return [200, PNG, 'image/png'];
        };
    }
    const hold = () => {
        let release; const promise = new Promise((r) => { release = r; });
        gate = { promise };
        return release;
    };
    return { api: { ...BOOKS, '/api/search': () => [200, answer] }, scans, reqs, hold };
}

async function until(fn, ms) {
    let v;
    for (let t = 0; t < ms; t += 50) { v = await fn(); if (v) return v; await sleep(50); }
    return v;
}

async function openPassage(s, cite, phone) {
    if (phone) {
        const back = await s.centreOf('button', '← Back to Chat');
        if (back) await s.press(back);
    }
    await s.ev(`document.querySelector('button[title^="View Source"][title*="${cite.toUpperCase()}"]')?.scrollIntoView({block:'center'})`);
    const btn = await s.centreOf('button[title^="View Source"]', cite.toUpperCase());
    assert.ok(btn, `no citation button for ${cite}`);
    await s.press(btn);
    if (phone) {
        await s.ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'View Scan →')?.scrollIntoView({block:'center'})`);
        const open = await s.centreOf('button', 'View Scan →');
        assert.ok(open, 'no "View Scan" button on the phone');
        await s.press(open);
    }
}

/** One look at page 42's canvas: alpha at the old and new box centres (scan coords -> canvas pixels), computed opacity. */
const SNAP = `(()=>{
    const P1 = ${JSON.stringify(centre(BOX1))}, P2 = ${JSON.stringify(centre(BOX2))};
    const host = document.getElementById('gallery-page-42');
    if (!host) return { host: false };
    const img = host.querySelector('img'), cv = host.querySelector('canvas');
    const alphaAt = (p) => { if (!cv || !cv.width || !cv.height) return -1;
        const x = Math.min(cv.width - 1, Math.max(0, Math.round(p.cx / 3360 * cv.width)));
        const y = Math.min(cv.height - 1, Math.max(0, Math.round(p.cy / 5400 * cv.height)));
        return cv.getContext('2d').getImageData(x, y, 1, 1).data[3]; };
    return { host: true, canvases: host.querySelectorAll('canvas').length,
        opacity: cv ? parseFloat(getComputedStyle(cv).opacity) : 0, a1: alphaAt(P1), a2: alphaAt(P2),
        src: img ? img.currentSrc : null, complete: img ? img.complete : null, nw: img ? img.naturalWidth : null,
        note: /not available/i.test(host.textContent) };
})()`;

/** Install the per-frame sampler (and load / error stamps for the page-42 picture). */
const INSTALL = `(()=>{
    window.__S = []; window.__stop = false; window.__tLoad = null; window.__tErr = null;
    document.addEventListener('load', (e) => { if (e.target && e.target.tagName === 'IMG' && /vol8_page42/.test(e.target.src)) window.__tLoad = performance.now(); }, true);
    document.addEventListener('error', (e) => { if (e.target && e.target.tagName === 'IMG' && /vol8_page42/.test(e.target.src)) window.__tErr = performance.now(); }, true);
    const SNAP = () => ${SNAP};
    const tick = () => { try { const o = SNAP(); o.t = performance.now(); window.__S.push(o); } catch (e) { window.__S.push({ t: performance.now(), err: String(e) }); }
        if (!window.__stop) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
    return true;
})()`;

const VIS = 0.05;
const show = (f) => `t=${f.t.toFixed(0)} opacity=${f.opacity} a1=${f.a1} a2=${f.a2} src=${f.src} complete=${f.complete} nw=${f.nw}`;

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    for (const outcome of ['loads', 'fails']) {
        test(`${name}: another volume, same page number, new scan ${outcome}: the old scan's boxes are never visible`, async () => {
            const phone = size.mobile;
            const { api, scans, reqs, hold } = build();
            const s = await openSite({ size, api, scans });
            try {
                await askAndWait(s, 'the multitudes');
                if (phone) {
                    await s.ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'View Scan →')?.scrollIntoView({block:'center'})`);
                    const open = await s.centreOf('button', 'View Scan →');
                    assert.ok(open, 'no "View Scan" button on the phone');
                    await s.press(open);
                }
                // 1. P1's box is drawn: ink at its centre, none outside any box.
                const probe = (cx, cy) => s.ev(`(()=>{ const cv = document.querySelector('#gallery-page-42 canvas'); if (!cv || !cv.width) return -1;
                    return cv.getContext('2d').getImageData(Math.round(${cx} / 3360 * cv.width), Math.round(${cy} / 5400 * cv.height), 1, 1).data[3]; })()`);
                const p1 = centre(BOX1), p2 = centre(BOX2);
                const drawn = await until(async () => (await probe(p1.cx, p1.cy)) > 0, 6000);
                assert.ok(drawn, 'vol. 7 page 42: the highlight box was never drawn at its centre');
                assert.equal(await probe(3200, 5200), 0, 'ink outside any box on vol. 7 page 42');
                assert.equal(await probe(p2.cx, p2.cy), 0, 'ink at the second passage\'s box place on vol. 7 page 42');
                const src0 = (await s.ev(SNAP)).src;
                assert.match(src0 || '', /vol7_page42/, 'page 42 is not the vol. 7 scan');
                assert.ok(!inside(p1, BOX2), 'the two boxes overlap: the probe cannot tell them apart');

                // 2. Switch to P2, its scan held.
                const release = hold();
                assert.equal(await s.ev(INSTALL), true);
                await s.ev('window.__t0 = performance.now()');
                await openPassage(s, CITES[1], phone);
                await until(async () => reqs.includes(U(8, 42)), 4000);
                assert.ok(reqs.includes(U(8, 42)), `the vol. 8 page 42 scan was never requested (saw ${JSON.stringify(reqs)})`);
                // 3. W1: 400 ms after the switch.  The press itself takes time, so mark the switch at the new src.
                await until(async () => /vol8_page42/.test((await s.ev(SNAP)).src || ''), 4000);
                await s.ev('window.__t1 = performance.now()');
                await sleep(700);
                const held = await s.ev(SNAP);
                assert.ok(!(held.complete && held.nw > 0), 'the held scan loaded before it was released');

                // 4. Release (or fail) the scan; sample until 300 ms after its load / error event.
                await s.ev('window.__t2 = performance.now()');
                release(outcome === 'loads');
                const stamp = outcome === 'loads' ? '__tLoad' : '__tErr';
                const got = await until(async () => await s.ev(`window.${stamp}`), 6000);
                assert.ok(got, `no ${outcome === 'loads' ? 'load' : 'error'} event for vol. 8 page 42`);
                await sleep(500);
                await s.ev('window.__stop = true');
                const all = await s.ev('({ S: window.__S, t0: window.__t0, t1: window.__t1, t2: window.__t2, ev: window.' + stamp + ' })');
                const S = all.S.filter((f) => f.host);
                assert.ok(!all.S.some((f) => f.err), `the sampler threw: ${all.S.find((f) => f.err)?.err}`);

                const sw = S.find((f) => /vol8_page42/.test(f.src || ''));
                const tSw = sw ? sw.t : all.t1;   // the first frame that shows the new src is the switch
                const w1 = S.filter((f) => f.t >= all.t0 && f.t <= tSw + 400);
                const w2 = S.filter((f) => f.t >= all.t2 && f.t <= all.ev + 300);
                const oldVisible = (f) => f.opacity > VIS && f.a1 > 0;
                const w1bad = w1.filter((f) => oldVisible(f) && (/vol8_page42/.test(f.src || '') || !(f.nw > 0)));
                const w2bad = w2.filter((f) => oldVisible(f) && !inside(p1, BOX2));
                console.log(`# ${name} ${outcome}: W1 samples=${w1.length} visible-old-box=${w1bad.length}; W2 samples=${w2.length} visible-old-box=${w2bad.length}`);
                if (w1bad.length) console.log('# W1 frames:\n' + w1bad.slice(0, 12).map(show).join('\n'));
                if (w2bad.length) console.log('# W2 frames:\n' + w2bad.slice(0, 12).map(show).join('\n'));
                assert.ok(w1.length > 5, `W1 took ${w1.length} samples: the probe saw nothing`);
                assert.ok(w2.length > 5, `W2 took ${w2.length} samples: the probe saw nothing`);
                assert.equal(w1bad.length, 0, `W1: ${w1bad.length} of ${w1.length} frames show the old box (first: ${w1bad[0] && show(w1bad[0])})`);
                assert.equal(w2bad.length, 0, `W2: ${w2bad.length} of ${w2.length} frames show the old box (first: ${w2bad[0] && show(w2bad[0])})`);

                // 5. Control, and (6) the failed scan's note.
                await sleep(400);
                const end = await s.ev(SNAP);
                if (outcome === 'loads') {
                    assert.ok(end.a2 > 0, `control: the new box has no ink at its centre (${JSON.stringify(end)})`);
                    assert.equal(end.a1, 0, `control: the old box still has ink at its place (${JSON.stringify(end)})`);
                } else {
                    assert.ok(end.note, 'no "not available" note over the failed vol. 8 page 42');
                    assert.equal(end.canvases, 0, `a highlight canvas (${end.canvases}) is rendered over the failed scan's note`);
                    const eb = S.filter((f) => f.t >= all.ev && f.canvases > 0 && oldVisible(f));
                    assert.equal(eb.length, 0, `${eb.length} frames show the old box after the scan failed (first: ${eb[0] && show(eb[0])})`);
                }
            } finally {
                await s.close();
            }
        });
    }
}
