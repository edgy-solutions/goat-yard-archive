// What a visitor saw: the scan gallery remembered which pages had loaded BY PAGE NUMBER and never forgot.  Open a
// second passage whose scan has the same page number (another volume, or the same page reached again after it
// left the gallery) and the old "loaded" was still there, so the gallery scrolled to the highlight before the new
// scan had loaded, with the page not yet at its real height, and then never tried again: the visitor was left
// away from the highlight.  Now the gallery waits for the scan of the passage being opened (its URL), and does
// not wait for a scan that is already on screen.
// B and phone A are GUARD tests: they pass on the base and on the fix (see their names).  Desktop A is the one that fails on the base.
//   npm run build && node --test --test-concurrency=1 test/browser/scan-load-stale.test.mjs   (from frontend/)
//
// How "the highlight is in view" is measured: the highlight's box is drawn by a canvas over the page's <img>, in
// the scan's own coordinates (3360 x 5400 for these volumes).  So the box's top and bottom on screen are the
// <img>'s rect top + (y / 5400) * rect.height and the same for y + h; both must lie inside the scroll
// container's client rect (and the container must have a height: on a phone it is hidden until "View Scan").
//
// Scan requests: every /scans/ request is counted by URL (the harness calls the scan's function once per
// request), and each test states what it saw.  A held scan is answered only when the test releases it.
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
/** A valid white greyscale PNG, 3360 wide and `H` tall.  HB 20261224: the real scan width, because the gallery scales
 *  boxes by the picture's own natural size (F17), so boxes in scan pixels (and the 1024 px width floor) need a
 *  picture in that frame.  A picture's frame is its own natural height: 5400, or 10800 for the tall one. */
const makePng = (H) => {
    const W = 3360;
    const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(W, 0); ihdr.writeUInt32BE(H, 4); ihdr[8] = 8;
    const raw = Buffer.alloc((W + 1) * H, 255);
    for (let y = 0; y < H; y++) raw[y * (W + 1)] = 0;
    return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
        chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
};
const PNG_STD = makePng(5400);
const PNG_TALL = makePng(10800);   // vol. 8 page 42 is twice as tall, so a page measured before it loads is measured wrong

const CITES = ['Matthew 5:1', 'Mark 1:1', 'Luke 1:1', 'John 1:1'];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** passages: [{ vol, page, boxes }] in citation order.  Returns { api, scans, reqs, hold(url) -> release() }. */
function build(passages, tallUrls = []) {
    const answer = cannedAnswer(passages.length);
    const base = answer.evidence[0];
    const sents = base.sentence_data;
    answer.evidence = passages.map((p, i) => ({
        ...base, chunk_id: `chunk-${i}`, vol: p.vol, page: p.page, verse_ref: CITES[i], citation: CITES[i],
        sentence_data: [sents[i]], content: sents[i].text,
        scan: [{ vol: p.vol, page: p.page, boxes: p.boxes }],
    }));
    const reqs = [];
    const holds = {};
    const scans = {};
    for (const vol of [7, 8]) for (let p = 38; p <= 48; p++) {
        const url = `/scans/vol${vol}_page${p}_image${vol}.png`;
        scans[url] = async () => {
            reqs.push(url);
            if (holds[url]) await holds[url].promise;
            return [200, tallUrls.includes(url) ? PNG_TALL : PNG_STD, 'image/png'];
        };
    }
    const hold = (url) => {
        let release; const promise = new Promise((r) => { release = r; });
        holds[url] = { promise };
        return release;
    };
    return { api: { ...BOOKS, '/api/search': () => [200, answer] }, scans, reqs, hold };
}

/** The gallery's page `page`: its <img>, whether it has loaded, and whether the highlight box (scan y .. y + h)
 *  lies inside the scroll container. */
const look = (s, page, y, h) => s.ev(`(()=>{
    const host = document.getElementById('gallery-page-${page}');
    const sc = host && host.closest('.custom-scrollbar');
    if (!host || !sc) return { host: !!host };
    const img = host.querySelector('img');
    if (!img) return { host: true, img: false };
    const c = sc.getBoundingClientRect(), r = img.getBoundingClientRect();
    const fh = img.naturalHeight || 5400;   // the box frame is the picture's own height (F17)
    const top = r.top + (${y} / fh) * r.height, bottom = r.top + ((${y} + ${h}) / fh) * r.height;
    return { host: true, img: true, src: img.getAttribute('src'), loaded: img.complete && img.naturalWidth > 0,
             imgH: r.height, top, bottom, cTop: c.top, cBottom: c.bottom, scrollTop: sc.scrollTop,
             inView: c.height > 0 && r.height > 0 && top >= c.top && bottom <= c.bottom };
})()`);

