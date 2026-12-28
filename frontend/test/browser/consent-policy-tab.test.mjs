// What a visitor saw: a signed-in visitor with no recorded consent sees the consent box ("Update to Legal Terms").  Its
// two links, "Read Terms" and "Read Privacy Policy", open a new tab (/?view=terms, /?view=privacy).  In that tab the
// visitor is still signed in with no consent, so the same box opened again, over the Terms or Privacy text (the box is
// z-[210], the overlay z-[100]).  The visitor could not read what they were asked to agree to.  The box now waits while
// the Terms or Privacy overlay is showing, and comes back when it closes.  Each case runs at 1366x900 and at 390x844
// against the REAL src/App.tsx (test/browser/consent-policy-tab/: a page that renders App, with its Clerk and PostHog
// imports stubbed and no ClerkProvider or PostHogProvider), with the stub's signed-in user who has no consent:
//   P1 terms:    open /?view=terms.  The Terms overlay shows; the element at the centre of the Terms box is inside it;
//                no element with aria-labelledby="consent-title" is on the page; window.__ph has no 'opt_in'.
//   P2 privacy:  the same for /?view=privacy.
//   P3 close:    from /?view=terms, close the Terms with its Close button; the consent box then shows, focus is inside
//                it, and window.__ph has no 'opt_in'.  Once more with Escape instead of the button.
//   P4 who we are:  from /?view=privacy, use the Privacy text's own "Who We Are" link; the consent box shows over Who We Are.
//   P5 control:  open / with no view; the consent box shows at once, as before.
// The test's own server answers /api/books (the only /api call App makes on load) with {"books":["Matthew"]}; any other
// /api path gets 404 {} and is listed on stderr at the end.
// Not covered: a visitor signed in WITH consent or signed out (no box either way); About over the box (it is not paused).
//   node --test --test-concurrency=1 test/browser/consent-policy-tab.test.mjs   (from frontend/; CHROME=<path> if needed;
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
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-policy-dist-'));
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
process.on('exit', () => console.error('consent-policy-tab: /api paths requested: ' + [...apiSeen].join(' ')));

