// What a visitor meets in the search box: the box has a name a screen reader reads (not only a placeholder that
// vanishes on typing); an Enter that confirms Japanese or Chinese characters being composed is not a search; a
// phone keyboard's action key says "search".  Out of scope: a real IME session (this dispatches the events an IME
// produces; it does not drive one).
//   npm run build && node --test --test-concurrency=1 test/browser/search-box.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, PHONE, DESKTOP, BOOKS, SEARCH_BOX, cannedAnswer } from './harness.mjs';

const open = (size) => openSite({ size, api: { ...BOOKS, '/api/search': () => [200, cannedAnswer(2)] } });
const searches = (s) => s.apiCalls.filter((c) => c.path === '/api/search');
const boxValue = (s) => s.ev(`document.querySelector(${JSON.stringify(SEARCH_BOX)}).value`);
const focusBox = async (s) => {
    const at = await s.centreOf(SEARCH_BOX);
    assert.ok(at, 'the search box was not found');
    await s.press(at);
};
const realEnter = async (s) => {
    for (const type of ['keyDown', 'keyUp']) {
        await s.send('Input.dispatchKeyEvent', { type, key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13 });
    }
};

for (const size of [PHONE, DESKTOP]) {
    const where = size.mobile ? 'phone' : 'desktop';

    test(`${where}: T1 the search box's accessible name is "Ask a question"`, async () => {
        const s = await open(size);
        try {
            const { root } = await s.send('DOM.getDocument', { depth: 0 });
            const { nodeId } = await s.send('DOM.querySelector', { nodeId: root.nodeId, selector: SEARCH_BOX });
            assert.ok(nodeId, 'the search box was not found');
            await s.send('Accessibility.enable');
            const { nodes } = await s.send('Accessibility.getPartialAXTree', { nodeId, fetchRelatives: false });
            const node = nodes.find((n) => n.role?.value === 'textbox');
            assert.ok(node, 'the search box has no textbox node in the accessibility tree');
            assert.equal(node.name?.value, 'Ask a question', 'the search box has the wrong accessible name');
        } finally {
            await s.sleep(500); // let the page's own requests finish: closing mid-request fails the harness's reply
            await s.close();
        }
    });

    test(`${where}: T2 an Enter that confirms composed characters is not a search; a real Enter is`, async () => {
        const s = await open(size);
        try {
            await focusBox(s);
            await s.send('Input.insertText', { text: 'abc' });
            assert.equal(await boxValue(s), 'abc', 'the box does not hold what was typed');
            // Chrome's KeyboardEvent constructor takes isComposing; keyCode it ignores, so it is defined by hand.
            await s.ev(`(()=>{const i=document.querySelector(${JSON.stringify(SEARCH_BOX)});
                i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true}));
                const e=new KeyboardEvent('keydown',{key:'Enter',bubbles:true});
                Object.defineProperty(e,'keyCode',{value:229});
                i.dispatchEvent(e);})()`);
            await s.sleep(500);
            assert.equal(searches(s).length, 0, 'a composing Enter sent a search');
            // A search empties the box at once (App counts it), while the request itself waits out the sign-in
            // wait: the box still holding "abc" is the sign that no search started, however long the request takes.
            assert.equal(await boxValue(s), 'abc', 'a composing Enter started a search (the box emptied)');
            await realEnter(s);
            for (let k = 0; k < 150 && searches(s).length < 1; k++) await s.sleep(100);
            await s.sleep(500);
            const got = searches(s);
            assert.equal(got.length, 1, `${got.length} searches after a real Enter (expected 1)`);
            assert.equal(JSON.parse(got[0].body).query, 'abc', 'the search was not for "abc"');
        } finally {
            await s.sleep(500); // let the page's own requests finish: closing mid-request fails the harness's reply
            await s.close();
        }
    });

    test(`${where}: T3 the keyboard's action key says search`, async () => {
        const s = await open(size);
        try {
            const hint = await s.ev(`document.querySelector(${JSON.stringify(SEARCH_BOX)})?.getAttribute('enterkeyhint') ?? null`);
            assert.equal(hint, 'search', 'the search box has the wrong enterkeyhint');
        } finally {
            await s.sleep(500); // let the page's own requests finish: closing mid-request fails the harness's reply
            await s.close();
        }
    });

    test(`${where}: T4 guard: an empty box searches nothing on Enter; the Search button searches "abc" once`, async () => {
        const s = await open(size);
        try {
            await focusBox(s);
            await realEnter(s);
            await s.sleep(800);
            assert.equal(searches(s).length, 0, 'Enter in an empty box sent a search');
            await s.send('Input.insertText', { text: 'abc' });
            const button = await s.centreOf('button', 'Search');
            assert.ok(button, 'the Search button was not found');
            await s.press(button);
            for (let k = 0; k < 150 && searches(s).length < 1; k++) await s.sleep(100);
            await s.sleep(500);
            const got = searches(s);
            assert.equal(got.length, 1, `${got.length} searches after the Search button (expected 1)`);
            assert.equal(JSON.parse(got[0].body).query, 'abc');
        } finally {
            await s.sleep(500); // let the page's own requests finish: closing mid-request fails the harness's reply
            await s.close();
        }
    });
}
