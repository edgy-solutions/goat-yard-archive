// Not a test of the site: harness-close-race.test.mjs runs this file in a child `node --test` and requires it to FAIL.
// The /api/search answer throws while the browser is open; the harness must let that failure reach the test,
// not drop it as it drops a reply that was still in flight when close() began.
import { test } from 'node:test';
import { openSite, DESKTOP, BOOKS, SEARCH_BOX } from './harness.mjs';

test('fixture: an answer function that throws before close', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => { throw new Error('FIXTURE-HANDLER-FAILED'); } } });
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
