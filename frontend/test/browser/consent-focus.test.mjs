// What a visitor saw: the consent box ("Update to Legal Terms") covers the whole page, but it was not a dialog for a
// keyboard or a screen reader.  When it opened, focus stayed on the page behind it, so Tab went through the page under
// the dark backdrop; a screen reader was not told a dialog had opened (no role, no aria-modal, no name); and when the
// save succeeded and the box closed, focus fell to the top of the page, so the visitor began again from the top.
// Each case runs at 1366x900 and at 390x844 against the REAL component (test/browser/consent-focus/: a page with one
// search box and one link, then AnalyticsManager, with its Clerk and PostHog imports stubbed):
//   F1 open:    once the box shows, focus is inside it, it has role=dialog and aria-modal=true, and its name, read
//               through aria-labelledby, is "Update to Legal Terms".
//   F2 trap:    25 Tabs and 5 Shift+Tabs never take focus out of the box, and the Tabs reach all four places a keyboard
//               can stop in it (the two links and the two buttons), so Tab does not stick on one.
//   F3 return:  the search box has focus, the box opens (sign out, focus the search box, sign back in with no consent),
//               "I Agree & Continue" is pressed with Enter and the save succeeds; after the box closes, focus is back
//               on the search box.
//   F4 saving:  the save is held; while "Saving..." shows (both buttons disabled) 5 Tabs keep focus inside the box; the
//               save is then released and the box closes.
//   F5 control: with no box (signed out), nothing on the page is a dialog, and Tab moves on the page as before (from
//               the search box to the link after it).
// Not covered: a visitor signed in WITH consent (the stub has no such user; signed out is the no-box state used).
//   node --test --test-concurrency=1 test/browser/consent-focus.test.mjs   (from frontend/; CHROME=<path> if needed;
//   offline: under `unshare --user --map-current-user --net`)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { build } from 'vite';
import react from '@vitejs/plugin-react';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, 'consent-focus');
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-focus-dist-'));
// Removed when the process exits normally or on a throw.  A process killed by a signal skips exit hooks and can
// still leave it in the temp folder.
process.on('exit', () => fs.rmSync(out, { recursive: true, force: true }));
await build({
    root, configFile: false, logLevel: 'error', plugins: [react()],
    resolve: { alias: {
        '@clerk/clerk-react': path.join(root, 'clerk-stub.js'),
        'posthog-js/react': path.join(root, 'posthog-stub.js'),
    } },
    build: { outDir: out, emptyOutDir: true, minify: false },
});

const SITE = 'http://site.test';
const CHROME = process.env.CHROME || '/usr/bin/google-chrome';
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
const PHONE = { width: 390, height: 844, mobile: true };
const DESKTOP = { width: 1366, height: 900, mobile: false };

async function openPage({ size, query = '' }) {
    if (!fs.existsSync(CHROME)) throw new Error(`no Chrome at ${CHROME}: set CHROME`);
    const work = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-focus-chrome-'));
    const ch = spawn(CHROME, ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
        '--disable-background-networking', '--user-data-dir=' + path.join(work, 'prof'), '--remote-debugging-pipe', 'about:blank'],
        { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });
    let buf = '', id = 0;
    const pend = new Map(), handlers = [], errors = [];
    let closing = false;   // set by close(): a request still paused when Chrome shuts down cannot be answered
    ch.stdio[4].on('data', (d) => {
        buf += d; let i;
        while ((i = buf.indexOf('\0')) >= 0) {
            const m = JSON.parse(buf.slice(0, i)); buf = buf.slice(i + 1);
            if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); } else handlers.forEach((h) => h(m));
        }
    });
    const raw = (method, params = {}, sessionId) => new Promise((r) => {
        pend.set(++id, r);
        ch.stdio[3].write(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }) + '\0');
    });
    const tgt = (await raw('Target.createTarget', { url: 'about:blank' })).result.targetId;
    const sid = (await raw('Target.attachToTarget', { targetId: tgt, flatten: true })).result.sessionId;
    const send = async (method, params = {}) => {
        const r = await raw(method, params, sid);
        if (r.error) throw new Error(`${method}: ${r.error.message}`);
        return r.result;
    };
    handlers.push(async (m) => {
        if (m.sessionId !== sid) return;
        if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
        if (m.method !== 'Fetch.requestPaused') return;
        const { requestId, request } = m.params;
        try {
            const u = new URL(request.url);
            if (u.origin !== SITE) { await send('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' }); return; }
            let file = path.join(out, decodeURIComponent(u.pathname));
            if (!file.startsWith(out) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(out, 'index.html');
            await send('Fetch.fulfillRequest', {
                requestId, responseCode: 200, body: fs.readFileSync(file).toString('base64'),
                responseHeaders: [{ name: 'Content-Type', value: TYPES[path.extname(file)] || 'application/octet-stream' }],
            });
        } catch (e) {
            // Before close() this is a real fault and fails the test through `errors`; after it, Chrome is going away.
            if (!closing) errors.push(`serving ${request.url}: ${e.message}`);
        }
    });
    await send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: size.width, height: size.height, deviceScaleFactor: 1, mobile: size.mobile });
    if (size.mobile) await send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 });
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const ev = async (x) => {
        const r = await send('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true });
        if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
        return r.result.value;
    };
    const loaded = new Promise((r) => handlers.push((m) => { if (m.sessionId === sid && m.method === 'Page.loadEventFired') r(); }));
    await send('Page.navigate', { url: SITE + '/' + query });
    await loaded;
    for (let k = 0; k < 100 && !(await ev('document.getElementById("root").children.length>0')); k++) await sleep(50);
    const press = async ({ x, y }) => {
        if (size.mobile) {
            await send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
            await send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
        } else {
            await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1 });
            await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1 });
        }
        await sleep(300);
    };
    const close = async () => {
        closing = true;
        try { await raw('Browser.close'); } catch { /* already gone */ }
        await new Promise((r) => { if (ch.exitCode !== null) r(); else { ch.once('exit', r); setTimeout(r, 3000); } });
        fs.rmSync(work, { recursive: true, force: true });
    };
    return { ev, sleep, press, send, close, errors, size };
}

