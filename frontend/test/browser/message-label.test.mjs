// What a visitor saw: in the feedback form ("Write to us"), clicking the words "Your message (Optional)" did nothing,
// while clicking "Your email, if you would like a reply (Optional)" put the cursor in the email box.  A screen reader
// was given the box's placeholder ("Tell us what happened...") as its name, so it never heard that the message is
// optional.  The label was not tied to the box.
// Each test checks the email box first, which has always been tied to its label, so a probe that cannot see a label
// name or a label click fails there instead of passing on nothing.
//   npx --no-install vite build --outDir <dist> && DIST=<dist> env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/message-label.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS } from './harness.mjs';

async function openForm() {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS } });
    const c = await s.centreOf('footer button', 'Write to us');
    assert.ok(c, 'no visible "Write to us" button');
    await s.press(c);
    await s.sleep(600);
    const title = await s.ev(`(document.getElementById('report-modal-title')||{}).textContent||''`);
    assert.equal(title, 'Write to us', 'the feedback form did not open');
    return s;
}

/** The accessible name a screen reader is given for the first element matching sel. */
async function nameOf(s, sel) {
    await s.send('Accessibility.enable');
    const { root } = await s.send('DOM.getDocument', { depth: 0 });
    const { nodeId } = await s.send('DOM.querySelector', { nodeId: root.nodeId, selector: sel });
    assert.ok(nodeId, `no element ${sel}`);
    const { nodes } = await s.send('Accessibility.getPartialAXTree', { nodeId, fetchRelatives: false });
    const n = nodes.find((x) => !x.ignored) || {};
    return { role: n.role && n.role.value, name: (n.name && n.name.value) || '' };
}

/** Click the middle of the label whose text starts with start; return the tag and type of what has focus after. */
async function clickLabel(s, start) {
    const c = await s.ev(`(() => { const l = [...document.querySelectorAll('[role=dialog] label')].find(x => x.textContent.trim().startsWith(${JSON.stringify(start)}));
        if (!l) return null; const r = l.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`);
    assert.ok(c, `no label starting "${start}"`);
    await s.press(c);
    await s.sleep(200);
    return s.ev(`(document.activeElement.tagName + ':' + (document.activeElement.getAttribute('type') || '')).toLowerCase()`);
}

test('the message box is named by its label, as the email box is', async () => {
    const s = await openForm();
    try {
        const email = await nameOf(s, '[role=dialog] input[type=email]');
        assert.equal(email.role, 'textbox');
        assert.match(email.name, /your email/i, `the email box is named ${JSON.stringify(email.name)}`);
        const msg = await nameOf(s, '[role=dialog] textarea');
        assert.equal(msg.role, 'textbox');
        assert.match(msg.name, /your message \(optional\)/i, `a screen reader is given the message box as ${JSON.stringify(msg.name)}`);
    } finally { await s.sleep(300); await s.close(); }
});

test('clicking the words "Your message (Optional)" puts the cursor in the message box', async () => {
    const s = await openForm();
    try {
        assert.equal(await clickLabel(s, 'Your email'), 'input:email', 'clicking the email label did not focus the email box');
        assert.equal(await clickLabel(s, 'Your message'), 'textarea:', 'clicking "Your message (Optional)" did not focus the message box');
    } finally { await s.sleep(300); await s.close(); }
});
