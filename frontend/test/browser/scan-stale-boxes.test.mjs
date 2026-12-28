// What a visitor sees: an answer cites two passages that sit on the same page number in two volumes (here
// page 42 of vol. 7 and page 42 of vol. 8).  The gallery keys its pages by page number, so opening the second
// passage reuses the first one's page.  When the vol. 8 scan cannot be fetched, the visitor saw the "not
// available" note with vol. 7's yellow highlight boxes still drawn over it.  Now the note shows with no boxes.
//   npm run build && node --test --test-concurrency=1 test/browser/scan-stale-boxes.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import zlib from 'node:zlib';
import { openSite, DESKTOP, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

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
const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(W, 0); ihdr.writeUInt32BE(H, 4); ihdr[8] = 8;
const raw = Buffer.alloc((W + 1) * H, 255);
for (let y = 0; y < H; y++) raw[y * (W + 1)] = 0;
const png = Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);

// Two passages: the first (opened with the answer) on vol. 7 page 42, the second on vol. 8 page 42.
// A large highlight in the top half of each page 42, so the boxes, if drawn, cover the note's area.
const answer = cannedAnswer(2);
const base = answer.evidence[0];
const sents = base.sentence_data;
answer.evidence = [
    { ...base, chunk_id: 'chunk-7', vol: 7, page: 42, sentence_data: [sents[0]], content: sents[0].text,
      scan: [{ vol: 7, page: 42, boxes: [{ x: 200, y: 200, w: 2900, h: 2400 }] }] },
    { ...base, chunk_id: 'chunk-8', vol: 8, page: 42, verse_ref: 'Mark 1:1', citation: 'Mark 1:1',
      sentence_data: [sents[1]], content: sents[1].text,
      scan: [{ vol: 8, page: 42, boxes: [{ x: 200, y: 200, w: 2900, h: 2400 }] }] },
];
// HB 20261224 (D-009): the leaf label is the PRINTED page, and a response with no mapping prints "Page not mapped".
// This test is not about the not-mapped case, so the mapping is sent; offset 0 keeps the label equal to the file page.
answer.page_mappings = {
    '7': { offset: 0, file_page_first: 1, file_page_last: 900 },
    '8': { offset: 0, file_page_first: 1, file_page_last: 900 },
};
const api = { ...BOOKS, '/api/search': () => [200, answer] };
const scans = {};
for (const p of [41, 42, 43]) scans[`/scans/vol7_page${p}_image7.png`] = [200, png, 'image/png'];
for (const p of [41, 43]) scans[`/scans/vol8_page${p}_image8.png`] = [200, png, 'image/png'];   // vol. 8 page 42: 404

// What page 42 shows: the note's text, and every canvas there that a visitor could see with ink on it.
const look = (s) => s.ev(`(()=>{
    const host = document.getElementById('gallery-page-42');
    if (!host) return { host: false };
    const vis = (e) => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
        return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity) > 0; };
    const note = [...host.querySelectorAll('*')].find(e => /not available/i.test(e.textContent) && e.children.length === 0 && vis(e));
    const inked = [...host.querySelectorAll('canvas')].map(c => {
        if (!vis(c) || !c.width || !c.height) return 0;
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let k = 3; k < d.length; k += 4) if (d[k] > 0) n++;
        return n;
    });
    const img = host.querySelector('img');
    return { host: true, note: note ? note.textContent.trim() : null, inked, inkedTotal: inked.reduce((a, b) => a + b, 0),
             canvases: host.querySelectorAll('canvas').length,
             imgSrc: img ? img.getAttribute('src') : null, imgOk: !!(img && img.complete && img.naturalWidth > 0) };
})()`);

test('desktop: opening a passage whose page 42 scan fails shows the note with no highlight boxes from the other volume', async () => {
    const s = await openSite({ size: DESKTOP, api, scans });
    try {
        await askAndWait(s, 'the multitudes');
        // Precondition: vol. 7 page 42 is shown with its highlight drawn.  Without it the test proves nothing.
        let v;
        for (let k = 0; k < 60; k++) {
            v = await look(s);
            if (v.host && v.imgOk && v.inkedTotal > 0) break;
            await s.sleep(100);
        }
        assert.ok(v.host && v.imgOk, `vol. 7 page 42 never showed (${JSON.stringify(v)})`);
        assert.match(v.imgSrc || '', /vol7_page42/, 'page 42 is not the vol. 7 scan');
        assert.ok(v.inkedTotal > 1000, `vol. 7 page 42's highlight was not drawn (${v.inkedTotal} pixels), so the test cannot see the fault`);

        // Open the second passage (vol. 8): its page 42 scan is missing.
        await s.ev(`document.querySelector('button[title^="View Source"][title*="MARK 1:1"]')?.scrollIntoView({block:'center'})`);
        const btn = await s.centreOf('button[title^="View Source"]', 'MARK 1:1');
        assert.ok(btn, 'no citation button for the second passage');
        await s.press(btn);
        for (let k = 0; k < 60; k++) {
            v = await look(s);
            if (v.note) break;
            await s.sleep(100);
        }
        assert.ok(v.note, `no "not available" note on vol. 8 page 42 (${JSON.stringify(v)})`);
        assert.match(v.note, /42/);
        await s.sleep(700);   // past the canvas's 300 ms fade
        v = await look(s);
        assert.equal(v.inkedTotal, 0, `highlight boxes from vol. 7 are still drawn over the "not available" note (${v.inkedTotal} pixels)`);
        // No highlight layer at all over a failed scan, hidden or not: a hidden canvas still holds vol. 7's boxes, and
        // the visible-ink check above cannot see it.
        assert.equal(v.canvases, 0, `a highlight canvas (${v.canvases}) is still kept over the failed vol. 8 scan`);
    } finally {
        await s.close();
    }
});

test('desktop: going back to the first passage draws its highlight again', async () => {
    const s = await openSite({ size: DESKTOP, api, scans });
    try {
        await askAndWait(s, 'the multitudes');
        let v;
        for (let k = 0; k < 60; k++) { v = await look(s); if (v.imgOk && v.inkedTotal > 0) break; await s.sleep(100); }
        assert.ok(v.inkedTotal > 1000, 'vol. 7 page 42 highlight not drawn at first');
        await s.ev(`document.querySelector('button[title^="View Source"][title*="MARK 1:1"]')?.scrollIntoView({block:'center'})`);
        await s.press(await s.centreOf('button[title^="View Source"]', 'MARK 1:1'));
        for (let k = 0; k < 60; k++) { v = await look(s); if (v.note) break; await s.sleep(100); }
        assert.ok(v.note, 'the vol. 8 note never showed');
        await s.ev(`document.querySelector('button[title^="View Source"][title*="MATTHEW 5:1"]')?.scrollIntoView({block:'center'})`);
        const back = await s.centreOf('button[title^="View Source"]', 'MATTHEW 5:1');
        assert.ok(back, 'no citation button for the first passage');
        await s.press(back);
        for (let k = 0; k < 60; k++) { v = await look(s); if (v.imgOk && v.inkedTotal > 1000 && !v.note) break; await s.sleep(100); }
        assert.equal(v.note, null, 'the "not available" note is still shown for vol. 7 page 42, which loads');
        assert.match(v.imgSrc || '', /vol7_page42/);
        assert.ok(v.inkedTotal > 1000, `vol. 7 page 42's highlight was not drawn again (${v.inkedTotal} pixels)`);
    } finally {
        await s.close();
    }
});
