// What a visitor saw: on a desktop, About, Contact, Privacy, Terms and the feedback form ("Write to us") opened over
// the answer, and the Escape key did nothing.  The only way out was the screen's own Close button.
// What they see now: Escape closes the top layer, exactly as its Close button does.  The feedback form closes first;
// over Contact a second Escape then closes Contact.  The history ends where the Close button leaves it (no stray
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

for (const name of ['About', 'Contact']) {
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

test('desktop: over Contact, Escape closes the feedback form only; a held key closes nothing more; a second press closes Contact', async () => {
    const s = await openSite({ size: DESKTOP, api: API() });
    try {
        await askAndWait(s, 'who is blessed');
        const start = await index(s);
        await s.press(await s.centreOf('nav button', 'Contact'));
        // The button sits just below the fold at 1366x900: scroll to it, as a visitor does.
        await s.ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Submit Feedback')?.scrollIntoView({ block: 'center' })`);
        await s.sleep(200);
        const sub = await s.centreOf('button', 'Submit Feedback');
        assert.ok(sub, 'no "Submit Feedback" button on Contact');
        await s.press(sub);
        await s.sleep(400);
        assert.equal(await s.ev(FORM), true, 'Submit Feedback did not open the feedback form');
        await escape(s);
        assert.equal(await s.ev(FORM), false, 'Escape did not close the feedback form');
        assert.ok(await s.ev(OVERLAY), 'Escape on the form also closed Contact');
        assert.equal(await index(s), start + 1, 'Escape on the form moved the history index');
        await escape(s, { autoRepeat: true });
        assert.ok(await s.ev(OVERLAY), 'a held Escape key (a repeat) closed Contact too: one press closed two layers');
        await escape(s);
        await onAnswerAt(s, start, 'Contact');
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
