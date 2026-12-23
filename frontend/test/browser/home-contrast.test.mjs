// What a visitor saw: on the first screen, before any question, the heading "The Library is Open", the line under it
// and the three example question cards were drawn at 60% opacity: pale grey on cream, about 3.1:1 for the heading and
// 3.2:1 for the questions the visitor is meant to press, where WCAG AA asks 4.5:1.
// The test opens the site, and for the heading, the subtitle and each question reads back the colour a viewer sees by
// compositing every layer from the page root down (opacity applies to a layer as a group, not to each alpha), once with
// the text and once without it (the backdrop).  It asserts the heading and questions reach 4.5:1, that the seen ratio
// equals the ratio of the element's own colour on its nearest painted background (so a fade on the element or any
// ancestor is caught without naming a class), and that the heading ratio matches a constant computed here from
// #5D4037 on #F9F7F1.  A background image, filter, backdrop filter or blend mode in the chain fails the test as
// not computable, rather than being ignored.
// The subtitle's own colour (#8D6E63, 4.31:1) is below 4.5 even unfaded; that is out of scope and only the no-fading
// check applies to it.
//   npx --no-install vite build --outDir <dist> && DIST=<dist> env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/home-contrast.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS } from './harness.mjs';

const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
const lum = ([r, g, b]) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
// Control, independent of the page's computing.
const EXPECTED_HEADING = contrast(hex('#5D4037'), hex('#F9F7F1'));

const MEASURE = `(()=>{
    const parse = (s) => {
        const m = s.match(/^rgba?\\(([^)]+)\\)$/);
        if (!m) throw new Error('colour not rgb(): ' + s);
        const p = m[1].split(/[ ,\\/]+/).filter(Boolean).map(parseFloat);
        return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
    };
    const over = (below, [r, g, b, a]) => [0, 1, 2].map((k) => a * [r, g, b][k] + (1 - a) * below[k]);
    const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
    const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
    const measure = (el) => {
        const chain = [];
        for (let e = el; e; e = e.parentElement) chain.unshift(e);
        const css = chain.map((e) => getComputedStyle(e));
        // Layers this compositing does not model: refuse rather than guess (a filter: opacity() fade would pass otherwise).
        for (let i = 0; i < css.length; i++) {
            const c = css[i], odd = [['background-image', c.backgroundImage, 'none'], ['filter', c.filter, 'none'],
                ['backdrop-filter', c.backdropFilter || 'none', 'none'], ['mix-blend-mode', c.mixBlendMode, 'normal']].find(([, v, ok]) => v !== ok);
            if (odd) return { bgImage: chain[i].tagName + ' ' + odd[0] + ': ' + odd[1] };
        }
        const last = chain.length - 1;
        const render = (i, below, text, fade) => {
            const cs = css[i];
            let c = over(below, parse(cs.backgroundColor));
            c = i === last ? (text ? over(c, parse(cs.color)) : c) : render(i + 1, c, text, fade);
            const o = fade ? parseFloat(cs.opacity) : 1;
            return c.map((v, k) => o * v + (1 - o) * below[k]);
        };
        const white = [255, 255, 255];
        const seenText = render(0, white, true, true), seenBg = render(0, white, false, true);
        const declText = render(0, white, true, false), declBg = render(0, white, false, false);
        return { seen: ratio(seenText, seenBg), declared: ratio(declText, declBg) };
    };
    const wrap = [...document.querySelectorAll('.content-wrapper-responsive')];
    const heads = wrap.flatMap((w) => [...w.querySelectorAll('h2')]).filter((h) => h.textContent.includes('The Library is Open'));
    const subs = heads.flatMap((h) => [h.nextElementSibling]).filter((p) => p && p.tagName === 'P' && p.textContent.includes('Ask Dr. Gill a question'));
    const buttons = wrap.flatMap((w) => [...w.querySelectorAll('button')]).filter((b) => b.textContent.includes('What does Gill say about'));
    const qs = buttons.flatMap((b) => [...b.querySelectorAll('span.font-serif')]);
    return JSON.stringify({
        counts: { heading: heads.length, subtitle: subs.length, buttons: buttons.length, questions: qs.length },
        heading: heads.map(measure), subtitle: subs.map(measure), questions: qs.map(measure),
    });
})()`;

const find = async (s) => {
    for (let k = 0; k < 50; k++) {
        const found = await s.ev(`!![...document.querySelectorAll('h2')].some((h) => h.textContent.includes('The Library is Open'))`);
        if (found) return;
        await s.sleep(100);
    }
    assert.fail('the heading "The Library is Open" never appeared');
};

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    test(`${name} (${size.width} px): the first-screen heading and example questions are not faded`, async () => {
        const s = await openSite({ size, api: BOOKS });
        try {
            await find(s);
            const raw = await s.ev(MEASURE);
            const m = typeof raw === 'string' ? JSON.parse(raw) : raw;
            assert.deepEqual(m.counts, { heading: 1, subtitle: 1, buttons: 3, questions: 3 }, `probe found the wrong elements: ${JSON.stringify(m.counts)}`);
            const all = [['heading', m.heading[0]], ['subtitle', m.subtitle[0]], ...m.questions.map((q, i) => [`question ${i + 1}`, q])];
            for (const [what, r] of all) assert.ok(!r.bgImage, `a background image, filter or blend mode in the chain; contrast not computable (${what}: ${r.bgImage})`);
            const f = (x) => x.toFixed(2);
            const ctx = (what, r) => `${what} at ${size.width} px: seen ${f(r.seen)}:1, declared ${f(r.declared)}:1`;
            assert.ok(m.heading[0].seen >= 4.5, `${ctx('heading', m.heading[0])}, needs 4.5:1`);
            m.questions.forEach((q, i) => assert.ok(q.seen >= 4.5, `${ctx(`question ${i + 1}`, q)}, needs 4.5:1`));
            for (const [what, r] of all) assert.ok(Math.abs(r.seen - r.declared) <= 0.05, `${what} is faded (by itself or an ancestor): ${ctx(what, r)}`);
            assert.ok(Math.abs(m.heading[0].seen - EXPECTED_HEADING) <= 0.05,
                `control failed: the page's heading ratio ${f(m.heading[0].seen)} is not the ${f(EXPECTED_HEADING)} computed from #5D4037 on #F9F7F1; the page background or heading colour changed (or the probe is wrong)`);
        } finally { await s.sleep(300); await s.close(); }
    });
}
