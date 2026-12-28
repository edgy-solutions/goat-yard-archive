// Which footnotes a stretch of answer prose may show (0.4.0, prod report B7).
//
// The answer's `[^N]` marks were looked up in ONE list merged from every
// evidence passage, first match wins. With two passages that both have a note
// 4, a quote from the second showed the first one's note. Now each stretch of
// prose takes its notes from the passages cited right after it. Prose with no
// citation after it uses every passage, but keeps a number only when all its
// definitions agree, so the tooltip shows "not found" rather than a wrong note.
//
// DOES NOT: change the click-to-scroll target, which is `footnote-N` in the
// evidence pane, i.e. whichever passage the pane is showing.

export interface FootnoteSource {
    sentence_data?: Array<{ sentence_id: string }>;
    footnotes?: string[];
}

// The same pattern App.tsx splits answer lines with, anchored.
export const CITATION_PART = /^\[[A-Za-z0-9_, -]+\]$/;

/** The number a footnote definition starts with: "[4] Text" -> "4". */
export function footnoteNumber(def: string): string | null {
    const m = def.match(/^\[(\d+|[a-ik-uw-z])\]/);
    return m ? m[1] : null;
}

/** The note labels a text marks with `[^N]` or `[^a]`, in order: "x[^a] y[^12]" -> ["a", "12"]. */
export function noteLabelsInText(text: string): string[] {
    const labels: string[] = [];
    for (const m of text.matchAll(/\[\^(\d+|[a-ik-uw-z])\]/g)) labels.push(m[1]);
    return labels;
}

/** The labels cited right after parts[idx]: the citation parts that follow it,
 *  with only whitespace between. Empty when other prose comes first. */
export function citedAfter(parts: string[], idx: number, toIds: (part: string) => string[]): string[] {
    const ids: string[] = [];
    for (let j = idx + 1; j < parts.length; j++) {
        const p = parts[j];
        if (CITATION_PART.test(p)) {
            ids.push(...toIds(p));
            continue;
        }
        if (p.trim() === '') continue;
        break;
    }
    return ids;
}

/** Keep a footnote number only when every definition of it is the same text. */
function unambiguous(defs: string[]): string[] {
    const texts = new Map<string, Set<string>>();
    for (const d of defs) {
        const n = footnoteNumber(d);
        if (n === null) continue;
        if (!texts.has(n)) texts.set(n, new Set());
        texts.get(n)!.add(d);
    }
    return Array.from(new Set(defs)).filter(d => {
        const n = footnoteNumber(d);
        return n !== null && texts.get(n)!.size === 1;
    });
}

/** The footnote definitions for one stretch of prose. */
export function footnotesForProse(citedIds: string[], evidence: FootnoteSource[]): string[] {
    const cited = evidence.filter(ev =>
        (ev.sentence_data || []).some(s => citedIds.indexOf(s.sentence_id) !== -1));
    const pool = cited.length > 0 ? cited : evidence;
    return unambiguous(pool.flatMap(ev => ev.footnotes || []));
}
