// node --test frontend/test/galleryPagesNullPage.test.mjs   (Node 22.18 or later strips the TypeScript types)
// The gallery must not show page 1 of a volume for a citation that has no page (backend may send "page": null),
// and a page the gallery reported for one verse must not caption the next.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { galleryPages, emptyViewerMessage, NO_SCAN_PAGE_MESSAGE } from '../src/galleryPages.ts';
import { visiblePageFor } from '../src/viewerFocus.ts';

// Column-wide: MIN_HIGHLIGHT_WIDTH is 1024 (highlightBoxes.ts); this box is 1100 wide.
const WIDE = { x: 100, y: 200, w: 1100, h: 40 };
const ev = (page, vol, scan) => ({ vol, page, scan });

for (const bad of [null, undefined, 0, -3, 2.5, '7']) {
    test(`page ${JSON.stringify(bad)} with no scan shows no leaves`, () => {
        assert.deepEqual(galleryPages(ev(bad, 1, null)), []);
    });
}

test('page 5, vol 7, no scan: leaves 4,5,6 with no boxes', () => {
    const pages = galleryPages(ev(5, 7, null));
    assert.deepEqual(pages.map(p => p.page), [4, 5, 6]);
    assert.deepEqual(pages.map(p => p.url), [
        '/scans/vol7_page4_image7.png', '/scans/vol7_page5_image7.png', '/scans/vol7_page6_image7.png']);
    assert.ok(pages.every(p => p.boxes.length === 0 && p.vol === 7));
});

test('page 1, vol 1, no scan: leaves 1,2 (start clamps at 1)', () => {
    assert.deepEqual(galleryPages(ev(1, 1, null)).map(p => p.page), [1, 2]);
});

test('new-format scan, pages 10 and 11: leaves 9..12, boxes on 10 and 11 only', () => {
    const scan = [{ vol: 1, page: 10, boxes: [WIDE] }, { vol: 1, page: 11, boxes: [WIDE] }];
    const pages = galleryPages(ev(10, 1, scan));
    assert.deepEqual(pages.map(p => p.page), [9, 10, 11, 12]);
    assert.deepEqual(pages.map(p => p.boxes.length), [0, 1, 1, 0]);
});

test('new-format scan, one valid page 10 and one null page: leaves 9..11 only', () => {
    const scan = [{ vol: 1, page: null, boxes: [WIDE] }, { vol: 1, page: 10, boxes: [WIDE] }];
    const pages = galleryPages(ev(10, 1, scan));
    assert.deepEqual(pages.map(p => p.page), [9, 10, 11]);
    assert.deepEqual(pages.map(p => p.boxes.length), [0, 1, 0]);
});

test('new-format scan whose every page is null shows no leaves', () => {
    assert.deepEqual(galleryPages(ev(10, 1, [{ vol: 1, page: null, boxes: [WIDE] }])), []);
});

test('old-format Rect[] scan with page null shows no leaves', () => {
    assert.deepEqual(galleryPages(ev(null, 1, [WIDE])), []);
});

test('no evidence shows no leaves', () => {
    assert.deepEqual(galleryPages(null), []);
});

test('visiblePageFor: only for the evidence it was reported for', () => {
    const a = { id: 'a' };
    const aCopy = { id: 'a' };
    assert.equal(visiblePageFor({ ev: a, page: 12 }, a), 12);
    assert.equal(visiblePageFor({ ev: a, page: 12 }, aCopy), null);
    assert.equal(visiblePageFor(null, a), null);
    assert.equal(visiblePageFor({ ev: a, page: 12 }, null), null);
});

test('PRECONDITION: App.tsx imports galleryPages and visiblePageFor', () => {
    const src = readFileSync(fileURLToPath(new URL('../src/App.tsx', import.meta.url)), 'utf8');
    assert.match(src, /import\s*\{[^}]*\bgalleryPages\b[^}]*\}\s*from\s*'\.\/galleryPages\.ts'/);
    assert.match(src, /import\s*\{[^}]*\bvisiblePageFor\b[^}]*\}\s*from\s*'\.\/viewerFocus'/);
});

test('the empty-viewer words are the approved ones (ruling 24u)', () => {
    assert.equal(NO_SCAN_PAGE_MESSAGE, 'No scan page is recorded for this passage.');
});

test('emptyViewerMessage: a chosen passage with no leaf gets the message', () => {
    const e = ev(null, 1, null);
    assert.equal(emptyViewerMessage(e, galleryPages(e)), NO_SCAN_PAGE_MESSAGE);
    const e2 = ev(null, 1, [WIDE]);
    assert.equal(emptyViewerMessage(e2, galleryPages(e2)), NO_SCAN_PAGE_MESSAGE);
});

test('emptyViewerMessage: no message with leaves, or with no passage chosen', () => {
    const e = ev(5, 7, null);
    assert.equal(galleryPages(e).length, 3);
    assert.equal(emptyViewerMessage(e, galleryPages(e)), null);
    assert.equal(emptyViewerMessage(null, []), null);
});

test('App passes the message to the gallery, and the gallery shows it only with no leaves', () => {
    const app = readFileSync(fileURLToPath(new URL('../src/App.tsx', import.meta.url)), 'utf8');
    assert.match(app, /import\s*\{[^}]*\bemptyViewerMessage\b[^}]*\}\s*from\s*'\.\/galleryPages\.ts'/);
    assert.match(app, /emptyMessage=\{emptyViewerMessage\(activeEvidence, galleryPages\)\}/);
    const gal = readFileSync(fileURLToPath(new URL('../src/components/ScanGallery.tsx', import.meta.url)), 'utf8');
    assert.match(gal, /\{pages\.length === 0 && emptyMessage && \(/);
    assert.match(gal, /\{emptyMessage\}<\/p>/);
});
