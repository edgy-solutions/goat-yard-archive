// D-009: a leaf is labelled with its PRINTED page, never its scan file page.  Vol. 7's mapping has offset 26
// (printed = file page - 26), so file page 42 reads "Page 16" and file page 41 reads "Page 15".  A response with no
// mapping for the volume reads "Page not mapped": the file page is never substituted.
// The scan of file page 42 cannot be fetched, so the visitor reads the label in the "scan not available" note
// (printedPages.ts pageLabel; on 0.3.5 ScanGallery.tsx renders `{printedLabel}: the scan is not available.`;
// 0.4.0 words it `{printedLabel} — scan not available.`).
//   npm run build && node --test --test-concurrency=1 test/browser/scan-label-offset.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import zlib from 'node:zlib';
import { openSite, DESKTOP, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const crcTable = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc = (b) => { let c = 0xffffffff; for (const x of b) c = crcTable[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
const chunk = (type, data) => {
    const t = Buffer.concat([Buffer.from(type), data]);
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const sum = Buffer.alloc(4); sum.writeUInt32BE(crc(t));
    return Buffer.concat([len, t, sum]);
};
const W = 3360, H = 5400;   // the real scan size
const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(W, 0); ihdr.writeUInt32BE(H, 4); ihdr[8] = 8;
const raw = Buffer.alloc((W + 1) * H, 255);
for (let y = 0; y < H; y++) raw[y * (W + 1)] = 0;
const png = Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);

const scans = {
    '/scans/vol7_page41_image7.png': [200, png, 'image/png'],
    '/scans/vol7_page43_image7.png': [200, png, 'image/png'],   // page 42 is not served: 404
};
const makeApi = (mappings) => {
    const answer = cannedAnswer(2);
    answer.evidence[0].vol = 7; answer.evidence[0].page = 42;
    answer.evidence[0].scan = [{ vol: 7, page: 42, boxes: [{ x: 300, y: 600, w: 2700, h: 200 }] }];
    if (mappings) answer.page_mappings = mappings;
    return { ...BOOKS, '/api/search': () => [200, answer] };
};

/** The visible text of the "not available" note on file page 42, and the label text printed above file page 41. */
const look = (s) => s.ev(`(()=>{
    const note = [...document.querySelectorAll('#gallery-page-42 *')].find(e => /not available/i.test(e.textContent) && e.children.length === 0);
    const p41 = document.querySelector('#gallery-page-41');
    const label41 = p41 ? [...p41.querySelectorAll('div')].find(e => e.children.length === 0 && /^(Page |Front|Unnumbered)/.test(e.textContent.trim())) : null;
    return { note: note ? note.textContent.trim() : null, label41: label41 ? label41.textContent.trim() : null,
             alt41: p41 && p41.querySelector('img') ? p41.querySelector('img').getAttribute('alt') : null };
})()`);

async function labels(mappings) {
    const s = await openSite({ size: DESKTOP, api: makeApi(mappings), scans });
    try {
        await askAndWait(s, 'the multitudes');
        let v;
        for (let k = 0; k < 60; k++) { v = await look(s); if (v.note && v.label41) break; await s.sleep(100); }
        return v;
    } finally { await s.close(); }
}

test('offset 26: file page 42 is labelled "Page 16" and file page 41 "Page 15", never the file page', async () => {
    const v = await labels({ '7': { offset: 26, file_page_first: 1, file_page_last: 900 } });
    assert.ok(v.note, `no "not available" note on file page 42 (${JSON.stringify(v)})`);
    assert.equal(v.note, 'Page 16: the scan is not available.');
    assert.ok(!/42/.test(v.note), 'the note shows the scan file page 42');
    assert.equal(v.label41, 'Page 15');
    assert.equal(v.alt41, 'Page 15');
});

test('no mapping for the volume: the label is "Page not mapped", the file page is not substituted', async () => {
    const v = await labels(null);
    assert.ok(v.note, `no "not available" note on file page 42 (${JSON.stringify(v)})`);
    assert.equal(v.note, 'Page not mapped: the scan is not available.');
    assert.equal(v.label41, 'Page not mapped');
});
