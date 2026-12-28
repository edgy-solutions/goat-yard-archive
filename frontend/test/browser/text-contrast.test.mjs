// What a visitor saw: small secondary text (the header's About and Who We Are, the line under the home heading, "You asked",
// Helpful / Report Issue, the footer's Privacy / Terms / Write to us, Close buttons, the example-card labels, the search
// and report-form placeholders and the Privacy, Terms, About and Who We Are pages) was pale grey-brown on cream, #8D6E63
// (4.31:1 on #F9F7F1) or #A1887F (3.09:1), below the 4.5:1 that WCAG AA asks for small text.  They are now #81645A and #866C63.  The dark gallery footer's #8D6E63
// (4.09:1 on #15100D) is now #98796E (4.76:1 on the footer's #15100D, 4.60:1 on the #1A1410 pane above it): the same hue made LIGHTER, since a darker brown is worse on a dark background.
// The test opens the site at desktop and phone width, reaches eight states (home, an answer shown, About, Who We Are, Privacy,
// Terms, the "Write to us" form, the report form) and, for every visible element with its own text (or an input with a
// placeholder) whose computed colour is one of the old or new colours, or within 12 in every RGB channel of one of them,
// computes the WCAG ratio of the colour the visitor sees (the element's colour with its own alpha and every ancestor's
// opacity applied) against its background (the ancestors' background colours, each faded by the opacity above it).
// Compositing starts at the nearest ancestor whose background is opaque; an opacity below 1 on that ancestor or under it
// makes the element "not computable".  This branch sits on #78 (no home fade); on main the home text is faded to 60%.  A background image, filter, backdrop filter other than a plain
// blur(), or blend mode in the chain below that makes the element "not computable" and fails the test (a plain blur of a
// uniform cream backdrop does not change the colour behind the text; such elements are counted and reported).  It asserts:
// the old colours are on no text element at all; at least one new-colour element is found in every state and 25 over all states;
// every one reaches 4.5:1; no element has a colour near ours that is not exactly ours; and a control computed here from hex
// (#81645A on #F9F7F1 = 5.02) matches.  RULES: (a) EVERY element in the colour family (the four colours, or within 12 per channel)
// must reach 4.5:1 against its own composited background, the dark-footer uses included; (b) the old colours appear 0 times.
// No named exclusion from (a).  The scan-view label (App.tsx ~1002) had text-[#8D6E63] beside text-white/90; the white class
// comes later in the built CSS and was the one shown, so the dead brown class is removed (no visible change there).
// Exclusions, by identity: disabled controls only (WCAG exempts them).  Overlay states measure only what is inside the overlay box.
//   npx --no-install vite build --outDir <dist> && DIST=<dist> env -u TMPDIR unshare --user --map-current-user --net node --test --test-concurrency=1 test/browser/text-contrast.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { openSite, DESKTOP, PHONE, BOOKS, cannedAnswer, askAndWait } from './harness.mjs';

const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
const lum = ([r, g, b]) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
// Control, independent of the page's computing.
const EXPECTED = contrast(hex('#81645A'), hex('#F9F7F1'));

const OLD = [[141, 110, 99], [161, 136, 127]];
const NEW = [[129, 100, 90], [134, 108, 99], [152, 121, 110]];   // #81645A, #866C63, #98796E (dark footer)

