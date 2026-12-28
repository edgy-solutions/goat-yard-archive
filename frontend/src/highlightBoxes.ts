// Which stored highlight rectangles the viewer draws. RULING_20261220p item 1.
//
// Pure, no imports, no DOM, so frontend/tests/test_highlightBoxes.ts can run it
// under `node --experimental-strip-types` the way test_viewerFocus.ts runs
// viewerFocus.ts.
//
// THE DEFECT. Each passage's rectangles come from the verse alignment, stored
// unfiltered at ingest. Besides the passage's own column-wide block, 356 of
// 8,729 verse passages (vol. 1 and vol. 7) also carry a NARROW rectangle: a
// stray word or punctuation token the alignment gave the passage. Most often it
// is a running-head token near the top of the page, absorbed by the page's last
// verse. Luke 8:11 (vol. 7, file page 603) is the witness: a 19 x 32 px box on
// a ";" in the running head, far from its block at the foot of the page. The
// viewer drew every rectangle and scrolled to the union of all of them, so the
// reader got a few-pixel mark beside the wrong words and a scroll that centred
// on neither.
//
// THE RULE. Draw, and scroll to, only rectangles at least MIN_HIGHLIGHT_WIDTH
// scan pixels wide. A passage with none shows its page with no highlight:
// ScanGallery then takes viewerFocus.ts's 'cited-page-top' path, as it already
// does for a citation with no coordinates.
//
// WHERE 1024 COMES FROM. It is the criterion of the census the ruling was made
// on, not a fitted threshold. Over the alignment checkpoint (dr-voluminous
// ops_20261220/highlight_census_20261221, 10,884 rectangles), widths fall in
// ONE populated mode: 10,201 in [1024, 2048) and 303 in [2048, 4096), against
// 380 spread thinly from 4 to 1023 px (73 of them in [512, 1024)). A column of
// text is about 1,470 scan px wide in both volumes (median column box: vol. 1
// 1472, vol. 7 1480). With one mode there is no midpoint between modes to take,
// so the census's own boundary is used, and the ruling's count ("the 9
// passages with no column-wide block") is the count at exactly this value.
// The scan pixel is the unit of the stored rectangles, before any scaling to
// the rendered image.
//
// WHAT THIS DOES NOT DO. It does not highlight the quoted sentence: the stored
// rectangles are per passage, and sentence positions do not exist yet. That
// waits for the new text. A narrow rectangle that WAS the passage's own last
// short line is dropped too: a line ending a paragraph a few words in is under
// 1024 px, and is lost with the strays. A stray that happens to be 1024 px or
// wider is still drawn.

export const MIN_HIGHLIGHT_WIDTH = 1024;

export interface HighlightRect {
    x: number;
    y: number;
    w: number;
    h: number;
}

/**
 * The rectangles to draw and scroll to: those at least MIN_HIGHLIGHT_WIDTH
 * wide. Order is kept. A non-finite width (a malformed record) is dropped
 * rather than drawn, because a comparison with NaN is false either way and the
 * rule must say which way it falls.
 */
export function columnWideBoxes<T extends HighlightRect>(boxes: readonly T[] | null | undefined): T[] {
    if (!boxes) return [];
    return boxes.filter(b => Number.isFinite(b.w) && b.w >= MIN_HIGHLIGHT_WIDTH);
}
