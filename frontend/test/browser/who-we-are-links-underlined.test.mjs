// What a visitor saw: the links on the Contact page (two support addresses, four site links) were marked by
// colour alone, a brown too close to the text around it, and were underlined only when the pointer was over them.
// What they see now, on its replacement the Who We Are page: each link is underlined at rest.  Who We Are has three
// real links (the church's site, the write-to address, the builder's site) and two link-styled buttons
// ("Read the Declaration." and "Tell us."); all five are checked.  (Ported from the Contact test; spec_p11_port_contact_tests.md.)
//   npm run build && node --test --test-concurrency=1 test/browser/who-we-are-links-underlined.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS } from './harness.mjs';

const DIALOG = `document.querySelector('[role="dialog"]')`;
const HEAD = `[...document.querySelectorAll('h1')].some(h=>h.textContent.trim()==='Who We Are'&&h.getBoundingClientRect().width>0)`;
// Links in the Who We Are dialog that are shown (a box with width and height) and are not styled as buttons.
const SHOWN = `(()=>{const d=${DIALOG};if(!d)return [];return [...d.querySelectorAll('a')].filter(a=>{const h=a.getAttribute('href')||'';
  const r=a.getBoundingClientRect();return (h.startsWith('mailto:')||h.startsWith('http'))&&r.width>0&&r.height>0&&!a.classList.contains('no-underline')})})()`;
const COUNT = `${SHOWN}.length`;
const NOT_UNDERLINED = `${SHOWN}.filter(a=>!getComputedStyle(a).textDecorationLine.includes('underline')).map(a=>a.getAttribute('href'))`;
// The link-styled buttons: the shown buttons in the dialog other than Close.
const BUTTONS = `(()=>{const d=${DIALOG};if(!d)return [];return [...d.querySelectorAll('button')].filter(b=>{const r=b.getBoundingClientRect();
  return r.width>0&&r.height>0&&b.textContent.trim()!=='Close'})})()`;
const BUTTON_NAMES = `${BUTTONS}.map(b=>b.textContent.trim())`;
const BUTTONS_NOT_UNDERLINED = `${BUTTONS}.filter(b=>!getComputedStyle(b).textDecorationLine.includes('underline')).map(b=>b.textContent.trim())`;

async function open(size) {
    const s = await openSite({ size, api: BOOKS, query: '?view=who-we-are' });
    for (let k = 0; k < 100 && !(await s.ev(HEAD)); k++) await s.sleep(100);
    assert.equal(await s.ev(HEAD), true, 'the Who We Are heading never showed');
    return s;
}

for (const [size, label] of [[DESKTOP, 'desktop'], [PHONE, 'phone']]) {
    test(`C1 ${label}: the three Who We Are links are underlined at rest`, async () => {
        const s = await open(size);
        try {
            assert.equal(await s.ev(COUNT), 3, 'expected 3 shown links (mailto: or http) on the Who We Are page');
            const bad = await s.ev(NOT_UNDERLINED);
            assert.deepEqual(bad, [], `these links are not underlined at rest: ${JSON.stringify(bad)}`);
        } finally { await s.close(); }
    });
    test(`C2 ${label}: the "Read the Declaration." and "Tell us." buttons are shown and underlined at rest`, async () => {
        const s = await open(size);
        try {
            const names = await s.ev(BUTTON_NAMES);
            for (const n of ['Read the Declaration.', 'Tell us.']) assert.ok(names.includes(n), `the "${n}" button is not shown (shown: ${JSON.stringify(names)})`);
            const bad = await s.ev(BUTTONS_NOT_UNDERLINED);
            assert.deepEqual(bad, [], `these buttons are not underlined at rest: ${JSON.stringify(bad)}`);
        } finally { await s.close(); }
    });
}
