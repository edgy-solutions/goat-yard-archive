// FAULT REGISTER, page half: faults found in a read-through of the answer path.
//   node --test test/answerPathFaults.test.mjs   (from frontend/; Node 22.18+ strips the TypeScript types)
//
// Ruling 20261222b: "Each finding gets a failing offline test and a note of what a visitor would see.
// No fixes outside 0.4.0 drafts."
//
// Every F test asserts the CORRECT behaviour, so it FAILS on a tree that still has the fault. It fails
// until the fix lands, and it is NOT part of the green suite count. Backend half (F2 answer text, F4-F8):
// backend/test_answer_path_faults.py.
//
// Tests named "PRECONDITION ..." must pass: they show the source lines this file reads still exist, so an
// F test cannot pass (or fail) on nothing.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { stripSentenceIds } from '../src/visibleText.ts';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const APP_PATH = here('../src/App.tsx');
const APP = readFileSync(APP_PATH, 'utf8');
const MAIN_PY = readFileSync(here('../../backend/main.py'), 'utf8');
const BOT_PY = readFileSync(here('../../backend/bot.py'), 'utf8');
// bot.py with its full-line comments removed: a comment that quotes the old sentence is not code (#30's does).
// An inline trailing comment or a docstring that quotes it would still count; the backend half reads by ast.
const BOT_CODE = BOT_PY.split('\n').filter((l) => !/^\s*#/.test(l)).join('\n');
// The text of #30's CITATION_CHECK_FAILED: the string literals of its definition, joined. The definition may
// be annotated (`CITATION_CHECK_FAILED: str = `), one line, or parenthesized with the close on any line; pieces
// may be double- or single-quoted (a cold review of 7a28918 showed single-quoted pieces were dropped and the
// shortened text passed). A '#' comment inside the parentheses that quotes a word is still read (stated).
const CCF_DEF = BOT_CODE.match(/^CITATION_CHECK_FAILED(?:\s*:\s*[\w.]+)?\s*=\s*(\([\s\S]*?\)[ \t]*$|[^\n(][^\n]*$)/m)?.[1];
const CCF_TEXT = CCF_DEF
    ? [...CCF_DEF.matchAll(/"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'/g)].map((m) => m[1] ?? m[2]).join('')
    : null;

function regexFromLiteral(lit) {
    const m = lit.match(/^\/(.*)\/([a-z]*)$/s);
    return m ? new RegExp(m[1], m[2]) : null;
}
// The answer renderer's two regexes, read from App.tsx (~740 and ~744).
const splitLit = APP.match(/line\.split\((\/\(.*?\)\/g)\)/)?.[1];
const afterSplit = splitLit ? APP.slice(APP.indexOf(splitLit)) : '';
const matchLit = afterSplit.match(/part\.match\((\/\^\\\[.*?\$\/)\)/)?.[1];
const SPLIT_RE = splitLit && regexFromLiteral(splitLit);
const MATCH_RE = matchLit && regexFromLiteral(matchLit);

// COPY: App.tsx ~740-797 is inline JSX and cannot be imported, so this mirrors it. It omits the
// expandSentenceIdRange step (App.tsx ~750), which only matters for range labels like _S02-S04; no input here
// uses one. For a part that matches,
// ids are the comma-separated contents; if one resolves to evidence the render gives a citation pill. If none
// does, the render returns null (here ''), unless App.tsx has Lane B's underscore rule (b615cbd, in through #83):
// then only a group with an underscore in some item is hidden, and any other group is prose. UNDERSCORE_RULE says
// which, read from APP_CODE (comments removed), so a tree without that line still fails F1. Other parts go through
// the REAL stripSentenceIds. If a fix moves this render into a module, this test should import that module
// instead of mirroring.
// Cold review GC: the source is read with every comment and all white space removed (APP_FLAT below). The copy's ids
// and hasMatch are valid only while BRANCH_HEAD is there exactly once (a PRECONDITION), and the rule counts only as
// RULE_SEQ: straight after the pill block closes and straight before the prose return, so a rule wrapped in another
// test is not taken as the rule. Stated: the copy omits flatMap(expandSentenceIdRange), which BRANCH_HEAD still pins.
const BRANCH_HEAD = "constrawContent=part.replace(/^\\[+|\\]+$/g,'');constids=rawContent.split(',').map(s=>s.trim())"
    + ".filter(Boolean).flatMap(expandSentenceIdRange);consthasMatch=ids.some(id=>response.evidence.find(ev=>"
    + "ev.sentence_data?.some(s=>s.sentence_id===id)));if(hasMatch){";
const RULE_SEQ = "})}</span>);}if(ids.some(id=>id.includes('_')))returnnull;}return(<spankey={partIdx}><TextWithVerses";
let UNDERSCORE_RULE = null;          // set once APP_CODE is built below; visibleText() runs only inside tests
function visibleText(answer, evidence) {
    assert.ok(UNDERSCORE_RULE !== null, 'visibleText() ran before APP_CODE was read');
    return answer.split('\n').map((line) => line.split(SPLIT_RE).map((part) => {
        if (part.match(MATCH_RE)) {
            const ids = part.replace(/^\[+|\]+$/g, '').split(',').map((s) => s.trim()).filter(Boolean);
            const hit = ids.some((id) => evidence.find((ev) => ev.sentence_data?.some((s) => s.sentence_id === id)));
            if (hit) return '<PILL>';
            if (!UNDERSCORE_RULE || ids.some((id) => id.includes('_'))) return '';   // App.tsx returns null
        }
        return stripSentenceIds(part);
    }).join('')).join('\n');
}

// The badge pieces, in order, for the three shapes App.tsx has had. #30 (d8605be) tests evidence length first;
// the F3 fix (#98, 34c5d5b) also sends a failed answer and an unsupported reference to "No Passage Quoted".
const BADGE_ORDER_OLD = ['{response.verified ? (', '✓ Verified Source',
    ') : response.refused && (response.partial_match_sids?.length ?? 0) > 0 ? (', 'Partial Coverage',
    ') : (', '⚠️ Unverified'];
const BADGE_ORDER_NEW = ['{(response.evidence?.length ?? 0) === 0 ? (', 'No Passage Quoted',
    ') : response.verified ? (', '✓ Verified Source',
    ') : response.refused && (response.partial_match_sids?.length ?? 0) > 0 ? (', 'Partial Coverage',
    ') : (', '⚠️ Unverified'];
const BADGE_ORDER_F3 = ['{response.answer_unavailable || response.unsupported_query || (response.evidence?.length ?? 0) === 0 ? (',
    ...BADGE_ORDER_NEW.slice(1)];
// Block comments, JSX `{/* */}` included, are removed first: a label kept only in a comment is not rendered
// (cold review of d587196, I6: `✓ Verified Source {/* No Passage Quoted */}` passed the order).
// `//` line comments too (cold review of a2ff9a1, I-3: a badge order in a `//` comment passed). Only a `//`
// at a line start or after whitespace is a comment here, so `https://` and `\/\/` in a regex are kept.
// A `//` line comment is cut where it is not after a `:` (`https://` is kept) and not inside a double-quoted
// string or attribute on its line (an even count of `"` before it; cold review of a81dc2e, N-4).
// Quoted spans on the line are masked first: a double-quoted or template string, and a single-quoted string in a
// code position (after `=`, `(`, `,`, `:`, `[`, `?`, `{`, `return`), so `const q = '"'; // ...` is cut at its
// comment (cold review of 3803d8e, N-7). JSX text holds apostrophes, so a `'` after a letter is not a quote.
// Stated: a `//` inside a single-quoted string elsewhere, or a template string over several lines, is still cut.
const maskQuoted = (l) => l.replace(/"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`/g, (m) => '"' + '_'.repeat(m.length - 2) + '"')
    .replace(/((?:^|[=(,:[?{]|\breturn)\s*)'(?:[^'\\]|\\.)*'/g, (m, pre) => pre + "'" + '_'.repeat(m.length - pre.length - 2) + "'");
const stripSlashComments = (s) => s.split('\n').map((l) => {
    const m = maskQuoted(l);
    for (let k = m.indexOf('//'); k >= 0; k = m.indexOf('//', k + 1)) {
        if (m[k - 1] === ':') continue;
        if ((m.slice(0, k).match(/"/g) || []).length % 2 === 0) return l.slice(0, k);
    }
    return l;
}).join('\n');
const APP_CODE = stripSlashComments(APP.replace(/\{\s*\/\*[\s\S]*?\*\/\s*\}/g, '').replace(/\/\*[\s\S]*?\*\//g, ''));
const APP_FLAT = APP_CODE.replace(/\s+/g, '');
const BRANCH_HEAD_COUNT = APP_FLAT.split(BRANCH_HEAD).length - 1;
// Exactly one RULE_SEQ, after the one BRANCH_HEAD, or the rule is taken as absent.
UNDERSCORE_RULE = BRANCH_HEAD_COUNT === 1 && APP_FLAT.split(RULE_SEQ).length === 2
    && APP_FLAT.indexOf(RULE_SEQ) > APP_FLAT.indexOf(BRANCH_HEAD);
function orderFound(order) {
    let at = APP_CODE.indexOf(order[0]);
    if (at < 0) return false;
    for (const piece of order.slice(1)) {
        const next = APP_CODE.indexOf(piece, at);
        if (!(next > at && next - at < 1500)) return false;
        at = next;
    }
    return true;
}
const OLD_FOUND = orderFound(BADGE_ORDER_OLD);
const NEW_FOUND = orderFound(BADGE_ORDER_NEW);
const F3_FOUND = orderFound(BADGE_ORDER_F3);
// Exactly one of the three shapes, or none is recognised.
const BADGE_SHAPE = [OLD_FOUND, NEW_FOUND, F3_FOUND].filter(Boolean).length !== 1 ? null
    : OLD_FOUND ? 'pre-#30' : NEW_FOUND ? '#30' : 'F3';

// ---------------------------------------------------------------------------------------------
test('PRECONDITION: App.tsx has the answer split and match regexes', () => {
    assert.ok(SPLIT_RE, 'split regex not found in App.tsx');
    assert.ok(MATCH_RE, 'match regex not found in App.tsx');
    assert.ok(APP.includes('hasMatch'), 'the hasMatch branch is gone');
    // Cold review GC: the copy's ids and hasMatch are the source's (white space and comments aside). Any change there
    // fails here, and visibleText() must be updated with it.
    assert.equal(BRANCH_HEAD_COUNT, 1, 'App.tsx no longer has the ids/hasMatch lines the copy mirrors; update the copy');
    // Cold review of 94a4783, I-4: readable() removes the same invisible characters as the backend half's _visible. The
    // backend's range list (`_INVISIBLE_RANGES`) is read from its file; one character at each range's start and end is
    // put between the letters of a phrase, and readable() must give the phrase back (it also checks an Mn and an Me mark).
    const regBlock = readFileSync(here('../../backend/test_answer_path_faults.py'), 'utf8').match(/_INVISIBLE_RANGES = \[([\s\S]*?)\n\]/)?.[1];
    const ranges = [...(regBlock ?? '').matchAll(/\(0x([0-9A-Fa-f]+), 0x([0-9A-Fa-f]+)\)/g)].map((m) => [parseInt(m[1], 16), parseInt(m[2], 16)]);
    assert.ok(ranges.length >= 17, `the backend's _INVISIBLE_RANGES was not read (${ranges.length} ranges)`);
    const sample = ranges.map(([a, z]) => String.fromCodePoint(a) + String.fromCodePoint(z)).join('') + '́⃝';
    assert.equal(readable('Veri' + sample + 'fication'), 'Verification', 'readable() keeps an invisible character the backend removes');
});
// The reasoning panel's two regexes (App.tsx ~838-839), read whatever they are: a fix that widens them must
// not trip a precondition (cold review of d587196, I3). Page F5 below judges them.
// Read from APP_CODE, comments removed (cold review of a2ff9a1, I-2: a widened regex in a JSX comment passed F5).
// The argument may be a literal or a name; a name is followed to its `const NAME = /.../flags` (I-5).
const constLit = (name) => APP_CODE.match(new RegExp('\\bconst ' + name + '\\s*=\\s*(\\/.*?\\/[a-z]*)\\s*;?\\s*$', 'm'))?.[1];
const litOrConst = (arg) => (arg && /^[A-Za-z_$][\w$]*$/.test(arg) ? constLit(arg) : arg);
const rSplitArg = APP_CODE.match(/response\.reasoning\.split\((\/.*?\/[a-z]*|[A-Za-z_$][\w$]*)\)\.map/)?.[1];
const afterRSplit = rSplitArg ? APP_CODE.slice(APP_CODE.indexOf('response.reasoning.split(' + rSplitArg)) : '';
const rMatchArg = afterRSplit.match(/const m = part\.match\((\/.*?\/[a-z]*|[A-Za-z_$][\w$]*)\);/)?.[1];
const rSplitLit = litOrConst(rSplitArg);
const rMatchLit = litOrConst(rMatchArg);
const R_SPLIT_RE = rSplitLit && regexFromLiteral(rSplitLit);
const R_MATCH_RE = rMatchLit && regexFromLiteral(rMatchLit);
test('PRECONDITION: App.tsx has the reasoning-panel split and match regexes (~838) and the three badges (~707-722)', () => {
    assert.ok(R_SPLIT_RE && R_MATCH_RE, `reasoning regexes not read: split=${rSplitLit} match=${rMatchLit}`);
    // control: an ordinary label is split out and read, so page F5 cannot fail on regexes that read nothing
    assert.ok('a [NUMBERS_10_5_S01] b'.split(R_SPLIT_RE).includes('[NUMBERS_10_5_S01]'), 'control label not split out');
    assert.equal('[NUMBERS_10_5_S01]'.match(R_MATCH_RE)?.[1], 'NUMBERS_10_5_S01', 'control label not read');
    // The badge COPY below is valid only while App.tsx has exactly one of the three known orders. Any other
    // change to the badge makes this precondition fail, and the COPY must be updated with it.
    assert.ok(BADGE_SHAPE, `badge order: pre-#30 found=${OLD_FOUND}, #30 found=${NEW_FOUND}, F3 found=${F3_FOUND}; exactly one must be`);
});
// The empty-commentary return in main.py (~893-905), read from source because main.py cannot run here.
const NO_COMMENTARY_AT = MAIN_PY.indexOf('answer=("No relevant commentary found."');
// Python comments are stripped first: #30's comment there says "this exit returned verified=True", and an
// unstripped read takes the comment for the code. (A '#' inside a string literal in this span would be cut too.)
const NO_COMMENTARY_TAIL = NO_COMMENTARY_AT > 0
    ? MAIN_PY.slice(NO_COMMENTARY_AT, NO_COMMENTARY_AT + 700).split('\n').map((l) => l.replace(/#.*$/, '')).join('\n')
    : '';
test('PRECONDITION: main.py has the "No relevant commentary found." return, with evidence=[] and a verified= value', () => {
    assert.ok(NO_COMMENTARY_AT > 0, 'literal not found');
    assert.ok(/evidence=\[\]/.test(NO_COMMENTARY_TAIL) && /verified=(True|False)/.test(NO_COMMENTARY_TAIL), NO_COMMENTARY_TAIL);
});

// ---------------------------------------------------------------------------------------------
// F1
// VISITOR SEES: bracketed words inside a quoted Gill passage vanish under "✓ Verified Source":
//   "... without the deeds of ; for the  is done".
// Source: App.tsx ~740 (split) and ~744 (match): any [letters] part that resolves to no evidence renders
// as null. The verifier accepts model-inserted brackets such as "[work]" in a Gill quote.
// COPY: visibleText() above mirrors the branch that returns null.
test('F1: bracketed words in a quoted Gill passage stay visible', () => {
    assert.ok(SPLIT_RE && MATCH_RE);
    const evidence = [{ sentence_data: [{ sentence_id: 'ROMANS_3_28_S01' }] }];
    const line = 'Gill writes: "a man is justified by faith, without the deeds of [the law]; for the [work] is done" [ROMANS_3_28_S01]';
    const out = visibleText(line, evidence);
    for (const w of ['[the law]', '[work]']) assert.ok(out.includes(w), `${w} vanished; visitor reads: ${JSON.stringify(out)}`);
    // The other direction (cold review GC): an id the model wrote that resolves to nothing is not shown as prose.
    const debris = visibleText('Gill writes: "a quote" [GENESIS_1_End_S00] and [MATTHEW_5_s02, in spirit].', evidence);
    for (const id of ['GENESIS_1_End_S00', 'MATTHEW_5_s02', 'in spirit']) assert.ok(!debris.includes(id), `${id} shown; visitor reads: ${JSON.stringify(debris)}`);
});

// F2 (page half)
// VISITOR SEES: the answer card reads "Verification Failed: Cited sources not found in context.
//   Missing: ['']" under "⚠️ Unverified".
// Source: bot.py ~1323 text; App.tsx ~740-797 drops the bracketed label and leaves "['']".
// COPY: visibleText() mirrors the render; input is exactly the bot answer.
// The phrases are looked for in the text as a reader sees it (cold review of d27c29c, I-1): NFKC, every format
// character (\p{Cf}: zero-width, soft hyphen) removed, every space-like character one space; matched
// case-insensitively with optional space between the words. For checking only. Stated limit: a look-alike letter
// from another script (a Cyrillic "e") is NOT handled.
// Cold review of 94a4783, I-4: also removed are Mn/Me marks, every Default_Ignorable_Code_Point and the blank letters
// (U+115F, U+1160, U+3164, U+FFA0, U+2800, U+17B4, U+17B5), so a combining grapheme joiner, a Hangul filler or a
// braille blank cannot hide a phrase. The backend half removes the same set from its own range list; the first
// PRECONDITION test holds the two to the same starts and ends. Stated: a look-alike letter from another script stays a
// limit, and Node's and Python's Unicode tables may class a newly assigned character differently.
const readable = (s) => s.normalize('NFKC')
    .replace(/[\p{Cf}\p{Mn}\p{Me}\p{Default_Ignorable_Code_Point}ᅟᅠㅤﾠ⠀឴឵]/gu, '')
    .replace(/[\s\p{Z}]+/gu, ' ');
// Word edges at both ends of each phrase (cold review of 94a4783, N-4).
const VF_RE = /\bverification\s*failed\b/i;
const MISSING_RE = /\bmissing\s*:/i;
// ONE scanner for Python code in main.py (round 8, kept; cold review of 94a4783, I-6): the string and comment aware
// walk that responseProblem used. It returns the code with the INSIDE of every Python string (single, double, or
// triple quoted) and every `#` comment blanked, same length, newlines kept, so a search for `return SearchResponse(` or
// an `if` finds code only (G3 a comment, G6 a commented return, G7 a string that holds a return). Stated: an f-string
// whose replacement field reuses its own quote is not seen as one.
function maskPy(code) {
    const out = [];
    let q = null;
    const blank = (ch) => (ch === '\n' ? '\n' : ' ');
    for (let k = 0; k < code.length; k++) {
        const c = code[k];
        if (q) {
            if (c === '\\') { out.push(' '); if (k + 1 < code.length) out.push(blank(code[++k])); continue; }
            if (code.startsWith(q, k)) { out.push(q); k += q.length - 1; q = null; continue; }
            if (c === '\n' && q.length === 1) { q = null; out.push('\n'); continue; }
            out.push(blank(c));
            continue;
        }
        if (c === '#') {
            while (k < code.length && code[k] !== '\n') { out.push(' '); k++; }
            if (k < code.length) out.push('\n');
            continue;
        }
        if (c === '"' || c === "'") {
            q = code.startsWith(c.repeat(3), k) ? c.repeat(3) : c;
            out.push(q);
            k += q.length - 1;
            continue;
        }
        out.push(c);
    }
    return out.join('');
}
const MAIN_MASKED = maskPy(MAIN_PY);
// What `search` gives SearchResponse after the failure block (cold review of d27c29c, I-2; 94a4783, I-5), by text,
// over the masked code, in `search`'s own lines (a nested def's lines are skipped). EVERY `return` after the block is
// read. `return SearchResponse(<args>)` with no `*` argument, no method chained on it, and the answer given as
// `answer=` or first, is clean when that answer is the bare name `answer`, a FAULT when it is anything else; any other
// return (a variable, `.model_copy(...)`, `**kwargs`, a bare `return`, another call), or none, is UNREADABLE. Both
// fail the test (the page has no exit 2; the message says which). An unreadable return beside a fault reads as
// unreadable, as in the backend half. A write to `answer` before the block is not read (stated, N-3), and a name bound
// in a branch is judged by the backend half. Stated: `return (SearchResponse(...))` in brackets reads as unreadable.
const BLOCK_RE = /^\s*if\b[^\n]*(["'])[^"'\n]*Verification Failed[^"'\n]*\1/;
function responseProblem(lines, masked, from) {
    let startAt = -1;
    for (let i = from - 1; i >= 0 && startAt < 0; i--) if (/^(async\s+)?def\s+search\s*\(/.test(masked[i])) startAt = i;
    if (startAt < 0) return { kind: 'unreadable', message: 'main.py has no `def search` this file can find; it cannot tell what answer is sent' };
    let stopAt = lines.length;
    for (let i = startAt + 1; i < lines.length; i++) if (/^\S/.test(masked[i])) { stopAt = i; break; }
    const own = [];
    let skipIndent = null;
    for (let i = from; i < stopAt; i++) {
        const ind = masked[i].match(/^\s*/)[0].length;
        if (skipIndent !== null && (masked[i].trim() === '' || ind > skipIndent)) { own.push(' '.repeat(lines[i].length)); continue; }
        skipIndent = null;
        if (/^\s*(async\s+def|def|class)\b/.test(masked[i])) { skipIndent = ind; own.push(' '.repeat(lines[i].length)); continue; }
        own.push(masked[i]);
    }
    const body = own.join('\n');
    const orig = lines.slice(from, stopAt).join('\n');
    const lineOf = (idx) => from + body.slice(0, idx).split('\n').length;
    const rets = [...body.matchAll(/\breturn\b/g)];
    if (!rets.length) return { kind: 'unreadable', message: `main.py has no return after the block (line ${from}); this file cannot tell what answer it sends` };
    let fault = null;
    for (const m of rets) {
        let k = m.index + 6;
        while (body[k] === ' ' || body[k] === '\t') k++;
        const shown = (orig.slice(k).split('\n')[0] || 'nothing').trim().slice(0, 120) || 'nothing';
        const unreadable = { kind: 'unreadable', message: `main.py returns ${shown} at line ${lineOf(m.index)}; this file cannot tell what answer it sends` };
        const head = body.slice(k).match(/^(?:[A-Za-z_]\w*\s*\.\s*)*SearchResponse\s*\(/);
        if (!head) return unreadable;
        const open = k + head[0].length - 1;
        let depth = 0, close = -1;
        const args = [];
        let start = open + 1;
        for (let j = open; j < body.length; j++) {
            const c = body[j];
            if ('([{'.includes(c)) depth++;
            else if (')]}'.includes(c)) { depth--; if (depth === 0) { args.push([start, j]); close = j; break; } }
            else if (c === ',' && depth === 1) { args.push([start, j]); start = j + 1; }
        }
        if (close < 0 || /^[ \t]*(\\\n[ \t]*)?[.[(]/.test(body.slice(close + 1))) return unreadable;
        const texts = args.map(([a, z]) => body.slice(a, z).trim()).filter((s) => s !== '');
        if (texts.some((s) => s.startsWith('*'))) return unreadable;
        const named = args.map(([a, z]) => [body.slice(a, z).trim(), orig.slice(a, z).trim()]).find(([b]) => /^answer\s*=(?!=)/.test(b));
        const first = args.map(([a, z]) => [body.slice(a, z).trim(), orig.slice(a, z).trim()]).find(([b]) => b !== '');
        const given = named ? [named[0].replace(/^answer\s*=\s*/, ''), named[1].replace(/^answer\s*=\s*/, '')]
            : first && !/^[A-Za-z_]\w*\s*=(?!=)/.test(first[0]) ? first : null;
        if (!given) return unreadable;
        if (given[0] !== 'answer' && !fault) {
            fault = { kind: 'fault', message: `main.py sends ${given[1]} at line ${lineOf(m.index)}, not the answer the block fixes` };
        }
    }
    return fault;
}
test('F2: the visible text has no "Verification Failed", no "Missing:", no "[\'\']"', (t) => {
    assert.ok(SPLIT_RE && MATCH_RE);
    const mainLines = MAIN_PY.split('\n');
    const maskedLines = MAIN_MASKED.split('\n');
    // The block is the `if` line whose test holds "Verification Failed" in double or single quotes, with or without the
    // colon (cold review of 94a4783, I-6). Stated (N-2): this half stops at the FIRST plain literal in the block, a
    // later write or a literal under `if False:` is judged by the backend half, which runs the block.
    const blockAt = mainLines.findIndex((l) => BLOCK_RE.test(l));
    if (blockAt >= 0) {
        let end = blockAt + 1;
        const ind0 = mainLines[blockAt].match(/^\s*/)[0].length;
        while (end < mainLines.length && (mainLines[end].trim() === '' || mainLines[end].match(/^\s*/)[0].length > ind0)) end++;
        const wrong = responseProblem(mainLines, maskedLines, end);
        assert.equal(wrong, null, wrong ? `${wrong.kind === 'unreadable' ? 'COULD NOT JUDGE: ' : ''}${wrong.message}` : '');
    }
    const evidence = [{ sentence_data: [{ sentence_id: 'NUMBERS_10_5_S01' }] }];
    const answer = "Verification Failed: Cited sources not found in context. Missing: ['[NUMBERS_11_5_S01]']";
    // ONE FAULT, EITHER SIDE: if bot no longer writes the sentence, or main.py's "Verification Failed:" block
    // replaces `answer` (read from source; same rule as the backend half), the page never receives it.
    // Every text bot.py's code could send is rendered; none is required. A cold review of 7a28918 showed that
    // requiring exactly one known shape failed any other bot-side fix as if it were the fault.
    //  - 'Verification Failed' anywhere in bot.py's code (comments aside): the old answer may still be sent, so
    //    it is rendered below (a docstring or log string that quotes it fails this test falsely; stated).
    //  - CITATION_CHECK_FAILED defined: its text is rendered and must come through clean and unchanged.
    //  - neither: this half has no text to render; the backend half judges bot's REAL answer (diagnostic).
    const botOld = BOT_CODE.includes('Verification Failed');
    const botNew = /^CITATION_CHECK_FAILED\b/m.test(BOT_CODE);
    if (botNew) {
        // #30: the page receives CITATION_CHECK_FAILED's text. Render it, so this passes on the real text, not on nothing.
        assert.ok(CCF_TEXT && CCF_TEXT.length > 40, `CITATION_CHECK_FAILED's text not read from bot.py: ${JSON.stringify(CCF_TEXT)}`);
        const shownNew = visibleText(CCF_TEXT, evidence);
        const seenNew = readable(shownNew);
        assert.ok(!VF_RE.test(seenNew) && !MISSING_RE.test(seenNew) && !seenNew.includes("['']"), JSON.stringify(shownNew));
        assert.equal(shownNew, CCF_TEXT, 'the page changed the text of CITATION_CHECK_FAILED');
        if (!botOld) { t.diagnostic('fixed on this tree by #30 (62a0b5e)'); return; }
    }
    if (!botOld) {
        t.diagnostic('bot.py code has no "Verification Failed" and no CITATION_CHECK_FAILED: the backend half reads bot\'s real answer');
        return;
    }
    let replaced = null;
    const vf = MAIN_PY.split('\n');
    const i = vf.findIndex((l) => BLOCK_RE.test(l));
    if (i >= 0) {
        const ind = vf[i].match(/^\s*/)[0].length;
        const open_ = (s, a, z) => s.split(a).length - s.split(z).length;
        // A line's code without its Python strings and `#` comment: a `#` or a bracket inside a string is not code
        // (cold review of 3803d8e, N-5: `print("FAILED #1 (%s)" % answer)` left a `(` open and failed a right fix).
        // Stated: a triple-quoted string over several lines is not seen as a string.
        const pyCode = (l) => l.replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g, '""').replace(/#.*$/, '');
        let depth = 0;  // brackets left open by the block's earlier lines: a call over several lines (a81dc2e, N-1)
        for (let j = i + 1; j < vf.length; j++) {
            if (vf[j].trim() === '') continue;
            if (vf[j].match(/^\s*/)[0].length <= ind) break;
            // A plain string put in `answer` is rendered and judged here. Any other assignment to `answer` cannot be
            // evaluated by the page: the backend half RUNS main.py's block and judges what it leaves (cold review
            // of a2ff9a1, I-6). Stated: this half alone then passes, with a diagnostic; read the two together.
            const lit = vf[j].match(/^\s*answer\s*(?::\s*[\w.]+\s*)?=\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')\s*(#.*)?$/);
            if (lit && depth === 0) {  // inside an open bracket it is a keyword argument (3803d8e, N-6)
                replaced = lit[1].slice(1, -1);
                break;
            }
            // `answer` anywhere left of a plain `=` (a tuple target too: cold review of a2ff9a1, I-6); `+=` and `==`
            // are not assignments that replace the text.
            // A `=` inside an open bracket is a keyword argument (`log_it(x, answer=answer)`), not an assignment
            // (cold review of 7a671bf, N-3).
            const lhs = pyCode(vf[j]).match(/^([^=#]*?)(?<![=!<>+\-*/%&|^:])=(?!=)/)?.[1];
            const opens = (s) => open_(s, '(', ')') + open_(s, '[', ']') + open_(s, '{', '}');
            const inBracket = lhs !== undefined && depth + opens(lhs) > 0;
            depth += opens(pyCode(vf[j]));
            if (lhs !== undefined && !inBracket && /\banswer\b/.test(lhs)) {
                t.diagnostic(`main.py line ${j + 1} assigns answer from an expression the page cannot evaluate; the backend half runs the block`);
                return;
            }
        }
    }
    const shown = visibleText(replaced ?? answer, evidence);
    const seen = readable(shown);
    assert.ok(!VF_RE.test(seen), JSON.stringify(shown));
    assert.ok(!MISSING_RE.test(seen), JSON.stringify(shown));
    assert.ok(!seen.includes("['']"), JSON.stringify(shown));
});

// F5 (page half)
// VISITOR SEES: in "What the system reviewed", a chapter-end label that partly matched a passage gets no amber
// pill: the label vanishes from the sentence (stripSentenceIds removes it) and nothing can be opened.
// Source: App.tsx ~838-839, the reasoning panel's split and match regexes (upper-case S-number only).
// Backend half: backend/test_answer_path_faults.py F5 (main.py's _SID_IN_ANSWER_RE).
test('F5: the reasoning panel splits out [NUMBERS_10_End_S01] and reads its id', () => {
    assert.ok(R_SPLIT_RE && R_MATCH_RE);
    const parts = 'Gill speaks of it at [NUMBERS_10_End_S01] here.'.split(R_SPLIT_RE);
    assert.ok(parts.includes('[NUMBERS_10_End_S01]'), `not split out: ${JSON.stringify(parts)}`);
    const m = '[NUMBERS_10_End_S01]'.match(R_MATCH_RE);
    assert.ok(m && m[1] === 'NUMBERS_10_End_S01', `match gives ${JSON.stringify(m)}`);
});

// F3
// VISITOR SEES: "No relevant commentary found." (or "No commentary on X was found in the volumes on this site.") under a green
// "✓ Verified Source" badge. A range with verses lacking commentary looks complete, and refusals and
// failed-answer sentences wear "⚠️ Unverified".
// Source: main.py ~893-905 (verified=True, evidence=[]); SearchResponse fields answer_unavailable,
// unsupported_query, range_verses_without_commentary; badge at App.tsx ~707-722.
// On the 0.4.0 stack: badge fixed by #30 (d8605be); the three fields are still unread.
function srcFiles(dir) {
    return readdirSync(dir).flatMap((n) => {
        const p = join(dir, n);
        return statSync(p).isDirectory() ? srcFiles(p) : /\.(ts|tsx)$/.test(n) ? [p] : [];
    });
}
// Comments are stripped, and only a property READ counts (`.field` or `?.field`): a type declaration
// (`field?: boolean`) or a mention in a comment is not a read.
const ALL_SRC = stripSlashComments(srcFiles(here('../src')).map((f) => readFileSync(f, 'utf8')).join('\n')
    .replace(/\/\*[\s\S]*?\*\//g, ''));
for (const f of ['answer_unavailable', 'unsupported_query', 'range_verses_without_commentary']) {
    test(`F3: frontend/src reads ${f}`, () => {
        assert.ok(new RegExp(`\\.${f}\\b`).test(ALL_SRC), `${f} is set by the backend and never read by the page`);
    });
}
// COPY: the badge rule of App.tsx ~707-722: verified, then refused with partial_match_sids, then Unverified.
// The COPY follows whichever shape the precondition found: '#30' puts "No Passage Quoted" (no evidence) first;
// 'F3' also puts a failed answer (answer_unavailable) and an unsupported reference there.
const badgeOld = (r) => r.verified ? 'Verified Source'
    : (r.refused && (r.partial_match_sids || []).length > 0) ? 'Partial Coverage' : 'Unverified';
const badge = BADGE_SHAPE === '#30'
    ? (r) => (r.evidence?.length ?? 0) === 0 ? 'No Passage Quoted' : badgeOld(r)
    : BADGE_SHAPE === 'F3'
        ? (r) => (r.answer_unavailable || r.unsupported_query || (r.evidence?.length ?? 0) === 0) ? 'No Passage Quoted' : badgeOld(r)
        : badgeOld;
test('F3: the "No relevant commentary found." response does not get "Verified Source"', (t) => {
    // verified is read from main.py's return, so a fix on either side (main.py or the badge rule) moves this test.
    const verified = /verified=True/.test(NO_COMMENTARY_TAIL.match(/verified=(True|False)/)?.[0] ?? '');
    const response = { answer: 'No relevant commentary found.', verified, evidence: [], citations: [] };
    // With neither badge shape found in App.tsx's code, the mirror below would judge a rule App.tsx no longer
    // has: fail here, not pass beside a failed precondition (cold review of d587196, I6 on the stack).
    assert.ok(BADGE_SHAPE !== null, 'App.tsx badge shape not recognised (labels moved or only in a comment): this test cannot read the rendered rule');
    assert.notEqual(badge(response), 'Verified Source', 'verified=True and evidence=[] wears the green badge');
    if (BADGE_SHAPE === '#30' || BADGE_SHAPE === 'F3') t.diagnostic(`fixed on this tree by #30's evidence-first badge (d8605be); main.py's return has verified=${verified ? 'True' : 'False'}`);
});
// EP (cold review of the third shape): evidence=[] alone sends both the '#30' and the 'F3' COPY to "No Passage
// Quoted", so the check above cannot tell them apart. This one gives passages back, so only F3's own terms move it.
test('F3: a failed answer, or a reference the page does not serve, does not wear a passage badge when passages came back', (t) => {
    assert.ok(BADGE_SHAPE !== null, 'App.tsx badge shape not recognised (labels moved or only in a comment): this test cannot read the rendered rule');
    const passage = [{ sentence_id: 'NUMBERS_10_5_S01', text: 'x' }];
    const cases = [
        ['answer_unavailable', { answer: 'x', verified: false, refused: true, evidence: passage, citations: [], answer_unavailable: true }],
        ['unsupported_query', { answer: 'x', verified: false, refused: false, evidence: passage, citations: [], unsupported_query: 'cross_chapter' }],
    ];
    for (const [field, r] of cases) {
        assert.equal(badge(r), 'No Passage Quoted', `${field} set and passages returned: the page shows "${badge(r)}"`);
    }
    if (BADGE_SHAPE === 'F3') t.diagnostic('fixed on this tree by F3 (#98, 34c5d5b): the badge reads answer_unavailable and unsupported_query');
});

// F8 (page half)
// VISITOR SEES: a visitor who IS signed in and reaches the signed-in daily limit reads the anonymous sentence:
//   "...exhausted your daily allowance of ten inquiries per day ... join our number by signing in ...".
//   The number is not theirs and they are already signed in.
// Source: App.tsx shows SEARCH_ERROR_SENTENCE.rate_limit (visibleText.ts) for every 429; main.py's
// custom_rate_limit_handler returns one text for both limits (RATE_LIMIT with anon_limit_key, AUTH_RATE_LIMIT).
// Written to pass on ANY honest fix: it needs only that visibleText.ts exports rateLimitSentence and that
// rateLimitSentence('signed_in') carries neither the anonymous number nor the sign-in ask.
// Backend half: backend/test_answer_path_faults.py F8 (it runs the registered handler).
test('F8: the page has one rate-limit sentence for signed-in and anonymous visitors', async () => {
    const VT = await import('../src/visibleText.ts');
    assert.equal(typeof VT.rateLimitSentence, 'function',
        'F8: the page has one rate-limit sentence for signed-in and anonymous visitors');
    const s = VT.rateLimitSentence('signed_in');
    assert.equal(typeof s, 'string');
    assert.ok(s.length > 20, `the signed-in sentence is empty or too short: ${JSON.stringify(s)}`);
    assert.ok(!/ten inquiries/i.test(s), `a signed-in visitor reads the anonymous number: ${JSON.stringify(s)}`);
    assert.ok(!/sign(ing)? in/i.test(s), `a signed-in visitor is asked to sign in: ${JSON.stringify(s)}`);
});
