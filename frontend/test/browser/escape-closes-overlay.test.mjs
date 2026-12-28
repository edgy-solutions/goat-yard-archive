// What a visitor saw: on a desktop, About, Who We Are, Privacy, Terms and the feedback form ("Write to us") opened over
// the answer, and the Escape key did nothing.  The only way out was the screen's own Close button.
// What they see now: Escape closes the top layer, exactly as its Close button does.  The feedback form closes first;
// over Who We Are the Declaration it opens closes with it.  The history ends where the Close button leaves it (no stray
// entry), a held key closes one layer only, and Escape with nothing open changes nothing.
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/escape-closes-overlay.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS, SITE, cannedAnswer, askAndWait } from './harness.mjs';

const API = () => ({ ...BOOKS, '/api/search': () => [200, cannedAnswer(3)] });
const OVERLAY = `(()=>{const h=document.querySelector('.fixed.inset-0.z-\\\\[100\\\\]');return h?h.textContent.trim().slice(0,40):null})()`;
const ANSWER = `document.body.textContent.includes('Paragraph 1:')`;
const FORM = "!!document.querySelector('.fixed.inset-0.z-\\\\[200\\\\]')";
const CITATION = 'button[title^="View Source"], button[title^="Open:"]';
const index = async (s) => (await s.send('Page.getNavigationHistory')).currentIndex;
const where = (s) => s.ev('location.origin + location.pathname');

/** One press of Escape, as a keyboard sends it (autoRepeat marks a held key's repeats). */
async function escape(s, { autoRepeat = false } = {}) {
    for (const type of ['rawKeyDown', 'keyUp'])
        await s.send('Input.dispatchKeyEvent', { type, key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27, nativeVirtualKeyCode: 27, autoRepeat: type === 'rawKeyDown' && autoRepeat });
    await s.sleep(600);
}
// Let the page finish its own requests before the browser closes; a request answered after close fails the next test.
const done = async (s) => { await s.sleep(500); await s.close(); };

async function onAnswerAt(s, start, what) {
    assert.equal(await where(s), SITE + '/', `after Escape (${what}) the visitor is no longer on the site`);
    assert.equal(await s.ev(OVERLAY), null, `Escape did not close ${what}`);
    assert.equal(await s.ev(FORM), false, `the feedback form is open after Escape (${what})`);
    assert.equal(await s.ev(ANSWER), true, `the answer is missing after Escape (${what})`);
    assert.equal(await index(s), start, `Escape (${what}) left the history index at ${await index(s)}, not back at ${start}: a stray entry`);
}

for (const name of ['About', 'Who We Are']) {
    test(`desktop: Escape closes ${name} and leaves no stray history entry`, async () => {
        const s = await openSite({ size: DESKTOP, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            const start = await index(s);
            await s.press(await s.centreOf('nav button', name));
            assert.ok(await s.ev(OVERLAY), `clicking ${name} did not open it`);
            await escape(s);
            await onAnswerAt(s, start, name);
        } finally { await done(s); }
    });
}

for (const name of ['Privacy', 'Terms']) {
    test(`desktop: Escape closes ${name} (opened from the footer) and leaves no stray history entry`, async () => {
        const s = await openSite({ size: DESKTOP, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            const start = await index(s);
            await s.ev(`[...document.querySelectorAll('footer button')].find(b => b.textContent.trim() === ${JSON.stringify(name)} && b.getBoundingClientRect().width > 0).scrollIntoView({ block: 'center' })`);
            const c = await s.centreOf('footer button', name);
            assert.ok(c, `no visible "${name}" button in the footer`);
            await s.press(c);
            assert.ok(await s.ev(OVERLAY), `clicking ${name} did not open it`);
            await escape(s);
            await onAnswerAt(s, start, name);
        } finally { await done(s); }
    });
}

test('desktop: Escape closes the feedback form opened from the footer and leaves no stray history entry', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.ev(`[...document.querySelectorAll('footer button')].find(b => b.textContent.trim() === 'Write to us' && b.getBoundingClientRect().width > 0).scrollIntoView({ block: 'center' })`);
        const c = await s.centreOf('footer button', 'Write to us');
        assert.ok(c, 'no visible "Write to us" button in the footer');
        await s.press(c);
        await s.sleep(400);
        assert.equal(await s.ev(FORM), true, '"Write to us" did not open the feedback form');
        await escape(s);
        await onAnswerAt(s, start, 'the feedback form');
    } finally { await done(s); }
});

