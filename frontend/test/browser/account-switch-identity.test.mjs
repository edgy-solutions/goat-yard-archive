// What went wrong: when Clerk swapped one signed-in account for another with no sign-out between (account A to account
// B), AnalyticsManager did nothing to PostHog.  A was opted in, so B was never identified and B's events went out under
// A's id; if B had not consented, A's identity still sat in PostHog's storage.  The same happened across page loads: the
// page loads signed in as B while PostHog's stored distinct id is still A's Clerk id.  (Ruling 24m: an account switch must
// clear the old identity.)  The box now opts out and resets on a switch, and also when the stored id is another Clerk id
// (user_...), on every signed-in render and before the consent branches; PostHog's own anonymous ids are kept.  A first
// version reset only inside the "not yet opted in" branch and after opt_in_capturing(): a reset clears the opt-in, so a
// consented B was left opted out, and a page that loaded already opted in as A was skipped (cold review cr_n34).
// Method: the real src/components/AnalyticsManager.tsx is rendered through the real src/App.tsx in a tiny page
// (test/browser/account-switch-identity/) with its Clerk and PostHog imports stubbed (no ClerkProvider or
// PostHogProvider), in headless Chrome over CDP with no network and no port.  The PostHog stub records each call in
// window.__ph as identify:<id>, reset, opt_in, opt_out; get_distinct_id() returns its current id (identify sets it,
// reset sets anon-<n> and clears the opt-in, as posthog-js does; an identify while opted out is recorded as
// identify-while-opted-out:<id>).  The Clerk stub's window.__switchTo(id, consented) swaps the signed-in user with no
// sign-out.
// 9 checks, each at 1366x900:
//   T1 switch, B consented:   A (user_a, consented) loads: opt_in, identify:user_a.  After __switchTo('user_b', true) the
//                             calls that follow are exactly opt_out, reset, opt_in, identify:user_b; the id is user_b.
//   T2 switch, B not consented: after __switchTo('user_b', false) the calls that follow are exactly opt_out, reset;
//                             there is no identify:user_b; the consent box is shown.
//   T3 stored id on load:     the stub starts with distinct id user_a (opted out), the page loads signed in as user_b,
//                             consented: the calls are exactly reset, opt_in, identify:user_b; B ends opted in, id user_b.
//   T4 control:               A re-renders as the same consented user (__switchTo('user_a', true)): no reset, no second identify.
//   T5 anonymous id kept:     the stub starts with distinct id anon-0, user_a loads consented: no reset before identify.
//   T6 load after A opted in: the stub starts as user_a, opted in; the page loads as user_b, consented: exactly opt_out,
//                             reset, opt_in, identify:user_b; B ends opted in, id user_b.
//   T7 the same, B not consented: exactly opt_out, reset; opted out; the id is no longer user_a; the consent box shows.
//   T8 control:               the stub starts as user_a, opted in; the page loads as user_a, consented: no calls at all.
//   T9 account id only (N33, ruling 24p): identify is called with exactly one argument, the account id (no email, no role).
// Not covered: sign-out (consent-sign-out.test.mjs).
//   node --test --test-concurrency=1 test/browser/account-switch-identity.test.mjs   (from frontend/; CHROME=<path> if needed;
//   offline: under `env -u TMPDIR unshare --user --map-current-user --net`)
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
const root = path.join(here, 'account-switch-identity');
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'account-switch-dist-'));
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
process.on('exit', () => console.error('account-switch-identity: /api paths requested: ' + [...apiSeen].join(' ')));

