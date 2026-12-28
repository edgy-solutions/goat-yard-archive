// What a visitor saw: a signed-in visitor with no recorded consent sees the consent box ("Update to Legal Terms") over
// everything (z-[210]); its only ways out are to agree or to sign out.  On /?view=who-we-are, or on Who We Are opened from the
// Privacy text, the box shows over the Who We Are overlay (it waits only for Privacy and Terms).  The visitor pressed Escape;
// App's window keydown listener closed Who We Are behind the box, unseen, while the box stayed.  The box now takes Escape
// first (a capture-phase keydown listener on window, active only while the box is showing) and marks it handled, so App
// leaves the page alone.  (/?view=about does not open About, and the page behind the box cannot be used, so About is not tested.)
// Each case runs at 1366x900 and at 390x844 against the REAL src/App.tsx (test/browser/consent-policy-tab/, used as it
// is: a page that renders App, with its Clerk and PostHog imports stubbed), with the stub's signed-in user who has no consent:
//   E1 who we are:   open /?view=who-we-are; wait for the consent box; press Escape; wait 500 ms.  The Who We Are overlay is still
//                 on the page, the consent box is still showing, and window.__ph has no 'opt_in'.
//   E2 privacy link to who we are: open /?view=privacy, use the Privacy text's own "Who We Are" link (as consent-policy-tab
//                 P4); the box shows over Who We Are; press Escape; Who We Are and the box are still there.
//   E3 signed out (control): /?view=who-we-are; wait for the box; sign out through the box's own "Sign out" button (the
//                 button was used, not window.__signOut()); the box goes; press Escape; the Who We Are overlay closes.
//   E6 sign in again: open /?view=who-we-are; wait for the box and Who We Are; window.__signOut(), wait until no box;
//                 window.__signIn(), wait for the box; wait 300 ms; Escape; wait 500 ms; Who We Are and the box are still there.
//                 Why E6 exists: here the box's listener is added after App last re-registered its own, so only a
//                 capture-phase listener runs first (E1 and E2 pass with a bubble-phase one, by registration order).
//   E4 privacy (control): /?view=privacy; no consent box is on the page (paused); Escape closes the Privacy overlay.
//   E5 no layer (control): open / with no view; the box shows; Escape; the box is still showing.
// The test's own server answers /api/books with {"books":["Matthew"]}; any other /api path gets 404 {} and is listed on
// stderr at the end.
//   node --test --test-concurrency=1 test/browser/consent-escape.test.mjs   (from frontend/; CHROME=<path> if needed;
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
const root = path.join(here, 'consent-policy-tab');
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-escape-dist-'));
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
const API = { '/api/books': { books: ['Matthew'] } };   // everything the page asks of the server on load
const apiSeen = new Set();
process.on('exit', () => console.error('consent-escape: /api paths requested: ' + [...apiSeen].join(' ')));

