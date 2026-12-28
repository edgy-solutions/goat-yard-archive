// What a visitor saw: on a phone, with every scan loading fine, tapping "View Scan →" on a cited passage opened
// the scan panel at the top of the first page and never scrolled to the highlighted sentence (the gallery
// measured the panel while it was still hidden, got zeros, scrolled nowhere and never tried again).
// What they see now: the panel scrolls to the highlighted sentence once it is on screen, as on desktop.
//   npm run build && node --test --test-concurrency=1 test/browser/phone-scan-scroll.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import zlib from 'node:zlib';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

// A valid white 336 x 540 greyscale PNG (the real scans are 3360 x 5400, ten times this).
const crcTable = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc = (b) => { let c = 0xffffffff; for (const x of b) c = crcTable[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
const chunk = (type, data) => {
    const t = Buffer.concat([Buffer.from(type), data]);
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const sum = Buffer.alloc(4); sum.writeUInt32BE(crc(t));
    return Buffer.concat([len, t, sum]);
};
const W = 336, H = 540;
const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(W, 0); ihdr.writeUInt32BE(H, 4); ihdr[8] = 8;
const raw = Buffer.alloc((W + 1) * H, 255);
for (let y = 0; y < H; y++) raw[y * (W + 1)] = 0;
const png = Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);

// One highlight low on page 41 (y 4500-4700 of 5400), below the first screen.
const answer = cannedAnswer(2);
answer.evidence[0].vol = 7; answer.evidence[0].page = 41;
answer.evidence[0].scan = [{ vol: 7, page: 41, boxes: [{ x: 300, y: 4500, w: 2700, h: 200 }] }];
const api = { ...BOOKS, '/api/search': () => [200, answer] };
// Every page the gallery could ask for is served (pages 38-44, image numbers 1-9 are cheap to cover).
const scans = {};
for (let p = 36; p <= 46; p++) for (let i = 0; i <= 9; i++) scans[`/scans/vol7_page${p}_image${i}.png`] = [200, png, 'image/png'];

const look = (s) => s.ev(`(()=>{
    const sc = [...document.querySelectorAll('.custom-scrollbar')].find(e => e.querySelector('#gallery-page-41'));
    const img = document.querySelector('#gallery-page-41 img');
    if (!sc || !img) return null;
    const c = sc.getBoundingClientRect(), r = img.getBoundingClientRect();
    const y = r.top + (4600 / 5400) * r.height;
    return { y, top: c.top, bottom: c.bottom, scrollTop: sc.scrollTop, loaded: img.complete && img.naturalWidth > 0,
             inView: c.height > 0 && y > c.top && y < c.bottom };
})()`);

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    test(`${name}: with every scan loaded, the scan panel scrolls to the highlighted sentence`, async () => {
        const s = await openSite({ size, api, scans });
        try {
            await askAndWait(s, 'the multitudes');
            if (size.mobile) {
                await s.ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'View Scan →')?.scrollIntoView({block:'center'})`);
                const open = await s.centreOf('button', 'View Scan →');
                assert.ok(open, 'no "View Scan" button on the phone');
                await s.press(open);
            }
            let v = null;
            for (let k = 0; k < 60; k++) {   // up to 6 s
                v = await look(s);
                if (v && v.loaded && v.scrollTop > 0 && v.inView) break;
                await s.sleep(100);
            }
            assert.ok(v && v.loaded, 'the scan of page 41 never appeared');
            assert.ok(v.scrollTop > 0, 'the scan panel stays at the top of the first page; the visitor has to scroll to find the highlight');
            assert.ok(v.inView, `the highlighted sentence is not on screen (y ${v.y}, panel ${v.top}..${v.bottom})`);
        } finally {
            await s.close();
        }
    });
}
