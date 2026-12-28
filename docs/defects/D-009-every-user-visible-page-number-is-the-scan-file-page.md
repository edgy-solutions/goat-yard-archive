# D-009 — every user-visible page number is the scan-FILE page; users must see the PRINTED page

**Status**: fixed on branch `release-0.3.4`, 2026-11-22 (unreleased, not
deployed, frontend not yet built -- see *What this fix does NOT solve*).
Scheduled for 0.3.4 by ruling (Chris, 2026-11-15): *users see
the printed page of the BSB volume, never the scan-file page.* Scope and
acceptance are [§5 of the 0.3.4 scope](../releases/0.3.4.md), alongside
[D-008](D-008-viewer-opens-on-the-page-before-the-citation.md).
**Found**: 2026-11-15, from the same Genesis 2:15 panel that produced D-008.
**Affects**: 0.3.0, 0.3.2 and 0.3.3 identically — the number is born in
`backend/gill_search.py` and rendered by a `frontend/` that is byte-identical
from tag `0.3.0` to `release-0.3.3`. **Pre-existing on production, not a 0.3.3
regression.**
**User-visible**: yes, on every answer, in seven places, with no flag set.

## What happens

`gill_search.py:343` builds the citation string `[Vol {vol}, p. {page}]` from
`page_number`, which `ingest.py:1030` writes from `parse_page_info`'s parse of
the **filename** (`page106_image1.png`). That number is the scan file's index,
not the number printed on the leaf.

For volume 1 the printed page is `file - 88`. So the panel's `p. 106` is
printed page **18**, and the viewer badge's `PAGE 105` is printed **17**.

This is also why the scan URL resolves: the citation string and
`/scans/vol1_page106_image1.png` come from the same field in the same frame, so
they cannot disagree. The number is internally consistent and **not citable** —
a reader who opens Gill vol. 1 at p. 106 does not find Genesis 2:15.

## Every place the file page reaches a user

Read from the code, 2026-11-15. All of these render the file page today:

| where | code | shows |
|---|---|---|
| evidence panel citation | `App.tsx:799` ← `ev.citation` ← `gill_search.py:343` | `Vol 1, p. 106` |
| viewer badge | `App.tsx:949` | `Vol. 1 — Page 105` |
| gallery per-scan label | `ScanGallery.tsx:101` | `Page 105` |
| scan `alt` text | `ScanGallery.tsx:110` | `Page 105` — screen readers |
| hover titles | `App.tsx:692-693`, `App.tsx:761` | `View Source: [Vol 1, p. 106]` |
| citations array | `main.py:1108` → `App.tsx:821` | the same strings |
| dev fixture | `frontend/src/mock_data.ts:7` | `[Vol 1, p. 287]` |

## The channel rendering cannot fix

**The answer LM is handed the file page inside its context.** `bot.py:1016-1020`
writes `citation_tag` into `formatted_context`, and the `GillSignature` input
field says the context is *"tagged with Sentence IDs and [Vol, Page]
citations"* (`bot.py:984`). The prompt tells the model to cite with inline
SIDs, not `p.` strings, so in practice the prose does not carry page
numbers — but **the number is in the model's input**, and any draw that echoes
it produces a file page inside generated prose, downstream of every render fix.

Changing that tag is a **prompt-surface** change, gated by the standing rule
that a prompt edit can move the verbatim boundary and regress `verified`. So
either the tag carries the printed page under that gate, or a check asserts the
answer prose contains no `p. <n>` string. **Named, not decided.**

## The mapping does not exist yet

Searched 2026-11-15: **no `printed_page`, `page_offset`, `PAGE_OFFSET` or page
`-88` exists anywhere in the repository** — not in `backend/`, not in
`pipeline/scripts/`, not in the chart. Volume 1's offset of 88 is a lane fact
carried in notes and handoffs. There is nothing to generalize from and nothing
to copy: the per-volume mapping has to be **created**, and the other served
volume's offset **does not exist**.

It must be derived by a stated rule, not pinned as a number somebody
remembered: read the printed number in the **running head** of a sample of that
volume's scans, recorded as readings with the file page beside each; solve for
the offset and require it to be **constant across the sample** — a sample
yielding two offsets means a discontinuity (inserted plate, numbering restart)
and a single integer is the wrong model, which must be said rather than
averaged; record the offset with the volume, its derivation sample and the
date.