async function openPage({ size, query = '' }) {
    if (!fs.existsSync(CHROME)) throw new Error(`no Chrome at ${CHROME}: set CHROME`);
    const work = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-escape-chrome-'));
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
            if (u.pathname.startsWith('/api/')) {
                apiSeen.add(u.pathname);
                const known = Object.prototype.hasOwnProperty.call(API, u.pathname);
                await send('Fetch.fulfillRequest', {
                    requestId, responseCode: known ? 200 : 404,
                    body: Buffer.from(JSON.stringify(known ? API[u.pathname] : {})).toString('base64'),
                    responseHeaders: [{ name: 'Content-Type', value: 'application/json' }],
                });
                return;
            }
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

/** One press of Escape, as a keyboard sends it (as in escape-closes-overlay.test.mjs). */
async function escape(s, wait = 300) {
    for (const type of ['rawKeyDown', 'keyUp'])
        await s.send('Input.dispatchKeyEvent', { type, key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27, nativeVirtualKeyCode: 27 });
    await s.sleep(wait);
}

// `overlay` is the About/Who We Are/Privacy/Terms box (role=dialog with an aria-label); `consents` counts the consent box
// (aria-labelledby="consent-title"); consentHit says whether the centre of the consent box is the box itself.
const STATE = `(()=>{
  const ov=document.querySelector('[role=dialog][aria-label]'), co=document.querySelector('[aria-labelledby="consent-title"]');
  let hit=null;
  if(co){const r=co.getBoundingClientRect();const h=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);hit=!!(h&&co.contains(h));}
  return {overlay:ov?ov.getAttribute('aria-label'):null, consents:document.querySelectorAll('[aria-labelledby="consent-title"]').length,
    consentVisible:hit, ph:(window.__ph||[]).slice()}})()`;
const waitFor = async (s, pred, ms = 3000) => {
    let st;
    for (let k = 0; k < ms / 100; k++) { st = await s.ev(STATE); if (pred(st)) return st; await s.sleep(100); }
    return st;
};

async function withPage(size, query, fn) {
    let s;
    try {
        s = await openPage({ size, query });
        await fn(s);
        assert.deepEqual(s.errors, [], 'the page threw errors');
    } finally {
        if (s) await s.close();
    }
}

/** The consent box is over the overlay; Escape must leave both as they were. */
async function escapeLeavesTheLayer(s, label) {
    const before = await waitFor(s, (x) => x.consents === 1 && x.overlay === label, 5000);
    assert.equal(before.overlay, label, `control: the ${label} overlay did not show`);
    assert.equal(before.consents, 1, `control: the consent box did not show (found ${before.consents})`);
    await escape(s, 500);
    const st = await s.ev(STATE);
    assert.equal(st.overlay, label, `Escape closed the ${label} overlay behind the consent box`);
    assert.equal(st.consents, 1, `the consent box is no longer showing (found ${st.consents})`);
    assert.equal(st.consentVisible, true, 'the consent box is covered');
    assert.equal(st.ph.includes('opt_in'), false, 'tracking was switched on without consent');
}

for (const [name, size] of [['desktop 1366x900', DESKTOP], ['phone 390x844', PHONE]]) {
    test(`${name} E1 who we are: Escape with the consent box showing leaves Who We Are open`, async () => {
        await withPage(size, '?view=who-we-are', (s) => escapeLeavesTheLayer(s, 'Who We Are'));
    });

    test(`${name} E2 privacy link to who we are: Escape with the box over Who We Are leaves Who We Are open`, async () => {
        await withPage(size, '?view=privacy', async (s) => {
            await waitFor(s, (x) => x.overlay === 'Privacy', 5000);
            await s.sleep(800);
            const find = () => s.ev(`(()=>{const o=document.querySelector('[role=dialog][aria-label]');if(!o)return null;
              const e=[...o.querySelectorAll('button')].find(b=>b.textContent.trim()==='Who We Are');if(!e)return null;
              e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();const x=r.left+r.width/2,y=r.top+r.height/2;
              const h=document.elementFromPoint(x,y);return {x,y,reached:!!(h&&e.contains(h))}})()`);
            const pos = await find();
            assert.ok(pos, 'control: the Privacy text has no Who We Are link');
            assert.equal(pos.reached, true, 'control: the Who We Are link cannot be pressed');
            await s.press(pos);
            await waitFor(s, (x) => x.overlay === 'Who We Are' && x.consents === 1, 3000);
            await escapeLeavesTheLayer(s, 'Who We Are');
        });
    });

    test(`${name} E6 sign in again: Escape with the box back over Who We Are leaves Who We Are open`, async () => {
        await withPage(size, '?view=who-we-are', async (s) => {
            await waitFor(s, (x) => x.consents === 1 && x.overlay === 'Who We Are', 5000);
            await s.ev('window.__signOut()');
            const gone = await waitFor(s, (x) => x.consents === 0, 3000);
            assert.equal(gone.consents, 0, 'control: the consent box did not go after sign-out');
            await s.ev('window.__signIn()');
            await waitFor(s, (x) => x.consents === 1, 3000);
            await s.sleep(300);
            await escapeLeavesTheLayer(s, 'Who We Are');
        });
    });

    test(`${name} E3 signed out (control): with no box, Escape closes Who We Are`, async () => {
        await withPage(size, '?view=who-we-are', async (s) => {
            await waitFor(s, (x) => x.consents === 1 && x.overlay === 'Who We Are', 5000);
            // The box's own Sign out button, pressed by a click (a tap on the phone).
            const pos = await s.ev(`(()=>{const co=document.querySelector('[aria-labelledby="consent-title"]');
              const b=co&&[...co.querySelectorAll('button')].find(b=>b.textContent.trim()==='Sign out');if(!b)return null;
              const r=b.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
            assert.ok(pos, 'control: the consent box has no Sign out button');
            await s.press(pos);
            const gone = await waitFor(s, (x) => x.consents === 0, 3000);
            assert.equal(gone.consents, 0, 'control: the consent box did not go after Sign out');
            assert.equal(gone.overlay, 'Who We Are', 'control: Who We Are closed by itself');
            await escape(s);
            const st = await waitFor(s, (x) => x.overlay === null, 3000);
            assert.equal(st.overlay, null, 'Escape did not close Who We Are once the box was gone');
        });
    });

    test(`${name} E4 privacy paused (control): Escape closes Privacy, which has no consent box over it`, async () => {
        await withPage(size, '?view=privacy', async (s) => {
            await waitFor(s, (x) => x.overlay === 'Privacy', 5000);
            await s.sleep(800);   // give the box time to appear if it will
            const before = await s.ev(STATE);
            assert.equal(before.consents, 0, `control: the consent box is on the page over Privacy (${before.consents})`);
            await escape(s);
            const st = await waitFor(s, (x) => x.overlay === null, 3000);
            assert.equal(st.overlay, null, 'Escape did not close the Privacy overlay');
        });
    });

    test(`${name} E5 no layer (control): Escape on / leaves the consent box showing`, async () => {
        await withPage(size, '', async (s) => {
            const before = await waitFor(s, (x) => x.consents === 1, 5000);
            assert.equal(before.consents, 1, `control: the consent box did not show (found ${before.consents})`);
            assert.equal(before.overlay, null, 'control: an overlay is open on /');
            await escape(s, 500);
            const st = await s.ev(STATE);
            assert.equal(st.consents, 1, `the consent box is gone after Escape (found ${st.consents})`);
            assert.equal(st.ph.includes('opt_in'), false, 'tracking was switched on without consent');
        });
    });
}
