// Not a test of the site: harness-close-race.test.mjs runs this file in a child `node --test` and requires it to FAIL.
// FIXTURE_KIND picks the failure, made while the browser is open; the harness must let it reach the test, not drop it
// as it drops a reply that was still in flight when close() began.
//   own:     the /api/search answer function throws (the test's own error).
//   browser: the answer gives status 0, so the browser refuses the reply (a failed browser command before close()).
import { test } from 'node:test';
import { openSite, DESKTOP, BOOKS, SEARCH_BOX } from './harness.mjs';

const KIND = process.env.FIXTURE_KIND;
const ANSWERS = {
    own: () => { throw new Error('FIXTURE-HANDLER-FAILED'); },
    browser: () => [0, { detail: 'FIXTURE-BAD-STATUS' }],
};

test(`fixture: a failure before close (${KIND})`, async () => {
    if (!ANSWERS[KIND]) throw new Error(`FIXTURE_KIND must be one of ${Object.keys(ANSWERS).join(', ')}; got ${KIND}`);
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': ANSWERS[KIND] } });
    try {
        await s.press(await s.centreOf(SEARCH_BOX));
        await s.type('dogs');
        await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
        for (let k = 0; k < 100 && !s.apiCalls.some((c) => c.path === '/api/search'); k++) await s.sleep(100);
        await s.sleep(500);
    } finally {
        await s.close();
    }
});
