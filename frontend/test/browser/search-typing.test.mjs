// What a visitor sees: once an answer is showing, the search box lags behind their typing, more so on a phone.
// The box's text is App state, so every keystroke runs the whole App again: the answer is re-split and its
// markdown re-parsed paragraph by paragraph, the evidence pane and the scan gallery are drawn again.  The test
// counts the components React runs for one keystroke (harness.mjs, window.__renders); a keystroke should run the
// search box, not the page.  The time each keystroke takes is printed with the CPU slowed four times, as a phone
// is, but only the count is asserted: a count does not depend on how busy the machine is.
//   npm run build && node --test --test-concurrency=1 test/browser/search-typing.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS, SEARCH_BOX, cannedAnswer, askAndWait } from './harness.mjs';

// Measured with an 8-paragraph answer showing, at both sizes: 344 components a keystroke on main 5c01dce (box text
// in App), 1 with the box holding its own text.  The bound is the midpoint of the two; it is about this answer and
// this page, not a budget for any page; a partial return of the fault (say 100 to 170 a key) would pass it.
const MAX_RENDERS_PER_KEY = 172;

const KEYS = 'about dogs';
const OBSERVE = `window.__keys=[];new PerformanceObserver(l=>{for(const e of l.getEntries())if(e.name==='keydown')window.__keys.push(e.duration)})
    .observe({type:'event',durationThreshold:16});`;

for (const size of [PHONE, DESKTOP]) {
    const where = size.mobile ? 'phone' : 'desktop';
    test(`${where}: a keystroke in the search box with an answer showing runs the search box, not the page`, async () => {
        const s = await openSite({ size, cpuThrottle: 4, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(8)] } });
        try {
            await askAndWait(s, 'dogs');
            await s.press(await s.centreOf(SEARCH_BOX));
            await s.sleep(300);
            await s.ev(OBSERVE);
            const before = await s.ev('window.__renders');
            for (const c of KEYS) { await s.type(c); await s.sleep(120); }
            await s.sleep(500);
            const perKey = (await s.ev('window.__renders') - before) / KEYS.length;
            const keys = (await s.ev('window.__keys')).sort((a, b) => a - b);
            console.log(`# ${where}: ${perKey} components run per keystroke; keydown-to-paint over 16 ms on ${keys.length} of ${KEYS.length} keys, median ${keys[keys.length >> 1] ?? 0} ms (CPU x4)`);
            assert.equal(await s.ev(`document.querySelector(${JSON.stringify(SEARCH_BOX)}).value`), KEYS, 'the box does not hold what was typed');
            // At least the box itself runs for each key: a count of 0 means the counter saw nothing, not a fast page.
            assert.ok(perKey >= 1, `${perKey} components run per keystroke: the render counter is not counting`);
            assert.ok(perKey <= MAX_RENDERS_PER_KEY, `${perKey} components run per keystroke (at most ${MAX_RENDERS_PER_KEY})`);
        } finally {
            await s.close();
        }
    });
}

// The box empties when a search starts, wherever it was started from: the box itself (Enter), or an example
// question while the box holds other text.  Moving the text out of App must not lose this.
test('the search box empties when a search starts from the box or from an example question', async () => {
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] } });
    const boxValue = () => s.ev(`document.querySelector(${JSON.stringify(SEARCH_BOX)}).value`);
    const asked = () => s.apiCalls.filter(c => c.path === '/api/search').map(c => JSON.parse(c.body).query);
    try {
        await s.press(await s.centreOf(SEARCH_BOX));
        await s.type('half a question');
        assert.equal(await boxValue(), 'half a question');
        const example = 'What does Gill say about baptism?';
        await s.press(await s.centreOf('button span.font-serif', example));
        for (let k = 0; k < 100 && !asked().length; k++) await s.sleep(100);
        assert.deepEqual(asked(), [example], 'the example question was not the one searched');
        assert.equal(await boxValue(), '', 'the box kept its text after an example question started a search');
        for (let k = 0; k < 100 && !(await s.ev('!!document.querySelector(".answer-pane-responsive")')); k++) await s.sleep(100);
        await askAndWait(s, 'dogs');
        assert.deepEqual(asked(), [example, 'dogs']);
        assert.equal(await boxValue(), '', 'the box kept its text after Enter started a search');
    } finally {
        await s.close();
    }
});

// Retry after a failed search asks the same question again and empties the box, as before the box held its text.
test('Retry after a failed search asks the same question again and empties the search box', async () => {
    let n = 0;
    const s = await openSite({ size: DESKTOP, api: { ...BOOKS, '/api/search': () => (++n === 1 ? [500, { error: 'down' }] : [200, cannedAnswer(2)]) } });
    const boxValue = () => s.ev(`document.querySelector(${JSON.stringify(SEARCH_BOX)}).value`);
    const asked = () => s.apiCalls.filter(c => c.path === '/api/search').map(c => JSON.parse(c.body).query);
    try {
        await s.press(await s.centreOf(SEARCH_BOX));
        await s.type('dogs');
        await s.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
        let retry = null;
        for (let k = 0; k < 100 && !retry; k++) { await s.sleep(100); retry = await s.centreOf('button', 'Retry'); }
        assert.ok(retry, 'no Retry button showed after the search failed');
        await s.press(await s.centreOf(SEARCH_BOX));
        await s.type('half');
        assert.equal(await boxValue(), 'half');
        await s.press(await s.centreOf('button', 'Retry'));
        for (let k = 0; k < 100 && asked().length < 2; k++) await s.sleep(100);
        assert.deepEqual(asked(), ['dogs', 'dogs'], 'Retry did not ask the same question again');
        assert.equal(await boxValue(), '', 'the box kept its text after Retry started a search');
    } finally {
        await s.close();
    }
});
