// What a visitor typed must not reach a session replay (Chris, ruling 16b1a0111da5adfe).  This builds the REAL app
// (src/main.tsx, with the real posthog-js and posthog-js/react; only @clerk/clerk-react is replaced, by
// test/browser/replay-mask/clerk-stub.js: a signed-in user who has agreed to the terms, so PostHog is opted in).
// Headless Chrome (1366x900) opens the page with every request answered by the test (CDP Fetch):
//   http://site.test  the built app, /api/books and /api/search (a canned answer holding none of the typed words)
//   http://ph.test    PostHog: POST /flags/ (turns session recording on, endpoint /s/), GET /static/lazy-recorder.js
//                     (the recorder from node_modules/posthog-js/dist), and every POST to /s/ or /e/ is recorded
//                     (URL and bytes) and answered 200 {"status":1}.
// The visitor types the question "zebra quokka marmalade" with key events and presses Enter; the "You asked" line
// shows; "Write to us" opens; the message "xylophone nectarine" and the email "tester@quincemail.example" are typed
// (not sent).  The test then waits for the recorder to upload a full snapshot and later incremental events.
//   R0 the probe can see: a /s/ batch holds a full snapshot (rrweb type 2) and the decoded text holds "You asked".
//   R1 no decoded /s/ batch holds any of the typed words.
//   R2 no /e/ body holds any of the typed words (events are N19's: if one does, this is a todo with the finding).
// Run (from frontend/, offline; CHROME=<path> if needed):
//   env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/replay-mask.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import zlib from 'node:zlib';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { build } from 'vite';
import react from '@vitejs/plugin-react';

const here = path.dirname(fileURLToPath(import.meta.url));
const frontend = path.join(here, '..', '..');
const out = fs.mkdtempSync(path.join(os.tmpdir(), 'replay-mask-dist-'));
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'replay-mask-chrome-'));
// Removed when the process exits normally or on a throw.  A process killed by a signal skips exit hooks.
process.on('exit', () => { fs.rmSync(out, { recursive: true, force: true }); fs.rmSync(work, { recursive: true, force: true }); });

process.env.VITE_POSTHOG_KEY = 'phc_replaymasktest';
process.env.VITE_POSTHOG_HOST = 'http://ph.test';
process.env.VITE_CLERK_PUBLISHABLE_KEY = 'pk_test_replaymask';
await build({
    root: frontend, configFile: false, logLevel: 'error', plugins: [react()],
    resolve: { alias: { '@clerk/clerk-react': path.join(here, 'replay-mask', 'clerk-stub.js') } },
    build: { outDir: out, emptyOutDir: true, minify: false },
});

const SITE = 'http://site.test';
const PH = 'http://ph.test';
const CHROME = process.env.CHROME || '/usr/bin/google-chrome';
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
const RECORDER = path.join(frontend, 'node_modules', 'posthog-js', 'dist', 'lazy-recorder.js');
const QUESTION = 'zebra quokka marmalade', MESSAGE = 'xylophone nectarine', EMAIL = 'tester@quincemail.example';
const WORDS = ['zebra', 'quokka', 'marmalade', 'xylophone', 'nectarine', 'quincemail'];
const ANSWER = { answer: 'The commentary speaks briefly of this.', citations: [], evidence: [], verified: false, refused: false };
const TOKEN = 'phc_replaymasktest';
// What PostHog's config.js / config say: session recording on, endpoint /s/ (field names as posthog-js 1.311.0 reads them).
const REMOTE = { token: TOKEN, supportedCompression: ['gzip', 'gzip-js'], hasFeatureFlags: false, autocapture_opt_out: true,
    sessionRecording: { endpoint: '/s/', recorderVersion: 'v2' }, surveys: false, heatmaps: false, siteApps: [] };
const CORS = [{ name: 'Access-Control-Allow-Origin', value: SITE }, { name: 'Access-Control-Allow-Headers', value: '*' },
    { name: 'Access-Control-Allow-Methods', value: 'GET, POST, OPTIONS' }];

const captured = [];          // { path, url, raw: Buffer, seq }
const phSeen = new Set();     // every ph.test path, for the failure message
const pageErrors = [];
let seq = 0;

/** All the text a captured body holds, decoded as far as it goes: gzip, base64, url-encoding, and PostHog's own
 *  compressed events (an event with `cv`: its fields are gzip as latin-1 strings). */