/** One press of a key, as a keyboard sends it (copied from overlay-focus.test.mjs).  `text` makes it a character key (Enter). */
async function key(s, name, code, shift = false, text) {
    for (const type of text ? ['keyDown', 'keyUp'] : ['rawKeyDown', 'keyUp'])
        await s.send('Input.dispatchKeyEvent', { type, key: name, code: name, windowsVirtualKeyCode: code, nativeVirtualKeyCode: code, modifiers: shift ? 8 : 0, ...(text && type === 'keyDown' ? { text } : {}) });
    await s.sleep(40);
}

/** Where focus is: inside the dialog, or a short description of the element outside it (copied from overlay-focus.test.mjs, for [role=dialog]). */
const focusIn = (s) => s.ev(`(()=>{const o=document.querySelector('[role=dialog]');const a=document.activeElement;
  if(o&&a&&o.contains(a))return true;return a?(a.tagName+' '+(a.id||a.textContent||a.getAttribute('placeholder')||'').trim().slice(0,30)):'nothing'})()`);

// Everything the test needs to know about the box and the focus, from the page.
const STATE = `(()=>{const h=[...document.querySelectorAll('h2')].filter(e=>e.textContent.trim()==='Update to Legal Terms');
  const ds=[...document.querySelectorAll('[role=dialog]')], d=ds[0];
  const lab=d&&d.getAttribute('aria-labelledby'), le=lab?document.getElementById(lab):null;
  const a=document.activeElement;
  const m=document.querySelector('.fixed.inset-0'), bs=m?[...m.querySelectorAll('button')].map(b=>({text:b.textContent.trim(),disabled:b.disabled})):[];
  return {headings:h.length,dialogs:ds.length,modal:d?d.getAttribute('aria-modal'):null,name:le?le.textContent.trim():null,
    inside:!!(d&&a&&d.contains(a)),activeId:a?a.id:'',activeText:a?a.textContent.trim():'',buttons:bs,held:window.__heldCount()}})()`;
const STOP_LIST = `[...document.querySelector('.fixed.inset-0').querySelectorAll('a[href],button:not([disabled])')].filter(e=>e.getClientRects().length>0)`;

async function withPage(size, fn) {
    let s;
    try {
        s = await openPage({ size });
        await fn(s);
        assert.deepEqual(s.errors, [], 'the page threw errors');
    } finally {
        if (s) await s.close();
    }
}
const waitFor = async (s, pred, ms = 3000) => {
    let st;
    for (let k = 0; k < ms / 100; k++) { st = await s.ev(STATE); if (pred(st)) return st; await s.sleep(100); }
    return st;
};
const shown = (x) => x.headings > 0;
const gone = (x) => x.headings === 0;

/** Tab (up to 8 times) until "I Agree & Continue" has focus; false if it never does. */
async function tabToAgree(s) {
    for (let k = 0; k < 8; k++) {
        if ((await s.ev(STATE)).activeText === 'I Agree & Continue') return true;
        await key(s, 'Tab', 9);
    }
    return (await s.ev(STATE)).activeText === 'I Agree & Continue';
}
/** Sign out, put focus on the page's search box, and sign the same no-consent user back in: the box opens over it. */
async function openOverSearch(s) {
    await waitFor(s, shown, 5000);
    await s.ev('window.__signOut()');
    const st = await waitFor(s, gone);
    assert.equal(st.headings, 0, 'control: the box did not close on sign-out');
    await s.ev(`document.getElementById('page-search').focus()`);
    assert.equal((await s.ev(STATE)).activeId, 'page-search', 'control: the search box did not take focus');
    await s.ev('window.__signBackIn()');
    const again = await waitFor(s, shown);
    assert.equal(again.headings, 1, 'control: the box did not open again on sign-in');
    await s.sleep(300);
}

