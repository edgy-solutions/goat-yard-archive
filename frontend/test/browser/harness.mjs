// Opens the BUILT site (frontend/dist) in headless Chrome over CDP, with no port and no network.
// Every request the page makes is intercepted: the site's own files come from dist, /api/books, /api/search
// and /api/feedback get the answers the test supplies, and anything else (fonts, sign-in, analytics) is refused
// and recorded.  Nothing leaves the machine; nothing listens on a port.
//
//   npm run build   (once; the tests read frontend/dist, or DIST=<folder>)
//   node --test --test-concurrency=1 test/browser/*.test.mjs   (from frontend/; CHROME=<path> if Chrome is elsewhere)
//
// A missing build or a missing Chrome fails the test; it is never a skip.
//
// Optional `scans` (openSite option): maps a /scans/... path to [status, bytes, contentType], e.g.
// { '/scans/vol7_page41_image7.png': [200, pngBytes, 'image/png'] }.  A /scans/ path not listed gets 404.
// A value may also be a function returning a Promise of that triple; it is awaited before the response is fulfilled,
// so a test can hold a scan back and release it.
// Without `scans` nothing changes (a /scans/ request falls through to the site's own files, as before).
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const SITE = 'http://site.test';
const here = path.dirname(fileURLToPath(import.meta.url));
const DIST = process.env.DIST || path.resolve(here, '../../dist');
const CHROME = process.env.CHROME || '/usr/bin/google-chrome';
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.svg': 'image/svg+xml', '.json': 'application/json' };
// A publishable key of the right shape that names a host that is never reached (its script is refused below),
// so the sign-in provider renders the page signed out instead of throwing.
const FAKE_KEY = 'pk_test_' + Buffer.from('clerk.site.test$').toString('base64');

export const PHONE = { width: 390, height: 844, mobile: true };
export const DESKTOP = { width: 1366, height: 900, mobile: false };

const b64 = (s) => Buffer.from(s).toString('base64');

/** The catch for an event handler's promise. Only a command to the browser that failed while the browser is closing
 *  is dropped (send() marks its own errors `fromBrowser`). Any other failure is thrown again, so the test still fails
 *  on it: one before close(), and one of the test's own (an answer function that throws) even during close(). */
export const dropWhileClosing = (isClosing) => (e) => { if (!(isClosing() && e && e.fromBrowser === true)) throw e; };

