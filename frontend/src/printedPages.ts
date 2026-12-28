// The printed page of a leaf, from the scan file page. D-009.
//
// This file contains NO page offsets, and it must never gain one. The two
// served volumes do not share an offset — volume 1's is 88 and volume 7's is
// 26 — so a constant copied here would be a wrong number on one of them, and
// a default would be a wrong number on every unmapped volume. The mapping is
// derived once, in backend/printed_pages.py, from readings of the running
// heads, and travels on the response as `page_mappings`. Everything here only
// consumes what the server sent.
//
// The gallery renders one leaf either side of the cited page, and the scroll
// tracker reports whichever file page is visible, so the UI must be able to
// label a page the evidence list does not contain. That is why the mapping
// comes as a per-volume record rather than a per-row value.

import type { CaptionTarget } from './viewerFocus';

export interface PageMapping {
    offset: number;
    file_page_first: number;
    file_page_last: number;
}

export type PageMappings = Record<string, PageMapping>;

// Mirrors backend/printed_pages.py's BASIS_* values. A caller that shows no
// page number can say WHY, and an operator can tell "this leaf has no printed
// number" from "nobody mapped this volume" — different facts, and one of them
// is a bug.
export type PrintedPageBasis =
    | 'derived-offset'
    | 'front-matter'
    | 'back-matter'
    | 'volume-not-mapped'
    | 'file-page-invalid';

export interface PrintedPage {
    printed: number | null;
    basis: PrintedPageBasis;
}

// A leaf with no printed number is NAMED, never numbered. Front matter is not
// "page 0" and back matter is not "page 872".
const NO_NUMBER_LABEL: Record<PrintedPageBasis, string> = {
    'derived-offset': '',
    'front-matter': 'Front matter',
    'back-matter': 'Unnumbered',
    'volume-not-mapped': 'Page not mapped',
    'file-page-invalid': 'Page not mapped',
};

export function resolvePrintedPage(
    vol: number | null | undefined,
    filePage: number | null | undefined,
    mappings: PageMappings | undefined,
): PrintedPage {
    if (vol === null || vol === undefined || filePage === null || filePage === undefined) {
        return { printed: null, basis: 'file-page-invalid' };
    }
    if (!Number.isFinite(vol) || !Number.isFinite(filePage) || filePage < 1) {
        return { printed: null, basis: 'file-page-invalid' };
    }
    const m = mappings ? mappings[String(vol)] : undefined;
    // An absent record means the server could state no printed number for this
    // volume. Show none. Do NOT fall back to the file page: substituting it is
    // the whole of D-009.
    if (!m) return { printed: null, basis: 'volume-not-mapped' };
    if (filePage < m.file_page_first) return { printed: null, basis: 'front-matter' };
    if (filePage > m.file_page_last) return { printed: null, basis: 'back-matter' };

    const printed = filePage - m.offset;
    if (printed < 1) return { printed: null, basis: 'front-matter' };
    return { printed, basis: 'derived-offset' };
}

/** "Page 18", or the name of the state for a leaf with no printed number. */
export function pageLabel(
    vol: number | null | undefined,
    filePage: number | null | undefined,
    mappings: PageMappings | undefined,
): string {
    const r = resolvePrintedPage(vol, filePage, mappings);
    if (r.printed !== null) return `Page ${r.printed}`;
    return NO_NUMBER_LABEL[r.basis];
}

/** "Vol. 1 — Page 18", or "Vol. 1 — Front matter". */
export function volumePageLabel(
    vol: number | null | undefined,
    filePage: number | null | undefined,
    mappings: PageMappings | undefined,
): string {
    return `Vol. ${vol} — ${pageLabel(vol, filePage, mappings)}`;
}

/**
 * The viewer badge, from the caption decision in viewerFocus.ts. D-008.
 *
 * It names the leaf on screen, and when that leaf is not one the citation
 * claims it also names where the citation is. The badge therefore has no form
 * in which it says a page number without saying what that number is: the old
 * badge showed a bare number computed from whichever leaf the observer liked,
 * which on the witnessed failure was the leaf before the citation.
 */
export function viewerBadgeLabel(
    vol: number | null | undefined,
    target: CaptionTarget,
    mappings: PageMappings | undefined,
): string {
    const shown = volumePageLabel(vol, target.page, mappings);
    if (target.basis === 'reader-scrolled-away') {
        return `${shown} · cited: ${pageLabel(vol, target.citedPage, mappings)}`;
    }
    return shown;
}
