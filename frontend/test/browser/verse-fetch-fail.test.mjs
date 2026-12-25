// What a visitor saw: an answer cites "Rom. i. 4".  Hovering the reference shows a tooltip with the verse text.
// When the site failed to fetch the verse (server error 500, rate limit 429, network down) the tooltip said
// "Verse text not found", the same words as for a verse that really does not exist, so the visitor was told the
// Bible verse does not exist.  They now see "Could not load this verse. Try again later." for a failed fetch;
// a genuine not-found (the backend's 404 {"detail":"Verse not found: ..."}) still says "Verse text not found".
//   npm run build && node --test --test-concurrency=1 test/browser/verse-fetch-fail.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

// The component asks /api/verse/<encodeURIComponent(reference)>; match any /api/verse/ path.
const withVerse = (reply) => new Proxy({ ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] }, {
    get: (t, k) => (typeof k === 'string' && k.startsWith('/api/verse/')) ? reply : t[k],
});

async function tooltipAfterHover(reply, kind) {
    const s = await openSite({ size: DESKTOP, api: withVerse(reply) });
    try {
        await askAndWait(s, 'the multitudes');
        // The reference is a span inside the evidence/answer text; find the dotted amber one reading "Rom. i. 4".
        const pos = await s.ev(`(()=>{for(const e of document.querySelectorAll('span.text-amber-700')){
            if(!/Rom\\. i\\. 4/.test(e.textContent))continue;e.scrollIntoView({block:'center'});
            const r=e.getBoundingClientRect();if(r.width&&r.height)return {x:r.left+r.width/2,y:r.top+r.height/2};}return null})()`);
        assert.ok(pos, 'no "Rom. i. 4" reference to hover on the page');
        await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: pos.x, y: pos.y });
        let text = null;
        for (let k = 0; k < 40 && (text === null || /Loading/.test(text)); k++) {
            await s.sleep(100);
            text = await s.ev(`(()=>{const t=document.querySelector('body > div.pointer-events-none');return t?t.textContent.trim():null})()`);
        }
        assert.ok(s.apiCalls.some((a) => a.path.startsWith('/api/verse/')), 'the page never asked for the verse');
        return text;
    } finally {
        await s.close();
    }
}

test('desktop: a verse that fails to load (500) does not tell the visitor the verse is missing', async () => {
    const text = await tooltipAfterHover(() => [500, { detail: 'Internal Server Error' }]);
    assert.ok(text, 'hovering the reference showed no tooltip');
    assert.doesNotMatch(text, /not found/i, `the visitor is told the verse does not exist when the fetch only failed: "${text}"`);
    assert.match(text, /could not load/i, `the tooltip does not say the verse could not be loaded: "${text}"`);
});

test('desktop: a verse the API says does not exist (404) still says it was not found', async () => {
    const text = await tooltipAfterHover(() => [404, { detail: 'Verse not found: Rom. i. 4' }]);
    assert.match(text ?? '', /not found/i, `a verse that really does not exist no longer says so: "${text}"`);
});

test('desktop: a verse that loads shows its text (control)', async () => {
    const text = await tooltipAfterHover(() => [200, { ref: 'ROMANS 1:4', text: 'Declared to be the Son of God with power.' }]);
    assert.match(text ?? '', /Declared to be the Son of God/, `the verse text is not shown: "${text}"`);
});

test('desktop: a verse that loaded keeps its text when a later background refetch fails', async () => {
    // react-query refetches on window focus; when that refetch fails it keeps the verse it already had.
    // The visitor must still see the verse, not "could not load" over text the page already holds.
    let reply = () => [200, { ref: 'ROMANS 1:4', text: 'Declared to be the Son of God with power.' }];
    const s = await openSite({ size: DESKTOP, api: withVerse((...a) => reply(...a)) });
    try {
        await askAndWait(s, 'the multitudes');
        const hover = async () => {
            const pos = await s.ev(`(()=>{for(const e of document.querySelectorAll('span.text-amber-700')){
                if(!/Rom\\. i\\. 4/.test(e.textContent))continue;e.scrollIntoView({block:'center'});
                const r=e.getBoundingClientRect();if(r.width&&r.height)return {x:r.left+r.width/2,y:r.top+r.height/2};}return null})()`);
            assert.ok(pos, 'no "Rom. i. 4" reference to hover on the page');
            await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: 2, y: 2 });
            await s.sleep(100);
            await s.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: pos.x, y: pos.y });
            let text = null;
            for (let k = 0; k < 40 && (text === null || /Loading/.test(text)); k++) {
                await s.sleep(100);
                text = await s.ev(`(()=>{const t=document.querySelector('body > div.pointer-events-none');return t?t.textContent.trim():null})()`);
            }
            return text;
        };
        const first = await hover();
        assert.match(first ?? '', /Declared to be the Son of God/, `the verse text is not shown at first: "${first}"`);
        const verseCalls = () => s.apiCalls.filter((a) => a.path.startsWith('/api/verse/')).length;
        const before = verseCalls();
        reply = () => [500, { detail: 'Internal Server Error' }];
        await s.ev(`window.dispatchEvent(new Event('visibilitychange'))`);   // what react-query hears when the tab regains focus
        for (let k = 0; k < 30 && verseCalls() === before; k++) await s.sleep(100);
        assert.ok(verseCalls() > before, 'the page did not refetch the verse on focus, so this test checks nothing');
        await s.sleep(300);
        const later = await hover();
        assert.match(later ?? '', /Declared to be the Son of God/,
            `after a failed background refetch the visitor no longer sees the verse the page already had: "${later}"`);
    } finally {
        await s.close();
    }
});
