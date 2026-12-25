// What a visitor saw: the six links on the Contact page (two support addresses, four site links) were marked by
// colour alone, a brown too close to the text around it, and were underlined only when the pointer was over them.
// What they see now: each is underlined at rest.
//   npm run build && node --test --test-concurrency=1 test/browser/contact-links-underlined.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS } from './harness.mjs';

const DIALOG = `document.querySelector('[role="dialog"]')`;
const HEAD = `[...document.querySelectorAll('h1')].some(h=>h.textContent.trim()==='Contact & Support'&&h.getBoundingClientRect().width>0)`;
// Links in the Contact dialog that are shown (a box with width and height) and are not styled as buttons.
const SHOWN = `(()=>{const d=${DIALOG};if(!d)return [];return [...d.querySelectorAll('a')].filter(a=>{const h=a.getAttribute('href')||'';
  const r=a.getBoundingClientRect();return (h.startsWith('mailto:')||h.startsWith('http'))&&r.width>0&&r.height>0&&!a.classList.contains('no-underline')})})()`;
const COUNT = `${SHOWN}.length`;
const NOT_UNDERLINED = `${SHOWN}.filter(a=>!getComputedStyle(a).textDecorationLine.includes('underline')).map(a=>a.getAttribute('href'))`;
const BUTTON = `(()=>{const d=${DIALOG};if(!d)return false;const b=[...d.querySelectorAll('button')].find(b=>b.textContent.trim()==='Submit Feedback');
  if(!b)return false;const r=b.getBoundingClientRect();return r.width>0&&r.height>0})()`;

async function open(size) {
    const s = await openSite({ size, api: BOOKS, query: '?view=contact' });
    for (let k = 0; k < 100 && !(await s.ev(HEAD)); k++) await s.sleep(100);
    assert.equal(await s.ev(HEAD), true, 'the Contact heading never showed');
    return s;
}

for (const [size, label] of [[DESKTOP, 'desktop'], [PHONE, 'phone']]) {
    test(`C1 ${label}: the six Contact links are underlined at rest`, async () => {
        const s = await open(size);
        try {
            assert.equal(await s.ev(COUNT), 6, 'expected 6 shown links (mailto: or http) on the Contact page');
            const bad = await s.ev(NOT_UNDERLINED);
            assert.deepEqual(bad, [], `these links are not underlined at rest: ${JSON.stringify(bad)}`);
        } finally { await s.close(); }
    });
    test(`C2 ${label}: the Submit Feedback button is still shown`, async () => {
        const s = await open(size);
        try { assert.equal(await s.ev(BUTTON), true, 'the Submit Feedback button is not shown'); } finally { await s.close(); }
    });
}
