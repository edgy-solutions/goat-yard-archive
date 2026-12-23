// What a visitor sees: when a Bible reference or a footnote mark sits inside bold or italic words, the answer (and
// the passage in the evidence pane) shows the raw asterisks: "Gill calls this **Matt. 5:3** the first" appears with
// the two pairs of stars, and "*He went up, as Rom. i. 4 shows, into a mountain*" shows a star at each end, in plain
// type.  TextWithVerses cut the text at every reference and footnote mark first and gave each piece to the markdown
// reader on its own, so an opening "**" and its closing "**" landed in different pieces and neither was read.
//   npm run build && node --test --test-concurrency=1 test/browser/answer-markdown.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS, askAndWait } from './harness.mjs';

const sid = (k) => `MATTHEW_5_1_S${String(k).padStart(2, '0')}`;
const PARAS = [
    `Gill calls this **Matt. 5:3** the first of the blessings [${sid(1)}].`,
    `*He went up, as Rom. i. 4 shows, into a mountain* [${sid(2)}].`,
    `A note on **the words[^1] themselves** [${sid(3)}].`,
    `Plain *slanted* and **heavy** words [${sid(4)}].`,
];
const SENTENCES = [
    { sentence_id: sid(1), text: 'The first sentence, with *slanted words and Rom. i. 4 inside them* in the middle.' },
    { sentence_id: sid(2), text: 'The second sentence, with **heavy words[^1] around a mark** in it.' },
    // Text that merely looks like the links used inside TextWithVerses must not break the passage.  (In the answer
    // App.tsx takes every [word] for a citation group first, so this can only be tried in the passage.)
    { sentence_id: sid(3), text: 'The third sentence, with odd [here](#gill-verse:%E0%A4%A) and [there](#gill-footnote:x) links, [a mark](#gill-footnote:1e3) and [a blank](#gill-verse:%20) too.' },
    { sentence_id: sid(4), text: 'The fourth sentence.' },
];
const answer = () => ({
    answer: PARAS.join('\n'),
    citations: SENTENCES.map(s => s.sentence_id),
    evidence: [{
        chunk_id: 'chunk-1', content: SENTENCES.map(s => s.text).join(' '), verse_ref: 'Matthew 5:1', citation: 'Matthew 5:1',
        vol: 7, page: 40, scan: null, score: 1, footnotes: ['[1] A footnote of the expositor.'], sentence_data: SENTENCES,
    }],
    verified: true, refused: false, trace_id: 'trace-test',
});
const api = { ...BOOKS, '/api/search': () => [200, answer()] };

// The text of the smallest element that holds `phrase`.
const lineOf = (s, phrase) => s.ev(`(()=>{let best=null; for (const e of document.querySelectorAll('div,p,span'))
    if (e.textContent.includes(${JSON.stringify(phrase)}) && (!best || e.textContent.length < best.length)) best=e.textContent; return best})()`);
const look = (s, selector, text) => s.ev(`[...document.querySelectorAll(${JSON.stringify(selector)})].some(e=>e.textContent.includes(${JSON.stringify(text)}))`);

test('the answer shows no raw asterisks around a reference or a footnote mark, and keeps their bold, slant and links', async () => {
    const s = await openSite({ size: DESKTOP, api });
    try {
        await askAndWait(s, 'blessings');
        for (const phrase of ['Gill calls this', 'He went up', 'A note on', 'Plain']) {
            const line = await lineOf(s, phrase);
            assert.ok(line, `the answer line "${phrase}…" is not on the page`);
            assert.ok(!line.includes('*'), `the answer shows raw asterisks: ${JSON.stringify(line.slice(0, 90))}`);
        }
        assert.ok(await look(s, 'strong', 'Matt. 5:3'), '"Matt. 5:3" is not shown in bold');
        assert.ok(await look(s, 'em', 'He went up'), '"He went up … mountain" is not shown slanted');
        assert.ok(await look(s, 'strong', 'themselves'), '"the words themselves" is not shown in bold');
        assert.ok(await look(s, 'em', 'slanted') && await look(s, 'strong', 'heavy'), 'plain bold and slant are lost');
        assert.ok(await look(s, '.cursor-help', 'Matt. 5:3'), '"Matt. 5:3" is no longer a verse reference');
        assert.ok(await look(s, '.cursor-help', 'Rom. i. 4'), '"Rom. i. 4" is no longer a verse reference');
        assert.ok(await look(s, '.align-super', '[1]'), 'the footnote mark [1] is no longer a footnote');
    } finally {
        await s.close();
    }
});

test('the evidence pane shows no raw asterisks around a reference or a footnote mark', async () => {
    const s = await openSite({ size: DESKTOP, api });
    try {
        await askAndWait(s, 'blessings');
        await s.press(await s.centreOf('button[title^="View Source"]'));
        await s.sleep(600);
        for (const phrase of ['The first sentence', 'The second sentence']) {
            const line = await lineOf(s, phrase);
            assert.ok(line, `the passage sentence "${phrase}…" is not on the page`);
            assert.ok(!line.includes('*'), `the passage shows raw asterisks: ${JSON.stringify(line.slice(0, 90))}`);
        }
        const odd = await lineOf(s, 'The third sentence');
        assert.ok(odd && odd.includes('here') && odd.includes('there') && odd.includes('a mark') && odd.includes('a blank too.'), `the passage with odd links reads ${JSON.stringify(odd)}`);
        // Odd links show as plain words: no footnote mark such as [1000], no verse popup, no link to nowhere.
        assert.ok(!odd.includes('[1000]'), `an odd footnote link became a footnote mark: ${JSON.stringify(odd)}`);
        const oddLinks = await s.ev(`(()=>{let best=null; for (const e of document.querySelectorAll('div,p,span'))
            if (e.textContent.includes('The third sentence') && (!best || e.textContent.length < best.textContent.length)) best=e;
            return best ? best.querySelectorAll('a, .cursor-help, .align-super').length : -1})()`);
        assert.equal(oddLinks, 0, 'an odd link in the passage is shown as a link, a verse or a footnote mark');
        assert.ok(await s.ev(`[...document.querySelectorAll('#evidence-scroll-container .cursor-help')].some(e=>e.textContent.includes('Rom. i. 4'))`),
            '"Rom. i. 4" in the passage is no longer a verse reference');
        // Redraws (the search finishing, the citation click) must not remount the verse popups: each verse is
        // fetched once, as before the change.
        const verses = s.apiCalls.filter(c => c.path.startsWith('/api/verse/')).map(c => c.path);
        assert.ok(verses.length >= 2, `too few verse lookups to judge: ${verses.length}`);
        assert.equal(verses.length, new Set(verses).size, `verses were fetched again on redraw: ${verses.length} lookups of ${new Set(verses).size} verses`);
    } finally {
        await s.close();
    }
});
