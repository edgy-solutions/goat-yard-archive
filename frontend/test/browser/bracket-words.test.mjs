// What a visitor sees: words the answer puts in square brackets vanish.  "Blessed are the poor [in spirit] and the
// meek [sic]" is shown as "Blessed are the poor and the meek", with a doubled gap where the words were.  App.tsx takes
// every bracketed group of letters, digits, spaces, commas and hyphens for a list of sentence ids, and a group that
// matches no sentence in the evidence was dropped, whatever it held.  Groups that look like ids (GENESIS_1_End_S00, a
// non-canonical id the model writes) must still be hidden: Chris, 2026-12-20, raw ids are never shown.
//   npm run build && node --test --test-concurrency=1 test/browser/bracket-words.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS, askAndWait } from './harness.mjs';

const sid = (k) => `MATTHEW_5_1_S${String(k).padStart(2, '0')}`;
const PARAS = [
    `Blessed are the poor [in spirit] and the meek [sic] [${sid(1)}].`,
    `The next line cites a sentence that is not in the evidence [GENESIS_1_End_S00] and a real one [${sid(2)}].`,
    `Other id spellings [MATTHEW_5_s02] and a mixed group [GENESIS_1_End_S00, in spirit] leave nothing behind [${sid(2)}].`,
];
const SENTENCES = [
    { sentence_id: sid(1), text: 'The first sentence of the passage.' },
    { sentence_id: sid(2), text: 'The second sentence of the passage.' },
];
const answer = () => ({
    answer: PARAS.join('\n'),
    citations: SENTENCES.map(s => s.sentence_id),
    evidence: [{
        chunk_id: 'chunk-1', content: SENTENCES.map(s => s.text).join(' '), verse_ref: 'Matthew 5:1', citation: 'Matthew 5:1',
        vol: 7, page: 40, scan: null, score: 1, footnotes: [], sentence_data: SENTENCES,
    }],
    verified: true, refused: false, trace_id: 'trace-test',
});
const api = { ...BOOKS, '/api/search': () => [200, answer()] };

// The text of the smallest element that holds `phrase`.
const lineOf = (s, phrase) => s.ev(`(()=>{let best=null; for (const e of document.querySelectorAll('div,p,span'))
    if (e.textContent.includes(${JSON.stringify(phrase)}) && (!best || e.textContent.length < best.length)) best=e.textContent; return best})()`);
// The text of the answer line (the div.mb-4 that holds `phrase`).
const answerLine = (s, phrase) => s.ev(`(()=>{const e=[...document.querySelectorAll('div.mb-4')]
    .find(d=>d.textContent.includes(${JSON.stringify(phrase)})); return e ? e.textContent : null})()`);

test('bracketed words in an answer are shown, and an id-shaped group with no match is still hidden', async () => {
    const s = await openSite({ size: DESKTOP, api });
    try {
        await askAndWait(s, 'blessed');
        const first = await answerLine(s, 'Blessed are the poor');
        assert.ok(first, 'the answer line "Blessed are the poor…" is not on the page');
        assert.ok(first.includes('[in spirit]'), `"[in spirit]" is missing from the answer: ${JSON.stringify(first.slice(0, 90))}`);
        assert.ok(first.includes('[sic]'), `"[sic]" is missing from the answer: ${JSON.stringify(first.slice(0, 90))}`);
        assert.ok(!first.includes(sid(1)), `the sentence id is shown raw: ${JSON.stringify(first.slice(0, 120))}`);

        // Control: an id-shaped group that resolves to nothing stays hidden, and the real citation still renders.
        const second = await answerLine(s, 'The next line cites');
        assert.ok(second, 'the second answer line is not on the page');
        assert.ok(!second.includes('GENESIS_1_End_S00') && !second.includes('End_S00'),
            `a raw id is shown: ${JSON.stringify(second.slice(0, 120))}`);
        assert.ok(!second.includes(sid(2)), `the real sentence id is shown raw: ${JSON.stringify(second.slice(0, 120))}`);
        const chips = await s.ev(`[...document.querySelectorAll('div.mb-4 span.inline-flex')].length`);
        assert.ok(chips >= 2, `expected a citation for each real sentence id, found ${chips}`);
        assert.ok(await lineOf(s, 'and the meek'), 'the words after the bracket are lost');

        // Control: id-like groups in other spellings, and a group mixing an id with words, are hidden whole.
        const third = await answerLine(s, 'Other id spellings');
        assert.ok(third, 'the third answer line is not on the page');
        for (const bit of ['_s02', 's02', 'End_S00', '[,', ', in spirit', '[ ', ' ]'])
            assert.ok(!third.includes(bit), `the line shows ${JSON.stringify(bit)}: ${JSON.stringify(third.slice(0, 140))}`);
    } finally {
        await s.close();
    }
});
