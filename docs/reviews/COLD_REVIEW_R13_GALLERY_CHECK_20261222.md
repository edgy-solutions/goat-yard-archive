# Cold review BV, part E: the gallery check in test_highlightBoxes.ts (R13)

Lane A1, 22 December 2026.

R13 is a finding from the 0.4.0 rehearsal. Before 7af48d8, the gallery test in
`frontend/tests/test_highlightBoxes.ts` failed whenever ScanGallery.tsx contained the word "scan". PR #51
(fix F18) adds the note "This page scan could not be loaded.", so the test failed even though nothing read the
raw `scan` field. Chris's ruling of 22 December (20261222h): "fix the test, not the wording. It checks for a
read of the scan field, not for the word ... with a mutant showing it still fails on a real read."

The change is made here, in #28, because release-0.4.0 has no copy of this test and #51 cannot carry it.

Commit 7af48d8 made the first change. Cold reviewer BV then read it, as part E of a joint review of the
changes made after cold review (#51, #55, #56, #59, this check, and the rehearsal union). BV read the code
without having seen it written.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BV-9 | IMPORTANT for the test's purpose, confirmed by running | The check missed several real reads: `{ scan = null }` and `{ a, scan = [] }` (a default value), `'scan' in x`, `x.hasOwnProperty('scan')`, `Reflect.get(x, 'scan')`, a key held in a variable (`const k = 'scan'; x[k]`) and `Object.entries(x).find(([k]) => k === "scan")`. | Fixed in the follow-up commit. Any quoted string that is exactly `scan` now counts as a read, which catches every listed form. `=` joins the characters allowed after a name in braces. The prop form is narrowed to `scan={`, with no space before `=`. |
| BV-10 | NIT, confirmed by running | Some text a visitor sees still fails the check: a comma or full stop right before the word ("Page 5, scan: not loaded", ". scan unavailable") or a file name ending ".scan". A local `let scan = {}` also failed. | Partly fixed: `let scan = {}` now passes, because the prop branch needs `scan={` with no space. The rest is left as is and stated in the test's comment. The check fails closed: it can only fail on such wording, never pass over a read. The wording that #51 actually adds passes. |

What held, per BV: the common forms were caught (member, optional member, bracket with a literal, destructuring,
destructuring with a rename, spaced member), and the #51 gallery passed.

## Mutant run after the fix (Lane A1)

The script `mut_r13_v2.sh` copies the tree's `frontend/src` and `frontend/tests`, adds one line to
ScanGallery.tsx (or swaps in the #51 gallery), and runs the test file offline (`unshare -rn`). A read must fail
exactly the gallery test (9/10). A control must pass 10/10.

| Kind | Case | Result |
|---|---|---|
| control | the tree unchanged | 10/10 |
| control | the #51 gallery, with its note | 10/10 |
| control | `"Page scan"`, `"scan-note"`, `rescan`, `.scanBoxes`, `let scan = {};` | 10/10 each |
| read | `.scan`, `?.scan`, `['scan']`, `. scan` with spaces | 9/10 each |
| read | `{ scan }`, `{ boxes: b0, scan: raw }`, `{ scan = null }`, `{ boxes: b1, scan = [] }` | 9/10 each |
| read | `'scan' in`, `hasOwnProperty('scan')`, `Reflect.get(x, 'scan')`, `const k = 'scan'; x[k]`, `Object.entries(x).find(([k]) => k === "scan")` | 9/10 each |

20 of 20 behaved as intended. The same script run on the 7af48d8 check gave 7 of the 13 reads 10/10, so all 7
were missed: both default-value forms, `in`, `hasOwnProperty`, `Reflect.get`, the variable key and
`Object.entries`. It also failed the `let scan = {}` control (9/10).

## Does NOT solve

- A key built from pieces (`'sc' + 'an'`, a template with a substitution) is not caught. The check reads text,
  not code. A test that parses the file could catch it, but that would be a larger change than this ruling asks.
- Visitor text with a comma or full stop right before "scan" fails the check (BV-10, above). Whoever writes such
  wording must reword it or change the check.
- The follow-up itself has not been cold reviewed yet. Review BW is asked for and will be recorded here.
