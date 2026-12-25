// node --test frontend/test/browser/letterNoteMarks.test.mjs
// It sits with the browser tests because, like them, it needs frontend/node_modules (esbuild, react,
// react-dom); it starts no browser. The plain unit tests in frontend/test/ run without node_modules.
// F47 (h): a letter note mark [^a] is rendered as a note by TextWithVerses; [^j] stays plain text;
// a digit mark still works. The component is bundled with esbuild (in node_modules, no network) together
// with react and react-dom/server (one copy of React), and rendered to static markup. One test-only
// change to the source in memory: the footnote mark span gets a data-note attribute holding the
// looked-up note, so the lookup can be read without a mouse (the tooltip draws only on hover).
// The test asserts that change was applied. Invented English text only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import * as esbuild from 'esbuild';

const SRC = process.env.F47_SRC || fileURLToPath(new URL('../../src/components/TextWithVerses.tsx', import.meta.url)); // F47_SRC: a mutant copy
const ROOT = fileURLToPath(new URL('../..', import.meta.url));
const MARK_SPAN = 'className="cursor-pointer align-super';
let applied = 0;
const result = await esbuild.build({
    stdin: {
        contents: `export { TextWithVerses } from ${JSON.stringify(SRC)};
import React from 'react';
export { React };
export { renderToStaticMarkup } from 'react-dom/server';`,
        resolveDir: ROOT,
        loader: 'tsx',
    },
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'node',
    jsx: 'transform',
    logLevel: 'silent',
    nodePaths: [ROOT + 'node_modules'],
    // react-dom/server asks for node's own modules with require; give the data: module one
    banner: { js: `import { createRequire as __cr } from 'node:module'; const require = __cr(${JSON.stringify(ROOT + 'x.js')});` },
    define: { 'import.meta.env': '{}', 'process.env.NODE_ENV': '"production"' },
    plugins: [{
        name: 'data-note',
        setup(build) {
            build.onLoad({ filter: /TextWithVerses\.tsx$/ }, (args) => {
                let text = readFileSync(args.path, 'utf8');
                if (text.includes(`<span ${MARK_SPAN}`)) applied++;
                text = text.replace(`<span ${MARK_SPAN}`, `<span data-note={fnContent} ${MARK_SPAN}`);
                return { contents: text, loader: 'tsx' };
            });
        },
    }],
});
const mod = await import('data:text/javascript;base64,' + Buffer.from(result.outputFiles[0].text).toString('base64'));

const render = (text, footnotes, renderMarkdown) =>
    mod.renderToStaticMarkup(mod.React.createElement(mod.TextWithVerses, { text, footnotes, renderMarkdown }));

let checks = 0;
const EXPECTED_CHECKS = 12;
const ok = (cond, label) => { checks++; assert.ok(cond, label); };

test('PRECONDITION: the test-only data-note change applied once', () => {
    ok(applied === 1, 'the footnote mark span was found once');
    ok(typeof mod.TextWithVerses === 'function', 'TextWithVerses is exported');
});

for (const markdown of [false, true]) {
    const mode = markdown ? 'markdown' : 'plain';
    test(`h (${mode}): [^a] with footnotes ["[a] text"] renders the note`, () => {
        const html = render('Walk beside the river[^a] today.', ['[a] note text'], markdown);
        ok(html.includes('data-note="[a] note text"'), `${mode}: the note for a is looked up`);
        ok(html.includes('>[a]</span>'), `${mode}: the mark shows [a]`);
    });
    test(`h (${mode}): [^j] stays plain text`, () => {
        const html = render('Walk beside the river[^j] today.', ['[j] never'], markdown);
        ok(!html.includes('data-note'), `${mode}: no note for j`);
        ok(html.includes('[^j]'), `${mode}: the words [^j] are shown as text`);
    });
    test(`h (${mode}): a digit mark still works`, () => {
        const html = render('Walk beside the river[^3] today.', ['[3] digit note'], markdown);
        ok(html.includes('data-note="[3] digit note"'), `${mode}: the note for 3 is looked up`);
    });
}

test('check count', () => {
    assert.equal(checks, EXPECTED_CHECKS, `ran ${checks} checks, wrote ${EXPECTED_CHECKS}`);
});
