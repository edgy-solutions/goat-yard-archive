// Born-test for F45: shownCitation picks the sentence's own page and citation, or the chunk's.
//
// Run it:
//
//   node --experimental-strip-types frontend/tests/test_sentenceCitation.ts
//
// Invented ASCII data only. Exits non-zero on any failure or a check-count mismatch.

import { shownCitation, type SentenceCitationSource } from '../src/sentenceCitation.ts';

const EXPECTED_CHECKS = 23;
let checks = 0;
let failures = 0;

function check(got: unknown, want: unknown, label: string): void {
    checks += 1;
    const g = JSON.stringify(got);
    const w = JSON.stringify(want);
    if (g === w) {
        console.log('PASS ' + label);
    } else {
        failures += 1;
        console.log('FAIL ' + label + ': got ' + g + ' want ' + w);
    }
}

const CHUNK = { page: 91, citation: '[Vol 1, p. 3]', printed_page: 3, printed_page_basis: 'derived' };
const SENT = { page: 92, citation: '[Vol 1, p. 4]', printed_page: 4, printed_page_basis: 'derived' };
const FROM_CHUNK = { page: 91, citation: '[Vol 1, p. 3]', printed_page: 3, printed_page_basis: 'derived' };
const FROM_SENT = { page: 92, citation: '[Vol 1, p. 4]', printed_page: 4, printed_page_basis: 'derived' };

function ev(sentence: Record<string, unknown>): SentenceCitationSource {
    return { ...CHUNK, sentence_data: [{ sentence_id: 'T_1_2_S03', ...sentence } as never] };
}

// the sentence's values are used, all four together
check(shownCitation(ev(SENT), 'T_1_2_S03', [90, 91, 92, 93]), FROM_SENT, 'a) sentence values used, page in the gallery');
check(shownCitation(ev(SENT), 'T_1_2_S03'), FROM_SENT, 'a) no galleryPages given: sentence values used');
check(shownCitation(ev(SENT), 'T_1_2_S03', []), FROM_CHUNK, 'a) empty galleryPages given: chunk values (page not in it)');

// missing page, missing citation
check(shownCitation(ev({ citation: '[Vol 1, p. 4]', printed_page: 4, printed_page_basis: 'derived' }), 'T_1_2_S03'),
    FROM_CHUNK, 'b) missing page: chunk values');
check(shownCitation(ev({ page: 92, printed_page: 4, printed_page_basis: 'derived' }), 'T_1_2_S03'),
    FROM_CHUNK, 'b) missing citation: chunk values, not a mix');
check(shownCitation(ev({ page: 92, citation: '', printed_page: 4 }), 'T_1_2_S03'),
    FROM_CHUNK, 'b) empty citation: chunk values');

// bad pages
check(shownCitation(ev({ ...SENT, page: 92.5 }), 'T_1_2_S03'), FROM_CHUNK, 'c) page 92.5: chunk values');
check(shownCitation(ev({ ...SENT, page: NaN }), 'T_1_2_S03'), FROM_CHUNK, 'c) page NaN: chunk values');
check(shownCitation(ev({ ...SENT, page: Infinity }), 'T_1_2_S03'), FROM_CHUNK, 'c) page Infinity: chunk values');
check(shownCitation(ev({ ...SENT, page: '92' }), 'T_1_2_S03'), FROM_CHUNK, 'c) page "92" (a string): chunk values');

// sentence id
check(shownCitation(ev(SENT), null), FROM_CHUNK, 'd) sid null: chunk values');
check(shownCitation(ev(SENT), undefined), FROM_CHUNK, 'd) sid undefined: chunk values');
check(shownCitation(ev(SENT), ''), FROM_CHUNK, 'd) sid empty: chunk values');
check(shownCitation(ev(SENT), 'T_1_2_S99'), FROM_CHUNK, 'd) sid not found: chunk values');

// gallery
check(shownCitation(ev(SENT), 'T_1_2_S03', [90, 91]), FROM_CHUNK, 'e) page outside galleryPages: chunk values');
check(shownCitation(ev(SENT), 'T_1_2_S03', [92]), FROM_SENT, 'e) page inside galleryPages: sentence values');

// never mixes
const mixed = shownCitation(ev({ page: 92, citation: '[Vol 1, p. 4]' }), 'T_1_2_S03');
check(mixed, { page: 92, citation: '[Vol 1, p. 4]' }, 'f) a sentence with only page and citation: only its values, none from the chunk');
check('printed_page' in mixed && mixed.printed_page !== undefined, false, 'f) no chunk printed_page leaks into it');

// the chunk with no sentence_data at all
check(shownCitation({ ...CHUNK }, 'T_1_2_S03'), FROM_CHUNK, 'g) no sentence_data: chunk values');
check(shownCitation({ ...CHUNK, sentence_data: [] }, 'T_1_2_S03'), FROM_CHUNK, 'g) empty sentence_data: chunk values');

// pre-F45 data: a sentence with only id and text
check(shownCitation(ev({ text: 'invented', index: 3 }), 'T_1_2_S03', [91, 92]), FROM_CHUNK,
    'g) pre-F45 sentence (no page keys): chunk values');

// the other sentence of the chunk is not used
const two: SentenceCitationSource = {
    ...CHUNK,
    sentence_data: [
        { sentence_id: 'T_1_2_S02', page: 91, citation: '[Vol 1, p. 3]', printed_page: 3, printed_page_basis: 'derived' },
        { sentence_id: 'T_1_2_S03', ...SENT },
    ],
};
check(shownCitation(two, 'T_1_2_S02', [91, 92]).page, 91, 'h) the first sentence is on the start page');
check(shownCitation(two, 'T_1_2_S03', [91, 92]).page, 92, 'h) the second sentence is on the next page');

console.log('checks ' + checks + ', failures ' + failures);
if (checks !== EXPECTED_CHECKS) {
    console.log('FAIL check count: got ' + checks + ' want ' + EXPECTED_CHECKS);
}
process.exit(failures === 0 && checks === EXPECTED_CHECKS ? 0 : 1);
