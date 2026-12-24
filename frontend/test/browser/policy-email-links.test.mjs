// What a visitor saw: the privacy address on the Privacy and Terms pages was printed as plain text, so tapping it
// did nothing.  What they see now: each printing of the address is an underlined mailto link (Privacy has 1, Terms
// has 2).
//   npm run build && node --test --test-concurrency=1 test/browser/policy-email-links.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS } from './harness.mjs';

const ADDR = 'privacy@goatyardarchive.org';
const PAGES = [['privacy', 'Privacy Policy', 1], ['terms', 'Terms of Use', 2]];

// Text nodes holding the address that are not inside an <a>.
const PLAIN = `(()=>{let n=0;const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  while(w.nextNode()){const t=w.currentNode;if(t.textContent.includes(${JSON.stringify(ADDR)})&&!t.parentElement.closest('a'))n++}return n})()`;
// Links to the address that are shown (a box with width and height) and underlined without a hover: their colour
// is too close to the text around them to mark them by colour alone.
const LINKS = `[...document.querySelectorAll('a')].filter(a=>a.getAttribute('href')==='mailto:'+${JSON.stringify(ADDR)}
  &&a.textContent.trim()===${JSON.stringify(ADDR)}&&a.getBoundingClientRect().width>0&&a.getBoundingClientRect().height>0
  &&getComputedStyle(a).textDecorationLine.includes('underline')).length`;
const MENTIONS = `(document.body.textContent.split(${JSON.stringify(ADDR)}).length-1)`;

for (const [size, label] of [[DESKTOP, 'desktop'], [PHONE, 'phone']]) {
    for (const [view, heading, links] of PAGES) {
        test(`${label}: the privacy address on ${view} is a mailto link`, async () => {
            const s = await openSite({ size, api: BOOKS, query: `?view=${view}` });
            try {
                const head = `[...document.querySelectorAll('h1')].some(h=>h.textContent.trim()===${JSON.stringify(heading)}&&h.getBoundingClientRect().width>0)`;
                for (let k = 0; k < 100 && !(await s.ev(head)); k++) await s.sleep(100);
                assert.equal(await s.ev(head), true, `the ${heading} heading never showed`);
                assert.ok(await s.ev(MENTIONS) >= 1, `the address is not on the ${view} page at all`);
                assert.equal(await s.ev(PLAIN), 0, `the address is still plain text on ${view}`);
                assert.equal(await s.ev(LINKS), links, `expected ${links} visible mailto link(s) on ${view}`);
            } finally { await s.close(); }
        });
    }
}