**Front matter needs a third state, not a number.** Pages whose printed number
is roman, or absent, have no arabic printed page, and no integer offset covers
them: `file 1 - 88` is negative. The mapping is a **function with a declared
domain**; a page outside that domain renders as what it is — the roman numeral,
or front matter with no number — **never a clamped 1, never a negative, never a
silently substituted file page**. A system with no "this page has no printed
number" channel turns an honest gap into a fabricated citation.

## Acceptance (from the 0.3.4 scope)

- Every row of the table renders the printed page, or renders no page number at
  all. One record may not carry a true and a false statement about one page.
- The response carries both numbers under **distinct names** (`page` stays the
  file page for the scan lookup; the printed page is its own field). No
  consumer infers one from the other by arithmetic at the call site.
- The mapping lives in **one named place, keyed by volume**, with its
  derivation sample and date beside it, returning a typed "no printed number"
  for front matter.
- **Born-tests, per volume**: expected printed numbers are *recorded readings
  of the running head*, never values computed by the mapping under test — a
  test that derives its expectation from the code it checks proves nothing.
  Assert the **count** of sampled pages, so a sample that silently shrinks
  reads as a failure rather than as silence. At least one front-matter page per
  volume, asserting the no-number state.
- The scan URL still resolves from the file page after the split, with a test
  that says so.
- The dev fixture is updated with it, or it teaches the next reader the old
  contract.

## What this entry does NOT establish

- **Not** that `-88` is right for volume 1 beyond the pages this lane has read.
  It is a lane fact with no recorded derivation sample in the repo; this entry
  schedules the derivation, it does not supply it.
- **Not** anything about the second served volume. Its offset is unknown, and
  assuming 88 would be exactly the "number somebody remembered" the acceptance
  forbids.
- **Not** that the file page should disappear. Internals keep file pages
  exactly as now; the scan lookup depends on them. Only the rendering changes.
- **Not** a fix for the viewer landing on the wrong page, which is
  [D-008](D-008-viewer-opens-on-the-page-before-the-citation.md). Correcting
  the number on a page the reader should not be looking at trades one wrong
  statement for another.

## Fixed in 0.3.4 — what was decided

Lane A1, 2026-11-22, on `release-0.3.4`. No model calls were involved in the
derivation or the fix.

**The mapping.** `backend/printed_pages.py` is the one named place. Keyed by
volume, each entry carrying its offset, its domain and the derivation prose
beside it:

| volume | offset | file pages | printed pages |
|---|---|---|---|
| 1 | 88 | 90–959 | 2–871 |
| 7 | 26 | 28–881 | 2–855 |

**Volume 7's offset is 26, not 88.** Assuming volume 1's number — the error
this entry named — would have put every volume-7 citation 62 pages wrong.

**The third state is typed, not clamped.** `resolve()` returns
`PrintedPage(printed, basis)` where `printed` is `None` for front matter, back
matter, an unmapped volume or an invalid file page, and `basis` names which.
It never raises, never clamps to 1, never returns a negative, and never
substitutes the file page. `citation()` renders `[Vol 1, p. 18]` or
`[Vol 1, front matter]` — there is no form of that string that shows the file
page. Import-time guards refuse a volume whose domain would render a
non-positive printed page at its own first leaf.

**How the offsets were derived.** Not remembered, and not read by a model. The
ingestion pipeline's own Tesseract word boxes
(`dr-voluminous: commentary/<volume>/pageNNN_imageM_ocr.json`) are a recorded
read of the pixels by a tool that knows nothing about any offset, so it cannot
be the mapping agreeing with itself. The stated rule: the running head is the
topmost text line; the page number is the integer-shaped token at the **outer
margin**, told apart from the chapter/verse numerals in the same head
(`CH. I. V. 3.`) by the **ratio** of the gap to its inboard neighbour, not by a
pixel threshold; a page whose margins do not discriminate **abstains** rather
than guessing. `offset = file_page - printed_page`.

A margin-position-only rule was written first and discarded before it ran: the
head of volume 1 file 100 reads `12 GENESIS. CH.I. V. 3.`, so both margins hold
integer-shaped tokens and that rule would have abstained on nearly every body
page.

**The census, over all 1,842 pages of both volumes** (recorded in
`backend/data/printed_page_readings.json` under `census`):

| | vol 1 | vol 7 |
|---|---|---|
| pages with OCR | 960 | 882 |
| readings resolved / abstained | 781 / 179 | 787 / 95 |
| agreeing with the offset | 655 (83.9% of resolved) | 703 (89.3%) |
| longest contiguous non-modal run | **1 page** | **2 pages** |
| agreement in the 20 pages below the domain | 0.0 | 0.0 |
| agreement in the 20 pages above the domain | 0.0 | 0.0 |

