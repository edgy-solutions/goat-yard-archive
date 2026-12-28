// node --test frontend/test/reasoningLabelsF5.test.mjs
// F5, page half: the "What the system reviewed" panel splits labels out of the model's reasoning
// (App.tsx, response.reasoning.split ... part.match) and gives each a pill. The two regexes read
// upper case only, so the stored chapter-end spelling NUMBERS_10_End_S01 got no pill and vanished.
// The regexes are read from App.tsx's source, so the test judges the page's own code.
// Backend half: backend/test_chapter_end_in_answer_f5.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const APP = readFileSync(here('../src/App.tsx'), 'utf8');
const fromLiteral = (lit) => {
    const m = lit && lit.match(/^\/(.*)\/([a-z]*)$/);
    return m ? new RegExp(m[1], m[2]) : null;
};
const splitAll = [...APP.matchAll(/response\.reasoning\.split\((\/.*?\/[a-z]*)\)\.map/g)];
const after = splitAll.length === 1 ? APP.slice(splitAll[0].index) : '';
const matchLit = after.match(/const m = part\.match\((\/.*?\/[a-z]*)\);/)?.[1];
const SPLIT = splitAll.length === 1 ? fromLiteral(splitAll[0][1]) : null;
const MATCH = fromLiteral(matchLit);

test('PRECONDITION: App.tsx has one reasoning split, and the match that follows it', () => {
    assert.equal(splitAll.length, 1, `reasoning.split found ${splitAll.length} times`);
    assert.ok(SPLIT && MATCH, `split=${splitAll[0]?.[1]} match=${matchLit}`);
});

test('END: the stored chapter-end label is split out and its id read', () => {
    const parts = 'Gill speaks of it at [NUMBERS_10_End_S01] here.'.split(SPLIT);
    assert.deepEqual(parts, ['Gill speaks of it at ', '[NUMBERS_10_End_S01]', ' here.']);
    assert.equal('[NUMBERS_10_End_S01]'.match(MATCH)?.[1], 'NUMBERS_10_End_S01');
});

test('ORDINARY and UPPER: the labels read before are still read', () => {
    for (const id of ['NUMBERS_10_5_S01', 'NUMBERS_10_END_S01']) {
        assert.ok(`a [${id}] b`.split(SPLIT).includes(`[${id}]`), id);
        assert.equal(`[${id}]`.match(MATCH)?.[1], id);
    }
});

test('NOT A LABEL: a page citation, a bare label and plain text are left as text', () => {
    for (const t of ['See [Vol 1, p. 900].', 'see NUMBERS_10_End_S01 here', 'No label at all.']) {
        assert.deepEqual(t.split(SPLIT), [t], t);
    }
    assert.equal('[NUMBERS_10_End_S01] x'.match(MATCH), null, 'the match must be anchored to a whole part');
});

test('OLD COPY: the upper-case-only regex misses the chapter-end label (the test can see the fault)', () => {
    const old = /(\[[A-Z0-9_]+_S\d+\])/g;
    assert.ok(!'at [NUMBERS_10_End_S01] here.'.split(old).includes('[NUMBERS_10_End_S01]'));
});