async function openPage({ size, query = '', start = {} }) {
    if (!fs.existsSync(CHROME)) throw new Error(`no Chrome at ${CHROME}: set CHROME`);
    const work = fs.mkdtempSync(path.join(os.tmpdir(), 'account-switch-chrome-'));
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
    // Set before any of the page's scripts run: the stub's starting distinct id and the signed-in user.
    const pre = (start.phId ? 'window.__phStartId=' + JSON.stringify(start.phId) + ';' : '')
        + (start.optedIn ? 'window.__phStartOptedIn=true;' : '')
        + (start.user ? 'window.__clerkStart=' + JSON.stringify(start.user) + ';' : '');
    if (pre) await send('Page.addScriptToEvaluateOnNewDocument', { source: pre });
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

const log = (s) => s.ev('(window.__ph||[]).slice()');
const consentBoxes = (s) => s.ev('document.querySelectorAll(\'[aria-labelledby="consent-title"]\').length');
const waitLog = async (s, pred, ms = 5000) => {
    let l;
    for (let k = 0; k < ms / 100; k++) { l = await log(s); if (pred(l)) return l; await s.sleep(100); }
    return l;
};

async function withPage(start, fn) {
    let s;
    try {
        s = await openPage({ size: DESKTOP, start });
        await fn(s);
        assert.deepEqual(s.errors, [], 'the page threw errors');
    } finally {
        if (s) await s.close();
    }
}

test('T1 switch, B consented: opt_out, reset, opt_in, identify:user_b, and the id is user_b', async () => {
    await withPage({}, async (s) => {
        const first = await waitLog(s, (l) => l.includes('identify:user_a'));
        assert.deepEqual(first, ['opt_in', 'identify:user_a'], 'control: A did not load as expected');
        await s.ev(`window.__switchTo('user_b', true)`);
        const l = await waitLog(s, (x) => x.includes('identify:user_b'));
        assert.deepEqual(l.slice(first.length), ['opt_out', 'reset', 'opt_in', 'identify:user_b']);
        assert.equal(await s.ev('window.__phId()'), 'user_b');
    });
});

test('T2 switch, B not consented: opt_out and reset, no identify, the consent box shows', async () => {
    await withPage({}, async (s) => {
        const first = await waitLog(s, (l) => l.includes('identify:user_a'));
        await s.ev(`window.__switchTo('user_b', false)`);
        const l = await waitLog(s, (x) => x.length >= first.length + 2);
        await s.sleep(500);
        const after = await log(s);
        assert.deepEqual(after.slice(first.length), ['opt_out', 'reset']);
        assert.equal(after.includes('identify:user_b'), false, 'B was identified without consent');
        assert.equal(await consentBoxes(s), 1, 'the consent box is not shown for B');
        assert.ok(l);
    });
});

test('T3 stored id on load: a stored user_a is reset before identify:user_b', async () => {
    await withPage({ phId: 'user_a', user: { id: 'user_b', consented: true } }, async (s) => {
        const l = await waitLog(s, (x) => x.includes('identify:user_b'));
        assert.ok(l.includes('reset'), 'no reset');
        assert.ok(l.indexOf('reset') < l.indexOf('identify:user_b'), 'the reset did not come before identify:user_b');
        // The reset comes before the opt-in: a reset clears the opt-in, so one after it would leave B opted out.
        assert.deepEqual(l, ['reset', 'opt_in', 'identify:user_b']);
        assert.equal(await s.ev('window.__phOptedIn()'), true, 'B consented but is left opted out');
        assert.equal(await s.ev('window.__phId()'), 'user_b');
    });
});

test('T6 load as B after A opted in: opt_out, reset, opt_in, identify:user_b', async () => {
    await withPage({ phId: 'user_a', optedIn: true, user: { id: 'user_b', consented: true } }, async (s) => {
        const l = await waitLog(s, (x) => x.some((c) => c.endsWith(':user_b')));
        await s.sleep(300);
        assert.deepEqual(await log(s), ['opt_out', 'reset', 'opt_in', 'identify:user_b']);
        assert.equal(await s.ev('window.__phOptedIn()'), true, 'B consented but is left opted out');
        assert.equal(await s.ev('window.__phId()'), 'user_b', "B's events would go out under A's id");
        assert.ok(l);
    });
});

test('T7 load as B (no consent) after A opted in: opt_out, reset, no identify, the consent box shows', async () => {
    await withPage({ phId: 'user_a', optedIn: true, user: { id: 'user_b', consented: false } }, async (s) => {
        const l = await waitLog(s, (x) => x.includes('reset'));
        await s.sleep(500);
        assert.deepEqual(await log(s), ['opt_out', 'reset']);
        assert.equal(await s.ev('window.__phOptedIn()'), false);
        assert.notEqual(await s.ev('window.__phId()'), 'user_a', "A's id is still in PostHog's storage");
        assert.equal(await consentBoxes(s), 1, 'the consent box is not shown for B');
        assert.ok(l);
    });
});

test('T8 control: reload as the same opted-in account is not reset or identified again', async () => {
    await withPage({ phId: 'user_a', optedIn: true, user: { id: 'user_a', consented: true } }, async (s) => {
        for (let k = 0; k < 10 && (await consentBoxes(s)) === 0 && (await log(s)).length === 0; k++) await s.sleep(100);
        await s.sleep(800);
        assert.deepEqual(await log(s), []);
        assert.equal(await s.ev('window.__phId()'), 'user_a');
        assert.equal(await consentBoxes(s), 0);
    });
});

test('T4 control: the same consented user re-rendering is not reset or identified again', async () => {
    await withPage({}, async (s) => {
        const first = await waitLog(s, (l) => l.includes('identify:user_a'));
        await s.ev(`window.__switchTo('user_a', true)`);
        await s.sleep(800);
        assert.deepEqual(await log(s), first);
    });
});

test('T5 anonymous id kept: a stored anon-0 is not reset before identify:user_a', async () => {
    await withPage({ phId: 'anon-0' }, async (s) => {
        const l = await waitLog(s, (x) => x.includes('identify:user_a'));
        await s.sleep(300);
        assert.deepEqual(await log(s), ['opt_in', 'identify:user_a']);
        assert.ok(l);
    });
});

test('T9 account id only: identify is called with exactly one argument', async () => {
    await withPage({}, async (s) => {
        await waitLog(s, (l) => l.includes('identify:user_a'));
        assert.deepEqual(await s.ev('window.__identifyArgs'), [1]);
    });
});
