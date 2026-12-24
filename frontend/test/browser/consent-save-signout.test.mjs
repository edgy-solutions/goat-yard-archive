// What a visitor saw (read from the code of AnalyticsManager.tsx): the consent box's save is not tied to the sign-in
// that started it.  F1: the "could not be saved" alert survives a sign-out and shows in the next box.  F2: a save
// that is pending when the visitor is signed out (another tab) rejects afterwards and sets the alert for the next
// box.  F3: a save pending across sign-out and sign-in resolves and closes the NEW box, whose buttons were
// disabled meanwhile.  T4 is the one-session control and must pass with or without the fix.
// Method as in consent-sign-out.test.mjs: the real component is built into a tiny page (test/browser/consent-save-signout/)
// with its Clerk and PostHog imports stubbed; the stub can sign the visitor out and in on command and hold update().
// Desktop width only: the box's logic does not depend on width.
//   node --test --test-concurrency=1 test/browser/consent-save-signout.test.mjs   (from frontend/; CHROME=<path> if needed)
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
const root = path.join(here, 'consent-save-signout');
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-save-signout-dist-'));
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
const SIDEWAYS = { width: 568, height: 320, mobile: true };   // a small phone held sideways

async function openPage({ size, query = '' }) {
    if (!fs.existsSync(CHROME)) throw new Error(`no Chrome at ${CHROME}: set CHROME`);
    const work = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-save-signout-chrome-'));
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
    const key = async (k, code, vk, text) => {
        await send('Input.dispatchKeyEvent', { type: text ? 'keyDown' : 'rawKeyDown', key: k, code, windowsVirtualKeyCode: vk, ...(text ? { text } : {}) });
        await send('Input.dispatchKeyEvent', { type: 'keyUp', key: k, code, windowsVirtualKeyCode: vk });
        await sleep(150);
    };
    const close = async () => {
        closing = true;
        try { await raw('Browser.close'); } catch { /* already gone */ }
        await new Promise((r) => { if (ch.exitCode !== null) r(); else { ch.once('exit', r); setTimeout(r, 3000); } });
        fs.rmSync(work, { recursive: true, force: true });
    };
    return { ev, sleep, press, key, close, errors, size };
}

// Everything the test needs to know about the box, from the page.
const BOX = `(()=>{const h=[...document.querySelectorAll('h2')].filter(e=>e.textContent.trim()==='Update to Legal Terms');
  const m=document.querySelector('.fixed.inset-0');
  const bs=m?[...m.querySelectorAll('button')].map(b=>{const r=b.getBoundingClientRect();
    return {text:b.textContent.trim(),disabled:b.disabled,x:r.left+r.width/2,y:r.top+r.height/2}}):[];
  const a=m?m.querySelector('[role=alert]'):null;
  return {headings:h.length,boxText:document.body.textContent.includes('Update to Legal Terms'),buttons:bs,
    alert:a?a.textContent.trim():null,updates:window.__updateCalls||0,held:window.__heldCount()}})()`;

async function withPage(fn) {
    let s;
    try {
        s = await openPage({ size: DESKTOP });
        await fn(s);
        assert.deepEqual(s.errors, [], 'the page threw errors');
    } finally {
        if (s) await s.close();
    }
}
const waitFor = async (s, pred, ms = 3000) => {
    let st;
    for (let k = 0; k < ms / 100; k++) { st = await s.ev(BOX); if (pred(st)) return st; await s.sleep(100); }
    return st;
};
const boxShown = (x) => x.headings > 0 && x.buttons.length === 2;
const accept = (st) => st.buttons.find((b) => b.text === 'I Agree & Continue' || b.text === 'Saving...');
// What is wrong with a freshly shown box: an alert, a disabled button.  Empty when it is as a new box should be.
const faults = (st) => {
    const f = [];
    if (st.headings !== 1) f.push(`box present: ${st.headings}`);
    if (st.alert !== null) f.push(`alert present: ${JSON.stringify(st.alert)}`);
    for (const b of st.buttons) if (b.disabled) f.push(`button disabled: ${JSON.stringify(b.text)}`);
    return f;
};

test('T1 desktop: an alert from a failed save is gone after sign-out and signing in again', async () => {
    await withPage(async (s) => {
        const st = await waitFor(s, boxShown, 5000);
        assert.equal(st.headings, 1, 'the box did not show');
        await s.ev('window.__failNext = true');
        await s.press(accept(st));
        const failed = await waitFor(s, (x) => x.alert !== null);
        assert.notEqual(failed.alert, null, 'control: the "could not be saved" alert did not show after a failed save');
        await s.ev('window.__signOut()');
        const gone = await waitFor(s, (x) => !x.boxText);
        assert.equal(gone.boxText, false, 'the box is still there after signing out');
        await s.ev('window.__signBackIn()');
        await waitFor(s, boxShown);
        await s.sleep(300);
        const again = await s.ev(BOX);
        assert.deepEqual(faults(again), [], `the new box is wrong: ${faults(again).join('; ')}`);
    });
});

