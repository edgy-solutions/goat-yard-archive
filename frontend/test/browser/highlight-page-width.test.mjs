// What a visitor saw: on a scan from volume 3, the yellow box that marks the cited passage sat to the right of the
// words it marks, by more the further right the words are; in the right-hand column it runs past them and off the page.
// So did the wider pages of volume 4; volumes 2, 5, 6 and 9, and the rest of 4, drift the same way by less.  The box positions are in the pixels of the page pictures, which
// are 5400 high in every volume but differ in width: 3584 (volumes 1 and 3, and part of 4), 3424 (volumes 2, 5, 6, 9 and
// the rest of 4), 3360 (volumes 7 and 8).  The gallery scaled every volume but 1 by a width of 3360.
// Each test serves a picture of a real page's size and shape, cites a box in the right-hand column, and
// reads the drawn box's edges back from the canvas.  Volume 7 is the control: its width was always right, so a probe
// that cannot find or measure the drawn box fails there.
//   npx --no-install vite build --outDir <dist> && DIST=<dist> env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/highlight-page-width.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import zlib from 'node:zlib';
import { readFileSync } from 'node:fs';
import { openSite, DESKTOP, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const crcTable = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc = (b) => { let c = 0xffffffff; for (const x of b) c = crcTable[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
const chunk = (type, data) => {
    const t = Buffer.concat([Buffer.from(type), data]);
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const sum = Buffer.alloc(4); sum.writeUInt32BE(crc(t));
    return Buffer.concat([len, t, sum]);
};
/** A valid white w x h greyscale PNG. */
function png(w, h) {
    const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8;
    const raw = Buffer.alloc((w + 1) * h, 255);
    for (let y = 0; y < h; y++) raw[y * (w + 1)] = 0;
    return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
        chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}

// The cited words: right-hand column, in page pixels.
// HB 20261224: only rectangles at least MIN_HIGHLIGHT_WIDTH wide are drawn (c012d82), so the box is that wide (read from
// the source, not copied), keeping its right edge at 3250, inside the narrowest page (3360).
// Reading never throws at import: a failed read leaves NaN, and the named test below fails (as do the box tests).
let MIN_HIGHLIGHT_WIDTH = NaN;
try {
    MIN_HIGHLIGHT_WIDTH = Number(/export const MIN_HIGHLIGHT_WIDTH = (\d+);/.exec(
        readFileSync(new URL('../../src/highlightBoxes.ts', import.meta.url), 'utf8'))?.[1]);
} catch { /* reported by the named test */ }
test('MIN_HIGHLIGHT_WIDTH can be read from src/highlightBoxes.ts', () => {
    assert.ok(MIN_HIGHLIGHT_WIDTH > 0, 'could not read MIN_HIGHLIGHT_WIDTH from src/highlightBoxes.ts');
});
const BOX_W = MIN_HIGHLIGHT_WIDTH + 26;
const BOX = { x: 3250 - BOX_W, y: 1000, w: BOX_W, h: 150 };
const PAGE_H = 5400;

/** The drawn box's outer edges, as fractions of the picture's shown width and height, or null if none is drawn yet. */
const drawn = (s, page) => s.ev(`(()=>{
    const img = document.querySelector('#gallery-page-${page} img'), cv = document.querySelector('#gallery-page-${page} canvas');
    if (!img || !cv || !img.complete || !img.naturalWidth || !cv.width) return null;
    const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
    let x0 = 1e9, x1 = -1, y0 = 1e9, y1 = -1;
    for (let y = 0; y < cv.height; y++) for (let x = 0; x < cv.width; x++) {
        const i = (y * cv.width + x) * 4;
        if (d[i + 3] > 200 && d[i] > 220 && d[i + 1] > 130 && d[i + 1] < 185 && d[i + 2] < 60) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    }
    if (x1 < 0) return null;
    return { x0, x1: x1 + 1, y0, y1: y1 + 1, cw: cv.width, ch: cv.height, iw: img.clientWidth, ih: img.clientHeight };
})()`);

// Volume 4 has pages of both of its widths, so no width per volume can be right for it.
for (const [vol, pageW] of [[7, 3360], [3, 3584], [2, 3424], [4, 3424], [4, 3584]]) {
    test(`volume ${vol} (pages ${pageW} x ${PAGE_H}): the yellow box is drawn over the cited words`, async () => {
        const answer = cannedAnswer(2);
        Object.assign(answer.evidence[0], { vol, page: 40, scan: [{ vol, page: 40, boxes: [BOX] }] });
        // HB 20261224: the real page size.  The gallery scales boxes by the picture's own natural size (F17), so a
        // shrunken picture with full-size box coordinates puts the box below the picture.
        const pic = png(pageW, PAGE_H);
        const scans = Object.fromEntries([39, 40, 41].map((p) => [`/scans/vol${vol}_page${p}_image${vol}.png`, [200, pic, 'image/png']]));
        const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => [200, answer] }, scans });
        try {
            await askAndWait(s, 'the multitudes');
            let v = null;
            for (let k = 0; k < 60 && !v; k++) { v = await drawn(s, 40); if (!v) await s.sleep(100); }
            assert.ok(v, 'no highlight drawn on page 40');
            assert.equal(v.cw, v.iw, 'the canvas is not the width of the picture');
            // The stroke is 2 px wide on the box's edge, so the drawn edges sit 1 px outside it.
            const want = { x0: BOX.x / pageW * v.iw - 1, x1: (BOX.x + BOX.w) / pageW * v.iw + 1,
                           y0: BOX.y / PAGE_H * v.ih - 1, y1: (BOX.y + BOX.h) / PAGE_H * v.ih + 1 };
            const off = (k) => Math.abs(v[k] - want[k]);
            const msg = `drawn x ${v.x0}..${v.x1}, y ${v.y0}..${v.y1}; the words are at x ${want.x0.toFixed(1)}..${want.x1.toFixed(1)}, y ${want.y0.toFixed(1)}..${want.y1.toFixed(1)} (picture ${v.iw} x ${v.ih})`;
            assert.ok(off('y0') <= 2 && off('y1') <= 2, `the box is at the wrong height: ${msg}`);
            assert.ok(off('x0') <= 2 && off('x1') <= 2, `the box is not over the cited words: ${msg}`);
        } finally { await s.sleep(300); await s.close(); }
    });
}
