// What a visitor sees: in "Write to us" the Send button is bronze words on the cream form, with no fill and no
// edge, so it reads as a line of text, not a button; it darkens only under a mouse pointer, which a phone does not
// have.  The consent box's "I Agree & Continue" button is drawn the same way.  Both buttons ask for a class,
// bg-wood, that the site stopped defining (frontend/src/index.css lost .bg-wood in 8661574, which also darkened
// .text-gold for use on cream), so the browser paints no background at all.
//   npm run build && node --test --test-concurrency=1 test/browser/button-fill.test.mjs   (from frontend/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { openSite, DESKTOP, PHONE, BOOKS } from './harness.mjs';

const FORM = '.fixed.inset-0';
const api = { ...BOOKS, '/api/feedback': () => [202, { status: 'received' }] };

const rgba = (s) => {
    const m = s.match(/rgba?\(([^)]+)\)/);
    assert.ok(m, `not a colour: ${s}`);
    const [r, g, b, a = 1] = m[1].split(',').map(Number);
    return { r, g, b, a };
};
const lum = ({ r, g, b }) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
};
const contrast = (x, y) => { const [hi, lo] = [lum(x), lum(y)].sort((p, q) => q - p); return (hi + 0.05) / (lo + 0.05); };

for (const [name, size] of [['desktop', DESKTOP], ['phone', PHONE]]) {
    test(`${name}: the Send button in "Write to us" has a fill of its own, and its words stand out on it`, async () => {
        const s = await openSite({ size, api });
        try {
            // Opened by a script click: on a phone a tap on the footer can fall through it (a separate fault).
            await s.ev(`[...document.querySelectorAll('footer button')].find(b=>b.textContent.trim()==='Write to us').click()`);
            await s.sleep(300);
            const look = await s.ev(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(FORM + ' button')})]
                .find(x=>x.textContent.trim()==='Send'); if(!b) return null; const c=getComputedStyle(b);
                return {bg:c.backgroundColor, fg:c.color}})()`);
            assert.ok(look, 'no Send button in the form');
            const bg = rgba(look.bg), fg = rgba(look.fg);
            assert.ok(bg.a > 0.9, `the Send button has no fill (background ${look.bg})`);
            const ratio = contrast(fg, bg);
            assert.ok(ratio >= 4.5, `the Send button's words are hard to read on its fill: ${ratio.toFixed(2)}:1 (${look.fg} on ${look.bg})`);
        } finally {
            await s.close();
        }
    });
}

// The consent box shows only to a signed-in visitor who has not yet agreed, which the test site cannot sign in as,
// so this checks the built style sheet instead: every colour class on the "I Agree & Continue" button has a rule.
test('every colour class on the consent button and the Send button is defined in the built style sheet', () => {
    const here = fileURLToPath(new URL('.', import.meta.url));
    const dist = new URL('../../dist/assets/', import.meta.url);
    const css = readdirSync(dist).filter(f => f.endsWith('.css')).map(f => readFileSync(new URL(f, dist), 'utf8')).join('\n');
    assert.ok(css.includes('.rounded'), 'the built style sheet was not found or is empty');
    const checked = [];
    for (const [file, marker] of [['AnalyticsManager.tsx', '"I Agree & Continue"'], ['ReportModal.tsx', "'Sending…' : 'Send'"]]) {
        const src = readFileSync(`${here}../../src/components/${file}`, 'utf8');
        assert.equal(src.split(marker).length, 2, `${file}: the button's label ${marker} is not found exactly once`);
        const at = src.lastIndexOf('className=', src.indexOf(marker));
        const cls = src.slice(at).match(/className="([^"]+)"/)[1].split(/\s+/);
        for (const c of cls.filter(c => /^(bg|text)-[a-z]+$/.test(c) && !/^text-(xs|sm|base|lg|xl|center|left|right)$/.test(c))) {
            checked.push(`${file}:${c}`);
            assert.ok(css.includes(`.${c}{`) || css.includes(`.${c} {`), `${file}: the class ${c} has no rule in the built style sheet`);
        }
    }
    assert.ok(checked.length >= 2, `found too few colour classes to check: ${checked.join(', ')}`);
});
