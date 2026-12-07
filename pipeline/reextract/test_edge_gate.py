# -*- coding: utf-8 -*-
u"""Born-test for edge_gate: the own-ink gate (item 2) and the excluded-glyph check (item 4).

RUN: python -I -X utf8 pipeline/reextract/test_edge_gate.py

Synthetic crops, because the answer has to be known independently of the code being tested.  A
test built from the 45 real crops could only compare this instrument against itself -- the real
crops have no ground truth about which component is the span's, which is the very thing the gate
decides.  So the fixtures are drawn here, one property at a time, and the real 45 are MEASURED
separately (scratchpad/gate45.py) rather than used as a test.

THE MUTATION THAT MATTERS, and the reason this file exists rather than a smoke test: cases 2 and 3
are identical in how much ink touches the crop edge and differ ONLY in whether that ink is joined
to the glyph inside the box.  Under Chris's withdrawn wording both are failures; under the ruled
own-ink reading exactly one is.  A gate with the connectivity test deleted passes every other
check in this file and fails this pair -- which makes the pair the only check here that proves the
discriminator is actually running.  Two channels, one difference: the disagreement is the signal.

Checks are counted and never raised, and the count is pinned: a raise in a test file aborts the
suite and leaves its own tally computed over a truncated population.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import edge_gate as EG  # noqa: E402

OK, FAIL = [], []


def ck(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print("%-5s %s%s" % ("ok" if cond else "FAIL", name, ("  -- " + detail) if detail else ""))


W, H, PAD = 40, 30, 6
BOX = EG.box_for_pad((28, 18), PAD)          # (6, 6, 34, 24)


def blank():
    return np.full((H, W), 255, dtype=np.uint8)


def bar(a, x, y, w, h):
    a[y:y + h, x:x + w] = 0
    return a


# ---------------------------------------------------------------- 0. the fixture frame is as meant
ck("box_is_inset_by_the_pad", BOX == (6, 6, 34, 24), "%r" % (BOX,))
ck("box_is_half_open_28_wide", BOX[2] - BOX[0] == 28 and BOX[3] - BOX[1] == 18)

# ---------------------------------------------------------------- 1. clean crop: two glyphs inside
a = bar(bar(blank(), 10, 10, 3, 8), 17, 10, 3, 8)       # gap = 17 - 13 = 4
g = EG.gate(a, BOX)
ck("clean_passes", g["verdict"] == EG.PASS, g["verdict"])
ck("clean_sendable", g["sendable"] is True)
ck("clean_two_components", g["n_components"] == 2, "%d" % g["n_components"])
ck("clean_two_in_box", g["n_in_box"] == 2)
ck("clean_no_own_at_edge", g["own_ink_at_edge"] == [])
ck("clean_bitonal_detected", g["grey_levels"] == 2, "%d levels" % g["grey_levels"])
x = EG.excluded_glyph(a, BOX)
ck("clean_gap_measured_4", x["gap_px"] == 4.0, "%r" % x["gap_px"])
ck("clean_no_candidates", x["flag"] is False and x["candidates"] == [])

# ---------------------------------------------------------------- 2. the span's OWN ink at an edge
a2 = bar(bar(blank(), 10, 10, 3, 8), 17, 10, 3, 8)
a2 = bar(a2, 0, 13, 11, 2)                  # a stroke from the left crop edge INTO the glyph at 10
g2 = EG.gate(a2, BOX)
ck("own_ink_holds", g2["verdict"] == EG.HOLD, g2["verdict"])
ck("own_ink_not_sendable", g2["sendable"] is False)
ck("own_ink_named_the_left_edge", g2["own_at_edge_by_edge"]["left"] == 1,
   "%r" % g2["own_at_edge_by_edge"])
ck("own_ink_no_foreign", g2["foreign_at_edge"] == [])

# ---------------------------------------------------------------- 3. FOREIGN ink at the same edge
a3 = bar(bar(blank(), 10, 10, 3, 8), 17, 10, 3, 8)
a3 = bar(a3, 0, 13, 4, 2)                   # same edge, same rows, NOT joined to the glyph
g3 = EG.gate(a3, BOX)
ck("foreign_does_not_hold", g3["verdict"] == EG.PASS, g3["verdict"])
ck("foreign_is_sendable", g3["sendable"] is True, "Chris: foreign ink at an edge does not hold it")
ck("foreign_is_recorded", g3["foreign_at_edge_by_edge"]["left"] == 1,
   "%r" % g3["foreign_at_edge_by_edge"])
ck("foreign_not_counted_as_own", g3["own_ink_at_edge"] == [])

# ---- THE MUTATION: 2 and 3 are indistinguishable on "ink touches an edge" and must differ here
edge_px_2 = int((np.asarray(a2)[:, 0] == 0).sum())
edge_px_3 = int((np.asarray(a3)[:, 0] == 0).sum())
ck("mutation_pair_has_identical_edge_ink", edge_px_2 == edge_px_3 == 2,
   "left column ink: case2 %d px, case3 %d px" % (edge_px_2, edge_px_3))
ck("mutation_pair_verdicts_differ", g2["verdict"] != g3["verdict"],
   "%s vs %s -- the connectivity test is live; delete it and this is the only check that fails"
   % (g2["verdict"], g3["verdict"]))
ck("mutation_pair_withdrawn_reading_would_fail_both",
   g2["foreign_at_edge"] == [] and g3["own_ink_at_edge"] == [],
   "each case lands in exactly one bucket, so the two readings cannot be confused")

# ---------------------------------------------------------------- 4. item 4: the excluded glyph
a4 = bar(bar(blank(), 10, 10, 3, 8), 17, 10, 3, 8)
a4 = bar(a4, 3, 10, 3, 8)                   # left of the box edge (6); distance to glyph = 10-6 = 4
g4 = EG.gate(a4, BOX)
x4 = EG.excluded_glyph(a4, BOX)
ck("excluded_glyph_crosses_no_edge", g4["verdict"] == EG.PASS,
   "the gate alone cannot see it: this is the blind spot Chris named on p428:n0")
ck("excluded_glyph_is_flagged", x4["flag"] is True)
ck("excluded_glyph_side_left", x4["candidates"] and x4["candidates"][0]["side"] == "left",
   "%r" % x4["candidates"])
ck("excluded_glyph_distance_within_gap",
   x4["candidates"] and x4["candidates"][0]["distance_px"] <= x4["gap_px"],
   "d=%r gap=%r" % (x4["candidates"][0]["distance_px"] if x4["candidates"] else None, x4["gap_px"]))

# the same glyph, beyond one gap: must NOT flag
a5 = bar(bar(blank(), 10, 10, 3, 8), 17, 10, 3, 8)
a5 = bar(a5, 0, 10, 2, 8)                   # distance to the glyph at 10 is 8 > gap 4
x5 = EG.excluded_glyph(a5, BOX)
ck("beyond_one_gap_not_flagged", x5["flag"] is False, "%r" % x5["candidates"])
ck("beyond_one_gap_gap_still_4", x5["gap_px"] == 4.0)

# the same glyph, within one gap, on a DIFFERENT y band: must NOT flag (adjacent text line)
a6 = bar(bar(blank(), 10, 10, 3, 8), 17, 10, 3, 8)
a6 = bar(a6, 3, 20, 3, 4)                   # below the span's band (10..18)
x6 = EG.excluded_glyph(a6, BOX)
ck("other_band_not_flagged", x6["flag"] is False,
   "p428:n0's band holds ink from an adjacent line; flagging that would fire everywhere")
ck("band_is_the_glyphs_not_the_box", x6["band"] == [10, 18], "%r" % x6["band"])

# right side too, not just left.  THE GLYPHS MUST SIT AT THE BOX'S RIGHT EDGE for this to test
# anything: the first version of this fixture put them at x=10..20 and the candidate at x=36, 16 px
# from the last glyph inside and four times the measured gap, so it was correctly NOT flagged and
# the check read as a failure of the code.  A fixture that does not place the thing it is asking
# about tests the fixture.
a7 = bar(bar(blank(), 24, 10, 3, 8), 31, 10, 3, 8)      # inside, ending flush at box x1 = 34
x7in = EG.excluded_glyph(a7, BOX)
ck("right_fixture_gap_is_4", x7in["gap_px"] == 4.0, "%r" % x7in["gap_px"])
ck("inside_the_box_is_not_a_candidate", x7in["flag"] is False,
   "a component inside the box is a glyph, not an exclusion")
a7b = bar(np.array(a7), 35, 10, 3, 8)                   # 1 px beyond the box edge, within the gap
x7 = EG.excluded_glyph(a7b, BOX)
ck("right_side_flagged", x7["flag"] is True and x7["candidates"][0]["side"] == "right",
   "%r" % x7["candidates"])
ck("right_side_distance_is_1", x7["candidates"] and x7["candidates"][0]["distance_px"] == 1,
   "%r" % x7["candidates"])
ck("right_side_crosses_no_crop_edge", EG.gate(a7b, BOX)["verdict"] == EG.PASS,
   "the same blind spot on the right as on the left")

# ---------------------------------------------------------------- 5. the abstentions
a8 = bar(blank(), 10, 10, 3, 8)             # ONE glyph inside: no spacing to measure
x8 = EG.excluded_glyph(a8, BOX)
ck("one_glyph_abstains", x8["flag"] is None, "%r" % x8["flag"])
ck("one_glyph_says_why", x8["why"] == EG.GAP_UNDEFINED, x8["why"])
ck("one_glyph_gap_is_None", x8["gap_px"] is None,
   "a fabricated gap would return a confident verdict computed from nothing")

a9 = bar(bar(blank(), 10, 10, 4, 8), 14, 10, 4, 8)      # two glyphs, joined: no positive gap
x9 = EG.excluded_glyph(a9, BOX)
ck("joined_glyphs_abstain", x9["flag"] is None, "%r" % x9["flag"])
ck("joined_glyphs_not_gap_zero", x9["gap_px"] is None,
   "a 0 px gap makes the check vacuous while looking like it ran")

# ---------------------------------------------------------------- 6. the two broken inputs
g10 = EG.gate(blank(), BOX)
ck("blank_crop_is_not_a_pass", g10["verdict"] == EG.NO_CONTRAST, g10["verdict"])
ck("blank_crop_not_sendable", g10["sendable"] is False,
   "a verdict about a picture with no ink is a verdict about nothing")
ck("blank_crop_is_not_held_either", g10["held"] is False,
   "the first version of ink_mask thresholded a uniform crop at its only level, so `a <= thr` was "
   "True everywhere and a blank crop came back as solid ink and was HELD -- a confident verdict "
   "about a crop that carried no information")
ck("blank_crop_reports_its_level", g10["grey_level"] == 255.0, "%r" % g10["grey_level"])
g10b = EG.gate(np.zeros((H, W), dtype=np.uint8), BOX)
ck("all_ink_crop_also_no_contrast", g10b["verdict"] == EG.NO_CONTRAST, g10b["verdict"])
ck("all_ink_and_all_paper_are_distinguishable",
   g10b["grey_level"] == 0.0 and g10["grey_level"] == 255.0,
   "one verdict, but the level says which, so the two causes do not arrive under one name")

# the NO_INK branch: unreachable through the real thresholds, so proved by substitution and
# labelled as such rather than left to look like it was exercised by a crop
_real_mask = EG.ink_mask
try:
    EG.ink_mask = lambda arr: (np.zeros(np.asarray(arr).shape[:2], dtype=bool), 0.0, 2)
    gni = EG.gate(blank(), BOX)
    ck("no_ink_branch_does_not_fall_through_to_pass", gni["verdict"] == EG.NO_INK, gni["verdict"])
    ck("no_ink_branch_not_sendable", gni["sendable"] is False)
finally:
    EG.ink_mask = _real_mask
ck("ink_mask_restored_after_substitution", EG.ink_mask is _real_mask,
   "a test that leaves a module patched makes every later check a test of the patch")
a11 = bar(blank(), 0, 0, 3, 3)              # ink, all of it outside the box
g11 = EG.gate(a11, BOX)
ck("ink_outside_box_only", g11["verdict"] == EG.NO_BOX_INK, g11["verdict"])
ck("the_two_broken_inputs_are_distinct", EG.NO_INK != EG.NO_BOX_INK,
   "an absent span and a misplaced box must not arrive under one name")

# ---------------------------------------------------------------- 7. the labeller, independently
d = blank()
d[10, 10] = 0
d[11, 11] = 0                               # diagonal neighbours
m, thr, lv = EG.ink_mask(d)
lab, n = EG.label8(m)
ck("label8_is_8_connected", n == 1, "diagonal pair labelled as %d component(s)" % n)
d2 = blank()
d2[10, 10] = 0
d2[12, 12] = 0                              # not touching, even diagonally
m2, _, _ = EG.ink_mask(d2)
ck("label8_separates_the_separate", EG.label8(m2)[1] == 2, "%d" % EG.label8(m2)[1])

# ---------------------------------------------------------------- 8. the non-bitonal path
grey = blank()
grey = bar(grey, 10, 10, 3, 8)
grey[20, 20] = 128                          # a third level forces the computed threshold
mg, thrg, lvg = EG.ink_mask(grey)
ck("non_bitonal_detected", lvg > 2, "%d levels" % lvg)
ck("non_bitonal_threshold_is_computed", 0.0 < thrg < 255.0, "thr=%r" % thrg)
ck("bitonal_threshold_is_the_dark_value", EG.ink_mask(a)[1] == 0.0, "%r" % EG.ink_mask(a)[1])

# ---------------------------------------------------------------- 9. assess() joins them honestly
asm = EG.assess(a4, BOX)
ck("assess_passes_the_gate_and_still_flags",
   asm["gate"]["verdict"] == EG.PASS and asm["excluded_glyph"]["flag"] is True)
ck("assess_needs_a_human_on_a_flag", asm["needs_a_human"] is True,
   "a crop can pass the gate and still have a glyph outside the box -- neither check overrides "
   "the other")
ck("assess_clean_needs_nobody", EG.assess(a, BOX)["needs_a_human"] is False)
ck("assess_blank_needs_a_human", EG.assess(blank(), BOX)["needs_a_human"] is True)

# ---------------------------------------------------------------- the tally, with the count pinned
N_EXPECTED = 59   # measured 2026-12-06 after the two fixture fixes; see the header on why a pin
print("")
print("%d ok, %d fail, %d checks" % (len(OK), len(FAIL), len(OK) + len(FAIL)))
if len(OK) + len(FAIL) != N_EXPECTED:
    print("FAIL check-count: ran %d, pinned %d" % (len(OK) + len(FAIL), N_EXPECTED))
if FAIL:
    print("failed: %s" % ", ".join(FAIL))
sys.exit(1 if (FAIL or len(OK) + len(FAIL) != N_EXPECTED) else 0)