for (const [name, size] of [['desktop 1366x900', DESKTOP], ['phone 390x844', PHONE]]) {
    test(`${name} F1 open: focus is inside a modal dialog named "Update to Legal Terms"`, async () => {
        await withPage(size, async (s) => {
            await waitFor(s, shown, 5000);
            await s.sleep(300);
            const st = await s.ev(STATE);
            assert.equal(st.dialogs, 1, `the box is not a role=dialog (found ${st.dialogs})`);
            assert.equal(st.modal, 'true', `aria-modal is ${JSON.stringify(st.modal)}, not "true"`);
            assert.equal(st.name, 'Update to Legal Terms', `the dialog's name through aria-labelledby is ${JSON.stringify(st.name)}`);
            assert.equal(await focusIn(s), true, `the box opened, but focus is outside it, on: ${await focusIn(s)}`);
        });
    });

    test(`${name} F2 trap: 25 Tabs and 5 Shift+Tabs never leave the box, and reach all four stops`, async () => {
        await withPage(size, async (s) => {
            await waitFor(s, shown, 5000);
            await s.sleep(300);
            let where = await focusIn(s);
            assert.equal(where, true, `the box opened, but focus is outside it, on: ${where}`);
            const stops = await s.ev(`${STOP_LIST}.length`);
            assert.equal(stops, 4, `the box has ${stops} places a keyboard can stop, expected 4 (two links, two buttons)`);
            const seen = new Set();
            for (let k = 1; k <= 25; k++) {
                await key(s, 'Tab', 9);
                where = await focusIn(s);
                assert.equal(where, true, `Tab ${k} took focus out of the box, to: ${where}`);
                const t = (await s.ev(STATE)).activeText;
                if (t) seen.add(t);
            }
            assert.equal(seen.size, 4, `25 Tabs reached ${seen.size} of the 4 places in the box: ${[...seen].join(' | ')}`);
            for (let k = 1; k <= 5; k++) {
                await key(s, 'Tab', 9, true);
                where = await focusIn(s);
                assert.equal(where, true, `Shift+Tab ${k} took focus out of the box, to: ${where}`);
            }
        });
    });

    test(`${name} F3 return: after Agree from the keyboard, focus is back on the search box`, async () => {
        await withPage(size, async (s) => {
            await openOverSearch(s);
            assert.equal(await tabToAgree(s), true, 'control: Tab did not reach "I Agree & Continue"');
            await key(s, 'Enter', 13, false, '\r');
            const st = await waitFor(s, gone);
            assert.equal(st.headings, 0, 'the box did not close after Agree with a successful save');
            await s.sleep(200);
            const after = await s.ev(STATE);
            assert.equal(after.activeId, 'page-search', `after the box closed, focus is on: ${after.activeId || after.activeText || 'the page top (body)'}, not the search box`);
        });
    });

    test(`${name} F4 saving: while "Saving..." shows, 5 Tabs keep focus inside the box`, async () => {
        await withPage(size, async (s) => {
            await waitFor(s, shown, 5000);
            await s.sleep(300);
            assert.equal(await tabToAgree(s), true, 'control: Tab did not reach "I Agree & Continue"');
            await s.ev('window.__holdUpdates = true');
            try {
                await key(s, 'Enter', 13, false, '\r');
                const st = await waitFor(s, (x) => x.buttons.some((b) => b.text === 'Saving...'));
                assert.equal(st.held, 1, 'control: the save was not held');
                assert.deepEqual(st.buttons.map((b) => b.disabled), [true, true], 'control: both buttons should be disabled while saving');
                for (let k = 1; k <= 5; k++) {
                    await key(s, 'Tab', 9);
                    const where = await focusIn(s);
                    assert.equal(where, true, `while saving, Tab ${k} took focus out of the box, to: ${where}`);
                }
            } finally {
                await s.ev('window.__holdUpdates = false');
            }
            await s.ev('window.__releaseUpdate(true)');
            const done = await waitFor(s, gone);
            assert.equal(done.headings, 0, 'the box did not close after the held save was released');
        });
    });

    test(`${name} F5 control: with no box, nothing is a dialog and Tab moves on the page`, async () => {
        await withPage(size, async (s) => {
            await waitFor(s, shown, 5000);
            await s.ev('window.__signOut()');
            await waitFor(s, gone);
            await s.sleep(200);
            const st = await s.ev(STATE);
            assert.equal(st.dialogs, 0, 'a role=dialog is on the page with no consent box');
            await s.ev(`document.getElementById('page-search').focus()`);
            await key(s, 'Tab', 9);
            const after = await s.ev(STATE);
            assert.equal(after.activeId, 'page-link', `Tab from the search box did not go on to the page link; focus is on: ${after.activeId || after.activeText || 'body'}`);
        });
    });
}
