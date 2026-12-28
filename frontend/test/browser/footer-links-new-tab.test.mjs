// What a visitor saw: the footer's "Powered by Edgy Solutions" and "Text via Baptist Standard Bearer" links
// replaced the whole site when tapped, so the answer and the evidence being read were lost.  They now open in a
// new tab and the site stays where it was.  Checked with a real click at the centre of each link, on the desktop
// right pane (footer 'full') and on the phone scan view (footer 'gallery').
//   npx vite build --outDir <dist> && DIST=<dist> unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/footer-links-new-tab.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait, SITE } from './harness.mjs';

const HREFS = ['https://www.edgy-solutions.com', 'https://standardbearer.org/'];
const api = () => ({ ...BOOKS, '/api/search': () => [200, cannedAnswer(3)] });

const pages = async (s) => (await s.send('Target.getTargets')).targetInfos.filter((t) => t.type === 'page');
const linkCentre = (s, href) => s.ev(`(()=>{for(const a of document.querySelectorAll('footer a')){
    if(a.getAttribute('href')!==${JSON.stringify(href)})continue;
    const r=a.getBoundingClientRect();if(r.width===0||r.height===0)continue;
    return {x:r.left+r.width/2,y:r.top+r.height/2,rel:(a.getAttribute('rel')||'').split(/\\s+/)};}return null})()`);

/** Click every external footer link; assert the site stays and a new tab opens each time.  Returns the click count. */
async function clickEach(s, where) {
    let clicks = 0;
    for (const href of HREFS) {
        const pos = await linkCentre(s, href);
        assert.ok(pos, `${where}: no visible footer link to ${href}`);
        // The new tab must not get a handle on this one (window.opener), and the other site must not learn which page sent it.
        for (const word of ['noopener', 'noreferrer'])
            assert.ok(pos.rel.includes(word), `${where}: the link to ${href} lacks rel="${word}" (has ${JSON.stringify(pos.rel)})`);
        const before = (await pages(s)).length;
        await s.press(pos);
        clicks++;
        await s.sleep(700);
        await s.send('Page.bringToFront'); // the new tab takes focus; a background tab does not answer a touch
        const here = await s.ev('location.href').catch(() => 'gone');
        assert.ok(here.startsWith(SITE), `${where}: clicking ${href} took the visitor off the site (now ${here})`);
        assert.ok(await s.ev('!!document.querySelector(".answer-pane-responsive")'), `${where}: the answer is gone after clicking ${href}`);
        assert.ok((await pages(s)).length > before, `${where}: clicking ${href} opened no new tab`);
    }
    return clicks;
}

test('desktop: footer links open a new tab and the answer stays', async () => {
    const s = await openSite({ size: DESKTOP, api: api() });
    try {
        await askAndWait(s, 'the multitudes');
        assert.equal(await clickEach(s, 'desktop'), HREFS.length, 'not every link was clicked, so the test proves nothing');
    } finally { await s.close(); }
});

test('phone: footer links on the scan view open a new tab and the answer stays', async () => {
    const s = await openSite({ size: PHONE, api: api() });
    try {
        await askAndWait(s, 'the multitudes');
        await s.press(await s.centreOf('button[title^="View Source"]'));
        const view = await s.centreOf('button', 'View Scan →');
        assert.ok(view, 'phone: no "View Scan" button after opening a citation');
        await s.press(view);
        await s.sleep(500);
        assert.equal(await clickEach(s, 'phone'), HREFS.length, 'not every link was clicked, so the test proves nothing');
    } finally { await s.close(); }
});
