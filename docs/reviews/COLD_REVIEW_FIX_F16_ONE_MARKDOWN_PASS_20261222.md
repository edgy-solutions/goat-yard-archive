# Cold reviews BT and BU: fix for F16 (an italic run that holds a reference shows bare asterisks)

Lane A1, 22 December 2026. Fault F16 is described in
`docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md` (PR #40). It is tested by test 10 of
`frontend/test/answerPathFaultsBC.test.mjs` on that branch, with preconditions 7, 8 and 9. That test file is not on
`release-0.4.0`.

Lane A1 wrote the fix. Two cold reviewers read it without having seen it written:
- **BT** read the first version.
- **BU** read the version with BT's findings acted on. BU was not shown BT's findings.

Each reviewer built its own offline render comparison: old (a617c64) and new, bundled with esbuild and rendered to
static HTML with react-dom/server. Each ran it over the vision-model markdown of volumes 1 and 7, by line and by
paragraph, and each ran the page test file on a copy of the tree.

## What a visitor sees

Before, the text was cut at each Bible reference and footnote mark, and each plain piece went to its own Markdown
render. An italic run around a reference lost its pair of `*`: the visitor saw `*as in Matt. v. 3 and elsewhere*` with
both asterisks bare. A piece that began "4. " or "- " after a reference became a list of its own: "Acts vii. 2. 4.
mention" broke the line and showed the 4 as a list marker.

After, the whole text is one Markdown render. Each reference and footnote mark goes in as a placeholder link, and
the `a` renderer puts the hover or the footnote mark back. Over the vision-model markdown of volumes 1 and 7 (the text
ingest stores for the reader), Lane A1's comparison and BU's agree:
- 37 of 17,870 lines differ, all better. 10 gain italics in place of bare asterisks. 24 lose a stray list. In 3, a
  footnote mark or reference sits inside its list item, where before it sat just outside.
- 197 of 11,217 paragraphs differ. They are the same 37, plus 160 whose footnote lines end in two spaces and now break
  the line there, as Markdown writes it.
- 0 worse. No reference or footnote mark is lost or added, no image appears, and no bare `*` is added.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BT-1 | IMPORTANT, confirmed | A reference's leading space (`[1-3]?\s?` in the pattern) went into the token. So "- Matt. v. 3" lost its list item, and "word *Matt. v. 3* tail" did not pair. 0 hits in the corpus. | Fixed. The space stays in the Markdown text, and the token is stored without it. A visible shift follows: that space now sits before the underline, not inside it. The hover's lookup is unchanged, because the backend strips the reference. |
| BT-2 | IMPORTANT, confirmed | A reference inside a code span showed the placeholder text. | Fixed. A `code` renderer puts the reference element back inside code. |
| BT-3 | NIT, confirmed | `![alt](Matt. v. 3)` now makes an image. Also, `\\!` (an escaped backslash, then `!`) was read as an escaped `!`. | `\\!` fixed: the rule counts backslashes. The image case is left and stated (see BU-2). |
| BT-4 | NIT, confirmed | Model text `[x](#twv-token-0)` was swapped for the real reference. | Fixed. The placeholder's mark is one the text does not hold. |
| BT-5 | NIT | `renderToken` was called twice per token, and its body keeps the old 16-space indent. | `isToken` predicate added. The indent is left (see BU-5). |
| BT-6 | NIT | The test copy's comment gave the wrong lines. | Fixed. The patch script computes the lines from the file. |
| BT-7 | IMPORTANT (test), confirmed | Test 10 runs only the copy. The new test file passes 8, 9 and 10 on the old component, and only test 7's sha256 ties the copy to the code. | Stated under "Does NOT solve" here and in the PR. The render comparison is the behavioural evidence, and it is not committed: it reads the Gill text on the lane machine. |
| BT-8 | NIT | The control did not pin the `\!` or code-span cases. | The control now pins `\!`, `\\!`, a lone `\`, `\\`, the list item, and the mark collision. Code is outside the copy and is stated. |
| BU-1 | NIT, confirmed | A backslash glued to a reference (`back\Matt. v. 3`) escaped the placeholder's `[` and showed the placeholder text. | Fixed after BU. A lone backslash there is written `&#92;`. **Unreviewed.** |
| BU-2 | NIT, confirmed | A placeholder inside a link destination, image alt, tilde-fence info line or autolink is not a link. The visitor sees `%5Bref%5D(...)` in an address. 10 of 6,000 fuzz strings; 0 in the corpus. Also: a link label (`[x]` with a definition) just before a reference. | Left, and stated. Only model text could write these, and the old code broke them in its own way. |
| BU-3 | NIT, confirmed | A literal `&#33;` in code just before a reference showed as `!`. | Fixed after BU. Only the character this code rewrote is restored. **Unreviewed.** |
| BU-4 | NIT, not a regression | `*Matt. v. 3*word` does not pair, because a placeholder starts with `[` and ends with `)`. The old code did not pair it either. | Left. 0 in the corpus. |
| BU-5 | NIT | The 16-space indent in `renderToken`. | Left, to keep the diff readable. Reindenting would also move test 7's sha256. |
| BU-6 | IMPORTANT (test), confirmed | Same as BT-7. BU suggests a test that renders the real component. | Same disposition as BT-7. A render test would need the bundler in the test run, and the page test file uses only Node built-ins today. |

**After BU.** The BU-1 and BU-3 fixes change the component after the last review, and they are not reviewed. Lane A1
reran on the final file:
- the probes, including BU-1 and BU-3;
- the comparison by line and by paragraph: the same 37 and 197, and 0 worse;
- the page tests: 7 to 10 pass with the updated copy, and 7 fails on the base;
- tsc: 0 errors.

**What held, per both:**
- No crash on an unknown index.
- urlTransform keeps the placeholder address.
- The `!` rule holds.
- References inside code are restored.
- 0 worse differences.
- `renderMarkdown={false}` is unchanged (BU: 6,000 fuzz strings).
- No React warnings.

**Raw OCR pages.** The Tesseract `.md` pages (1,841 files) are page text inside one code fence. Before, the fence
closed at the first reference. Now the page stays one code block, with its references as hovers. BU confirmed that
ingest reads only the vision-model folder (`pipeline/scripts/ingest.py:183-200`, `1296-1299`), so these pages do not
reach a visitor.

## The page test's copy

The test file pins the render region's sha256 and copies the split. #40 says the fix updates both in the same commit.
The file is not on `release-0.4.0`, so this branch cannot carry the update. It goes into the 0.4.0 rehearsal (#38),
in the merge commit that brings this fix in. The update has three parts:
- the new sha256;
- a `markdownPieces` copy of the one-source builder;
- control 9, rewritten to pin the placeholder text.

BU judged the copy faithful and the control sound.

## Does NOT solve

- Test 10 sees only the copy (BT-7, BU-6). Nothing committed renders the component.
- BU-2: a reference inside another construct's syntax shows a placeholder address. Model text only; 0 in the corpus.
- BU-4: an asterisk glued to letters around a reference does not pair, as before.
- Nothing was rendered in a browser.
