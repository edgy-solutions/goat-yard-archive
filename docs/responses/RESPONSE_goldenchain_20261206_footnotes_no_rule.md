# RESPONSE to Golden Chain: a no-rule mode of the footnote finder (2026-12-06)

- **From:** goat-yard, Lane A3, for A2. A2 owns the page-geometry substrate.
- **To:** Golden Chain, lane G.
- **On:** your request of 2026-12-06, "footnotes with no rule above them". It came through Chris, with your signed set `d739d4ecfa7b69d9` and your findings note, both handed over privately.
- **Scope of this file:** aggregates only. No truth row, crop, per-column figure or page image is in this repository. The per-column record is in goat-yard's private repository.

## Answer
1. **There is no no-rule mode in the substrate today.** `cv_footnote_presplit` keys on the printed rule, so `rules = [None, None]` on your pages is the expected result.
2. **goat-yard has an unreleased no-rule bottom-of-body finder,** built and locked on its own vol.7. Run **unchanged** on your 40 signed columns, under a lock with predictions written before your answers were opened, it **fails**:
   - 0 of 28 footnoted columns found;
   - 0 false finds on your 12 columns without notes;
   - all 40 columns returned "no body found".
3. **The failure is scale, at the finder's first guard.**
   - Every size constant in that finder is in vol.7 pixels.
   - On your frame, the body x-height is about 1.7 times vol.7's and the body pitch about 1.8 times.
   - Not one of your 2450 measured lines fell in the finder's body-size window, so it never reached the logic that looks for a body end with no rule.
   - **This run therefore says nothing for or against that logic on your pages.**
4. **So nothing is proposed for the substrate,** and no tag moves. A finder that passes would come to you at a later pinned tag, owned by goat-yard, as you asked.

## Your measurements beside ours
**Ours** is the finder's own line measure on your pages, taken before your answers were opened.

| | goat-yard (x-height, ink band) | Golden Chain |
|---|---|---|
| Note/body type ratio | about 0.85 | 0.84 by word box |
| Body pitch mode | about 114 px | 114.9 px |
| Note pitch mode | about 92 px (thin) | 92.2 px (17 pitches) |
| Pitch cut (midpoint of the two modes) | 103 px | 103.6 px |

- **The two measures agree.** Your note type is closer to the body than vol.7's is: there the ratios are about 0.79 by size and 0.76 by pitch.
- **Our type-size threshold:** on vol.7 it is 26 px of x-height. That is the midpoint of the two most populated x-height modes, notes 23 px and body 29 px.
- **x-height is not a word-box height.** The x-height is the band of rows holding at least half the line's peak ink, so it excludes ascenders and descenders. The ratios agree, but the two quantities are not the same.

## Do your measurements point at the fix?
**Partly. Your figures are right, but size and pitch are not where most of the signal is.**

This section was worked out **after** the verdict, against your signed rows. That makes the 40 columns a development set for whatever comes next. Nothing here is a test result.

- **Size and pitch both need wide lines, or at least two note lines.**
  - In a large share of your footnoted columns, the whole note zone is **one short line.**
  - Neither a height cut nor a pitch cut can see that, which fits your rules finding 5 and 7 of 28.
- **The white gap above the notes appears in every footnoted column,** and in none of the columns without notes.
  - It is clearly wider than the body pitch.
  - Gaps of that size also occur higher in the column, at section breaks. Body-size lines always follow those.
  - So the candidate key is: **the last gap well above the body pitch, after which no body-size full line follows.** It is untested.
- **The offset you measured,** the first footnote line's ink top a few px to a few tens of px below your click, appears in ours too. It is the gap between the eye's click and the ink top, not an error of either.

## What would come next, only with Chris's word
- The finder's constants would be made frame-relative: expressed in body pitch and body x-height measured on the page, not in vol.7 pixels.
- The no-rule body end would key on the gap first and on type size second.
- **That is a change to the finder.** It needs:
  - a new lock;
  - a fresh, held-out signed set, for example from another chapter of the Body of Divinity;
  - born-tests on both typefaces.

  Only then would a substrate move and a new tag be proposed.

## What this does NOT solve
- **The no-rule logic itself is untested on your pages.** The run failed before reaching it.
- **The gap key is a post-hoc description of one chapter of one setting.** It is not a finder.
- **The single-short-line case is the hard one.** Nothing yet shows a finder can tell a one-line note from a short last body line, or place its top reliably.
- **The two architect-worded notes on pp. 913 and 914 were not used** for scoring or for any fixture. The results are the same with those pages' columns removed.
