// The leaves the scan gallery shows for one piece of evidence: the cited page(s) with one leaf either side.
// Pure, so it can be tested under plain `node --test` (no React, no DOM).
import { pageLabel, type PageMappings } from './printedPages.ts';
import { columnWideBoxes } from './highlightBoxes.ts';

export interface Rect { x: number; y: number; w: number; h: number; }

export interface ScanPageHighlight {
    vol: number;
    page: number;
    boxes: Rect[];
}

/** The part of an evidence item the gallery reads. The backend may send `page: null` (gill_search.py). */
export interface GalleryEvidence {
    vol: number;
    page: number;
    scan: Rect[] | ScanPageHighlight[] | null;
}

export interface GalleryPage { vol: number; page: number; url: string; boxes: Rect[]; printedLabel: string }

const isFilePage = (p: unknown): p is number => typeof p === 'number' && Number.isInteger(p) && p >= 1;

// Prepare Pages for Gallery (Prev + Highlighted + Next)
export function galleryPages(ev: GalleryEvidence | null, mappings?: PageMappings): GalleryPage[] {
    if (!ev) return [];

    let pages: GalleryPage[] = [];
    let minPage = ev.page;
    let maxPage = ev.page;
    let vol = ev.vol;
    let highlights: ScanPageHighlight[] = [];

    // Normalize Scan Data
    if (ev.scan) {
        if (Array.isArray(ev.scan) && ev.scan.length > 0 && 'page' in ev.scan[0]) {
            // New Format
            highlights = ev.scan as ScanPageHighlight[];
        } else if (Array.isArray(ev.scan)) {
            // Old Format (Rect[]) - assume current page
            highlights = [{ vol: ev.vol, page: ev.page, boxes: ev.scan as Rect[] }];
        } else {
            // Single Object Rect
            highlights = [{ vol: ev.vol, page: ev.page, boxes: [ev.scan as Rect] }];
        }
    }

    // A page that is not a file page (null, 0, a fraction, a string) cannot be shown. Without this guard a null
    // page made minPage and maxPage null, so the gallery showed page 1 of the volume as if it were the cited
    // page, with no warning. Better no leaves than the wrong one.
    const hadHighlights = highlights.length > 0;
    highlights = highlights.filter(h => isFilePage(h.page));
    // Highlights were given but none names a page: the citation has nowhere to point.
    if (hadHighlights && highlights.length === 0) return [];

    if (highlights.length > 0) {
        minPage = Math.min(...highlights.map(h => h.page));
        maxPage = Math.max(...highlights.map(h => h.page));
        vol = highlights[0].vol; // Assume single volume for now
    } else if (!isFilePage(ev.page)) {
        return [];
    }

    // Add Context Pages (One before, One after)
    const startPage = Math.max(1, minPage - 1);
    const endPage = maxPage + 1; // Limit logic?

    for (let p = startPage; p <= endPage; p++) {
        // Find boxes for this page
        const h = highlights.find(x => x.page === p && x.vol === vol);
        pages.push({
            vol: vol,
            page: p,
            // Suffix is the volume number, not an image index — extract_images.py
            // writes page{N}_image{volume}.png, which setup_minio.py uploads as
            // vol{volume}_page{N}_image{volume}.png. Hardcoding _image1 only ever
            // worked while volume 1 was the sole volume.
            url: `/scans/vol${vol}_page${p}_image${vol}.png`,
            // Only column-wide rectangles are drawn and scrolled to: the
            // stored set also carries stray narrow tokens (a running-head
            // ";" for Luke 8:11). Filtered HERE, once, so the drawing, the
            // scroll target, the badge's claimed leaves and the load wait all
            // see the same set. See highlightBoxes.ts. RULING_20261220p.
            boxes: h ? columnWideBoxes(h.boxes) : [],
            // The label is resolved per leaf, not per row: a context page
            // one either side of the citation is not in the evidence list,
            // and a leaf with no printed number gets the name of its state
            // rather than a substituted file page.
            printedLabel: pageLabel(vol, p, mappings)
        });
    }

    return pages;
}

// The words the viewer shows when a passage is chosen but has no leaf to show (ruling 24u, approved wording).
export const NO_SCAN_PAGE_MESSAGE = 'No scan page is recorded for this passage.';

/** The viewer's empty-state message: only when a passage is chosen and none of its leaves can be shown. */
export function emptyViewerMessage(ev: GalleryEvidence | null, pages: readonly GalleryPage[]): string | null {
    return ev && pages.length === 0 ? NO_SCAN_PAGE_MESSAGE : null;
}
