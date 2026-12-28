// What a visitor saw: on a phone, after asking a question, they opened About (or Who We Are, Privacy, Terms) or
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
/** The system Forward button. */
async function systemForward(s) {
    const h = await s.send('Page.getNavigationHistory');
    assert.ok(h.currentIndex + 1 < h.entries.length, 'no forward entry to step to');
    await s.send('Page.navigateToHistoryEntry', { entryId: h.entries[h.currentIndex + 1].id });
    await s.sleep(600);
}
const index = async (s) => (await s.send('Page.getNavigationHistory')).currentIndex;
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
for (const name of ['Who We Are']) {
    test(`phone: Back from ${name} closes it and keeps the answer`, async () => {
        const s = await openSite({ size: PHONE, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            if (name !== 'Who We Are') await s.ev(`[...document.querySelectorAll('footer button')].find(b => b.textContent.trim() === ${JSON.stringify(name)} && b.getBoundingClientRect().width > 0).scrollIntoView({ block: 'center' })`);
            const c = name === 'Who We Are' ? await s.centreOf('nav button', 'Who We Are') : await s.centreOf('footer button', name);
            assert.ok(c, `no "${name}" button to tap`);
            await s.press(c);
            assert.ok(await s.ev(OVERLAY), `tapping ${name} did not open it`);
            await systemBack(s);
            await stillOnAnswer(s, name);
        } finally { await s.close(); }
    });
}

// After the screen's own Close the visitor must be on the site at the history index they had before it opened (a Close
// that only set state would leave the index one too high; one that popped twice would leave the site), Forward must
// show nothing, and Back from there must behave as before.
async function closedCleanly(s, start, what, stillOpen) {
    assert.equal(await where(s), SITE + '/', `after Close (${what}) the visitor is no longer on the site`);
    assert.equal(await stillOpen(), false, `Close did not close ${what}`);
    assert.equal(await s.ev(ANSWER), true, `the answer is missing after Close (${what})`);
    assert.equal(await index(s), start, `Close (${what}) left the history index at ${await index(s)}, not back at ${start}: a stray entry`);
    await systemForward(s);
    assert.equal(await where(s), SITE + '/', `Forward after Close (${what}) left the site`);
    assert.equal(await stillOpen(), false, `Forward after Close (${what}) reopened it`);
    assert.equal(await s.ev(ANSWER), true, `the answer is missing after Forward (${what})`);
    await systemBack(s);
    assert.equal(await where(s), SITE + '/', `Back after Close then Forward (${what}) left the site`);
    assert.equal(await index(s), start, `Back after Close then Forward (${what}) is not at index ${start}`);
    assert.equal(await stillOpen(), false, `Back after Close (${what}) reopened it`);
}
const overlayOpen = (s) => async () => (await s.ev(OVERLAY)) !== null;
const scanOpen = (s) => async () => (await s.centreOf('button', '← Back to Chat')) !== null;

test('phone: Close on About leaves no stray entry and Back/Forward after it show nothing', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'About'));
        assert.equal(await index(s), start + 1, 'opening About did not add one history entry');
        await s.press(await s.centreOf('.fixed button', 'Close'));
        await s.sleep(600);
        await closedCleanly(s, start, 'About', overlayOpen(s));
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

test('phone: "Back to Chat" leaves no stray entry and Back/Forward after it show nothing', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await s.centreOf(CITATION));
        const start = await index(s);
        await s.press(await s.centreOf('button', 'View Scan →'));
        assert.equal(await index(s), start + 1, 'opening the scan view did not add one history entry');
        await s.press(await s.centreOf('button', '← Back to Chat'));
        await s.sleep(600);
        await closedCleanly(s, start, 'the scan view', scanOpen(s));
    } finally { await s.close(); }
});

test('phone: Back, Forward, then opening About again leaves no stray entry (one Back closes it)', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'About'));
        await systemBack(s);
        await systemForward(s);
        assert.equal(await s.ev(OVERLAY), null, 'Forward reopened About by itself');
        await s.press(await s.centreOf('nav button', 'About'));
        assert.ok(await s.ev(OVERLAY), 'tapping About after Forward did not open it');
        await systemBack(s);
        await stillOnAnswer(s, 'About after Back/Forward');
        assert.equal(await index(s), start, 'one Back did not return to the starting entry: a stray entry was pushed');
    } finally { await s.close(); }
});

test('phone: two Close taps in the same tick step back once and stay on the site', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'About'));
        await s.ev("(()=>{const b=[...document.querySelectorAll('.fixed button')].find(x=>x.textContent.trim()==='Close'); b.click(); b.click(); return 1})()");
        await s.sleep(900);
        assert.equal(await where(s), SITE + '/', 'two Close taps in one tick left the site');
        assert.equal(await s.ev(OVERLAY), null, 'About is still open');
        assert.equal(await index(s), start, 'two Close taps did not land back on the starting entry');
    } finally { await s.close(); }
});

test('phone: a page opened with ?view=privacy shows it and Back closes it, staying on the site', async () => {
    const s = await openSite({ size: PHONE, api: API(), query: '?view=privacy' });
    try {
        await s.sleep(800);
        assert.ok(await s.ev(OVERLAY), '?view=privacy did not open Privacy');
        const start = await index(s);
        await systemBack(s);
        assert.equal(await where(s), SITE + '/', 'Back from a ?view=privacy page left the site');
        assert.equal(await s.ev(OVERLAY), null, 'Back did not close Privacy');
        assert.equal(await index(s), start - 1, 'Back did not step exactly one entry');
    } finally { await s.close(); }
});