// EXCLUSIONS (by exact identity, nothing else): disabled controls (el.disabled, or inside a [disabled] element): WCAG exempts
// inactive components.
// PHONE: Privacy, Terms and Write to us are not tested at phone width: a tap on the phone footer does nothing in this tree
// (#42, footer taps on a phone); they are measured at desktop.
const MEASURE = (restrict) => `(()=>{
    const OLD = ${JSON.stringify(OLD)}, NEW = ${JSON.stringify(NEW)};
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
    const same = (c, o) => c[0] === o[0] && c[1] === o[1] && c[2] === o[2];
    const near = (c, o) => Math.abs(c[0] - o[0]) <= 12 && Math.abs(c[1] - o[1]) <= 12 && Math.abs(c[2] - o[2]) <= 12;
    let blurOnly = 0;
    const bgOf = (el, textColour) => {
        const chain = [];
        for (let e = el; e; e = e.parentElement) chain.unshift(e);
        const css = chain.map((e) => getComputedStyle(e));
        // start at the nearest ancestor whose background is opaque: layers above it are covered
        let start = 0;
        for (let i = chain.length - 1; i >= 0; i--) { const b = parse(css[i].backgroundColor); if (b[3] === 1 && css[i].backgroundImage === 'none') { start = i; break; } }
        for (let i = start; i < css.length; i++) {
            const c = css[i], bf = c.backdropFilter || 'none';
            if (/^blur\\([^)]*\\)$/.test(bf)) blurOnly++;
            const odd = [['background-image', c.backgroundImage, 'none'], ['filter', c.filter, 'none'],
                ['backdrop-filter', /^blur\\([^)]*\\)$/.test(bf) ? 'none' : bf, 'none'], ['mix-blend-mode', c.mixBlendMode, 'normal']].find(([, v, ok]) => v !== ok);
            if (odd) return { notComputable: chain[i].tagName + ' ' + odd[0] + ': ' + odd[1] };
        }
        for (let i = 0; i <= start; i++) if (parseFloat(css[i].opacity) < 1) return { notComputable: chain[i].tagName + ' opacity ' + css[i].opacity + ' at or under the opaque background' };
        let bg = [255, 255, 255], fade = 1;
        for (let i = start; i < css.length; i++) {
            if (i > start) fade *= parseFloat(css[i].opacity);
            const b = parse(css[i].backgroundColor);
            bg = over(bg, [b[0], b[1], b[2], b[3] * fade]);
        }
        const seen = over(bg, [textColour[0], textColour[1], textColour[2], textColour[3] * fade]);
        return { ratio: ratio(seen, bg), bg: bg.map(Math.round).join(","), bgLum: lum(bg), fade, seen: seen.map(Math.round).join(",") };
    };
    const excluded = (el) => (el.disabled || el.closest("[disabled]")) ? "disabled" : null;
    const root = ${restrict ? `document.querySelector(${JSON.stringify(restrict)})` : 'document.body'};
    if (!root) return JSON.stringify({ error: 'no root' });
    const out = { found: [], excluded: [], notComputable: [], unknownNear: [] };
    for (const el of [root, ...root.querySelectorAll('*')]) {
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        const cs = getComputedStyle(el);
        if (cs.visibility === 'hidden' || cs.display === 'none') continue;
        const cols = [];
        const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim() !== '');
        if (own) cols.push(['text', parse(cs.color), (el.textContent || '').trim()]);
        if ((el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') && el.placeholder && el.value === '') cols.push(['placeholder', parse(getComputedStyle(el, '::placeholder').color), el.placeholder]);
        for (const [kind, c, text] of cols) {
            const isOld = OLD.some((o) => same(c, o)), isNew = NEW.some((o) => same(c, o));
            const isNear = [...OLD, ...NEW].some((o) => near(c, o));
            if (!isOld && !isNew && !isNear) continue;
            const rec = { kind, text: text.slice(0, 40), colour: c.slice(0, 3).join(","), tag: el.tagName, inFooter: !!el.closest("footer") };
            const ex = excluded(el);
            if (ex) { out.excluded.push({ ...rec, why: ex }); continue; }
            if (!isOld && !isNew) out.unknownNear.push(rec);
            const m = bgOf(el, c);
            if (m.notComputable) { out.notComputable.push({ ...rec, why: m.notComputable }); continue; }
            out.found.push({ ...rec, old: isOld, ratio: m.ratio, bg: m.bg, bgLum: m.bgLum, fade: m.fade, seen: m.seen });
        }
    }
    out.blurOnly = blurOnly;
    return JSON.stringify(out);
})()`;

const api = { ...BOOKS, '/api/search': () => [200, cannedAnswer(2)], '/api/feedback': () => [202, { status: 'received' }] };
const OVERLAY = '.fixed.inset-0';
const waitFor = async (s, sel) => {
    for (let k = 0; k < 50 && !(await s.ev(`!!document.querySelector(${JSON.stringify(sel)})`)); k++) await s.sleep(100);
    assert.ok(await s.ev(`!!document.querySelector(${JSON.stringify(sel)})`), `${sel} never appeared`);
    await s.sleep(400);
};
const STATES = [
    ['home', async () => null],
    ['answer', async (s) => { await askAndWait(s, 'dogs'); return null; }],
    ['About', async (s) => { await s.press(await s.centreOf('nav button', 'About')); await waitFor(s, OVERLAY); return OVERLAY; }],
    ['Who We Are', async (s) => { await s.press(await s.centreOf('nav button', 'Who We Are')); await waitFor(s, OVERLAY); return OVERLAY; }],
    ['Privacy', async (s) => { await s.press(await s.centreOf('footer button', 'Privacy')); await waitFor(s, OVERLAY); return OVERLAY; }],
    ['Terms', async (s) => { await s.press(await s.centreOf('footer button', 'Terms')); await waitFor(s, OVERLAY); return OVERLAY; }],
    ['Write to us form', async (s) => { await s.press(await s.centreOf('footer button', 'Write to us')); await waitFor(s, OVERLAY); return OVERLAY; }],
    ['report form', async (s) => {
        await askAndWait(s, 'dogs');
        await s.ev(`document.querySelector('button[title="Report an issue with this answer"]').scrollIntoView({block:'center'})`);
        await s.press(await s.centreOf('button[title="Report an issue with this answer"]'));
        await waitFor(s, OVERLAY); return OVERLAY;
    }],
];

const tally = { total: 0, perState: {}, blur: 0, dark: new Set() };

