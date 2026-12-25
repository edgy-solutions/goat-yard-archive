// node --test frontend/test/letterNoteLabels.test.mjs   (from frontend/; Node 22.18+ strips the TypeScript types)
// F47 review fix: the evidence list in App.tsx takes its note labels from answerFootnotes.ts
// (noteLabelsInText for the marks in the text, footnoteNumber for the definitions), so a letter label
// is listed and linked. A letter a-z is a label except j and v; upper case is not; a digit is unchanged.
// F47_FN_SRC names a mutant copy of answerFootnotes.ts. Invented text only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';

const SRC = process.env.F47_FN_SRC
    ? pathToFileURL(process.env.F47_FN_SRC).href
    : new URL('../src/answerFootnotes.ts', import.meta.url).href;
const { footnoteNumber, noteLabelsInText } = await import(SRC);

test('footnoteNumber: a letter definition gives its letter', () => {
    assert.equal(footnoteNumber('[a] text'), 'a');
});

test('footnoteNumber: [j] is not a label', () => {
    assert.equal(footnoteNumber('[j] text'), null);
});

test('footnoteNumber: a digit definition is unchanged', () => {
    assert.equal(footnoteNumber('[3] text'), '3');
});

test('noteLabelsInText: letter and digit marks, in order', () => {
    assert.deepEqual(noteLabelsInText('x[^a] y[^12]'), ['a', '12']);
});

test('noteLabelsInText: [^j] and [^A] are not marks', () => {
    assert.deepEqual(noteLabelsInText('[^j]'), []);
    assert.deepEqual(noteLabelsInText('[^A]'), []);
});
