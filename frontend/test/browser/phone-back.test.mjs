// What a visitor saw: on a phone, after asking a question, they opened About (or Contact, Privacy, Terms) or
// tapped "View Scan" on an answer, then pressed the system Back button.  Those screens are plain page state with
// no history entry, so Back left the site altogether and the answer was lost.
// What they see now: Back closes the overlay or the scan view and they are on the answer, still on the site.
// Closing with the screen's own Close / "Back to Chat" button leaves no stray entry, so Back after it does not
// reopen anything.
//   npm run build && node --test --test-concurrency=1 test/browser/phone-back.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS, SITE, cannedAnswer, askAndWait } from './harness.mjs';

const API = () => ({ ...BOOKS, '/api/search': () => [200, cannedAnswer(3)] });
const OVERLAY = `(()=>{const h=document.querySelector('.fixed.inset-0.z-\\\\[100\\\\]');return h?h.textContent.trim().slice(0,40):null})()`;
const ANSWER = `document.body.textContent.includes('Paragraph 1:')`;
const CITATION = 'button[title^="View Source"], button[title^="Open:"]';

/** The system Back button: the browser's own history step back, then a moment for the page to react. */
async function systemBack(s) {
    const h = await s.send('Page.getNavigationHistory');
    if (h.currentIndex === 0) { await s.send('Page.navigate', { url: 'about:blank' }); await s.sleep(500); return; }
    await s.send('Page.navigateToHistoryEntry', { entryId: h.entries[h.currentIndex - 1].id });
    await s.sleep(600);
}
const where = (s) => s.ev('location.origin + location.pathname');

async function stillOnAnswer(s, what) {
    assert.equal(await where(s), SITE + '/', `after Back the visitor is no longer on the site (${what}): the answer is gone`);
    assert.equal(await s.ev(ANSWER), true, `after Back the answer text is missing (${what})`);
    assert.equal(await s.ev(OVERLAY), null, `after Back an overlay is still covering the answer (${what})`);
}

for (const [size, label] of [[PHONE, 'phone'], [DESKTOP, 'desktop']]) {
    test(`${label}: Back from About closes it and keeps the answer`, async () => {
        const s = await openSite({ size, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            await s.press(await s.centreOf('nav button', 'About'));
            assert.ok(await s.ev(OVERLAY), 'tapping About did not open the About page');
            await systemBack(s);
            await stillOnAnswer(s, 'About');
        } finally { await s.close(); }
    });
}

// Privacy and Terms are not here: on a phone their footer buttons cannot be tapped until the separate footer-taps fix lands.
for (const name of ['Contact']) {
    test(`phone: Back from ${name} closes it and keeps the answer`, async () => {
        const s = await openSite({ size: PHONE, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            if (name !== 'Contact') await s.ev(`[...document.querySelectorAll('footer button')].find(b => b.textContent.trim() === ${JSON.stringify(name)} && b.getBoundingClientRect().width > 0).scrollIntoView({ block: 'center' })`);
            const c = name === 'Contact' ? await s.centreOf('nav button', 'Contact') : await s.centreOf('footer button', name);
            assert.ok(c, `no "${name}" button to tap`);
            await s.press(c);
            assert.ok(await s.ev(OVERLAY), `tapping ${name} did not open it`);
            await systemBack(s);
            await stillOnAnswer(s, name);
        } finally { await s.close(); }
    });
}

test('phone: Close on About, then Back, does not reopen it or pile up entries', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const before = (await s.send('Page.getNavigationHistory')).entries.length;
        await s.press(await s.centreOf('nav button', 'About'));
        await s.press(await s.centreOf('.fixed button', 'Close'));
        assert.equal(await s.ev(OVERLAY), null, 'the Close button did not close About');
        await s.sleep(400);
        const after = (await s.send('Page.getNavigationHistory')).entries.length;
        assert.equal(await s.ev(ANSWER), true, 'the answer is missing after Close');
        assert.ok(after <= before + 1, `opening and closing About left ${after - before} extra history entries`);
        await systemBack(s);
        assert.equal(await s.ev(OVERLAY), null, 'Back after Close reopened About');
    } finally { await s.close(); }
});

test('phone: Back from the scan view returns to the answer on the site', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await s.centreOf(CITATION));
        const scan = await s.centreOf('button', 'View Scan →');
        assert.ok(scan, 'no "View Scan" button after tapping a citation');
        await s.press(scan);
        assert.ok(await s.centreOf('button', '← Back to Chat'), 'tapping View Scan did not open the scan view');
        await systemBack(s);
        assert.equal(await where(s), SITE + '/', 'after Back from the scan view the visitor left the site: the answer is gone');
        assert.equal(await s.centreOf('button', '← Back to Chat'), null, 'after Back the scan view is still showing');
        assert.equal(await s.ev(ANSWER), true, 'after Back from the scan view the answer text is missing');
    } finally { await s.close(); }
});

test('phone: "Back to Chat" closes the scan view and Back after it does not reopen it', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await s.centreOf(CITATION));
        await s.press(await s.centreOf('button', 'View Scan →'));
        await s.press(await s.centreOf('button', '← Back to Chat'));
        await s.sleep(400);
        assert.equal(await s.centreOf('button', '← Back to Chat'), null, '"Back to Chat" did not close the scan view');
        assert.equal(await s.ev(ANSWER), true, 'the answer is missing after "Back to Chat"');
        await systemBack(s);
        assert.equal(await s.centreOf('button', '← Back to Chat'), null, 'Back after "Back to Chat" reopened the scan view');
    } finally { await s.close(); }
});