/** Open the site. `api` maps a path ('/api/search') to a function (bodyText) => [status, jsonValue]. */
export async function openSite({ size = DESKTOP, api = {}, scans = null, cpuThrottle = 1, query = '' } = {}) {
    if (!fs.existsSync(path.join(DIST, 'index.html'))) throw new Error(`no build at ${DIST}: run npm run build first`);
    if (!fs.existsSync(CHROME)) throw new Error(`no Chrome at ${CHROME}: set CHROME`);
    const work = fs.mkdtempSync(path.join(os.tmpdir(), 'site-browser-'));
    const ch = spawn(CHROME, ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
        '--disable-background-networking', '--disable-component-update', '--disable-sync', '--disable-domain-reliability',
        '--user-data-dir=' + path.join(work, 'prof'), '--remote-debugging-pipe', 'about:blank'],
        { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });
    let buf = '', id = 0;
    const pend = new Map(), handlers = [];
    const refused = [], errors = [], apiCalls = [];
    // Set when close() begins. A request the page made can still be waiting for its reply then (the test has
    // seen what it needed and closes): that reply is dropped and its command recorded in `afterClose`, instead
    // of being sent to a browser that is going away and failing the test as an unhandled rejection.
    let closing = false;
    const afterClose = [];
    ch.stdio[4].on('data', (d) => {
        buf += d; let i;
        while ((i = buf.indexOf('\0')) >= 0) {
            const m = JSON.parse(buf.slice(0, i)); buf = buf.slice(i + 1);
            if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); }
            else handlers.forEach((h) => { Promise.resolve(h(m)).catch(dropWhileClosing(() => closing)); });
        }
    });
    const raw = (method, params = {}, sessionId) => new Promise((r) => {
        if (closing && method !== 'Browser.close') { afterClose.push(method); r({ error: { message: 'browser is closing' } }); return; }
        pend.set(++id, r);
        ch.stdio[3].write(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }) + '\0');
    });
    const tgt = (await raw('Target.createTarget', { url: 'about:blank' })).result.targetId;
    const sid = (await raw('Target.attachToTarget', { targetId: tgt, flatten: true })).result.sessionId;
    const send = async (method, params = {}) => {
        const r = await raw(method, params, sid);
        if (r.error) throw Object.assign(new Error(`${method}: ${r.error.message}`), { fromBrowser: true });
        return r.result;
    };

    handlers.push(async (m) => {
        if (m.sessionId !== sid) return;
        if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
        if (m.method !== 'Fetch.requestPaused') return;
        const { requestId, request } = m.params;
        const u = new URL(request.url);
        if (u.origin !== SITE) { refused.push(u.origin); return send('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' }); }
        const reply = (status, body, type) => send('Fetch.fulfillRequest', {
            requestId, responseCode: status, body: b64(body),
            responseHeaders: [{ name: 'Content-Type', value: type }, { name: 'Cache-Control', value: 'no-store' }],
        });
        if (u.pathname.startsWith('/api/')) {
            const fn = api[u.pathname];
            apiCalls.push({ path: u.pathname, method: request.method, body: request.postData ?? null });
            if (!fn) return reply(404, '{"detail":"Not Found"}', 'application/json');
            const [status, value] = await fn(request.postData ?? '');
            return reply(status, JSON.stringify(value), 'application/json');
        }
        if (scans && u.pathname.startsWith('/scans/')) {
            const hit = scans[u.pathname];
            if (!hit) return reply(404, 'Not Found', 'text/plain');
            const triple = typeof hit === 'function' ? await hit() : hit;
            return send('Fetch.fulfillRequest', { requestId, responseCode: triple[0], body: Buffer.from(triple[1]).toString('base64'),
                responseHeaders: [{ name: 'Content-Type', value: triple[2] }, { name: 'Cache-Control', value: 'no-store' }] });
        }
        let file = path.join(DIST, decodeURIComponent(u.pathname));
        if (!file.startsWith(DIST) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(DIST, 'index.html');
        let body = fs.readFileSync(file);
        if (file.endsWith('index.html')) {
            body = Buffer.from(body.toString('utf8').replace('<script id="runtime-config"></script>',
                `<script id="runtime-config">window.__RUNTIME_CONFIG__=${JSON.stringify({ VITE_CLERK_PUBLISHABLE_KEY: FAKE_KEY })}</script>`));
        }
        return send('Fetch.fulfillRequest', {
            requestId, responseCode: 200, body: body.toString('base64'),
            responseHeaders: [{ name: 'Content-Type', value: TYPES[path.extname(file)] || 'application/octet-stream' }],
        });
    });

    await send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
    await send('Page.enable');
    await send('Runtime.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: size.width, height: size.height, deviceScaleFactor: 1, mobile: size.mobile });
    if (size.mobile) await send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 });
    if (cpuThrottle > 1) await send('Emulation.setCPUThrottlingRate', { rate: cpuThrottle });

    // Counts the components React runs, through the hook React DevTools uses (the production build calls it too).
    // A component counts once per commit in which its function ran: it has React's PerformedWork flag (1) and is
    // not the very fiber object that stood in the tree after the last commit (a subtree React skipped keeps the
    // old objects, with old flags).  window.__renders is the running total.
    await send('Page.addScriptToEvaluateOnNewDocument', { source: `(()=>{let prev=new WeakSet();window.__renders=0;window.__commits=0;
        window.__REACT_DEVTOOLS_GLOBAL_HOOK__={isDisabled:false,supportsFiber:true,renderers:new Map(),
          inject(r){this.renderers.set(1,r);return 1},checkDCE(){},onScheduleFiberRoot(){},onCommitFiberUnmount(){},onPostCommitFiberRoot(){},
          onCommitFiberRoot(id,root){window.__commits++;const now=new WeakSet();let n=0;const st=[root.current];
            while(st.length){const f=st.pop();now.add(f);if((f.tag===0||f.tag===1||f.tag===11||f.tag===15)&&(f.flags&1)&&!prev.has(f))n++;
              if(f.sibling)st.push(f.sibling);if(f.child)st.push(f.child);}
            prev=now;window.__renders+=n;}};})()` });

    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const ev = async (x) => {
        const r = await send('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true });
        if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
        return r.result.value;
    };
    const loaded = new Promise((r) => handlers.push((m) => { if (m.sessionId === sid && m.method === 'Page.loadEventFired') r(); }));
    await send('Page.navigate', { url: SITE + '/' + query });
    await loaded;
    // The page has drawn when the search box is there.
    for (let k = 0; k < 100 && !(await ev('!!document.querySelector("input[placeholder=\'Ask a question...\']")')); k++) await sleep(50);

    /** Centre of the first element matching `sel` whose text is `text` (visible ones only), or null. */
    const centreOf = (sel, text) => ev(`(()=>{for(const e of document.querySelectorAll(${JSON.stringify(sel)})){
        if(${JSON.stringify(text ?? null)}!==null&&e.textContent.trim()!==${JSON.stringify(text ?? '')})continue;
        const r=e.getBoundingClientRect();if(r.width===0||r.height===0)continue;
        return {x:r.left+r.width/2,y:r.top+r.height/2,w:r.width,h:r.height};}return null;})()`);
    /** A real press at (x, y): a touch on a phone, a mouse click on a desktop. */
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
    /** Type into the focused element one key at a time, as a person does. */
    const type = async (text) => {
        for (const c of text) await send('Input.dispatchKeyEvent', { type: 'keyDown', text: c, key: c, unmodifiedText: c });
    };
    const close = async () => {
        closing = true;
        try { await raw('Browser.close'); } catch { /* already gone */ }
        await new Promise((r) => { if (ch.exitCode !== null) r(); else { ch.once('exit', r); setTimeout(r, 3000); } });
        fs.rmSync(work, { recursive: true, force: true });
    };
    return { send, ev, sleep, centreOf, press, type, close, refused, errors, apiCalls, afterClose };
}

