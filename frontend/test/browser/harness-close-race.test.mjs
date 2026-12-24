// What went wrong: search-typing.test.mjs's Retry test failed about one run in three with
// "Fetch.fulfillRequest: Session with given id not found". harness.mjs records an /api/search call before it
// sends the reply; the test saw the call, passed, and closed Chrome while that reply was still being sent; the
// failed send was an unhandled rejection, so the test failed though the site had done nothing wrong.
// This test makes that race happen every time: it holds the reply back, starts close(), then lets the reply go.
//   npm run build && node --test --test-concurrency=1 test/browser/harness-close-race.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { openSite, DESKTOP, BOOKS, SEARCH_BOX, cannedAnswer, dropWhileClosing } from './harness.mjs';

test('a handler failure is dropped only while the browser is closing', () => {
    const boom = new Error('handler failed');
    assert.throws(() => dropWhileClosing(() => false)(boom), /handler failed/, 'a failure before close() was swallowed');
    assert.doesNotThrow(() => dropWhileClosing(() => true)(boom), 'a failure during close() was raised');
});

test('a reply still held when the test closes the browser is dropped, not raised', async () => {
    let release = null;
    const held = new Promise((r) => { release = r; });
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': async () => { await held; return [200, cannedAnswer(2)]; } } });
    let closed = null;
    try {
        await s.press(await s.centreOf(SEARCH_BOX));
        await s.type('dogs');
        await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
        for (let k = 0; k < 100 && !s.apiCalls.some((c) => c.path === '/api/search'); k++) await s.sleep(100);
        assert.ok(s.apiCalls.some((c) => c.path === '/api/search'), 'the search was never asked, so the race was not set up');
        closed = s.close();
        release();
        await closed;
    } finally {
        if (!closed) { release(); await s.close(); }
    }
    // Give a rejection that escaped a turn to surface inside this test.
    await new Promise((r) => setTimeout(r, 200));
    assert.ok(s.afterClose.includes('Fetch.fulfillRequest'),
        `the held reply was not the command dropped after close; dropped: ${JSON.stringify(s.afterClose)}`);
});

test('an answer function that throws while the browser is open still fails its test', () => {
    const fixture = path.join(path.dirname(fileURLToPath(import.meta.url)), 'harness-close-race.fixture.mjs');
    // node --test runs this file with NODE_TEST_CONTEXT set; a child that inherits it reports to a parent runner
    // instead of exiting non-zero on a failure, so it is removed.
    const env = { ...process.env };
    delete env.NODE_TEST_CONTEXT;
    const r = spawnSync(process.execPath, ['--test', '--test-concurrency=1', fixture], { encoding: 'utf8', timeout: 90000, env });
    const out = (r.stdout || '') + (r.stderr || '');
    assert.notEqual(r.status, 0, 'the fixture passed: a handler failure before close() was swallowed');
    assert.match(out, /FIXTURE-HANDLER-FAILED/, `the fixture failed, but not on its own error:\n${out.slice(-1500)}`);
});
