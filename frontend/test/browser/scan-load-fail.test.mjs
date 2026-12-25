// What a visitor sees: an answer cites passages on two pages of one volume (here vol. 7, pages 41 and 42).
// The scan of page 42 cannot be fetched (404; the same happens past the end of a volume).  The gallery used to
// show a white box one line high with the picture's alt text "Page 42", no message, and, because it waited for
// every highlighted page to load, never scrolled to the highlight on page 41.  It now shows a readable box saying
// the scan is not available, no broken picture, and scrolls to the highlight on the page that did load.
//   npm run build && node --test --test-concurrency=1 test/browser/scan-load-fail.test.mjs   (from frontend/)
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
// HB 20261224: served at the real scan size (3360 x 5400): the gallery scales boxes by the picture's natural size (F17).
const W = 3360, H = 5400;
const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(W, 0); ihdr.writeUInt32BE(H, 4); ihdr[8] = 8; // 8-bit greyscale
const raw = Buffer.alloc((W + 1) * H, 255);
for (let y = 0; y < H; y++) raw[y * (W + 1)] = 0;   // each row starts with filter type 0 (none), then white pixels
const png = Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);

// Highlights low on page 41 (y 4500-4700 of 5400) and on page 42; page 42 is the one that fails to load.
const answer = cannedAnswer(2);
answer.evidence[0].vol = 7; answer.evidence[0].page = 41;
answer.evidence[0].scan = [
    { vol: 7, page: 41, boxes: [{ x: 300, y: 4500, w: 2700, h: 200 }] },
    { vol: 7, page: 42, boxes: [{ x: 300, y: 600, w: 2700, h: 200 }] },
];
// HB 20261224 (D-009): the leaf label is the PRINTED page, and a response with no mapping prints "Page not mapped".
// This test is not about the not-mapped case, so the mapping is sent; offset 0 keeps the label equal to the file page
// (scan-label-offset.test.mjs covers a non-zero offset).
answer.page_mappings = { '7': { offset: 0, file_page_first: 1, file_page_last: 900 } };
const api = { ...BOOKS, '/api/search': () => [200, answer] };
const scans = {
    '/scans/vol7_page40_image7.png': [200, png, 'image/png'],
    '/scans/vol7_page41_image7.png': [200, png, 'image/png'],
    '/scans/vol7_page43_image7.png': [200, png, 'image/png'], // page 42 is not served: 404
};

// Everything the visitor could see about the gallery, read from the page.
const look = (s) => s.ev(`(()=>{
    const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
    const box = [...document.querySelectorAll('#gallery-page-42 *')].find(e => /not available/i.test(e.textContent) && e.children.length === 0 && vis(e));
    const br = box && box.getBoundingClientRect();
    const brokenShown = [...document.querySelectorAll('#gallery-page-42 img')].filter(i => vis(i)).length;
    const sc = [...document.querySelectorAll('.custom-scrollbar')].find(e => e.querySelector('#gallery-page-41'));
    const img = document.querySelector('#gallery-page-41 img');
    let hi = null;
    if (sc && img) {
        const c = sc.getBoundingClientRect(), r = img.getBoundingClientRect();
        const y = r.top + (4600 / 5400) * r.height;           // middle of the highlight on page 41
        hi = { y, top: c.top, bottom: c.bottom, scrollTop: sc.scrollTop, inView: y > c.top && y < c.bottom };
    }
    return { text: box ? box.textContent.trim() : null, w: br ? br.width : 0, h: br ? br.height : 0, brokenShown, hi,
             loaded41: !!(img && img.complete && img.naturalWidth > 0) };
})()`);

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    const title = size.mobile
        ? `${name}: a scan that fails to load shows a "not available" box, and the page that did load still shows`
        : `${name}: a scan that fails to load shows a "not available" box, and the gallery still scrolls to the highlight that loaded`;
    test(title, async () => {
        const s = await openSite({ size, api, scans });
        try {
            await askAndWait(s, 'the multitudes');
            if (size.mobile) {   // on a phone the scan panel opens from the evidence on the answer
                await s.ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'View Scan →')?.scrollIntoView({block:'center'})`);
                const open = await s.centreOf('button', 'View Scan →');
                assert.ok(open, 'no "View Scan" button on the phone');
                await s.press(open);
            }
            let v;
            for (let k = 0; k < 60; k++) {   // up to 6 s for the pictures, the 100 ms wait and the smooth scroll
                v = await look(s);
                if (v.text && v.hi && v.loaded41 && (size.mobile || (v.hi.scrollTop > 0 && v.hi.inView))) break;
                await s.sleep(100);
            }
            assert.ok(v.text, 'no visible "scan is not available" text in place of the failed page 42 (the visitor sees a bare white box and the alt text)');
            assert.match(v.text, /42/, 'the not-available text does not name the page');
            assert.ok(v.w >= 100 && v.h >= 40, `the fallback box is too small to read (${v.w} x ${v.h})`);
            assert.equal(v.brokenShown, 0, 'the failed picture is still shown');
            assert.ok(v.loaded41, 'page 41 did not render');
            // On a phone the scroll is computed while the scan panel is still hidden (zero height), so even with every
            // scan present it stays at the top: a separate fault this fix does not touch.  Scrolling is asserted on desktop.
            if (size.mobile) return;
            assert.ok(v.hi && v.hi.scrollTop > 0, 'the gallery never scrolled (it waits on the failed page)');
            assert.ok(v.hi.inView, `the highlight on page 41 is not in view (y ${v.hi.y}, panel ${v.hi.top}..${v.hi.bottom})`);
        } finally {
            await s.close();
        }
    });
}