async function openPage({ size, query = '' }) {
    if (!fs.existsSync(CHROME)) throw new Error(`no Chrome at ${CHROME}: set CHROME`);
    const work = fs.mkdtempSync(path.join(os.tmpdir(), 'consent-policy-chrome-'));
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
async function escape(s) {
    for (const type of ['rawKeyDown', 'keyUp'])
        await s.send('Input.dispatchKeyEvent', { type, key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27, nativeVirtualKeyCode: 27 });
    await s.sleep(300);
}

// Everything the test needs to know, from the page.  `overlay` is the Terms/Privacy/Who We Are box (role=dialog with an
// aria-label); `consent` the consent box (aria-labelledby="consent-title").
const STATE = `(()=>{
  const ov=document.querySelector('[role=dialog][aria-label]'), co=document.querySelector('[aria-labelledby="consent-title"]');
  const at=(e)=>{if(!e)return null;const r=e.getBoundingClientRect();const x=r.left+r.width/2,y=r.top+r.height/2;
    const h=document.elementFromPoint(x,y);return h?{inside:e.contains(h),hit:h.tagName+' '+(h.id||h.textContent||'').trim().slice(0,40)}:{inside:false,hit:'nothing'};};
  const a=document.activeElement;
  return {overlay:ov?ov.getAttribute('aria-label'):null, overlayHit:at(ov), consents:document.querySelectorAll('[aria-labelledby="consent-title"]').length,
    consentHit:at(co), focusInConsent:!!(co&&a&&co.contains(a)), active:a?(a.tagName+' '+(a.id||a.textContent||'').trim().slice(0,30)):'nothing',
    ph:(window.__ph||[]).slice()}})()`;
const waitFor = async (s, pred, ms = 3000) => {
    let st;
    for (let k = 0; k < ms / 100; k++) { st = await s.ev(STATE); if (pred(st)) return st; await s.sleep(100); }
    return st;
};
const rectOf = (s, selector, text) => s.ev(`(()=>{const o=document.querySelector('[role=dialog][aria-label]');if(!o)return null;
  const e=[...o.querySelectorAll(${JSON.stringify(selector)})].find(b=>b.getAttribute("title")===${JSON.stringify(text)}||b.textContent.trim()===${JSON.stringify(text)});
  if(!e)return null;const r=e.getBoundingClientRect();const x=r.left+r.width/2,y=r.top+r.height/2;const h=document.elementFromPoint(x,y);
  return {x,y,reached:!!(h&&e.contains(h)),hit:h?h.tagName+' '+(h.id||h.textContent||'').trim().slice(0,40):'nothing'}})()`);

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

/** Open the policy page in its own tab (as the link does), and check what the visitor can read. */
async function policyIsReadable(s, label) {
    const st = await waitFor(s, (x) => x.overlay === label, 5000);
    assert.equal(st.overlay, label, `the ${label} overlay did not show`);
    await s.sleep(800);   // the consent check runs as the page loads; give the box time to appear if it will
    const now = await s.ev(STATE);
    assert.equal(now.overlay, label, `the ${label} overlay went away`);
    assert.equal(now.overlayHit.inside, true, `the centre of the ${label} box is covered by: ${now.overlayHit.hit}`);
    assert.equal(now.consents, 0, `the consent box is on the page over the ${label} text (${now.consents} found)`);
    assert.equal(now.ph.includes('opt_in'), false, 'tracking was switched on without consent');
}

for (const [name, size] of [['desktop 1366x900', DESKTOP], ['phone 390x844', PHONE]]) {
    test(`${name} P1 terms: /?view=terms shows the Terms, not covered by the consent box`, async () => {
        await withPage(size, '?view=terms', (s) => policyIsReadable(s, 'Terms'));
    });

    test(`${name} P2 privacy: /?view=privacy shows the Privacy text, not covered by the consent box`, async () => {
        await withPage(size, '?view=privacy', (s) => policyIsReadable(s, 'Privacy'));
    });

    for (const how of ['Close button', 'Escape']) {
        test(`${name} P3 close (${how}): closing the Terms brings the consent box, with focus in it`, async () => {
            await withPage(size, '?view=terms', async (s) => {
                await waitFor(s, (x) => x.overlay === 'Terms', 5000);
                await s.sleep(800);
                if (how === 'Escape') {
                    await escape(s);
                } else {
                    const pos = await rectOf(s, 'button', 'Close');
                    assert.ok(pos, 'control: the Terms box has no Close button');
                    assert.equal(pos.reached, true, `control: the Close button cannot be pressed; the centre of it is covered by: ${pos.hit}`);
                    await s.press(pos);
                }
                const st = await waitFor(s, (x) => x.overlay === null && x.consents === 1, 3000);
                assert.equal(st.overlay, null, `the Terms did not close by ${how}`);
                assert.equal(st.consents, 1, `after the Terms closed, the consent box did not show (found ${st.consents})`);
                assert.equal(st.focusInConsent, true, `the consent box showed, but focus is on: ${st.active}`);
                assert.equal(st.ph.includes('opt_in'), false, 'tracking was switched on without consent');
            });
        });
    }

    test(`${name} P4 who we are: the Who We Are link in Privacy brings the consent box over Who We Are`, async () => {
        await withPage(size, '?view=privacy', async (s) => {
            await waitFor(s, (x) => x.overlay === 'Privacy', 5000);
            await s.sleep(800);
            const pos = await rectOf(s, 'button', 'Who We Are');
            assert.ok(pos, 'control: the Privacy text has no Who We Are link');
            await s.ev(`document.querySelector('[role=dialog][aria-label]').querySelectorAll('button').forEach(b=>{if(b.textContent.trim()==='Who We Are')b.scrollIntoView({block:'center'})})`);
            const pos2 = await rectOf(s, 'button', 'Who We Are');
            assert.equal(pos2.reached, true, `control: the Who We Are link cannot be pressed; the centre of it is covered by: ${pos2.hit}`);
            await s.press(pos2);
            const st = await waitFor(s, (x) => x.overlay === 'Who We Are' && x.consents === 1, 3000);
            assert.equal(st.overlay, 'Who We Are', 'control: Who We Are did not open');
            assert.equal(st.consents, 1, `the consent box did not show over Who We Are (found ${st.consents})`);
            assert.equal(st.consentHit.inside, true, `the consent box is covered by: ${st.consentHit.hit}`);
        });
    });

    test(`${name} P5 control: / with no view shows the consent box at once`, async () => {
        await withPage(size, '', async (s) => {
            const st = await waitFor(s, (x) => x.consents === 1, 5000);
            assert.equal(st.consents, 1, `the consent box did not show (found ${st.consents})`);
            assert.equal(st.overlay, null, 'control: an overlay is open on /');
            assert.equal(st.consentHit.inside, true, `the consent box is covered by: ${st.consentHit.hit}`);
        });
    });
}
