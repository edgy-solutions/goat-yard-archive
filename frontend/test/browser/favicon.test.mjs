// What a visitor saw: every browser tab showed the generic blank-page icon, because the page asked for /vite.svg,
// a file the site does not ship.  The fix is a real icon (public/favicon.svg) that the page links to.
//
// Method: open the BUILT site in headless Chrome (harness.mjs), find the page's icon link, fetch it from the page,
// check it is a plain SVG (no script, no event handler, no reference to any other file or address, no embedded
// image or HTML, no text that needs a font), load it as an image and draw it on a 64x64 canvas.  Then check it is the
// monogram and not just any brown-and-cream icon: brown (#4A3B32) and cream (#E6D5B8) pixels both present, cream in
// the left half (the D) and in the right half (the V), the amber rule (#B45309) present and only in the bottom quarter,
// and the middle row crossing cream-brown edges at least 6 times (D stem, D bowl, both arms of the V; a filled shape
// crosses 2).  Also read the built dist: it must contain favicon.svg and its index.html must not mention vite.svg.
//
//   npx --no-install vite build --outDir <dist> && DIST=<dist> env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/favicon.test.mjs   (from frontend/)
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { openSite, DESKTOP, BOOKS } from './harness.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const DIST = process.env.DIST || path.resolve(here, '../../dist');
const blank = (why) => `tab shows the blank-page icon: ${why}`;

test('the built site ships a favicon and index.html no longer points at vite.svg', () => {
    assert.ok(fs.existsSync(path.join(DIST, 'favicon.svg')), blank('dist has no favicon.svg'));
    const html = fs.readFileSync(path.join(DIST, 'index.html'), 'utf8');
    assert.ok(!html.includes('vite.svg'), blank('built index.html still mentions vite.svg'));
});

test('the tab icon loads and is the brown-and-cream monogram', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS } });
    try {
        const n = await s.ev('document.querySelectorAll(\'link[rel~="icon"]\').length');
        assert.equal(n, 1, blank(`${n} icon links in the page, expected exactly 1`));
        const href = await s.ev('document.querySelector(\'link[rel~="icon"]\').href');

        const got = await s.ev(`fetch(${JSON.stringify(href)}).then(async r => ({ status: r.status, type: r.headers.get('content-type') || '', body: await r.text() }))`);
        assert.equal(got.status, 200, blank(`${href} answered ${got.status}`));
        assert.ok(got.type.startsWith('image/svg+xml'), blank(`${href} is served as "${got.type}", not an SVG image`));
        assert.match(got.body, /^\s*(<\?xml[^>]*\?>\s*)?<svg/, blank('the file does not start with <svg'));
        const body = got.body.replace(/xmlns(:\w+)?="http:\/\/www\.w3\.org\/[^"]*"/g, '');   // the namespace is a name, not a fetch
        const unsafe = [
            [/<script/i, 'contains a script'], [/\son[a-z]+\s*=/i, 'contains an event handler (on...=)'],
            [/href\s*=/i, 'refers to another file or address (href)'], [/url\s*\(/i, 'refers to another file or address (url())'],
            [/@import/i, 'imports a stylesheet'], [/<(image|foreignObject|use|iframe|embed|object)\b/i, 'embeds another document or image'],
            [/<!ENTITY/i, 'declares an XML entity'], [/https?:|\/\//i, 'mentions an address'],
            [/<text\b/i, 'draws <text>, which needs a font a tab does not have'],
        ];
        for (const [re, why] of unsafe) assert.ok(!re.test(body), blank(`the icon ${why}`));

        const px = await s.ev(`new Promise((resolve) => {
            const img = new Image();
            img.onerror = () => resolve({ error: 'the icon would not load as an image' });
            img.onload = () => {
                const N = 64, c = document.createElement('canvas'); c.width = N; c.height = N;
                const g = c.getContext('2d'); g.drawImage(img, 0, 0, N, N);
                const d = g.getImageData(0, 0, N, N).data;
                const near = (i, r, gg, b) => d[i + 3] === 255 && Math.abs(d[i] - r) <= 24 && Math.abs(d[i + 1] - gg) <= 24 && Math.abs(d[i + 2] - b) <= 24;
                const kind = (i) => near(i, 0xE6, 0xD5, 0xB8) ? 'c' : near(i, 0x4A, 0x3B, 0x32) ? 'b' : near(i, 0xB4, 0x53, 0x09) ? 'a' : '';
                const seen = new Set(); let brown = 0, creamL = 0, creamR = 0, amber = 0, amberHigh = 0;
                for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
                    const i = 4 * (y * N + x), k = kind(i);
                    if (d[i + 3] === 255) seen.add(d[i] + ',' + d[i + 1] + ',' + d[i + 2]);
                    if (k === 'b') brown++;
                    if (k === 'c') { if (x < N / 2) creamL++; else creamR++; }
                    if (k === 'a') { amber++; if (y < 0.75 * N) amberHigh++; }
                }
                let edges = 0, last = '';
                const row = Math.round(0.47 * N);   // through the D's counter and both arms of the V
                for (let x = 0; x < N; x++) { const k = kind(4 * (row * N + x)); if (k === 'c' || k === 'b') { if (last && k !== last) edges++; last = k; } }
                const pc = (n) => 100 * n / (N * N);
                resolve({ colours: seen.size, brown: pc(brown), creamL: pc(creamL), creamR: pc(creamR), amber: pc(amber), amberHigh: pc(amberHigh), edges });
            };
            img.src = ${JSON.stringify(href)};
        })`);
        assert.ok(!px.error, blank(px.error));
        console.log(`favicon 64x64: ${JSON.stringify(px)}`);
        const f1 = (v) => v.toFixed(1);
        assert.ok(px.colours >= 3, blank(`only ${px.colours} opaque colour(s)`));
        assert.ok(px.brown >= 30, blank(`only ${f1(px.brown)}% of the icon is the brown #4A3B32 background (needs 30%)`));
        assert.ok(px.creamL >= 3, blank(`only ${f1(px.creamL)}% cream #E6D5B8 in the left half: no D (needs 3%)`));
        assert.ok(px.creamR >= 3, blank(`only ${f1(px.creamR)}% cream #E6D5B8 in the right half: no V (needs 3%)`));
        assert.ok(px.amber >= 1, blank(`only ${f1(px.amber)}% amber #B45309: no rule under the letters (needs 1%)`));
        assert.ok(px.amberHigh === 0, blank(`${f1(px.amberHigh)}% amber above the bottom quarter: the rule is not under the letters`));
        assert.ok(px.edges >= 6, blank(`the middle row crosses ${px.edges} cream-brown edges; the two letters cross at least 6`));
    } finally { await s.close(); }
});