/** Open a passage as a visitor does: press its "View Source" button.  On a phone the scan fills the screen, so
 *  first press "Back to Chat", and afterwards press "View Scan" again. */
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

/** Wait (up to ms) for `fn` to return a truthy value; return the last value. */
async function until(fn, ms) {
    let v;
    for (let t = 0; t < ms; t += 100) { v = await fn(); if (v) return v; await sleep(100); }
    return v;
}

const count = (reqs, url) => reqs.filter((u) => u === url).length;
const U = (vol, page) => `/scans/vol${vol}_page${page}_image${vol}.png`;
const LOW = { y: 4500, h: 200 };   // low on the page: a scroll is needed to see it

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    test(`${name} A${name === 'phone' ? ' (GUARD: passes on base and fix, the hidden panel measures zero)' : ''}: another volume, same page number: the gallery scrolls to the highlight once the new scan has loaded`, async () => {
        const phone = size.mobile;
        const { api, scans, reqs, hold } = build([
            { vol: 7, page: 42, boxes: [{ x: 300, ...LOW, w: 2700 }] },
            { vol: 8, page: 42, boxes: [{ x: 300, y: 4800, w: 2700, h: 200 }] },
        ], [U(8, 42)]);
        const s = await openSite({ size, api, scans });
        try {
            await askAndWait(s, 'the multitudes');
            if (phone) {
                await s.ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'View Scan →')?.scrollIntoView({block:'center'})`);
                const open = await s.centreOf('button', 'View Scan →');
                assert.ok(open, 'no "View Scan" button on the phone');
                await s.press(open);
            }
            let v = await until(async () => { const x = await look(s, 42, LOW.y, LOW.h); return x.loaded && /vol7_page42/.test(x.src) && x.scrollTop > 0 && x.inView && x; }, 6000);
            assert.ok(v, `vol. 7 page 42 never showed with its highlight in view (${JSON.stringify(await look(s, 42, LOW.y, LOW.h))})`);
            assert.equal(count(reqs, U(7, 42)), 1, `vol. 7 page 42 requested ${count(reqs, U(7, 42))} times, expected 1 (saw ${JSON.stringify(reqs)})`);

            // Second passage: vol. 8 page 42, its scan held back.
            const release = hold(U(8, 42));
            await openPassage(s, CITES[1], phone);
            const asked = await until(() => count(reqs, U(8, 42)) === 1, 3000);
            assert.ok(asked, `the vol. 8 page 42 scan was never requested (saw ${JSON.stringify(reqs)})`);
            await sleep(1500);
            let mid = await look(s, 42, 4800, 200);
            assert.ok(mid.src && /vol8_page42/.test(mid.src), `page 42 is not the vol. 8 scan while held (${mid.src})`);
            assert.ok(!mid.loaded, 'the held scan loaded before it was released');
            release();
            v = await until(async () => { const x = await look(s, 42, 4800, 200); return x.loaded && /vol8_page42/.test(x.src) && x; }, 6000);
            assert.ok(v, `vol. 8 page 42 never loaded (${JSON.stringify(await look(s, 42, 4800, 200))})`);
            assert.ok(v.imgH > 0);
            await sleep(1500);   // the 100 ms wait and the smooth scroll
            v = await look(s, 42, 4800, 200);
            assert.equal(count(reqs, U(8, 42)), 1, `vol. 8 page 42 requested ${count(reqs, U(8, 42))} times, expected 1`);
            assert.ok(v.inView, `after vol. 8 page 42 loaded, its highlight is not in the gallery (box ${v.top}..${v.bottom}, container ${v.cTop}..${v.cBottom}, scrollTop ${v.scrollTop}, page height ${v.imgH})`);
        } finally {
            await s.close();
        }
    });
}

test('desktop B (D-008 20261224: fails without the reloading-scan wait, a returning scan has zero height until it loads and the zero-height guard skips it): the same page reached again after it left the gallery: the gallery waits for the new scan', async () => {
    const { api, scans, reqs, hold } = build([
        { vol: 7, page: 42, boxes: [{ x: 300, ...LOW, w: 2700 }] },
        { vol: 7, page: 44, boxes: [{ x: 300, ...LOW, w: 2700 }] },
        { vol: 7, page: 42, boxes: [{ x: 300, y: 4700, w: 2700, h: 200 }] },
    ], [U(7, 42)]);
    const s = await openSite({ size: DESKTOP, api, scans });
    // Chrome re-uses an image it already fetched for the same URL (its list of available images) without a new
    // request, whatever the headers say, so a returning page could not be held back.  Switch its cache off.
    await s.send('Network.enable');
    await s.send('Network.setCacheDisabled', { cacheDisabled: true });
    try {
        await askAndWait(s, 'the multitudes');
        let v = await until(async () => { const x = await look(s, 42, LOW.y, LOW.h); return x.loaded && x.scrollTop > 0 && x.inView && x; }, 6000);
        assert.ok(v, 'vol. 7 page 42 never showed with its highlight in view');
        // Page 44's passage: pages 43, 44, 45.  Page 42 must be gone from the gallery.
        await openPassage(s, CITES[1], false);
        const gone = await until(async () => (await s.ev(`!document.getElementById('gallery-page-42') && !!document.getElementById('gallery-page-44')`)), 4000);
        assert.ok(gone, 'page 42 did not leave the gallery when the page 44 passage opened, so the test cannot see the fault');
        v = await until(async () => { const x = await look(s, 44, LOW.y, LOW.h); return x.loaded && x.inView && x; }, 6000);
        assert.ok(v, 'vol. 7 page 44 never showed with its highlight in view');
        const before = count(reqs, U(7, 42));
        assert.equal(before, 1, `vol. 7 page 42 requested ${before} times before returning, expected 1 (saw ${JSON.stringify(reqs)})`);
        // Back to page 42, whose scan is now held back (and taller).
        await s.send('Network.clearBrowserCache');
        const release = hold(U(7, 42));
        await openPassage(s, CITES[2], false);
        const back = await until(async () => (await s.ev(`!!document.getElementById('gallery-page-42')`)), 4000);
        assert.ok(back, 'page 42 did not come back to the gallery');
        const asked = await until(() => count(reqs, U(7, 42)) === 2, 3000);
        assert.ok(asked, `the page 42 scan was not requested again (saw ${JSON.stringify(reqs)})`);
        await sleep(1500);
        release();
        v = await until(async () => { const x = await look(s, 42, 4700, 200); return x.loaded && x; }, 6000);
        assert.ok(v, 'vol. 7 page 42 never loaded the second time');
        await sleep(1500);
        v = await look(s, 42, 4700, 200);
        assert.equal(count(reqs, U(7, 42)), 2, `vol. 7 page 42 requested ${count(reqs, U(7, 42))} times, expected 2`);
        assert.ok(v.inView, `after page 42 loaded again, its highlight is not in the gallery (box ${v.top}..${v.bottom}, container ${v.cTop}..${v.cBottom}, scrollTop ${v.scrollTop}, page height ${v.imgH})`);
    } finally {
        await s.close();
    }
});

test('desktop B2 (D-008 20261224, review S1): the scan that reloads is the leaf ABOVE the cited leaf and carries no boxes: the gallery still waits for it', async () => {
    // Cited page 42 shows leaves 41 (no boxes), 42 (boxes), 43.  Leaf 41 is tall; when 42 is reached again, 41 is held
    // back, so it has zero height and the cited leaf's offsetTop is short until it loads.
    const { api, scans, reqs, hold } = build([
        { vol: 7, page: 42, boxes: [{ x: 300, ...LOW, w: 2700 }] },
        { vol: 7, page: 44, boxes: [{ x: 300, ...LOW, w: 2700 }] },
        { vol: 7, page: 42, boxes: [{ x: 300, y: 300, w: 2700, h: 200 }] },
    ], [U(7, 41)]);
    const s = await openSite({ size: DESKTOP, api, scans });
    await s.send('Network.enable');
    await s.send('Network.setCacheDisabled', { cacheDisabled: true });
    try {
        await askAndWait(s, 'the multitudes');
        let v = await until(async () => { const x = await look(s, 42, LOW.y, LOW.h); return x.loaded && x.scrollTop > 0 && x.inView && x; }, 6000);
        assert.ok(v, 'vol. 7 page 42 never showed with its highlight in view');
        await openPassage(s, CITES[1], false);
        const gone = await until(async () => (await s.ev(`!document.getElementById('gallery-page-41') && !!document.getElementById('gallery-page-44')`)), 4000);
        assert.ok(gone, 'page 41 did not leave the gallery when the page 44 passage opened, so the test cannot see the fault');
        v = await until(async () => { const x = await look(s, 44, LOW.y, LOW.h); return x.loaded && x.inView && x; }, 6000);
        assert.ok(v, 'vol. 7 page 44 never showed with its highlight in view');
        assert.equal(count(reqs, U(7, 41)), 1, `vol. 7 page 41 requested ${count(reqs, U(7, 41))} times before returning, expected 1`);
        await s.send('Network.clearBrowserCache');
        const release = hold(U(7, 41));
        await openPassage(s, CITES[2], false);
        const asked = await until(() => count(reqs, U(7, 41)) === 2, 4000);
        assert.ok(asked, `the page 41 scan was not requested again (saw ${JSON.stringify(reqs)})`);
        await sleep(1500);
        release();
        v = await until(async () => { const x = await look(s, 41, 0, 1); return x.loaded && x; }, 6000);
        assert.ok(v, 'vol. 7 page 41 never loaded the second time');
        await sleep(1500);
        v = await look(s, 42, 300, 200);
        assert.ok(v.loaded, 'page 42 is not loaded');
        assert.ok(v.inView, `after the unboxed leaf above loaded again, the cited highlight is not in the gallery (box ${v.top}..${v.bottom}, container ${v.cTop}..${v.cBottom}, scrollTop ${v.scrollTop}, page height ${v.imgH})`);
    } finally {
        await s.close();
    }
});

test('desktop C: a second passage on the same scan: the gallery scrolls to its highlight with no new scan request', async () => {
    const { api, scans, reqs } = build([
        { vol: 7, page: 42, boxes: [{ x: 300, ...LOW, w: 2700 }] },
        { vol: 7, page: 42, boxes: [{ x: 300, y: 300, w: 2700, h: 200 }] },
    ], [U(7, 42)]);   // twice the height, so the two highlights are more than a screen apart
    const s = await openSite({ size: DESKTOP, api, scans });
    try {
        await askAndWait(s, 'the multitudes');
        let v = await until(async () => { const x = await look(s, 42, LOW.y, LOW.h); return x.loaded && x.scrollTop > 0 && x.inView && x; }, 6000);
        assert.ok(v, 'vol. 7 page 42 never showed with its low highlight in view');
        const n = reqs.length;
        assert.ok(n >= 1 && count(reqs, U(7, 42)) === 1, `expected one request for page 42 first (saw ${JSON.stringify(reqs)})`);
        const first = await look(s, 42, 300, 200);
        assert.ok(!first.inView, 'the second highlight (top of the page) is already in view, so the test cannot see a scroll');
        await openPassage(s, CITES[1], false);
        v = await until(async () => { const x = await look(s, 42, 300, 200); return x.inView && x; }, 3000);
        assert.ok(v, `the gallery did not scroll to the second highlight within 3 s (${JSON.stringify(await look(s, 42, 300, 200))})`);
        assert.equal(reqs.length, n, `the second passage asked for scans again (saw ${JSON.stringify(reqs)})`);
    } finally {
        await s.close();
    }
});

test('desktop D: a first search whose scan arrives late: the highlight is in view after it loads', async () => {
    const { api, scans, reqs, hold } = build([
        { vol: 7, page: 42, boxes: [{ x: 300, ...LOW, w: 2700 }] },
        { vol: 8, page: 42, boxes: [{ x: 300, ...LOW, w: 2700 }] },
    ]);
    const release = hold(U(7, 42));
    const s = await openSite({ size: DESKTOP, api, scans });
    try {
        await askAndWait(s, 'the multitudes');
        const asked = await until(() => count(reqs, U(7, 42)) === 1, 3000);
        assert.ok(asked, `the page 42 scan was never requested (saw ${JSON.stringify(reqs)})`);
        await sleep(1500);
        let v = await look(s, 42, LOW.y, LOW.h);
        assert.ok(!v.loaded, 'the held scan loaded before it was released');
        release();
        v = await until(async () => { const x = await look(s, 42, LOW.y, LOW.h); return x.loaded && x; }, 6000);
        assert.ok(v, 'vol. 7 page 42 never loaded');
        await sleep(1500);
        v = await look(s, 42, LOW.y, LOW.h);
        assert.equal(count(reqs, U(7, 42)), 1, `page 42 requested ${count(reqs, U(7, 42))} times, expected 1`);
        assert.ok(v.inView, `after the scan loaded, the highlight is not in the gallery (box ${v.top}..${v.bottom}, container ${v.cTop}..${v.cBottom}, scrollTop ${v.scrollTop})`);
    } finally {
        await s.close();
    }
});