test('control: #81645A on #F9F7F1 is 5.02:1', () => {
    assert.ok(Math.abs(EXPECTED - 5.02) < 0.005, `control failed: computed ${EXPECTED.toFixed(3)}, expected 5.02`);
});

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    for (const [state, go] of STATES) {
        if (size.mobile && ["Privacy", "Terms", "Write to us form"].includes(state)) continue; // #42
        test(`${name} (${size.width} px), ${state}: small text in the brown colours reaches 4.5:1`, async () => {
            const s = await openSite({ size, api });
            try {
                const restrict = await go(s);
                const raw = await s.ev(MEASURE(restrict));
                const m = typeof raw === 'string' ? JSON.parse(raw) : raw;
                assert.ok(!m.error, `probe failed: ${m.error}`);
                const where = `${state} at ${size.width} px`;
                const f = (x) => x.toFixed(2);
                assert.deepEqual(m.notComputable, [], `${where}: contrast not computable (background image, filter or blend mode): ${JSON.stringify(m.notComputable)}`);
                const old = m.found.filter((e) => e.old);
                assert.deepEqual(old.map((e) => `"${e.text}" rgb(${e.colour})`), [], `${where}: ${old.length} text element(s) still in an old colour`);
                assert.deepEqual(m.unknownNear.map((e) => `"${e.text}" rgb(${e.colour})`), [], `${where}: text in a colour near ours but not exactly ours`);
                const mine = m.found.filter((e) => !e.old); const family = m.found;
                for (const e of mine.filter((x) => x.bgLum <= 0.5)) tally.dark.add(`"${e.text}" rgb(${e.colour}) ${f(e.ratio)}:1`);
                assert.ok(mine.length >= 1, `${where}: the probe found no element in the new colours (a probe that finds nothing fails)`);
                for (const e of family) assert.ok(e.ratio >= 4.5, `${where}: "${e.text}" rgb(${e.colour}) at opacity ${e.fade} (seen as rgb(${e.seen})) on rgb(${e.bg}) is ${f(e.ratio)}:1, needs 4.5:1`);
                tally.perState[`${state}/${name}`] = mine.length;
                tally.total += mine.length;
                tally.blur += m.blurOnly;
            } finally { await s.sleep(200); await s.close(); }
        });
    }
}

test('over all states and both sizes at least 25 elements were found in the new colours', () => {
    console.log('per-state counts (new-colour elements): ' + JSON.stringify(tally.perState) + ' total ' + tally.total + ' (blur-only backdrop layers crossed: ' + tally.blur + '); new-colour uses on a dark background: ' + [...tally.dark].join('; '));
    assert.ok(tally.total >= 25, `only ${tally.total} found`);
});

// Source check, for the states the browser part does not open (loading, errors, footnotes, the consent box, ...):
// no text class or style colour in an old colour anywhere in src; no new colour with an alpha suffix (text-[#81645A]/60);
// and no class list that puts a new colour together with a fade: opacity below 100 (with or without a hover:/group-
// prefix, numbered or in brackets) or animate-pulse (opacity 1 to 0.5).  An ancestor's fade in a different class list
// is seen only by the browser part, for the states it opens.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
test('source: no text in the old colours, and no new-colour text faded by opacity in the same class list', () => {
    const src = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../src');
    const files = [];
    const walk = (d) => { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, e.name);
        if (e.isDirectory()) walk(p); else if (/\.(tsx?|jsx?|css)$/.test(e.name)) files.push(p); } };
    walk(src);
    // Floors near 80% of what src holds today (21 files, 312 class lists on 23 Dec): a walk that misses a folder fails.
    assert.ok(files.length >= 16, `only ${files.length} source files found under ${src}`);
    const oldText = /(?:^|[\s"'`{])(?:[a-z-]+:)*(?:text|placeholder|decoration)-\[#(?:8D6E63|A1887F)\]|color:\s*['"]?#(?:8D6E63|A1887F)\b/gi;
    const newAlpha = /(?:text|placeholder|decoration)-\[#(?:81645A|866C63|98796E)\]\/\[?[\d.]+/gi;
    const fade = /(?:^|\s)(?:[a-z-]+:)*(?:opacity-(?!100\b)(?:\d+|\[[^\]]*\])|animate-pulse)(?=\s|$)/;
    const bad = [], faded = [];
    let classLists = 0;
    for (const f of files) {
        const body = fs.readFileSync(f, 'utf8');
        for (const m of body.matchAll(oldText)) bad.push(`${path.relative(src, f)}: ${m[0].trim()}`);
        for (const m of body.matchAll(newAlpha)) faded.push(`${path.relative(src, f)}: ${m[0]}`);
        for (const m of body.matchAll(/className=(?:"([^"]*)"|\{`([^`]*)`\}|\{'([^']*)'\}|\{"([^"]*)"\})/g)) {
            classLists++;
            const cl = m[1] ?? m[2] ?? m[3] ?? m[4];
            if (/text-\[#(?:81645A|866C63|98796E)\]/i.test(cl) && fade.test(cl)) faded.push(`${path.relative(src, f)}: ${cl.slice(0, 120)}`);
        }
    }
    assert.ok(classLists >= 250, `only ${classLists} class lists read: the scan is not seeing the source`);
    assert.deepEqual(bad, [], 'text in an old colour');
    assert.deepEqual(faded, [], 'new-colour text faded by an opacity, a pulse or an alpha suffix');
});