**The run length is the test that could have come back the other way.** A
numbering discontinuity — an inserted plate, a restart at a new book — produces
a **contiguous run** at a different offset. A digit misread produces isolated
singletons. The longest contiguous non-modal run is 1 page in volume 1 and 2 in
volume 7, so neither volume has a discontinuity and a single integer is the
right model for both. Had a long run turned up, this entry's instruction was to
say so rather than average it.

**The domain boundaries are evidenced on both sides, not inferred.** Agreement
is 0.0 in the twenty pages below each domain and 0.0 above it, and the leaf
immediately below each domain reads `AN EXPOSITION` in both volumes — an
unnumbered title leaf. So printed page 1 is that leaf and the arabic sequence
genuinely begins at printed 2. Volume 7's front matter reads roman
(`xviii THE PREFACE.`), which is what shows the third state is a state rather
than a missing number.

**Where the number is rendered.** Four of the seven sites get the printed page
for free: they render the server's `citation` string, which now comes from
`printed_pages.citation()`. The three that compute their own label — the
gallery leaf caption, its `alt` text and the viewer badge — are served the
mapping as `page_mappings` on the response and resolve it through
`frontend/src/printedPages.ts`, which **holds no offsets and must never gain
one**. The mapping is per volume rather than per row because the gallery
renders one leaf either side of the citation and the scroll tracker reports
whichever file page is visible: a lookup built from the evidence rows alone
would blank or mislabel exactly the pages a reader scrolls to. The dev fixture
in `mock_data.ts` was updated with it.

`page` stays the scan **file** page everywhere — it resolves the PNG URL, the
gallery element ids and the images-loaded map. `printed_page` and
`printed_page_basis` are their own fields. No consumer does the arithmetic.

**Born-test**: `backend/test_printed_pages.py`, 29/29. Every expected printed
number is a recorded reading, never a value computed by the mapping under test.
Body fixtures were selected **by position only** — every Nth file page across
the domain, blind to whether the reading agrees — because fixtures chosen
*because* they agree would be the hypothesis rather than a test of it. `agrees`
is recorded as an outcome, and all three populations are counted: 19 agreeing,
3 misread, 2 abstained for volume 1; 16, 4 and 4 for volume 7. The offset is
also **recomputed from the readings** inside the suite and required to equal
the constant the module carries, which is the one assertion that can fail if
the offset itself is wrong.

**Proved by mutation**: `backend/mutate_d009_born_test.py`, 19/19 — 15 caught
by the named test, 2 refused by an import-time guard before any test ran, 1 by
the collected-count assertion, 1 inert by design.

## What this fix does NOT solve

- **Not** a per-page verification. The offset is supported by hundreds of
  agreeing readings and by the absence of a contiguous alternative. Counted
  over **pages**, not over resolved readings: 305 of volume 1's 960 pages
  (31.8%) and 179 of volume 7's 882 (20.3%) produced no agreeing reading —
  they abstained or were misread — and nothing here establishes the printed
  number on those pages individually. The share quoted as 83.9% / 89.3% above
  is of **resolved readings**, which is the smaller denominator; both numbers
  are stated because only one of them is the agreement rate per page.
- **Not** the answer LM being handed the file page in its prompt input.
  `bot.py:1016-1020` still writes `citation_tag` into `formatted_context`.
  That remains **named, not decided**, for the reason stated above: it is a
  prompt-surface change gated by the standing rule that a prompt edit can move
  the verbatim boundary and regress `verified`.
- **Not** the volumes nobody mapped. Volumes other than 1 and 7 resolve to
  `volume-not-mapped` and render no page number. `mapped_volumes()` exists so
  a caller can assert coverage loudly rather than discover it as a blank label.
- **Not** D-008. The viewer still opens on the leaf before the citation; this
  only corrects the number shown. Correcting the number on a page the reader
  should not be looking at trades one wrong statement for another.
- **Not** verified in a browser or a build. The frontend was **not typechecked
  and not built** in this session — `frontend/node_modules` does not exist and
  installing it overnight was not in scope. The TypeScript changes are asserted
  as source text only. **The 0.3.4 gate run has to build the frontend image and
  look at a real answer panel.** `backend/gill_search.py` likewise could not be
  imported here (`litellm` is not installed in the local interpreter), so its
  change is text-asserted and awaits the gate run.
- **Not** the `printed < 1` branch in `resolve()`. It is unreachable while the
  import-time guards hold — the mutation harness confirms mutating it changes
  no test outcome — so it is defense in depth and it is untested, not covered.
