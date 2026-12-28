// What a visitor may see, owned here and tested in frontend/test/visibleText.test.mjs.
// Chris, 2026-12-20: raw sentence IDs such as [XXX_S12] are never shown to a visitor; the server's own
// error text is never displayed (a plain sentence instead; the detail may go with a feedback report).

// A sentence ID is a reference made safe (letters, digits, underscores) followed by _S and digits, e.g.
// MATTHEW_24_45_S02 (pipeline/scripts/ingest.py). The model also writes ranges (..._S02-S04) and
// non-canonical forms with lowercase letters (GENESIS_1_End_S00). Ordinary prose never contains "_S<digits>".
const ID = String.raw`[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*_S\d+(?:-S?\d+)?`;
const BRACKETED_IDS = new RegExp(String.raw`\[\s*${ID}(?:\s*,\s*${ID})*\s*\]`, 'g');
const BARE_ID = new RegExp(String.raw`(?<![A-Za-z0-9_])${ID}(?![A-Za-z0-9_])`, 'g');

// Remove every sentence ID from text a visitor will read, bracketed or bare, then tidy the spaces left
// behind (no doubled spaces, no space before punctuation). Text with no ID comes back unchanged.
export function stripSentenceIds(text: string): string {
    const out = text.replace(BRACKETED_IDS, '').replace(BARE_ID, '');
    if (out === text) return text;
    return out
        .replace(/\(\s*\)/g, '')
        .replace(/[ \t]{2,}/g, ' ')
        .replace(/[ \t]+([,.;:!?)])/g, '$1')
        .replace(/\(\s+/g, '(')
        .replace(/^[ \t]+|[ \t]+$/gm, '');
}

// The label on a citation button: the verse reference, else the citation, else "Source"; never an ID.
export function citationLabel(verseRef?: string | null, citation?: string | null): string {
    const ref = stripSentenceIds((verseRef || '').trim());
    if (ref) return ref.toUpperCase();
    const cit = stripSentenceIds((citation || '').trim());
    return cit || 'Source';
}

export type SearchErrorKind = 'rate_limit' | 'backend_unavailable' | 'bad_request' | 'other';

// The plain sentence shown for each kind of failed search. The server's text is never shown. The
// rate-limit sentence is the backend's own 429 wording (backend/main.py, custom_rate_limit_handler), held
// here so that what a visitor reads does not depend on what reached the page.
export const SEARCH_ERROR_SENTENCE: Record<SearchErrorKind, string> = {
    rate_limit:
        'My dear friend, it appears you have exhausted your daily allowance of ten inquiries per day. ' +
        'To continue our study of the Scriptures together, I pray you would join our number by signing in, ' +
        'that we may search the deep things of God without constraint.',
    backend_unavailable:
        "We're briefly unable to reach the search index. This is usually a short interruption; the site " +
        'itself is otherwise working normally. Please try your inquiry again in a few minutes.',
    bad_request: 'That search did not go through. Please try again, or write to us if it keeps happening.',
    other: 'Something went wrong with that search. Please try again, or write to us if it keeps happening.',
};

// The note under an answer when a requested range has verses Gill does not comment on: the backend's own
// sentence (backend/main.py), or null when there are none. Refs are used as sent, trimmed.
export function rangeGapNote(refs?: string[] | null): string | null {
    const kept = (refs || []).map(r => (r || '').trim()).filter(Boolean);
    return kept.length === 0 ? null : "No commentary on " + kept.join(', ') + ' was found in the volumes on this site.';
}

// The sentence for a visitor who is signed in and has reached the signed-in daily limit (F8): no number,
// no ask to sign in. Same text as backend/main.py RATE_LIMIT_SENTENCE_SIGNED_IN.
export const RATE_LIMIT_SENTENCE_SIGNED_IN =
    "My dear friend, you have reached today's allowance of inquiries. " +
    'I pray you would return tomorrow, that we may continue our study of the Scriptures together.';

// The 429 body's "limit" word picks the sentence: 'signed_in' gets the signed-in one; anything else
// (missing, null, another word, a number) gets the anonymous one. The server's own text is still never shown.
export function rateLimitSentence(limit: unknown): string {
    return limit === 'signed_in' ? RATE_LIMIT_SENTENCE_SIGNED_IN : SEARCH_ERROR_SENTENCE.rate_limit;
}

// The detail sent with a feedback report after a failed search: one line, at most ERROR_DETAIL_MAX
// characters (worker/feedback.js LIMITS.errorDetail), or null.
export const ERROR_DETAIL_MAX = 500;
export function errorDetailForReport(detail: string | null | undefined): string | null {
    const one = (detail || '').replace(/\s+/g, ' ').trim();
    return one ? one.slice(0, ERROR_DETAIL_MAX) : null;
}
