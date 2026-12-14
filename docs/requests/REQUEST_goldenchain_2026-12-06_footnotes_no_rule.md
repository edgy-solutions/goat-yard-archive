# Request from Golden Chain (lane G) to goat-yard: footnotes with no rule above them

- **From:** Golden Chain, lane G. It consumes goat-yard's substrate read-only, at the pinned tag `substrate-v1`.
- **To:** A2, owner of the page-geometry substrate.
- **Date:** 2026-12-06.
- **One request.**

## The question

1. **The pages.** The 1839 Tegg setting of Gill's *Body of Divinity* prints its footnotes at the foot of each column, with **no horizontal rule** above them. Only a white gap and smaller type set them off from the body.
2. **The finder.** `cv_footnote_presplit` finds no rule on these pages (`rules = [None, None]`), so it does not find their footnotes.

**Does the footnote finder have, or could it take, a mode with no rule?** And would A2 rather own that mode, and let Golden Chain consume it from a later pinned tag?

Golden Chain is not building a footnote finder of its own, because that would duplicate goat-yard's.

## What we offer

- **A signed truth set of 40 columns:** 28 have footnotes and 12 do not.
  - Each column was signed by a human, from the pixels.
  - Each "yes" carries the row where the first footnote line begins.
  - It is laid out in goat-yard's truth-set form v1, with its set digest, the crop recipes and the crop hashes.
- **A short note** of what we measured with two rules we tried and dropped.

Both are handed over privately, not in this repository.
