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
// ids are the comma-separated contents; if none resolves to evidence the render returns null (here ''),
// else a citation pill. Other parts go through the REAL stripSentenceIds. If a fix moves this render into a
// module, this test should import that module instead of mirroring.
function visibleText(answer, evidence) {
    return answer.split('\n').map((line) => line.split(SPLIT_RE).map((part) => {
        if (part.match(MATCH_RE)) {
            const ids = part.replace(/^\[+|\]+$/g, '').split(',').map((s) => s.trim()).filter(Boolean);
            const hit = ids.some((id) => evidence.find((ev) => ev.sentence_data?.some((s) => s.sentence_id === id)));
            return hit ? '<PILL>' : '';          // App.tsx returns null when nothing matches
        }
        return stripSentenceIds(part);
    }).join('')).join('\n');
}

// The badge pieces, in order, for the two shapes App.tsx has had. #30 (d8605be) tests evidence length first.
const BADGE_ORDER_OLD = ['{response.verified ? (', '✓ Verified Source',
    ') : response.refused && (response.partial_match_sids?.length ?? 0) > 0 ? (', 'Partial Coverage',
    ') : (', '⚠️ Unverified'];
const BADGE_ORDER_NEW = ['{(response.evidence?.length ?? 0) === 0 ? (', 'No Passage Quoted',
    ') : response.verified ? (', '✓ Verified Source',
    ') : response.refused && (response.partial_match_sids?.length ?? 0) > 0 ? (', 'Partial Coverage',
    ') : (', '⚠️ Unverified'];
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
const BADGE_SHAPE = OLD_FOUND && !NEW_FOUND ? 'pre-#30' : NEW_FOUND && !OLD_FOUND ? '#30' : null;

// ---------------------------------------------------------------------------------------------
test('PRECONDITION: App.tsx has the answer split and match regexes', () => {
    assert.ok(SPLIT_RE, 'split regex not found in App.tsx');
    assert.ok(MATCH_RE, 'match regex not found in App.tsx');
    assert.ok(APP.includes('hasMatch'), 'the hasMatch branch is gone');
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
    // The badge COPY below is valid only while App.tsx has exactly one of the two known orders. Any other
    // change to the badge makes this precondition fail, and the COPY must be updated with it.
    assert.ok(BADGE_SHAPE, `badge order: pre-#30 found=${OLD_FOUND}, #30 found=${NEW_FOUND}; exactly one must be`);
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
const readable = (s) => s.normalize('NFKC').replace(/\p{Cf}/gu, '').replace(/[\s\p{Z}]+/gu, ' ');
const VF_RE = /verification\s*failed/i;
const MISSING_RE = /missing\s*:/i;
// What `search` gives SearchResponse after the failure block must be `answer` itself (cold review of d27c29c, I-2).
// Read by text: the first `return SearchResponse(` after the block must hold `answer=answer` at its own bracket
// depth, before its closing bracket. A write to `answer` before the block is not read (stated, N-3), and a name
// bound in a branch is judged by the backend half.
function responseProblem(lines, from) {
    const code = lines.slice(from).join('\n');
    const at = code.search(/\breturn\s+SearchResponse\s*\(/);
    if (at < 0) return 'no return SearchResponse after the block';
    const open = code.indexOf('(', at);
    let depth = 0, piece = '', args = [], q = null;
    for (let k = open; k < code.length; k++) {
        const c = code[k];
        if (q) { piece += c; if (c === '\\') { piece += code[++k] ?? ''; } else if (c === q) q = null; continue; }
        if (c === '#') { while (k < code.length && code[k] !== '\n') k++; continue; }
        if (c === '"' || c === "'") { q = c; piece += c; continue; }
        if ('([{'.includes(c)) { depth++; if (depth > 1) piece += c; continue; }
        if (')]}'.includes(c)) { depth--; if (depth === 0) { args.push(piece); break; } piece += c; continue; }
        if (c === ',' && depth === 1) { args.push(piece); piece = ''; continue; }
        piece += c;
    }
    const lineNo = from + code.slice(0, at).split('\n').length;
    if (args.some((a) => /^\s*answer\s*=\s*answer\s*$/.test(a))) return null;
    const given = args.map((a) => a.trim()).find((a) => /^answer\s*=/.test(a));
    return `main.py sends ${given ? given.replace(/^answer\s*=\s*/, '') : 'no answer='} at line ${lineNo}, not the answer the block fixes`;
}
test('F2: the visible text has no "Verification Failed", no "Missing:", no "[\'\']"', (t) => {
    assert.ok(SPLIT_RE && MATCH_RE);
    const mainLines = MAIN_PY.split('\n');
    const blockAt = mainLines.findIndex((l) => /^\s*if "Verification Failed:" in answer:/.test(l));
    if (blockAt >= 0) {
        let end = blockAt + 1;
        const ind0 = mainLines[blockAt].match(/^\s*/)[0].length;
        while (end < mainLines.length && (mainLines[end].trim() === '' || mainLines[end].match(/^\s*/)[0].length > ind0)) end++;
        const wrong = responseProblem(mainLines, end);
        assert.equal(wrong, null, String(wrong));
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
    const i = vf.findIndex((l) => /^\s*if "Verification Failed:" in answer:/.test(l));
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
// VISITOR SEES: "No relevant commentary found." (or "Gill's commentary has no entry for X.") under a green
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
// The COPY follows whichever shape the precondition found: '#30' puts "No Passage Quoted" (no evidence) first.
const badgeOld = (r) => r.verified ? 'Verified Source'
    : (r.refused && (r.partial_match_sids || []).length > 0) ? 'Partial Coverage' : 'Unverified';
const badge = BADGE_SHAPE === '#30'
    ? (r) => (r.evidence?.length ?? 0) === 0 ? 'No Passage Quoted' : badgeOld(r)
    : badgeOld;
test('F3: the "No relevant commentary found." response does not get "Verified Source"', (t) => {
    // verified is read from main.py's return, so a fix on either side (main.py or the badge rule) moves this test.
    const verified = /verified=True/.test(NO_COMMENTARY_TAIL.match(/verified=(True|False)/)?.[0] ?? '');
    const response = { answer: 'No relevant commentary found.', verified, evidence: [], citations: [] };
    // With neither badge shape found in App.tsx's code, the mirror below would judge a rule App.tsx no longer
    // has: fail here, not pass beside a failed precondition (cold review of d587196, I6 on the stack).
    assert.ok(BADGE_SHAPE !== null, 'App.tsx badge shape not recognised (labels moved or only in a comment): this test cannot read the rendered rule');
    assert.notEqual(badge(response), 'Verified Source', 'verified=True and evidence=[] wears the green badge');
    if (BADGE_SHAPE === '#30') t.diagnostic(`fixed on this tree by #30 (d8605be): evidence-first badge; main.py's return has verified=${verified ? 'True' : 'False'}`);
});
