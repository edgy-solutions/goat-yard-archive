# Cold review BO: fix for F17 (highlight boxes scaled by a wrong fixed scan size)

Lane A1, 22 December 2026. Fault F17 is described in
`docs/reviews/ANSWER_PATH_READTHROUGH_0_4_0_20261222.md` (PR #40). It is tested by test 13 of
`frontend/test/answerPathFaultsBC.test.mjs` on that branch, with preconditions 11 and 12.

Lane A1 wrote the fix. Cold reviewer BO read it without having seen it written. BO read App.tsx,
ScanViewer.tsx, ScanGallery.tsx and pipeline/scripts/setup_minio.py, measured every page PNG's size from its
header bytes, and ran the #40 test file against a copy of the tree.

## Findings and what was done

| # | Rating | Finding | Disposition |
|---|---|---|---|
| BO-1 | NIT, confirmed | ScanViewer.tsx is not mounted anywhere. App.tsx uses only ScanGallery, so the fix is exercised only through the gallery. ScanViewer already scales by natural size when given null. | None needed. Recorded. |
| BO-2 | NIT, confirmed | The fixed fallbacks left in the gallery's draw (`\|\| 2500`, `\|\| 3800`) and the new `\|\| 5400` in its scroll run only when the image has no natural size. The draw waits for `loaded` and the scroll waits for the page to settle, so this matters only for a broken image, where nothing is drawn. | Left as is. The `\|\| 2500` line is pinned exactly by precondition 12. |
| BO-3 | NIT, plausible | ScanViewer can draw once with the previous image's size when its address changes. This predates the fix, and that viewer is unused (BO-1). | Left as is. |
| BO-4 | NIT, confirmed | `void ev; return null as ...` compiles under `noUnusedParameters`, but the function is now a constant. | Left as is. The signature keeps the call site, the memo, and the line the test locates unchanged. A later per-page size from metadata could go back in here. |
| BO-5 | NIT, confirmed | Test 13 passes when the function returns null and the exact 3800 line is gone. It cannot see that the viewers really scale by natural size, or a different fixed number put in place of 3800. | Recorded under "Does NOT solve". |

What held, per BO: with null, every draw, resize and scroll path scales by the image's own size. The
fallbacks guard against NaN and divide-by-zero. setup_minio.py uploads the PNGs unchanged (`fput_object`, no
resize or re-encode). No fixed size can be right. Header census of the page scans (counts are pages):

| Volume | Width x height |
|---|---|
| 1, 3 | 3584 x 5400 |
| 2, 5, 6, 9 | 3424 x 5400 (vol 5: also 2 pages at 3425 x 5401) |
| 4 | 3424 x 5400 (496), 3584 x 5400 (200), 3425 x 5401 (1) |
| 7 | 3360 x 5400 (877), 3361 x 5401 (1) |
| 8 | 3360 x 5400 (865), 3424 x 5400 (3), 3361 x 5401 (1) |

The old table gave 3584 for volume 1 and 3360 for every other volume. That is wrong for volumes 2 to 6 and 9,
and for some pages of volume 8. On a 3424-wide page, scaling as if it were 3360 wide makes each box about 1.9%
too wide and moves it right by 1.9% of its distance from the left edge. On a 3584-wide page in volume 3 or 4,
the error is about 6.7%: near the right margin the box is about 220 scan pixels off, which is several words. Heights were
already right, since every scan is 5400 high.

## Checks run

- `#40` test file against a copy of this tree, offline (`unshare -rn`): tests 11 and 12 (preconditions) and 13
  (F17) pass. Tests 4, 5, 6, 10 and 16 still fail. They are F12, F14, F15, F16 and F18, which have separate fixes.
- `tsc --noEmit -p tsconfig.json`, offline, with node_modules from an identical lockfile: 0 errors, both on this
  tree and on its base a617c64.
- No non-ASCII in added lines. No saved secrets in the changed files.

## Does NOT solve

- That the box coordinates are in the same pixels as the served scans is a premise, not proven here. The OCR
  files are not on this machine. BO rated it plausible.
- Test 13 reads source text. No browser rendered the boxes over a real page.
- The served scans were not checked on live. The claim that they equal the measured PNGs rests on
  setup_minio.py in the repo.
- ScanViewer is unused and was not changed (BO-1, BO-3).
