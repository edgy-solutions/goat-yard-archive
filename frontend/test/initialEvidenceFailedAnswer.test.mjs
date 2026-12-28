// node --test frontend/test/initialEvidenceFailedAnswer.test.mjs   (Node 22.18 or later strips the TypeScript types)
// After a failed answer (answer_unavailable) no passage was chosen, so the evidence pane opens on none.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { initialEvidence } from '../src/initialEvidence.ts';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const A = { id: 'A' };
const B = { id: 'B' };

test('failed answer with evidence opens no passage', () => {
    assert.equal(initialEvidence({ answer_unavailable: true, evidence: [A, B] }, undefined), null);
});

test('failed answer with a firstCited still opens no passage', () => {
    assert.equal(initialEvidence({ answer_unavailable: true, evidence: [A, B] }, B), null);
});

test('ok answer with firstCited opens that chunk', () => {
    assert.equal(initialEvidence({ answer_unavailable: false, evidence: [A, B] }, B), B);
});

test('ok answer without firstCited opens the first chunk', () => {
    assert.equal(initialEvidence({ answer_unavailable: false, evidence: [A, B] }, undefined), A);
});

test('no evidence opens no passage', () => {
    assert.equal(initialEvidence({ answer_unavailable: false, evidence: [] }, undefined), null);
    assert.equal(initialEvidence({ evidence: null }, undefined), null);
    assert.equal(initialEvidence({}, undefined), null);
});

test('answer_unavailable absent behaves as ok', () => {
    assert.equal(initialEvidence({ evidence: [A, B] }, B), B);
    assert.equal(initialEvidence({ evidence: [A, B] }, undefined), A);
});

test('App.tsx uses initialEvidence and no longer picks the first chunk inline', () => {
    const src = readFileSync(here('../src/App.tsx'), 'utf8');
    assert.match(src, /import \{ initialEvidence \} from '\.\/initialEvidence'/);
    assert.ok(!src.includes('setActiveEvidence(firstCited || data.evidence[0])'), 'old inline choice is back');
    assert.match(src, /setActiveEvidence\(initialEvidence/);
});