function decode(raw) {
    const parts = [];
    const asText = (buf) => {
        let b = buf;
        if (b.length > 2 && b[0] === 0x1f && b[1] === 0x8b) { try { b = zlib.gunzipSync(b); } catch { /* keep */ } }
        return b.toString('utf8');
    };
    let text = asText(raw);
    parts.push(text);
    if (text.startsWith('data=')) {
        try { text = decodeURIComponent(text.slice(5)); } catch { /* keep */ }
        parts.push(text);
        try { const d = asText(Buffer.from(text, 'base64')); if (d.trim().startsWith('{') || d.trim().startsWith('[')) { text = d; parts.push(d); } } catch { /* keep */ }
    }
    const walk = (v) => {
        if (Array.isArray(v)) return v.forEach(walk);
        if (v && typeof v === 'object') {
            // (no object-level rule: a compressed event has `cv`, and its fields are the compressed strings, below)
            Object.values(v).forEach(walk);
        } else if (typeof v === 'string' && v.charCodeAt(0) === 0x1f && v.charCodeAt(1) === 0x8b) {
            try { const d = zlib.gunzipSync(Buffer.from(v, 'latin1')).toString('utf8'); parts.push(d); try { walk(JSON.parse(d)); } catch { /* not json */ } } catch { /* not gzip */ }
        } else if (typeof v === 'string' && (v.startsWith('{') || v.startsWith('[')) && v.length > 20) {
            try { walk(JSON.parse(v)); } catch { /* not json */ }
        }
    };
    try { walk(JSON.parse(text)); } catch { /* not json */ }
    return parts.join('\n');
}

/** The rrweb events of one /s/ batch (type numbers), including the ones inside compressed snapshots. */
function rrwebTypes(raw) {
    const types = [];
    const walk = (v) => {
        if (Array.isArray(v)) return v.forEach(walk);
        if (v && typeof v === 'object') {
            if (typeof v.type === 'number' && typeof v.timestamp === 'number') types.push(v.type);
            Object.values(v).forEach(walk);
        }
    };
    let text = decode(raw).split('\n')[0];
    try { walk(JSON.parse(text)); } catch { /* not json */ }
    return types;
}

if (!fs.existsSync(CHROME)) throw new Error(`no Chrome at ${CHROME}: set CHROME`);
const ch = spawn(CHROME, ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--disable-blink-features=AutomationControlled', '--user-data-dir=' + path.join(work, 'prof'), '--remote-debugging-pipe', 'about:blank'],
    { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });
