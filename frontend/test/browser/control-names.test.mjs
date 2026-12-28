// What a visitor saw: the feedback form ("Write to us") closes with a button that shows only "✕".  A screen reader
// was given that symbol as the button's whole name, with no word saying what it does.
// These tests open the site with an answer on screen, then each overlay a visitor can open (About, Who We Are, Privacy,
// Terms and the feedback form on a desktop; About and Who We Are from a phone's header), and check that every button,
// link, text box and choice a screen reader is given has a name with at least one letter or digit in it.
//   npx --no-install vite build --outDir <dist> && DIST=<dist> env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/control-names.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const API = () => ({ ...BOOKS, '/api/search': () => [200, cannedAnswer(3)] });
const ROLES = ['button', 'link', 'textbox', 'searchbox', 'combobox', 'radio', 'checkbox'];

/** The controls a screen reader is given now, as "role:name". */
async function controls(s) {
    await s.send('Accessibility.enable');
    const { nodes } = await s.send('Accessibility.getFullAXTree');
    return nodes.filter((n) => !n.ignored && n.role && ROLES.includes(n.role.value))
        .map((n) => `${n.role.value}:${(n.name && n.name.value) || ''}`);
}

const CASES = [
    [DESKTOP, 'desktop', null, null, null],
    [DESKTOP, 'desktop', 'nav button', 'About', 'About'],
    [DESKTOP, 'desktop', 'nav button', 'Who We Are', 'Who We Are'],
    [DESKTOP, 'desktop', 'footer button', 'Privacy', 'Privacy'],
    [DESKTOP, 'desktop', 'footer button', 'Terms', 'Terms'],
    [DESKTOP, 'desktop', 'footer button', 'Write to us', 'Write to us'],
    [PHONE, 'phone', null, null, null],
    [PHONE, 'phone', 'nav button', 'About', 'About'],
    [PHONE, 'phone', 'nav button', 'Who We Are', 'Who We Are'],
];
for (const [size, where, sel, text, dialog] of CASES) {
    test(`${where}: every control a screen reader is given has a name with a word in it (${text ? text + ' open' : 'an answer on screen'})`, async () => {
        const s = await openSite({ size, api: API() });
        try {
            await askAndWait(s, 'who is blessed');
            if (sel) {
                const c = await s.centreOf(sel, text);
                assert.ok(c, `no visible "${text}" button`);
                await s.press(c);
                await s.sleep(600);
            }
            // The state is the one named: no dialog with an answer on screen, else one dialog with the opener's name.
            const dialogs = await s.ev(`[...document.querySelectorAll('[role=dialog]')].map(d=>d.getAttribute('aria-label')||(document.getElementById(d.getAttribute('aria-labelledby'))||{}).textContent||'')`);
            assert.deepEqual(dialogs, dialog ? [dialog] : [], `open dialogs: ${JSON.stringify(dialogs)}`);
            const all = await controls(s);
            // The probe must see controls at all, and the closing one when a dialog is open.
            assert.ok(all.length >= 10, `only ${all.length} controls found`);
            if (dialog) assert.ok(all.some((x) => /^button:.*close/i.test(x) || x === 'button:Cancel'), `no closing button found in ${JSON.stringify(all)}`);
            const wordless = all.filter((x) => !/[A-Za-z0-9]/.test(x.slice(x.indexOf(':') + 1)));
            assert.deepEqual(wordless, [], `a screen reader is given these controls with no word in their name: ${JSON.stringify(wordless)}`);
        } finally { await s.sleep(300); await s.close(); }
    });
}
