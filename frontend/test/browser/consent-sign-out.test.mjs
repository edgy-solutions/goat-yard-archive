// What a visitor saw: a signed-in visitor whose account has no recorded consent got a full-screen "Update to Legal
// Terms" box with one button, "I Agree & Continue", over the header: no Close, no Decline, no way to sign out, so a
// visitor who did not agree could only close the tab.  The box must also offer "Sign out", which signs the visitor
// out and closes the box (the visitor then uses the site signed out), and must say so if signing out fails.
// Method: the real src/components/AnalyticsManager.tsx is built into a tiny page (test/browser/consent-signout/) with its
// two imports (@clerk/clerk-react, posthog-js/react) pointed at stubs, and opened in headless Chrome over CDP with
// no network and no port (the page's files are served from the build through request interception).  Presses are
// real CDP mouse clicks (desktop) or touches (phone); keys are real CDP key events.
//   node --test --test-concurrency=1 test/browser/consent-sign-out.test.mjs   (from frontend/; CHROME=<path> if needed)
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
const root = path.join(here, 'consent-signout');
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-signout-dist-'));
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
    const work = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-signout-chrome-'));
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
    return {text:b.textContent.trim(),disabled:b.disabled,x:r.left+r.width/2,y:r.top+r.height/2,w:r.width,h:r.height,
      inside:r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight}}):[];
  const a=m?m.querySelector('[role=alert]'):null;
  return {headings:h.length,boxText:document.body.textContent.includes('Update to Legal Terms'),buttons:bs,
    alert:a?a.textContent.trim():null,calls:window.__signOutCalls||0,updates:window.__updateCalls||0,ph:window.__ph||[]}})()`;

async function withPage(size, query, fn) {
    let s;
    try {
        s = await openPage({ size, query });   // inside try: a browser that fails to start still removes the temporary build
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
const signOutButton = (st) => {
    const found = st.buttons.filter((b) => b.text === 'Sign out');
    assert.equal(found.length, 1, `expected exactly one "Sign out" button, found ${found.length} among ${JSON.stringify(st.buttons.map((b) => b.text))}`);
    return found[0];
};

for (const [name, size] of [['desktop 1366x900', DESKTOP], ['phone 390x844', PHONE]]) {
    test(`${name}: the box shows with exactly two buttons, both inside the screen and at least 24x24`, async () => {
        await withPage(size, '', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            assert.equal(st.headings, 1, 'the "Update to Legal Terms" box did not show exactly once');
            assert.deepEqual(st.buttons.map((b) => b.text), ['I Agree & Continue', 'Sign out'], 'the box does not have exactly the two buttons');
            for (const b of st.buttons) {
                assert.ok(b.inside, `button "${b.text}" is not inside the screen: ${JSON.stringify(b)}`);
                assert.ok(b.w >= 24 && b.h >= 24, `button "${b.text}" is smaller than 24x24: ${b.w}x${b.h}`);
            }
        });
    });

    test(`${name}: pressing Sign out signs out once, the box closes, tracking is never switched on`, async () => {
        await withPage(size, '', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const after = await waitFor(s, (x) => !x.boxText);
            assert.equal(after.calls, 1, `signOut was called ${after.calls} times, expected 1`);
            assert.equal(after.boxText, false, 'the box is still there after signing out');
            assert.equal(after.ph.filter((c) => c === 'opt_in' || c === 'identify').length, 0, `tracking was switched on: ${JSON.stringify(after.ph)}`);
            await s.sleep(500);
            const later = await s.ev(BOX);
            assert.equal(later.boxText, false, 'the box came back');
            assert.equal(later.updates, 0, `signing out recorded consent: user.update was called ${later.updates} times`);
        });
    });

    test(`${name}: after signing out, signing in again without consent shows the box with both buttons working`, async () => {
        await withPage(size, '', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            await waitFor(s, (x) => !x.boxText);
            await s.ev('window.__signBackIn()');
            const again = await waitFor(s, (x) => x.headings > 0 && x.buttons.length === 2 && x.buttons.every((b) => !b.disabled));
            assert.equal(again.headings, 1, 'the box did not show again for a visitor signed in without consent');
            assert.deepEqual(again.buttons.map((b) => b.text), ['I Agree & Continue', 'Sign out'], `the buttons are stuck: ${JSON.stringify(again.buttons.map((b) => b.text))}`);
            assert.deepEqual(again.buttons.map((b) => b.disabled), [false, false], 'a button is still disabled after signing in again');
            assert.equal(again.alert, null, 'an old alert is still showing');
        });
    });

    test(`${name}: when signing out fails the box says so in an alert, stays, and both buttons work again`, async () => {
        await withPage(size, '?fail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const after = await waitFor(s, (x) => x.alert !== null && x.buttons.length === 2 && x.buttons.every((b) => !b.disabled));
            assert.ok(after.alert && /Could not sign out/.test(after.alert), `no "Could not sign out" alert: ${JSON.stringify(after)}`);
            assert.equal(after.headings, 1, 'the box did not stay');
            assert.equal(after.buttons.length, 2, 'the box lost a button');
            assert.deepEqual(after.buttons.map((b) => b.disabled), [false, false], 'a button is still disabled');
            assert.equal(after.calls, 1, `signOut was called ${after.calls} times, expected 1`);
        });
    });

    test(`${name}: signed out, then signOut() rejects late, then signing in again: the box shows with no old alert`, async () => {
        await withPage(size, '?flipfail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const out = await waitFor(s, (x) => !x.boxText);
            assert.equal(out.boxText, false, 'signing out did not close the box');
            await s.sleep(400);   // the late rejection lands while signed out
            await s.ev('window.__signBackIn()');
            const again = await waitFor(s, (x) => x.headings > 0 && x.buttons.length === 2 && x.buttons.every((b) => !b.disabled));
            assert.equal(again.headings, 1, 'the box did not show again');
            assert.equal(again.alert, null, `an old "Could not sign out" alert is showing: ${again.alert}`);
        });
    });

    test(`${name}: signed out, signed in again, THEN the late signOut() rejection arrives: no alert, both buttons work`, async () => {
        await withPage(size, '?flipfail=1&late=1500', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const out = await waitFor(s, (x) => !x.boxText);
            assert.equal(out.boxText, false, 'signing out did not close the box');
            await s.ev('window.__signBackIn()');   // well before the rejection, which comes 1500 ms after signing out
            const again = await waitFor(s, (x) => x.headings > 0);
            assert.equal(again.headings, 1, 'the box did not show again');
            await s.sleep(1800);                   // now the rejection has arrived
            const later = await s.ev(BOX);
            assert.equal(later.alert, null, `a "Could not sign out" alert shows for a sign-out nobody is doing: ${later.alert}`);
            assert.deepEqual(later.buttons.map((b) => [b.text, b.disabled]), [['I Agree & Continue', false], ['Sign out', false]], 'the buttons are not both working');
        });
    });

    test(`${name}: while signing out, both buttons are disabled and the button says "Signing out..."`, async () => {
        await withPage(size, '?slow=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const busy = await waitFor(s, (x) => x.buttons.some((b) => b.text === 'Signing out...'), 1000);
            assert.deepEqual(busy.buttons.map((b) => [b.text, b.disabled]), [['I Agree & Continue', true], ['Signing out...', true]], 'while signing out the buttons are not both disabled');
            const after = await waitFor(s, (x) => !x.boxText, 4000);
            assert.equal(after.boxText, false, 'the box did not close once signing out finished');
            assert.equal(after.updates, 0, 'signing out recorded consent');
        });
    });

    test(`${name}: after a failed sign-out, pressing Sign out again clears the alert while it tries`, async () => {
        await withPage(size, '?fail=1&slow=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled));
            assert.ok(failed.alert, 'the first, failing sign-out showed no alert');
            await s.press(signOutButton(failed));
            const retry = await waitFor(s, (x) => x.buttons.some((b) => b.text === 'Signing out...'), 1000);
            assert.equal(retry.alert, null, `the old alert stays up while signing out again: ${retry.alert}`);
            const after = await waitFor(s, (x) => !x.boxText, 4000);
            assert.equal(after.boxText, false, 'the second sign-out did not close the box');
            assert.equal(after.calls, 2, `signOut was called ${after.calls} times, expected 2`);
        });
    });

    // What a visitor saw: the save failed ("Your answer could not be saved"), they pressed Sign out (it worked), signed in
    // again without reloading, and the box came back still saying "could not be saved" about a save they never retried.
    test(`${name}: saving fails, Sign out, signing in again: the box shows with no old alert and both buttons work`, async () => {
        await withPage(size, '?updatefail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(st.buttons.find((b) => b.text === 'I Agree & Continue'));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(failed.alert && /could not be saved/.test(failed.alert), `no "could not be saved" alert: ${JSON.stringify(failed)}`);
            await s.press(signOutButton(failed));
            const out = await waitFor(s, (x) => !x.boxText, 20000);
            assert.equal(out.boxText, false, 'signing out did not close the box');
            await s.ev('window.__signBackIn()');
            const again = await waitFor(s, (x) => x.headings > 0 && x.buttons.length === 2 && x.buttons.every((b) => !b.disabled), 20000);
            assert.equal(again.headings, 1, 'the box did not show again');
            assert.equal(again.alert, null, `an old alert is showing in the box: ${again.alert}`);
            assert.deepEqual(again.buttons.map((b) => [b.text, b.disabled]), [['I Agree & Continue', false], ['Sign out', false]], 'the buttons are not both working');
            // Both work: Sign out signs out and closes the box; (signed in again) I Agree records consent and closes it.
            await s.press(signOutButton(again));
            const closed = await waitFor(s, (x) => !x.boxText, 20000);
            assert.equal(closed.boxText, false, 'Sign out did not close the box after signing in again');
            await s.ev('window.__signBackIn()');
            const third = await waitFor(s, (x) => x.headings > 0 && x.buttons.length === 2, 20000);
            assert.equal(third.alert, null, `an old alert is showing in the box: ${third.alert}`);
            await s.press(third.buttons.find((b) => b.text === 'I Agree & Continue'));
            const done = await waitFor(s, (x) => !x.boxText, 20000);
            assert.equal(done.boxText, false, 'I Agree did not close the box after signing in again');
            assert.equal(done.updates, 2, `user.update was called ${done.updates} times, expected 2`);
        });
    });


    // What a visitor saw: the save failed ("could not be saved"), the session ended elsewhere (another tab; not the Sign out
    // button), the visitor signed in again without reloading, and the box came back still saying "could not be saved".
    test(`${name}: saving fails, signed out elsewhere, signing in again: the box shows with no old alert and both buttons work`, async () => {
        await withPage(size, '?updatefail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(st.buttons.find((b) => b.text === 'I Agree & Continue'));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(failed.alert && /could not be saved/.test(failed.alert), `no "could not be saved" alert: ${JSON.stringify(failed)}`);
            await s.ev('window.__signOutElsewhere()');
            const out = await waitFor(s, (x) => !x.boxText, 20000);
            assert.equal(out.boxText, false, 'signing out elsewhere did not close the box');
            await s.ev('window.__signBackIn()');
            const again = await waitFor(s, (x) => x.headings > 0 && x.buttons.length === 2 && x.buttons.every((b) => !b.disabled), 20000);
            assert.equal(again.headings, 1, 'the box did not show again');
            assert.equal(again.alert, null, `an old alert is showing in the box: ${again.alert}`);
            assert.deepEqual(again.buttons.map((b) => [b.text, b.disabled]), [['I Agree & Continue', false], ['Sign out', false]], 'the buttons are not both working');
        });
    });
    // What a visitor saw: the save failed, they pressed Sign out, and while "Signing out..." showed the old
    // "Your answer could not be saved" alert stayed above it.
    test(`${name}: saving fails, then while signing out ("Signing out...") the "could not be saved" alert is gone`, async () => {
        await withPage(size, '?updatefail=1&slow=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(st.buttons.find((b) => b.text === 'I Agree & Continue'));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(failed.alert && /could not be saved/.test(failed.alert), `no "could not be saved" alert: ${JSON.stringify(failed)}`);
            await s.press(signOutButton(failed));
            const busy = await waitFor(s, (x) => x.buttons.some((b) => b.text === 'Signing out...'), 1000);
            assert.ok(busy.buttons.some((b) => b.text === 'Signing out...'), 'the box did not show "Signing out..."');
            assert.equal(busy.alert, null, `the old "could not be saved" alert stays up while signing out: ${busy.alert}`);
            const after = await waitFor(s, (x) => !x.boxText, 20000);
            assert.equal(after.boxText, false, 'the sign-out did not close the box');
        });
    });

    // What a visitor saw: Sign out failed ("Could not sign out"), they pressed I Agree & Continue instead, and the
    // sign-out alert stayed up above "Saving..." and after.  (a) the save works and the box closes: no alert is left in the page.
    test(`${name}: sign-out fails, then I Agree & Continue (saved): no alert is left`, async () => {
        await withPage(size, '?fail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(failed.alert && /Could not sign out/.test(failed.alert), `no "Could not sign out" alert: ${JSON.stringify(failed)}`);
            await s.press(failed.buttons.find((b) => b.text === 'I Agree & Continue'));
            assert.equal(await s.ev(`document.querySelectorAll('[role=alert]').length`), 0, 'an alert is still in the page right after pressing I Agree & Continue');
            const after = await waitFor(s, (x) => !x.boxText, 20000);
            assert.equal(after.boxText, false, 'the box did not close after accepting');
            await s.sleep(300);
            assert.equal(await s.ev(`document.querySelectorAll('[role=alert]').length`), 0, 'an alert remains in the page after the box closed');
        });
    });

    // (b) the save fails too, so the box stays: it may show "could not be saved", but not the old "Could not sign out".
    test(`${name}: sign-out fails, then I Agree & Continue (save fails): the "Could not sign out" alert is gone`, async () => {
        await withPage(size, '?fail=1&updatefail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(failed.alert && /Could not sign out/.test(failed.alert), `no "Could not sign out" alert: ${JSON.stringify(failed)}`);
            await s.press(failed.buttons.find((b) => b.text === 'I Agree & Continue'));
            const saved = await waitFor(s, (x) => x.alert !== null && /could not be saved/.test(x.alert) && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(saved.alert && /could not be saved/.test(saved.alert), `no "could not be saved" alert: ${JSON.stringify(saved)}`);
            const texts = await s.ev(`[...document.querySelectorAll('[role=alert]')].map(e=>e.textContent.trim())`);
            assert.equal(texts.length, 1, `expected only the save alert, found ${JSON.stringify(texts)}`);
            assert.ok(!/Could not sign out/.test(texts[0]), `the old "Could not sign out" alert is still showing: ${JSON.stringify(texts)}`);
        });
    });

    const alertTexts = (s) => s.ev(`[...document.querySelectorAll('[role=alert]')].map(e=>e.textContent.trim())`);
    const accept = (st) => {
        const found = st.buttons.filter((b) => b.text === 'I Agree & Continue');
        assert.equal(found.length, 1, `expected exactly one "I Agree & Continue" button, found ${found.length} among ${JSON.stringify(st.buttons.map((b) => b.text))}`);
        return found[0];
    };

    // T1: the save is still in flight when the session ends elsewhere; it fails later, after the visitor signed in again.
    test(`${name}: a save still pending when the session ends fails late: after signing in again no "could not be saved" alert, both buttons work`, async () => {
        await withPage(size, '?updatehang=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(accept(st));
            const saving = await s.ev(BOX);
            assert.equal(saving.updates, 1, `user.update was called ${saving.updates} times, expected 1`);
            await s.ev('window.__signOutElsewhere()');
            const out = await waitFor(s, (x) => !x.boxText);
            assert.equal(out.boxText, false, 'signing out elsewhere did not close the box');
            await s.ev('window.__rejectUpdate()');
            await s.sleep(300);
            await s.ev('window.__signBackIn()');
            const again = await waitFor(s, (x) => x.headings > 0 && x.buttons.length === 2 && x.buttons.every((b) => !b.disabled));
            assert.equal(again.headings, 1, 'the box did not show again');
            const texts = await alertTexts(s);
            assert.equal(texts.filter((t) => /could not be saved/.test(t)).length, 0, `an old "could not be saved" alert is showing: ${JSON.stringify(texts)}`);
            assert.deepEqual(again.buttons.map((b) => [b.text, b.disabled]), [['I Agree & Continue', false], ['Sign out', false]], 'the buttons are not both working');
        });
    });

    // T2: Clerk swaps to another account while still signed in; the old account's save alert must not follow.
    test(`${name}: saving fails, then the account switches (never signed out): the box shows with no "could not be saved" alert`, async () => {
        await withPage(size, '?updatefail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(accept(st));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(failed.alert && /could not be saved/.test(failed.alert), `no "could not be saved" alert: ${JSON.stringify(failed)}`);
            const before = await alertTexts(s);
            assert.equal(before.filter((t) => /could not be saved/.test(t)).length, 1, `expected one save alert before switching, found ${JSON.stringify(before)}`);
            await s.ev('window.__switchAccount()');
            const after = await waitFor(s, (x) => x.headings > 0 && x.alert === null && x.buttons.length === 2 && x.buttons.every((b) => !b.disabled));
            assert.equal(after.headings, 1, 'the box did not show after switching account');
            const texts = await alertTexts(s);
            assert.equal(texts.filter((t) => /could not be saved/.test(t)).length, 0, `the old "could not be saved" alert is still showing: ${JSON.stringify(texts)}`);
            assert.deepEqual(after.buttons.map((b) => [b.text, b.disabled]), [['I Agree & Continue', false], ['Sign out', false]], 'the buttons are not both working');
        });
    });

    // T3: the same for the sign-out alert.
    test(`${name}: sign-out fails, then the account switches (never signed out): the box shows with no "Could not sign out" alert`, async () => {
        await withPage(size, '?fail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(failed.alert && /Could not sign out/.test(failed.alert), `no "Could not sign out" alert: ${JSON.stringify(failed)}`);
            const before = await alertTexts(s);
            assert.equal(before.filter((t) => /Could not sign out/.test(t)).length, 1, `expected one sign-out alert before switching, found ${JSON.stringify(before)}`);
            await s.ev('window.__switchAccount()');
            const after = await waitFor(s, (x) => x.headings > 0 && x.alert === null);
            assert.equal(after.headings, 1, 'the box did not show after switching account');
            const texts = await alertTexts(s);
            assert.equal(texts.filter((t) => /Could not sign out/.test(t)).length, 0, `the old "Could not sign out" alert is still showing: ${JSON.stringify(texts)}`);
        });
    });

    // T4: Sign out failed, the session then ended elsewhere, the visitor signed in again: the sign-out alert is gone.
    test(`${name}: sign-out fails, signed out elsewhere, signing in again: the box shows with no "Could not sign out" alert`, async () => {
        await withPage(size, '?fail=1', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            await s.press(signOutButton(st));
            const failed = await waitFor(s, (x) => x.alert !== null && x.buttons.every((b) => !b.disabled), 20000);
            assert.ok(failed.alert && /Could not sign out/.test(failed.alert), `no "Could not sign out" alert: ${JSON.stringify(failed)}`);
            const before = await alertTexts(s);
            assert.equal(before.filter((t) => /Could not sign out/.test(t)).length, 1, `expected one sign-out alert before signing out elsewhere, found ${JSON.stringify(before)}`);
            await s.ev('window.__signOutElsewhere()');
            const out = await waitFor(s, (x) => !x.boxText);
            assert.equal(out.boxText, false, 'signing out elsewhere did not close the box');
            await s.ev('window.__signBackIn()');
            const again = await waitFor(s, (x) => x.headings > 0 && x.buttons.length === 2);
            assert.equal(again.headings, 1, 'the box did not show again');
            const texts = await alertTexts(s);
            assert.equal(texts.filter((t) => /Could not sign out/.test(t)).length, 0, `an old "Could not sign out" alert is showing: ${JSON.stringify(texts)}`);
        });
    });

    test(`${name}: pressing I Agree & Continue records consent once, closes the box, and does not sign out`, async () => {
        await withPage(size, '', async (s) => {
            const st = await waitFor(s, (x) => x.headings > 0, 5000);
            const accept = st.buttons.find((b) => b.text === 'I Agree & Continue');
            assert.ok(accept, 'no I Agree & Continue button');
            await s.press(accept);
            const after = await waitFor(s, (x) => !x.boxText);
            assert.equal(after.boxText, false, 'the box did not close after accepting');
            assert.equal(after.updates, 1, `user.update was called ${after.updates} times, expected 1`);
            assert.ok(!after.calls, `accepting signed the visitor out (${after.calls} signOut calls)`);
        });
    });

    test(`${name}: keyboard: Tab reaches Sign out, Enter signs out and the box closes`, async () => {
        await withPage(size, '', async (s) => {
            await waitFor(s, (x) => x.headings > 0, 5000);
            const focused = () => s.ev(`document.activeElement?document.activeElement.textContent.trim():null`);
            let seen = [], hit = false;
            for (let k = 0; k < 8 && !hit; k++) {
                await s.key('Tab', 'Tab', 9);
                const f = await focused();
                seen.push(f);
                hit = f === 'Sign out';
            }
            assert.ok(hit, `Tab never reached "Sign out"; focus visited ${JSON.stringify(seen)}`);
            assert.equal(await s.ev(`document.activeElement.closest('.fixed.inset-0')!==null`), true, 'the focused Sign out is not inside the box');
            await s.key('Enter', 'Enter', 13, '\r');
            const after = await waitFor(s, (x) => !x.boxText);
            assert.equal(after.calls, 1, `signOut was called ${after.calls} times, expected 1`);
            assert.equal(after.boxText, false, 'the box did not close after Enter');
        });
    });
}

// The box is taller than a phone held sideways.  The overlay itself does not scroll, so unless the box does, the
// buttons below the fold cannot be reached at all.  scrollIntoView moves only boxes that can scroll, like a visitor's
// swipe; if nothing can scroll the button stays off the screen.
for (const label of ['I Agree & Continue', 'Sign out']) {
    test(`phone held sideways 568x320: the box scrolls so "${label}" can be reached and pressed`, async () => {
        await withPage(SIDEWAYS, '', async (s) => {
            await waitFor(s, (x) => x.headings > 0, 5000);
            await s.ev(`[...document.querySelectorAll('.fixed.inset-0 button')].find(b=>b.textContent.trim()===${JSON.stringify(label)})?.scrollIntoView({block:'center'})`);
            await s.sleep(200);
            const st = await s.ev(BOX);
            const b = st.buttons.find((x) => x.text === label);
            assert.ok(b, `no "${label}" button: ${JSON.stringify(st.buttons.map((x) => x.text))}`);
            assert.ok(b.inside, `"${label}" cannot be brought onto a 568x320 screen: ${JSON.stringify(b)}`);
            await s.press(b);
            const after = await waitFor(s, (x) => !x.boxText);
            assert.equal(after.boxText, false, `the box did not close after pressing "${label}"`);
            if (label === 'Sign out') assert.equal(after.calls, 1, `signOut was called ${after.calls} times, expected 1`);
            else assert.equal(after.updates, 1, `user.update was called ${after.updates} times, expected 1`);
        });
    });
}
