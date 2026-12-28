// What a visitor with a screen reader met: the page had no header, main or search landmark, so there was no way to
// jump to the top bar, the examples and the answer, or the search box.  The top bar is now a <header>, the area
// holding the examples and the answer is a <main>, and the search box carries role="search".  Checked at desktop
// and phone size, on the home page before a search and after one answer.  A check that finds nothing fails.
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/landmarks.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const api = () => ({ ...BOOKS, '/api/search': () => [200, cannedAnswer(3)] });
const EXAMPLE = 'What does Gill say about the Garden?';

// Everything the checks need, read in one go; every landmark is described by its count, its box and what it holds.
const READ = `(()=>{
  const box = (e) => { const r = e.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height) }; };
  const headers = [...document.querySelectorAll('header')].filter((h) => !h.parentElement.closest('article,aside,main,nav,section'));
  const mains = [...document.querySelectorAll('main,[role="main"]')];
  const searches = [...document.querySelectorAll('[role="search"]')];
  const h = headers[0], m = mains[0], q = searches[0];
  return {
    allHeaders: document.querySelectorAll('header').length,
    headers: headers.length, mains: mains.length, searches: searches.length,
    header: h && { box: box(h), h1: [...h.querySelectorAll('h1')].map((e) => e.textContent.trim()),
      about: [...h.querySelectorAll('button')].some((b) => b.textContent.trim().toLowerCase() === 'about') },
    main: m && { box: box(m), tag: m.tagName, inHeader: !!m.closest('header'), holdsHeader: !!m.querySelector('header'),
      example: [...m.querySelectorAll('button')].some((b) => b.textContent.includes(${JSON.stringify(EXAMPLE)})),
      answer: m.textContent.includes('Paragraph 1:') },
    search: q && { box: box(q), input: !!q.querySelector('input[aria-label="Ask a question"]') },
  };
})()`;

function check(r, where, answered) {
    assert.equal(r.headers, 1, `${where}: expected exactly one top-level <header>, found ${r.headers} (${r.allHeaders} <header> in all)`);
    assert.ok(r.header.box.w > 0 && r.header.box.h > 0, `${where}: the <header> has no box ${JSON.stringify(r.header.box)}`);
    assert.deepEqual(r.header.h1, ['Dr. Voluminous'], `${where}: the <header> must hold the h1 "Dr. Voluminous", has ${JSON.stringify(r.header.h1)}`);
    assert.ok(r.header.about, `${where}: the <header> does not hold the About button`);

    assert.equal(r.mains, 1, `${where}: expected exactly one <main>, found ${r.mains}`);
    assert.equal(r.main.tag, 'MAIN', `${where}: the main landmark is not a <main> element`);
    assert.ok(r.main.box.w > 0 && r.main.box.h > 0, `${where}: the <main> has no box ${JSON.stringify(r.main.box)}`);
    assert.ok(!r.main.holdsHeader && !r.main.inHeader, `${where}: the <header> and the <main> must not hold each other`);
    if (answered) assert.ok(r.main.answer, `${where}: the <main> does not hold the answer text`);
    else assert.ok(r.main.example, `${where}: the <main> does not hold the example questions`);

    assert.equal(r.searches, 1, `${where}: expected exactly one role="search", found ${r.searches}`);
    assert.ok(r.search.box.w > 0 && r.search.box.h > 0, `${where}: the search landmark has no box ${JSON.stringify(r.search.box)}`);
    assert.ok(r.search.input, `${where}: the search landmark does not hold the input "Ask a question"`);
}

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    test(`${name}: home page before a search has a header, a main and a search landmark`, async () => {
        const s = await openSite({ size, api: api() });
        try {
            await s.sleep(800);
            check(await s.ev(READ), `${name} home`, false);
        } finally { await s.close(); }
    });

    test(`${name}: after an answer the landmarks are still there and main holds the answer`, async () => {
        const s = await openSite({ size, api: api() });
        try {
            await askAndWait(s, 'the multitudes');
            check(await s.ev(READ), `${name} answer`, true);
        } finally { await s.close(); }
    });
}
