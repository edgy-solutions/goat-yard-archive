# Cold review BI of F16 and F17 (page half) and its disposition

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Written 2026-12-22T20:54 CST.

**What was reviewed:** the F16 and F17 additions to `frontend/test/answerPathFaultsBC.test.mjs`, and their two sections in `docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md`, before their first commit (the branch was at d8195d9).

**Who reviewed:** a fresh agent that had not seen the files written. It was given the code and what each check is for, not Lane A1's conclusions. It ran mutants on scratch copies only. It used no system Python, deleted nothing, and edited no file in the worktree. Ruling 20261222b requires one cold review per piece of code, recorded with the commit; ruling 20261222e asks for one cold review, not a round per finding. The disposition below was not reviewed again.

**Where the F16 and F17 code came from:** F16 was written by implementer BG and F17 by implementer BH, each from a written spec. BH appended its block with a shell heredoc, against its spec; Lane A1 checked the block line by line (the one backslash in it is intact, and the size table matches the measurement log) before the review.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BI-1 | IMPORTANT, confirmed | F17 went green when `getOriginalDims` returned null for every volume. But ScanGallery.tsx:272 still scrolls by `(originalDims ? originalDims.h : 3800)`, against pages 5400 high, so the scroll lands in the wrong place. With this table, null is the only value that passes for volumes 4 and 8. | Fixed. A volume with no fixed size passes only if that exact 3800 line is gone. Mutant `return null;` now fails F17 for all nine volumes, naming the gallery. Stated limit: a replacement by another fixed number (5400, say) is not seen (mutant BM1b goes green). |
| BI-2 | IMPORTANT, confirmed | F16 judges a COPY of the split. The precondition guarded only two lines, so a fix at render time (one Markdown pass over the whole text, or stripping odd asterisks) left every precondition green and F16 red: a false fail. The header and doc claimed such a fix "turns precondition 3a red"; there is no 3a, and it did not. | Fixed. The first F16 precondition also pins the sha256 of the component's whole render region (TextWithVerses.tsx lines 144-225, from `export const TextWithVerses` to the end of `parts.map`). Both of BI's render mutants now turn it red, naming the lines. The claim is now true and is reworded: F16 never turns green on its own; whoever fixes it updates the copy and the digest in the same commit, and the reviewer judges the copy. |
| BI-3 | IMPORTANT, confirmed | `getOriginalDims` was rebuilt with `new Function` on the raw text, so a typed table inside it (a natural fix) could not be built: precondition red, F17 vacuously green. A table outside the function could not be built either. | Fixed for types: the function text goes through Node's own `stripTypeScriptTypes` (node:module) first, and the built function is called for volumes 1 to 9 at build time, so a free name fails the precondition, not F17. A typed table with nulls for 4 and 8 now builds and is judged (mutant BM4). Kept and stated: a table outside the function still cannot be built; the precondition goes red ("cannot judge"). |
| BI-4 | NIT, plausible | A trimmed piece starting "* " is a Markdown list bullet, not a printed asterisk. | Doc reworded: the asterisk is printed or read as a list bullet; the render was not run. |
| BI-5 | NIT, confirmed | The doc gave `getOriginalDims` as lines 451-464; it is 452-464. | Fixed. |
| BI-6 | NIT, confirmed | The F16 copy ignores the `renderMarkdown` flag. | Stated in the test header and the doc: every call site passes `renderMarkdown={true}` today (App.tsx:808; HighlightedContent.tsx:56, 65, 89); no test ties it. |

## What held
- Both F tests fail on the unmodified source with messages that name the inputs or the volumes. F17 names volumes 2, 3, 4, 5, 6, 8 and 9, not 1 or 7.
- The two F16 controls are real: no reference gives one piece; a reference gives two. The combined regex has no inner capture groups, so the copy splits as the component does.
- The F17 table is used correctly. The 1-pixel tolerance admits the 3425x5401 pages. The 6.7% and 1.9% in the doc match 3584/3360 and 3424/3360.
- The viewer precondition goes red when a viewer's size line changes. The end marker of `getOriginalDims` finds the right line. The run is offline.

## Runs after the disposition (network off, `unshare -rn`)
- Page file, plain run: exit 1. Tests 1, 2, 3, 7, 8, 9, 11 and 12 pass; 4 (F12), 5 (F14), 6 (F15), 10 (F16) and 13 (F17) fail, as before.
- Mutants, each on a scratch copy of the five files the test reads (`bi_mut.mjs`):

| Mutant | Change | 7 | 10 F16 | 11 | 12 | 13 F17 |
|---|---|---|---|---|---|---|
| BM0 | none | ok | fail | ok | ok | fail (2,3,4,5,6,8,9) |
| BM1 | `getOriginalDims` returns null | ok | fail | ok | ok | fail: all nine, gallery 3800 |
| BM1b | BM1, and the gallery's 3800 changed to 5400 | ok | fail | ok | ok | ok (stated limit) |
| BM2 | one ReactMarkdown pass over the whole text (BI's M2) | **fail** | fail | ok | ok | fail |
| BM3 | strip asterisks from odd pieces (BI's M3) | **fail** | fail | ok | ok | fail |
| BM4 | typed table, right sizes, null for 4 and 8 | ok | fail | ok | ok | fail: 4 and 8, gallery 3800 |
| BM4b | BM4, and the gallery scrolls by `img.naturalHeight` | ok | fail | ok | ok | **ok** |
| BM5 | table outside the function (BI's M6) | ok | fail | **fail** | ok | fail |

BM4b shows F17 can pass on a fix of a real shape. No mutant turned F16 green: by design it cannot turn green without its copy being updated.

## Does NOT solve
- F16 still judges a copy, and the render is still not run (no npm packages offline). The pinned digest makes any change to the render region read as "cannot judge", a correct fix included; it does not judge the fix.
- F17 reads the size the page scales by, not a drawn box. The size table is ground truth committed by hand from the PNG headers; if the scans change, it must be measured again.
- F17's gallery guard is one exact line; another fixed height in its place passes.
- A `getOriginalDims` that reads a name from outside itself cannot be judged.
- `stripTypeScriptTypes` is marked experimental in Node 22; if it is missing, the F17 precondition goes red.
- Which volumes the live site serves was not checked.
- The disposition was not cold-reviewed again (ruling 20261222e).