// Ported from main's "over Contact, Escape closes the feedback form only ...".  Who We Are has no feedback form
// that opens over it ("Tell us." closes the overlay; on this branch it then showed no form, so its ports were removed), so the two layers become Who We Are
// and the Declaration it links to ("Read the Declaration." swaps the overlay's page in place).  Escape closes the
// overlay at once, a held key closes nothing more, and the history ends where it started (spec_p11_port_contact_tests.md).
test('desktop: over Who We Are, Escape on the Declaration it opened closes the overlay in one press; a held key closes nothing before it', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'Who We Are'));
        assert.ok(await s.ev(OVERLAY), 'clicking Who We Are did not open it');
        await s.ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Read the Declaration.')?.scrollIntoView({ block: 'center' })`);
        await s.sleep(200);
        const dec = await s.centreOf('button', 'Read the Declaration.');
        assert.ok(dec, 'no "Read the Declaration." button on Who We Are');
        await s.press(dec);
        await s.sleep(400);
        assert.equal(await s.ev(`document.querySelector('[role=dialog]')?.getAttribute('aria-label')`), 'Declaration', '"Read the Declaration." did not show the Declaration');
        assert.equal(await s.ev(FORM), false, 'the feedback form opened with the Declaration');
        await escape(s, { autoRepeat: true });
        assert.ok(await s.ev(OVERLAY), 'a held Escape key (a repeat) closed the Declaration');
        await escape(s);
        await onAnswerAt(s, start, 'the Declaration over Who We Are');
    } finally { await done(s); }
});

// "Tell us." on Who We Are shows the feedback form alone (the overlay is gone); Escape closes the form and the
// history ends where it was before Who We Are opened (spec_p11_port_contact_tests.md, round 3).
test('desktop: "Tell us." on Who We Are opens the feedback form alone; Escape closes the form and leaves no stray history entry', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'Who We Are'));
        assert.ok(await s.ev(OVERLAY), 'clicking Who We Are did not open it');
        await s.ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Tell us.')?.scrollIntoView({ block: 'center' })`);
        await s.sleep(200);
        const tell = await s.centreOf('button', 'Tell us.');
        assert.ok(tell, 'no "Tell us." button on Who We Are');
        await s.press(tell);
        await s.sleep(600);
        assert.equal(await s.ev(FORM), true, '"Tell us." did not open the feedback form');
        assert.equal(await s.ev(OVERLAY), null, 'Who We Are stayed open behind the feedback form');
        await escape(s);
        await onAnswerAt(s, start, 'the feedback form opened from Who We Are');
    } finally { await done(s); }
});

test('desktop: Escape with nothing open, typing in the search box, changes nothing', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await escape(s);
        assert.equal(await where(s), SITE + '/', 'Escape with nothing open left the site');
        assert.equal(await s.ev(ANSWER), true, 'Escape with nothing open removed the answer');
        assert.equal(await index(s), start, 'Escape with nothing open moved the history index');
    } finally { await done(s); }
});

test('phone with a keyboard: Escape closes the scan view and leaves no stray history entry', async () => {
    const s = await openSite({ size: PHONE, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        await s.press(await s.centreOf(CITATION));
        const start = await index(s);
        const scan = await s.centreOf('button', 'View Scan →');
        assert.ok(scan, 'no "View Scan" button after tapping a citation');
        await s.press(scan);
        assert.ok(await s.centreOf('button', '← Back to Chat'), 'tapping View Scan did not open the scan view');
        await escape(s);
        assert.equal(await s.centreOf('button', '← Back to Chat'), null, 'Escape did not close the scan view');
        await onAnswerAt(s, start, 'the scan view');
    } finally { await done(s); }
});
