// What a visitor sees: in the evidence pane, one sentence's last word touches the next sentence's first word in the
// text ("...saith.The Lord..."): copying the passage, or a screen reader, joins the two words, and on screen only
// the 4px of padding separates them.  ingest.py stores each sentence stripped (`"text": txt.strip()`), and
// HighlightedContent puts each in its own span with nothing between the spans.  The fix puts one plain space between
// the spans, outside them, so a highlight never covers it.
//   npm run build && node --test --test-concurrency=1 test/browser/evidence-sentence-spaces.test.mjs   (from frontend/)
// Pill click copied from evidence-scroll.test.mjs.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS, askAndWait } from './harness.mjs';

const sid = (k) => `MATTHEW_5_1_S${String(k).padStart(2, '0')}`;
const SENTENCES = [
    { sentence_id: sid(1), text: 'The Lord saith.' },
    { sentence_id: sid(2), text: 'Then he went up.' },
    { sentence_id: sid(3), text: 'And he taught them.' },
];
const answer = (sentenceData) => ({
    answer: `Gill writes that he went up [${sid(2)}].`,
    citations: [sid(2)],
    evidence: [{
        chunk_id: 'chunk-1', content: SENTENCES.map(s => s.text).join(' '), verse_ref: 'Matthew 5:1', citation: 'Matthew 5:1',
        vol: 7, page: 40, scan: null, score: 1, footnotes: [], ...(sentenceData ? { sentence_data: SENTENCES } : {}),
    }],
    verified: true, refused: false, trace_id: 'trace-test',
});
const apiFor = (sentenceData) => ({ ...BOOKS, '/api/search': () => [200, answer(sentenceData)] });
// The lemma rides on the evidence item as `lemma` (App.tsx passes activeEvidence.lemma and .verse_ref to HighlightedContent).
const LEMMA = 'And seeing the multitudes';
const withLemma = (sentenceData) => {
    const a = answer(sentenceData);
    a.evidence[0].lemma = LEMMA;
    return { ...BOOKS, '/api/search': () => [200, a] };
};
const PANE ='document.getElementById("evidence-scroll-container")';

for (const size of [PHONE, DESKTOP]) {
    const where = size.mobile ? 'phone' : 'desktop';

    test(`${where}: S1 the pane's text has a space between one sentence and the next`, async () => {
        const s = await openSite({ size, api: apiFor(true) });
        try {
            await askAndWait(s, 'went up');
            const text = await s.ev(`${PANE} ? ${PANE}.textContent : null`);
            assert.ok(text, 'there is no evidence pane');
            assert.ok(text.includes('saith. Then'), `no space between sentences 1 and 2: ${JSON.stringify(text.slice(0, 120))}`);
            assert.ok(text.includes('up. And'), `no space between sentences 2 and 3: ${JSON.stringify(text.slice(0, 120))}`);
            assert.ok(!text.includes('saith.Then'), 'sentences 1 and 2 touch');
            assert.ok(!text.includes('up.And'), 'sentences 2 and 3 touch');
        } finally {
            await s.close();
        }
    });

    test(`${where}: S2 no sentence span starts or ends with a space`, async () => {
        const s = await openSite({ size, api: apiFor(true) });
        try {
            await askAndWait(s, 'went up');
            for (const sent of SENTENCES) {
                const t = await s.ev(`(()=>{const e=${PANE}.querySelector('[id=${JSON.stringify(sent.sentence_id)}]');return e?e.textContent:null})()`);
                assert.ok(t !== null, `sentence ${sent.sentence_id} is not in the pane`);
                assert.ok(!/^\s|\s$/.test(t), `the span of ${sent.sentence_id} holds a space at an end: ${JSON.stringify(t)}`);
            }
        } finally {
            await s.close();
        }
    });

    test(`${where}: S3 each id is on one element, and the cited sentence is highlighted, text exact`, async () => {
        const s = await openSite({ size, api: apiFor(true) });
        try {
            await askAndWait(s, 'went up');
            const pill = await s.ev(`(()=>{const b=[...document.querySelectorAll('.answer-pane-responsive button')]
                .filter(b=>b.className.includes('cursor-pointer'))[0];if(!b)return null;b.scrollIntoView({block:'center'});
                const r=b.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
            assert.ok(pill, 'the answer has no citation to click');
            await s.press(pill);
            await s.sleep(1200);
            for (const sent of SENTENCES) {
                const n = await s.ev(`document.querySelectorAll('[id=${JSON.stringify(sent.sentence_id)}]').length`);
                assert.equal(n, 1, `${sent.sentence_id} is on ${n} elements`);
            }
            const hit = await s.ev(`(()=>{const e=document.getElementById(${JSON.stringify(sid(2))});return {cls:e.className,text:e.textContent}})()`);
            assert.ok(hit.cls.includes('bg-yellow-200'), `the cited sentence is not highlighted: ${hit.cls}`);
            assert.equal(hit.text, SENTENCES[1].text);
            const other = await s.ev(`document.getElementById(${JSON.stringify(sid(1))}).className.includes('bg-yellow-200')`);
            assert.equal(other, false, 'an uncited sentence is highlighted');
        } finally {
            await s.close();
        }
    });

    test(`${where}: S5 verse ref, lemma and first sentence are spaced apart`, async () => {
        const s = await openSite({ size, api: withLemma(true) });
        try {
            await askAndWait(s, 'went up');
            const text = await s.ev(`${PANE} ? ${PANE}.textContent : null`);
            assert.ok(text, 'there is no evidence pane');
            assert.ok(text.includes('5:1. And seeing'), `verse ref and lemma are not spaced: ${JSON.stringify(text.slice(0, 120))}`);
            assert.ok(text.includes('multitudes The Lord'), `lemma and first sentence are not spaced: ${JSON.stringify(text.slice(0, 120))}`);
            assert.ok(!text.includes('5:1.And') && !text.includes('multitudesThe'), 'words are joined');
        } finally {
            await s.close();
        }
    });

    test(`${where}: S6 fallback branch: lemma and content are spaced apart`, async () => {
        const s = await openSite({ size, api: withLemma(false) });
        try {
            await askAndWait(s, 'went up');
            const text = await s.ev(`${PANE} ? ${PANE}.textContent : null`);
            assert.ok(text, 'there is no evidence pane');
            assert.ok(text.includes('5:1. And seeing'), `verse ref and lemma are not spaced: ${JSON.stringify(text.slice(0, 120))}`);
            assert.ok(text.includes('multitudes The Lord'), `lemma and content are not spaced: ${JSON.stringify(text.slice(0, 120))}`);
            assert.ok(!text.includes('multitudesThe'), 'words are joined');
        } finally {
            await s.close();
        }
    });

    test(`${where}: S4 control: with no sentence data the pane shows the content unchanged`, async () => {
        const s = await openSite({ size, api: apiFor(false) });
        try {
            await askAndWait(s, 'went up');
            const text = await s.ev(`${PANE} ? ${PANE}.textContent : null`);
            assert.ok(text, 'there is no evidence pane');
            assert.ok(text.includes(SENTENCES.map(x => x.text).join(' ')), `the content is not shown unchanged: ${JSON.stringify(text.slice(0, 120))}`);
        } finally {
            await s.close();
        }
    });
}