let buf = '', id = 0;
const pend = new Map(), handlers = [];
let closing = false;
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
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let sid;
const send = async (method, params = {}) => {
    const r = await raw(method, params, sid);
    if (r.error) throw new Error(`${method}: ${r.error.message}`);
    return r.result;
};
const ev = async (x) => {
    const r = await send('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
};
const fulfill = (requestId, code, body, headers) => send('Fetch.fulfillRequest', {
    requestId, responseCode: code, body: Buffer.from(body).toString('base64'), responseHeaders: headers,
});

async function onPaused(m) {
    const { requestId, request } = m.params;
    try {
        const u = new URL(request.url);
        if (u.origin === PH) {
            phSeen.add(request.method + ' ' + u.pathname);
            if (request.method === 'OPTIONS') return void await fulfill(requestId, 200, '', CORS);
            const json = [...CORS, { name: 'Content-Type', value: 'application/json' }];
            if (u.pathname.startsWith('/static/') && u.pathname.endsWith('lazy-recorder.js'))
                return void await fulfill(requestId, 200, fs.readFileSync(RECORDER), [...CORS, { name: 'Content-Type', value: 'text/javascript' }]);
            if (u.pathname.startsWith('/array/') && u.pathname.endsWith('/config.js'))
                return void await fulfill(requestId, 200, `window._POSTHOG_REMOTE_CONFIG=window._POSTHOG_REMOTE_CONFIG||{};window._POSTHOG_REMOTE_CONFIG[${JSON.stringify(TOKEN)}]={config:${JSON.stringify(REMOTE)},siteApps:[]};`, [...CORS, { name: 'Content-Type', value: 'text/javascript' }]);
            if (u.pathname.startsWith('/array/'))
                return void await fulfill(requestId, 200, JSON.stringify(REMOTE), json);
            if (u.pathname.startsWith('/flags'))
                return void await fulfill(requestId, 200, JSON.stringify({
                    featureFlags: {}, featureFlagPayloads: {}, errorsWhileComputingFlags: false,
                    supportedCompression: ['gzip', 'gzip-js'], autocapture_opt_out: true,
                    sessionRecording: { endpoint: '/s/', consoleLogRecordingEnabled: false, recorderVersion: 'v2' },
                }), json);
            if (request.method === 'POST') {
                const bytes = Buffer.concat((request.postDataEntries || []).map((e) => Buffer.from(e.bytes || '', 'base64')));
                captured.push({ path: u.pathname, url: request.url, raw: bytes, seq: ++seq });
                return void await fulfill(requestId, 200, '{"status":1}', json);
            }
            return void await fulfill(requestId, 200, '{}', json);
        }
        if (u.origin !== SITE) phSeen.add('OTHER ' + request.method + ' ' + u.origin + u.pathname);
        if (u.origin !== SITE) return void await send('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' });
        if (u.pathname === '/api/books') return void await fulfill(requestId, 200, '{"books":["Matthew"]}', [{ name: 'Content-Type', value: 'application/json' }]);
        if (u.pathname === '/api/search') return void await fulfill(requestId, 200, JSON.stringify(ANSWER), [{ name: 'Content-Type', value: 'application/json' }]);
        if (u.pathname.startsWith('/api/')) return void await fulfill(requestId, 404, '{}', [{ name: 'Content-Type', value: 'application/json' }]);
        let file = path.join(out, decodeURIComponent(u.pathname));
        if (!file.startsWith(out) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(out, 'index.html');
        await fulfill(requestId, 200, fs.readFileSync(file), [{ name: 'Content-Type', value: TYPES[path.extname(file)] || 'application/octet-stream' }]);
    } catch (e) {
        if (!closing) pageErrors.push(`serving ${request.url}: ${e.message}`);
    }
}

async function typeText(text) {
    for (const c of text) {
        await send('Input.dispatchKeyEvent', { type: 'keyDown', key: c, text: c });
        await send('Input.dispatchKeyEvent', { type: 'keyUp', key: c });
        await sleep(20);
    }
}
async function click(x, y) {
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1 });
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1 });
    await sleep(300);
}
const centre = (sel, text) => ev(`(()=>{const e=[...document.querySelectorAll(${JSON.stringify(sel)})].find(e=>(${JSON.stringify(text)}===null||e.textContent.trim()===${JSON.stringify(text)})&&e.offsetParent!==null);
  if(!e)return null;e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
async function waitFor(pred, ms, what) {
    for (let k = 0; k < ms / 100; k++) { if (await pred()) return; await sleep(100); }
    throw new Error('timed out waiting for ' + what);
}

let scenarioError = null;
let afterTyping = 0;
try {
    sid = (await raw('Target.attachToTarget', { targetId: (await raw('Target.createTarget', { url: 'about:blank' })).result.targetId, flatten: true })).result.sessionId;
    handlers.push((m) => {
        if (m.sessionId !== sid) return;
        if (m.method === 'Runtime.exceptionThrown') pageErrors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
        if (m.method === 'Fetch.requestPaused') onPaused(m);
    });
    await send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
    // posthog-js drops every event from a bot: a user agent that says HeadlessChrome, or navigator.webdriver (switched off by the Chrome flag above).
    await send('Emulation.setUserAgentOverride', { userAgent: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36' });
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 1366, height: 900, deviceScaleFactor: 1, mobile: false });
    const loaded = new Promise((r) => handlers.push((m) => { if (m.sessionId === sid && m.method === 'Page.loadEventFired') r(); }));
    await send('Page.navigate', { url: SITE + '/' });
    await loaded;

    await waitFor(() => ev('!!document.querySelector("input[placeholder=\\"Ask a question...\\"]")'), 10000, 'the search box');
    const box = await centre('input[placeholder="Ask a question..."]', null);
    await click(box.x, box.y);
    await typeText(QUESTION);
    for (const type of ['rawKeyDown', 'keyUp'])
        await send('Input.dispatchKeyEvent', { type, key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13, ...(type === 'rawKeyDown' ? { text: '\r' } : {}) });
    await waitFor(() => ev('document.body.textContent.includes("You asked")'), 10000, 'the "You asked" line');

    const write = await centre('button', 'Write to us');
    if (!write) throw new Error('no visible "Write to us" button');
    await click(write.x, write.y);
    await waitFor(() => ev('!!document.querySelector("textarea")&&!!document.getElementById("report-reply-email")'), 5000, 'the Write to us form');
    const ta = await centre('textarea', null);
    await click(ta.x, ta.y);
    await typeText(MESSAGE);
    const em = await centre('#report-reply-email', null);
    await click(em.x, em.y);
    await typeText(EMAIL);
    const shown = await ev('document.querySelector("textarea").value+"|"+document.getElementById("report-reply-email").value');
    assert.equal(shown, `${MESSAGE}|${EMAIL}`, 'control: the typed text is in the form');
    afterTyping = seq;

    // Wait for the recorder: a full snapshot, then incremental events in a batch that came after the typing.
    const sBatches = () => captured.filter((c) => c.path.startsWith('/s'));
    await waitFor(() => {
        const all = sBatches().flatMap((c) => rrwebTypes(c.raw));
        const later = sBatches().filter((c) => c.seq > afterTyping).flatMap((c) => rrwebTypes(c.raw));
        return all.includes(2) && later.includes(3) && sBatches().some((c) => decode(c.raw).includes('You asked'));
    }, 20000, 'a full snapshot and incremental events after the typing');
    await sleep(5000);   // more flushes, so the last keystrokes are in
} catch (e) {
    scenarioError = e;
    try { console.error('replay-mask: page state: ' + await ev('JSON.stringify({ls:Object.keys(localStorage),ck:document.cookie.slice(0,300),ph_oo:Object.entries(localStorage).filter(([k])=>k.includes("ph")).map(([k,v])=>k+"="+v.slice(0,200))})')); } catch { /* page gone */ }
}
closing = true;
try { await raw('Browser.close'); } catch { /* already gone */ }
await new Promise((r) => { if (ch.exitCode !== null) r(); else { ch.once('exit', r); setTimeout(r, 3000); } });

const S = captured.filter((c) => c.path.startsWith('/s'));
const E = captured.filter((c) => !c.path.startsWith('/s'));
const decodedS = S.map((c) => decode(c.raw));
const found = (texts) => {
    const hits = new Map();
    texts.forEach((t, n) => { const low = t.toLowerCase(); for (const w of WORDS) { const k = low.indexOf(w); if (k >= 0 && !hits.has(w)) hits.set(w, `batch ${n}: ...${t.slice(Math.max(0, k - 40), k + 40).replace(/\s+/g, ' ')}...`); } });
    return hits;
};
const dump = (name, texts) => {
    const d = path.join(work, name); fs.mkdirSync(d, { recursive: true });
    texts.forEach((t, n) => fs.writeFileSync(path.join(d, `${n}.txt`), t));
    console.error(`replay-mask: decoded ${name} batches kept in ${d} until exit`);
};

test('R0 the probe can see: a /s/ batch holds a full snapshot and the unmasked text "You asked"', () => {
    if (scenarioError) console.error('replay-mask: ph.test paths seen: ' + [...phSeen].join(' ') + '; captured: ' + captured.map((c) => c.path).join(' '));
    assert.equal(scenarioError, null, 'the visitor script failed: ' + (scenarioError && scenarioError.stack));
    assert.deepEqual(pageErrors, [], 'the page threw errors');
    assert.ok(S.length >= 1, `no /s/ batch was captured (ph.test paths seen: ${[...phSeen].join(' ')})`);
    assert.ok(S.some((c) => rrwebTypes(c.raw).includes(2)), 'no /s/ batch holds a full snapshot (rrweb type 2)');
    assert.ok(decodedS.some((t) => t.includes('You asked')), 'no decoded /s/ text holds "You asked"');
});

test('R1 no typed word is in any session-replay batch (/s/)', () => {
    const hits = found(decodedS);
    if (hits.size) dump('s', decodedS);
    assert.equal(hits.size, 0, 'typed words in the replay: ' + [...hits].map(([w, c]) => `${w} (${c})`).join('; '));
});

const eHits = found(E.map((c) => decode(c.raw)));
if (eHits.size) {
    test.todo('R2 FINDING (events are N19, not fixed here): typed words in /e/ bodies: ' + [...eHits].map(([w, c]) => `${w} (${c})`).join('; '));
} else {
    test('R2 no typed word is in any /e/ event body', () => {
        assert.ok(E.length >= 1, 'control: no /e/ body was captured, so there is nothing to check');
        assert.equal(eHits.size, 0);
    });
}
