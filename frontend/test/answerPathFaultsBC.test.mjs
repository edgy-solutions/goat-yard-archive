// FAULT REGISTER, page half (F12, F14, F15): faults found in a read-through of the answer path.
//   node --test test/answerPathFaultsBC.test.mjs   (from frontend/; Node 22.18+ strips the TypeScript types)
//
// Ruling 20261222b: "Each finding gets a failing offline test and a note of what a visitor would see.
// No fixes outside 0.4.0 drafts."
//
// Every F test asserts the CORRECT behaviour, so it FAILS on a tree that still has the fault. It fails
// until the fix lands. Backend half (F9, F10, F11, F13): backend/test_answer_path_faults_bc.py.
//
// Tests named "PRECONDITION ..." must pass: they show the source lines this file reads still exist, so an
// F test cannot pass (or fail) on nothing. node --test has no "could not judge" exit: a red PRECONDITION
// means this file could not judge, and its F lines are not read. The page regex is rebuilt from the source
// text of src/components/TextWithVerses.tsx; nothing is imported from npm. F12 reads the regex only: a fix
// made in the component's split code instead is not seen (cold review BF-6).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = readFileSync(new URL('../src/components/TextWithVerses.tsx', import.meta.url), 'utf8');

const booksLine = src.match(/^const BOOKS = "([^"]+)";/m);
const regexLine = src.match(/^const GILL_REF_REGEX = new RegExp\(`([^`]+)`, 'g'\);/m);

// The source is a JS template literal: `\\s` there is `\s` in the pattern. Interpret it the same way.
function build() {
    if (!booksLine || !regexLine) return null;
    const template = regexLine[1].replace(/\\\\/g, '\\').replaceAll('${BOOKS}', booksLine[1]);
    if (template.includes('${')) return null; // another interpolation: cannot rebuild it faithfully
    return new RegExp(template, 'g');
}
const re = build();
const matchesOf = (s) => (re ? [...s.matchAll(new RegExp(re.source, 'g'))].map((m) => m[0]) : []);
const wholeMatch = (s) => matchesOf(s).length === 1 && matchesOf(s)[0] === s;

const F13_SPELLINGS = [
    '1 Chron. xvi. 8', '2 Chron. vii. 14', 'Esth. iv. 16', 'Levit. xvi. 8',
    'Hagg. ii. 7', 'Eccles. xii. 1', 'Nehem. i. 1', 'Philem. i. 7',
];

test('PRECONDITION BOOKS and GILL_REF_REGEX are found in the source', () => {
    assert.ok(booksLine, 'const BOOKS line not found');
    assert.ok(regexLine, 'const GILL_REF_REGEX line not found');
    assert.ok(re instanceof RegExp);
});

test('PRECONDITION the rebuilt regex matches Matt. v. 3 and Isa. liii. 5 whole', () => {
    assert.ok(wholeMatch('Matt. v. 3'), JSON.stringify(matchesOf('Matt. v. 3')));
    assert.ok(wholeMatch('Isa. liii. 5'), JSON.stringify(matchesOf('Isa. liii. 5')));
});

// F13 page guard: these spellings are underlined today, which makes backend F13 "underlined but not found".
// It passes today. A fix of F15 that stops underlining them fails it: dropping the underline is not a fix of F13.
test('F13-page the F13 spellings stay underlined', () => {
    const notWhole = F13_SPELLINGS.filter((s) => !wholeMatch(s));
    assert.deepEqual(notWhole, [], 'not underlined whole: ' + notWhole.join(' | '));
});

// F12. A comma-joined next reference loses its book number to the previous one: "Matt. v. 3, 2 Cor. iv. 6"
// splits as "Matt. v. 3, 2" + "Cor. iv. 6". Census: 14 such joins in Gill's text.
// Visitor sees: the first hover adds verse 2, the second shows 1 Corinthians, a hover quoting the wrong passage.
test('F12 a comma-joined next reference keeps its book number', () => {
    const cases = [
        ['Matt. v. 3, 2 Cor. iv. 6', 'Matt. v. 3', '2 Cor'],
        ['Rom. i. 4, 1 Cor. xv. 3.', 'Rom. i. 4', '1 Cor'],
    ];
    const problems = [];
    for (const [text, first, secondStart] of cases) {
        const found = matchesOf(text);
        const head = (found[0] || '').replace(/[,.\s]+$/, '');
        if (found.length !== 2 || !(found[1] || '').startsWith(secondStart) || head !== first) {
            problems.push(`${text} -> ${JSON.stringify(found)}`);
        }
    }
    assert.deepEqual(problems, [], problems.join(' | '));
});

// F14. "1 Kings iii. 5" is never underlined: BOOKS has "Kgs", not "Kings". Census: 577 references.
// (The backend already maps it, so this is a page-only fault; it is not tested from node.)
// Visitor sees: a plain, unclickable reference where its neighbours are underlined.
test('F14 "1 Kings iii. 5" is underlined whole', () => {
    assert.ok(wholeMatch('1 Kings iii. 5'), JSON.stringify(matchesOf('1 Kings iii. 5')));
});

// F15. Non-Bible works are underlined as verses, because a book prefix takes any lower-case tail
// (Hab+bechira, Phil+ocalia, Gen+tes, Gal+ba). Census: Habbechira and kin ~56, Philocalia 17, Gentes 15, Galba 7.
// Visitor sees: an underlined citation of a Jewish or classical work whose hover says "Verse text not found".
test('F15 titles of non-Bible works are not underlined', () => {
    assert.ok(re, 'regex not rebuilt');
    const titles = ['Habbechira, c. 7', 'Philocalia, c. 23', 'Gentes, l. 1', 'Galba, c. 18'];
    const hit = titles.filter((t) => matchesOf(t).length > 0)
        .map((t) => `${t} -> ${JSON.stringify(matchesOf(t))}`);
    assert.deepEqual(hit, [], 'underlined: ' + hit.join(' | '));
});