/** A search answer with `paras` paragraphs, each citing one sentence of one evidence passage. */
export function cannedAnswer(paras = 6) {
    const sid = (k) => `MATTHEW_5_1_S${String(k + 1).padStart(2, '0')}`;
    const sentences = Array.from({ length: 40 }, (_, k) => ({
        sentence_id: sid(k),
        text: `Sentence ${k + 1} of the passage, in which the expositor opens the words of the text at some length, and shows how they agree with Rom. i. 4 and with the rest of scripture.`,
    }));
    return {
        answer: Array.from({ length: paras }, (_, k) =>
            `Paragraph ${k + 1}: Gill writes that *the multitudes* followed him [${sid(k)}], and he went up into a mountain.`).join('\n'),
        citations: sentences.slice(0, paras).map((s) => s.sentence_id),
        evidence: [{
            chunk_id: 'chunk-1', content: sentences.map((s) => s.text).join(' '), verse_ref: 'Matthew 5:1',
            citation: 'Matthew 5:1', vol: 7, page: 40, scan: null, score: 1, footnotes: [], sentence_data: sentences,
        }],
        verified: true, refused: false, trace_id: 'trace-test',
    };
}

export const BOOKS = { '/api/books': () => [200, { books: ['Matthew'] }] };
export const SEARCH_BOX = "input[placeholder='Ask a question...']";

/** Ask a question as a visitor does (tap the box, type, Enter) and wait for the answer to show.  The sign-in
 *  script is refused, so the search waits out the four-second sign-in wait first. */
export async function askAndWait(s, question) {
    await s.press(await s.centreOf(SEARCH_BOX));
    await s.type(question);
    await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
    for (let k = 0; k < 200 && !(await s.ev('!!document.querySelector(".answer-pane-responsive")')); k++) await s.sleep(100);
    if (!(await s.ev('!!document.querySelector(".answer-pane-responsive")'))) throw new Error('no answer showed within 20 s');
    await s.sleep(600);
}
