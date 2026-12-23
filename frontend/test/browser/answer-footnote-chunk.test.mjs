// What a visitor sees: an answer that quotes Gill can carry his footnote markers ("[1]"), and pointing at one shows
// the note.  The answer gathers the notes of every passage it cites into one list and shows the first note numbered
// 1, but notes are numbered from 1 on every page.  So when the answer cites two passages from different pages and
// quotes the second, the "[1]" in that quote shows the first passage's note: the wrong note, with nothing to say so.
// The test cites two passages, each with its own note 1, and quotes each once with its marker.  Pointing at each
// marker must show the note of the passage that sentence cites.
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/answer-footnote-chunk.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS, askAndWait } from './harness.mjs';

const NOTE_A = '[1] Note of the first passage, on page forty.';
const NOTE_B = '[1] Note of the second passage, on page forty-one.';
const passage = (id, page, note, words) => ({
    chunk_id: `chunk-${page}`, verse_ref: 'Matthew 5:1', citation: 'Matthew 5:1', vol: 7, page, scan: null, score: 1,
    content: `${words}[^1] and the rest of the passage.`, footnotes: [note],
    sentence_data: [{ sentence_id: id, text: `${words}[^1] and the rest of the passage.` }],
});
const ANSWER = {
    answer: [
        'Gill writes that "the multitudes followed him[^1]" [MATTHEW_5_1_S01].',
        'He adds that "he went up into a mountain[^1]" [MATTHEW_5_1_S02].',
    ].join('\n'),
    citations: ['MATTHEW_5_1_S01', 'MATTHEW_5_1_S02'],
    evidence: [
        passage('MATTHEW_5_1_S01', 40, NOTE_A, 'the multitudes followed him'),
        passage('MATTHEW_5_1_S02', 41, NOTE_B, 'he went up into a mountain'),
    ],
    verified: true, refused: false, trace_id: 'trace-test',
};
const done = async (s) => { await s.sleep(500); await s.close(); };

// The footnote markers in the answer, in order: the hover target around each "[1]".
const MARKS = `[...document.querySelectorAll('.answer-pane-responsive span.cursor-help')].filter(e=>/^\\[\\d+\\]$/.test(e.textContent.trim()))`;
const at = (i) => `(()=>{const e=${MARKS}[${i}];if(!e)return null;e.scrollIntoView({block:'center',behavior:'instant'});
    const r=e.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`;
const TIP = `(()=>{const t=document.querySelector('body > div.bg-gray-900');return t?t.textContent.trim():null})()`;

test('desktop: each footnote marker in the answer shows the note of the passage its sentence cites', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => [200, ANSWER] } });
    try {
        await askAndWait(s, 'the multitudes');
        const n = await s.ev(`${MARKS}.length`);
        assert.equal(n, 2, `the answer shows ${n} footnote markers, not 2`);
        const seen = [];
        for (const [i, want] of [[0, NOTE_A], [1, NOTE_B]]) {
            const p = await s.ev(at(i));
            assert.ok(p, `marker ${i} has no box`);
            await s.sleep(150);
            await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: p.x, y: p.y });
            let text = null;
            for (let k = 0; k < 20 && !text; k++) { await s.sleep(100); text = await s.ev(TIP); }
            assert.ok(text, `no note shown over marker ${i}`);
            seen.push(text);
            await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: 1, y: 1 });
            for (let k = 0; k < 20 && (await s.ev(TIP)); k++) await s.sleep(50);
        }
        assert.deepEqual(seen, [NOTE_A, NOTE_B], `the notes shown were ${JSON.stringify(seen)}`);
    } finally { await done(s); }
});