test('T2 desktop: a save that fails after sign-out leaves no alert in the next box', async () => {
    await withPage(async (s) => {
        const st = await waitFor(s, boxShown, 5000);
        await s.ev('window.__holdUpdates = true');
        await s.press(accept(st));
        const held = await s.ev(BOX);
        assert.equal(held.held, 1, 'control: the save was not held');
        await s.ev('window.__signOut()');
        const gone = await waitFor(s, (x) => !x.boxText);
        assert.equal(gone.boxText, false, 'the box is still there after signing out');
        await s.ev('window.__releaseUpdate(false)');
        await s.sleep(300);
        await s.ev('window.__holdUpdates = false; window.__signBackIn()');
        await waitFor(s, boxShown);
        await s.sleep(300);
        const again = await s.ev(BOX);
        assert.deepEqual(faults(again), [], `the new box is wrong: ${faults(again).join('; ')}`);
    });
});

test('T3 desktop: a save started before sign-out does not close or disable the next box', async () => {
    await withPage(async (s) => {
        const st = await waitFor(s, boxShown, 5000);
        await s.ev('window.__holdUpdates = true');
        await s.press(accept(st));
        const held = await s.ev(BOX);
        assert.equal(held.held, 1, 'control: the save was not held');
        await s.ev('window.__signOut()');
        await waitFor(s, (x) => !x.boxText);
        await s.ev('window.__signBackIn()');
        await waitFor(s, boxShown);
        await s.sleep(300);
        const again = await s.ev(BOX);
        const problems = faults(again);   // the old update is still held here
        await s.ev('window.__releaseUpdate(true)');
        await s.sleep(500);
        const later = await s.ev(BOX);
        if (later.headings !== 1) problems.push('after the old save resolved: box gone (closed)');
        assert.deepEqual(problems, [], `the new box is wrong: ${problems.join('; ')}`);
    });
});

test('T4 desktop (control, one session): a failed save shows the alert, a saved one closes the box', async () => {
    await withPage(async (s) => {
        const st = await waitFor(s, boxShown, 5000);
        await s.ev('window.__holdUpdates = true');
        await s.press(accept(st));
        await s.ev('window.__releaseUpdate(false)');
        const failed = await waitFor(s, (x) => x.alert !== null);
        assert.notEqual(failed.alert, null, 'the alert did not show after a failed save');
        const retry = await waitFor(s, (x) => accept(x) && !accept(x).disabled);
        await s.press(accept(retry));
        assert.equal((await s.ev(BOX)).held, 1, 'the second save was not held');
        await s.ev('window.__releaseUpdate(true)');
        const after = await waitFor(s, (x) => !x.boxText);
        assert.equal(after.boxText, false, 'the box did not close after a saved answer');
    });
});

test('T5 desktop: an old save that settles does not un-disable the new box while the new save is pending', async () => {
    await withPage(async (s) => {
        const st = await waitFor(s, boxShown, 5000);
        await s.ev('window.__holdUpdates = true');
        await s.press(accept(st));
        assert.equal((await s.ev(BOX)).held, 1, 'control: save 1 was not held');
        await s.ev('window.__signOut()');
        await waitFor(s, (x) => !x.boxText);
        await s.ev('window.__signBackIn()');
        const again = await waitFor(s, boxShown);
        await s.sleep(300);
        await s.press(accept(await s.ev(BOX)));
        assert.equal((await s.ev(BOX)).held, 2, 'control: save 2 was not held');
        await s.ev('window.__releaseUpdate(true)');   // save 1, the old one
        await s.sleep(500);
        const mid = await s.ev(BOX);
        const problems = [];
        if (mid.headings !== 1) problems.push('box gone (closed by the old save)');
        const a = accept(mid);
        if (!a || a.text !== 'Saving...') problems.push(`accept button text: ${JSON.stringify(a && a.text)}, expected "Saving..."`);
        else if (!a.disabled) problems.push('accept button not disabled');
        assert.deepEqual(problems, [], `after the old save settled: ${problems.join('; ')}`);
        await s.ev('window.__releaseUpdate(true)');   // save 2
        const after = await waitFor(s, (x) => !x.boxText);
        assert.equal(after.boxText, false, 'the box did not close after the new save resolved');
    });
});