// Ported from main's "Back with the feedback form open over Who We Are closes both".  Who We Are has no form that opens
// over it; its second layer is the Declaration ("Read the Declaration." swaps it in the same overlay).  Back closes
// the whole overlay, one history step (spec_p11_port_contact_tests.md).
test('phone: Back with the Declaration open from Who We Are closes the overlay and stays on the site', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'Who We Are'));
        await s.ev("[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Read the Declaration.').click()");
        await s.sleep(400);
        assert.equal(await s.ev("document.querySelector('[role=dialog]')?.getAttribute('aria-label')"), 'Declaration', '"Read the Declaration." did not show the Declaration');
        await systemBack(s);
        assert.equal(await where(s), SITE + '/', 'Back left the site');
        assert.equal(await s.ev(OVERLAY), null, 'Back did not close Who We Are');
        assert.equal(await index(s), start, 'Back did not return to the starting entry');
    } finally { await s.close(); }
});

// "Tell us." on Who We Are shows the feedback form alone; Back closes it and the visitor stays on the site (round 3).
test('phone: Back with the feedback form opened by "Tell us." on Who We Are closes it and stays on the site', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'Who We Are'));
        await s.ev("[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Tell us.').click()");
        await s.sleep(600);
        const FORM = "!!document.querySelector('[class*=bg-black]')";
        assert.equal(await s.ev(FORM), true, '"Tell us." did not open the feedback form');
        assert.equal(await s.ev(OVERLAY), null, 'Who We Are stayed open behind the feedback form');
        await systemBack(s);
        assert.equal(await where(s), SITE + '/', 'Back left the site');
        assert.equal(await s.ev(FORM), false, 'Back left the feedback form floating over the page');
        assert.equal(await s.ev(OVERLAY), null, 'Who We Are came back after Back');
        assert.equal(await index(s), start, 'Back did not return to the starting entry');
    } finally { await s.close(); }
});

// The feedback form opened from the footer's "Write to us" on the answer page, with no other screen open. It is
// clicked through the page because on a phone that footer button cannot be tapped until the footer-taps fix lands.
const FORM_OPEN = (s) => async () => (await s.ev("!!document.querySelector('[class*=bg-black]')")) === true;
async function openFormFromFooter(s) {
    const n = await s.ev("(()=>{const b=[...document.querySelectorAll('footer button')].filter(x=>x.textContent.trim()==='Write to us'); if (b[0]) b[0].click(); return b.length})()");
    assert.ok(n > 0, 'no "Write to us" button in the footer');
    await s.sleep(400);
    assert.equal(await FORM_OPEN(s)(), true, '"Write to us" did not open the feedback form');
}

test('phone: Back with the feedback form open from the footer closes it and stays on the site', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await openFormFromFooter(s);
        assert.equal(await index(s), start + 1, 'opening the feedback form did not add one history entry');
        await systemBack(s);
        assert.equal(await where(s), SITE + '/', 'Back from the feedback form left the site');
        assert.equal(await FORM_OPEN(s)(), false, 'Back did not close the feedback form');
        assert.equal(await s.ev(ANSWER), true, 'the answer is missing after Back');
        assert.equal(await index(s), start, 'Back did not return to the starting entry');
    } finally { await s.close(); }
});

test('phone: Cancel on the feedback form opened from the footer leaves no stray entry', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await openFormFromFooter(s);
        const c = await s.centreOf('button', 'Cancel');
        assert.ok(c, 'no Cancel button on the feedback form');
        await s.press(c);
        await s.sleep(600);
        await closedCleanly(s, start, 'the feedback form', FORM_OPEN(s));
    } finally { await s.close(); }
});

// Ported from main's "Cancel on the feedback form over Who We Are closes only the form; Back then closes Who We Are":
// the Declaration's own "Back" button returns to Who We Are (one layer); the system Back then closes Who We Are.
test('phone: "Back" on the Declaration returns to Who We Are only; the system Back then closes Who We Are', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'Who We Are'));
        await s.ev("[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Read the Declaration.').click()");
        await s.sleep(400);
        const label = () => s.ev("document.querySelector('[role=dialog]')?.getAttribute('aria-label')");
        assert.equal(await label(), 'Declaration', '"Read the Declaration." did not show the Declaration');
        const c = await s.centreOf('button', 'Back');
        assert.ok(c, 'no "Back" button on the Declaration');
        await s.press(c);
        await s.sleep(600);
        assert.equal(await label(), 'Who We Are', '"Back" on the Declaration did not return to Who We Are');
        assert.ok(await s.ev(OVERLAY), '"Back" on the Declaration also closed the overlay');
        assert.equal(await index(s), start + 1, '"Back" on the Declaration moved the history index');
        await systemBack(s);
        assert.equal(await where(s), SITE + '/', 'Back after "Back" left the site');
        assert.equal(await s.ev(OVERLAY), null, 'Back did not close Who We Are');
        assert.equal(await index(s), start, 'Back did not return to the starting entry');
    } finally { await s.close(); }
});
