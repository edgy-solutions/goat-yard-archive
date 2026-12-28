// node --test frontend/test/aboutTermsWording.test.mjs
// Waiting-page answer 24u: the About page names only the Exposition (the site holds no other work of Gill's),
// and the Terms page no longer says feedback may be used to train models (no code does that).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const read = (rel) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8');

test('About names the Exposition and no other work', () => {
    const src = read('../src/pages/About.tsx');
    // The probe must see its target: the Exposition is still named.
    assert.match(src, /9-volume <em>Exposition of the Bible<\/em> accessible,/);
    assert.doesNotMatch(src, /Body of Divinity/i);
});

test('Terms says nothing about training models, and keeps its other disclaimers', () => {
    const src = read('../src/pages/Terms.tsx');
    // The list the sentence sat in is still there.
    assert.match(src, /<strong>No Theological Authority:<\/strong>/);
    assert.doesNotMatch(src, /\btrain(ing|ed)?\b[^\n]*\bmodels?\b/i);
    assert.doesNotMatch(src, /Feedback Ownership/);
});
