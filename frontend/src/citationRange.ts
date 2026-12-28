// Expand a range-style sentence citation such as `[MATTHEW_24_45_S02-S04]`
// into the individual sentence labels S02, S03, S04 so each can be rendered
// as its own citation and matched against retrieved evidence.
//
// This mirrors the backend rule, backend/bot.py expand_cite_labels: stored
// labels are always at least two digits (pipeline/scripts/ingest.py writes
// f"{safe_ref}_S{i:02d}"), so the numbers are padded to max(2, width of the
// first number); "S01-03" is accepted as well as "S01-S03"; each number has at
// most 9 digits; the part before _S is a label prefix, [A-Za-z0-9_]+, the same
// class as bot.py's _CITE_LABEL_PARSE_RE.
//
// The cap exists because the model's text is untrusted input and this runs in
// the visitor's browser on every render: "X_S01-S999999999" would otherwise
// build a billion strings. A range that is reversed or longer than
// MAX_CITE_RANGE is returned unchanged, which then matches no evidence.

export const MAX_CITE_RANGE = 50;

export function expandSentenceIdRange(id: string): string[] {
    const m = id.match(/^([A-Za-z0-9_]+_S)(\d{1,9})-S?(\d{1,9})$/);
    if (!m) return [id];
    const [, prefix, startStr, endStr] = m;
    const start = parseInt(startStr, 10);
    const end = parseInt(endStr, 10);
    if (end < start || end - start + 1 > MAX_CITE_RANGE) return [id];
    const padTo = Math.max(2, startStr.length);
    const result: string[] = [];
    for (let n = start; n <= end; n++) {
        result.push(`${prefix}${String(n).padStart(padTo, '0')}`);
    }
    return result;
}
