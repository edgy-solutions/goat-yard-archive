# -*- coding: utf-8 -*-
u"""EDGE GATE -- a crop is held when the SPAN'S OWN ink touches a crop edge.

Chris, 2026-12-06, item 2, ruling the reading:

    "Edge gate: adopt the own-ink reading.  A crop is held or re-boxed when ink belonging to the
    span's own glyphs touches an edge.  Foreign ink at an edge is recorded per crop and does not
    hold it.  My earlier wording ('ink touching any edge') is withdrawn.  Install the gate with a
    born-test."

and item 4, naming the gate's blind spot and asking for the second check by code:

    "p428:n0 shows the gate's blind spot: a glyph wholly outside the box crosses no edge.  Add a
    second check, by code: for each crop, is there an ink component just beyond the left or right
    edge, within one inter-letter gap of the last glyph inside?  If so, flag 'possible excluded
    glyph'.  Report the count over the 45."

WHY THE TWO READINGS DIVERGE, AND WHY HIS WITHDRAWN ONE POINTED THE WRONG WAY.  At any pad the
box is INSET from the crop edge by exactly the pad, so ink at a crop edge is never box-interior
ink.  It is one of two things:

  (a) the span's OWN ink, overflowing its box by more than the pad and reaching the edge -- the
      glyph really is clipped, and this is the defect;
  (b) a NEIGHBOUR that the aperture reached -- a wider pad admits more of the page, so more
      foreign ink, which is the cost of the aperture and not a clipped glyph.

Widening the pad must reduce (a) and can only increase (b).  Measured over the 45 crops as sent,
PAD 12 -> 24 (EDGE45_before_after_973292349a73ad5d): the literal any-edge test goes 31/45 -> 42/45
and the own-ink test goes 6/45 -> 1/45.  The same change is a failure on one reading and a success
on the other, which is why only one of them can be the gate.

WHAT THIS GATE IS NOT.  crop_gate.py asks whether a crop has ink AT ALL -- the fabrication net,
a question about content.  This asks where the ink SITS relative to the box -- a question about
geometry.  Same input class, disjoint predicates, and neither subsumes the other: a crop can pass
the darkness floor and still have its first letter cut off.

DETERMINISTIC, SO CODE OWNS IT.  Whether a component touches an edge and whether it reaches into
the box are properties of the pixels.  No model is asked, and the model is never the last word on
whether its own input was clipped -- which is the whole reason item 4 exists: the readers were
never asked about clipping, so their silence about it was never evidence.

FILE pages throughout (printed = file - 88).
"""
import numpy as np

# --------------------------------------------------------------------------------- verdict strings
HOLD = "hold_own_ink_at_edge"
PASS = "pass"
NO_INK = "no_ink_in_crop"          # NOT a pass: a crop with no ink is a broken input, and a gate
                                   # that returns "pass" on it has answered a question about a
                                   # picture it never had.  Represented, not collapsed.
NO_BOX_INK = "no_ink_inside_box"   # ink in the crop, none of it inside the box: the box is in the
                                   # wrong place, or the span is not where the rect says.  Also
                                   # not a pass, and distinct from NO_INK so the two causes do not
                                   # arrive under one name.
NO_CONTRAST = "single_grey_level"  # the crop holds exactly one grey level, so it says nothing
                                   # about where ink sits -- all-paper and all-ink both land here
                                   # and `grey_level` reports which.  Not a pass, not a hold, and
                                   # not NO_INK: "I cannot tell" and "there is nothing" are
                                   # different answers and a gate that merges them has decided
                                   # something it did not measure.

EDGES = ("left", "right", "top", "bot")


# ------------------------------------------------------------------------------------- ink and bits
def ink_mask(arr):
    u"""True where there is ink.  Returns (mask, threshold, n_levels).

    The 45 crops are strictly bitonal -- 2 grey levels, measured, before and after the widening --
    so the threshold is the dark value itself and no Otsu is needed or wanted: an Otsu over two
    levels reports the darker one and looks like a computed threshold, which invites the reader to
    believe a decision was made.  For anything NOT bitonal the threshold IS computed, and the
    level count is returned either way so the caller can tell which happened.
    """
    a = np.asarray(arr)
    if a.ndim == 3:
        a = a[..., :3].mean(axis=2)
    a = a.astype(np.float64)
    levels = np.unique(a)
    if levels.size == 1:
        # ONE GREY LEVEL IS NOT A BITONAL CROP, and the first version of this function treated it
        # as one: `a <= levels.min()` is True EVERYWHERE on a uniform image, so a blank crop came
        # back as solid ink, every component touched every edge, and the gate HELD a picture with
        # nothing in it.  Found by the born-test's blank fixture.  The failure direction is what
        # makes it worth a comment: it was not a missed hold, it was a confident verdict about a
        # crop that carried no information -- the same shape as a read returning a signed string
        # for a zero-pixel crop.  A uniform crop is now decided by a STATED convention (dark is
        # ink below mid-grey), which distinguishes all-paper from all-ink, and the level count
        # tells the caller that a convention and not a measurement produced it.  gate() turns it
        # into its own verdict rather than letting it look like an answer.
        lv = float(levels[0])
        return np.full(a.shape, lv <= 127.0, dtype=bool), 127.0, 1
    if levels.size == 2:
        thr = float(levels.min())
        return (a <= thr), thr, 2
    # Otsu, over this crop only.  A threshold borrowed from another crop is a threshold about
    # another population.
    hist, edges_ = np.histogram(a, bins=256, range=(0.0, 255.0))
    tot = hist.sum()
    w0 = np.cumsum(hist)
    w1 = tot - w0
    centers = (edges_[:-1] + edges_[1:]) / 2.0
    s0 = np.cumsum(hist * centers)
    s1 = s0[-1] - s0
    with np.errstate(invalid="ignore", divide="ignore"):
        m0 = s0 / w0
        m1 = s1 / w1
        var = w0 * w1 * (m0 - m1) ** 2
    var[~np.isfinite(var)] = -1.0
    thr = float(centers[int(np.argmax(var))])
    return (a <= thr), thr, int(levels.size)


def label8(mask):
    u"""8-connected component labels, 1..n; 0 is background.  Written here because scipy is not
    installed in this venv, and a dependency added for one function is a dependency the next run
    can fail on."""
    H, W = mask.shape
    lab = np.zeros((H, W), dtype=np.int32)
    n = 0
    nbr = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    for sy in range(H):
        row = mask[sy]
        for sx in range(W):
            if not row[sx] or lab[sy, sx]:
                continue
            n += 1
            stack = [(sy, sx)]
            lab[sy, sx] = n
            while stack:
                y, x = stack.pop()
                for dy, dx in nbr:
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < H and 0 <= xx < W and mask[yy, xx] and not lab[yy, xx]:
                        lab[yy, xx] = n
                        stack.append((yy, xx))
    return lab, n


# ---------------------------------------------------------------------------------------- the gate
def components(mask, box):
    u"""One record per ink component.  `box` is (x0, y0, x1, y1) in CROP coordinates, half-open --
    the same convention as the stored native_rects, because reading those as inclusive once
    already moved every right and bottom edge by a pixel and changed which pixels ARE the edge."""
    lab, n = label8(mask)
    H, W = mask.shape
    bx0, by0, bx1, by1 = box
    out = []
    for i in range(1, n + 1):
        ys, xs = np.nonzero(lab == i)
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        inside = bool(np.any((xs >= bx0) & (xs < bx1) & (ys >= by0) & (ys < by1)))
        touch = {"left": bool(np.any(xs == 0)), "right": bool(np.any(xs == W - 1)),
                 "top": bool(np.any(ys == 0)), "bot": bool(np.any(ys == H - 1))}
        out.append({"id": i, "bbox": [x0, y0, x1, y1], "px": int(xs.size),
                    "reaches_into_box": inside, "touches": touch,
                    "touches_any": any(touch.values())})
    return out


def gate(arr, box):
    u"""THE GATE.  Returns a verdict dict; never raises on a legitimate input.

    verdict is HOLD when any component BOTH touches a crop edge AND reaches into the box: that
    component is the span's own ink, and it is cut.  Foreign ink at an edge is recorded in
    `foreign_at_edge` per edge and does not hold the crop -- Chris's ruling.

    The discriminator is 8-connectivity to the box interior, and it has one direction it gets
    WRONG, named here because it is the direction item 4 is about: a glyph wholly SEPARATED from
    the box -- a box so tight that it excludes the glyph, with clear paper between -- has no pixel
    inside the box and classifies as FOREIGN.  That is exactly backwards for the case it matters
    most in, and it is why `excluded_glyph` below is a SECOND check and not a tweak to this one:
    the two look at different things, and one cannot be made to answer the other's question.
    """
    mask, thr, levels = ink_mask(arr)
    H, W = mask.shape
    comps = components(mask, box)
    own = [c for c in comps if c["touches_any"] and c["reaches_into_box"]]
    foreign = [c for c in comps if c["touches_any"] and not c["reaches_into_box"]]
    in_box = [c for c in comps if c["reaches_into_box"]]

    own_edges = dict((e, sum(1 for c in own if c["touches"][e])) for e in EDGES)
    foreign_edges = dict((e, sum(1 for c in foreign if c["touches"][e])) for e in EDGES)

    if levels == 1:
        v = NO_CONTRAST
    elif not comps:
        # UNREACHED under the thresholds above: with two levels the darker one is ink by
        # definition, and Otsu always leaves something below its threshold, so `comps` is never
        # empty once there is contrast.  The branch is kept because the thresholds are a choice
        # and a future one could produce an empty mask; it must not fall through to PASS when it
        # does.  The born-test proves it by substituting a mask-maker that returns no ink, and
        # says so rather than implying the branch is exercised by a real crop.
        v = NO_INK
    elif not in_box:
        v = NO_BOX_INK
    elif own:
        v = HOLD
    else:
        v = PASS

    return {"verdict": v,
            "held": v == HOLD,
            "sendable": v == PASS,
            "own_ink_at_edge": [c["id"] for c in own],
            "own_at_edge_by_edge": own_edges,
            "foreign_at_edge": [c["id"] for c in foreign],
            "foreign_at_edge_by_edge": foreign_edges,
            "n_components": len(comps),
            "n_in_box": len(in_box),
            "crop_wh": [int(W), int(H)],
            "box": list(box),
            "threshold": thr,
            "grey_levels": levels,
            "grey_level": (float(np.asarray(arr).reshape(-1)[0]) if levels == 1 else None)}


# ----------------------------------------------------------------- item 4: the second check by code
GAP_UNDEFINED = "gap_undefined_fewer_than_two_glyphs_inside"


def excluded_glyph(arr, box):
    u"""Is there an ink component just beyond the box's left or right edge, within one inter-letter
    gap of the last glyph inside?  Chris's item 4.

    THE GAP IS MEASURED FROM THIS CROP'S OWN GLYPHS, never from a constant.  It is the median
    horizontal gap between consecutive components inside the box.  A constant would be a threshold
    whose population is "all crops", and these crops differ in scale; a median taken from the
    crop in hand is a threshold whose population is the crop it judges.

    WITH FEWER THAN TWO GLYPHS INSIDE THE BOX THERE IS NO GAP, AND THE ANSWER IS AN ABSTENTION,
    not a False.  One glyph gives no spacing to measure, and inventing one (a fraction of the box
    width, say) would return a confident verdict computed from nothing.  `flag` is None in that
    case and `why` says so, so an abstention cannot be counted as a pass.

    VERTICAL OVERLAP IS REQUIRED, and this is a CHOICE with a cost.  The candidate must overlap
    the y-band of the span's own glyphs, because p428:n0's band is known to contain ink from an
    adjacent text line and a check that flagged that would fire on the wrong thing everywhere.
    The cost: a glyph set clearly above or below the span's own band -- a raised marker, a point
    -- is NOT flagged by this check.  That is a miss this check will not see, and it is named
    rather than left for the reader to discover.
    """
    mask, thr, levels = ink_mask(arr)
    bx0, by0, bx1, by1 = box
    comps = components(mask, box)
    in_box = [c for c in comps if c["reaches_into_box"]]

    if len(in_box) < 2:
        return {"flag": None, "why": GAP_UNDEFINED, "gap_px": None,
                "n_in_box": len(in_box), "candidates": [],
                "threshold": thr, "grey_levels": levels}

    xs = sorted(in_box, key=lambda c: c["bbox"][0])
    gaps = []
    for a, b in zip(xs, xs[1:]):
        g = b["bbox"][0] - a["bbox"][2]
        if g > 0:
            gaps.append(g)
    if not gaps:
        # every inside component touches or overlaps its neighbour: a joined run, no gap to
        # measure.  Abstain for the same reason as above rather than fall back to 0, which would
        # make the check vacuous (nothing is ever within 0 px) while looking like it ran.
        return {"flag": None, "why": "gap_undefined_glyphs_inside_are_all_joined", "gap_px": None,
                "n_in_box": len(in_box), "candidates": [],
                "threshold": thr, "grey_levels": levels}
    gap = float(np.median(gaps))

    # the span's own y-band, from the components inside the box -- not the box's own y range, which
    # is the pad's doing and says nothing about where the letters actually sit
    ytop = min(c["bbox"][1] for c in in_box)
    ybot = max(c["bbox"][3] for c in in_box)
    left_edge = min(c["bbox"][0] for c in in_box)
    right_edge = max(c["bbox"][2] for c in in_box)

    cands = []
    for c in comps:
        if c["reaches_into_box"]:
            continue
        x0, y0, x1, y1 = c["bbox"]
        if y1 <= ytop or y0 >= ybot:          # no overlap with the span's own band
            continue
        if x1 <= bx0:                          # wholly left of the box
            d = left_edge - x1
            side = "left"
        elif x0 >= bx1:                        # wholly right of the box
            d = x0 - right_edge
            side = "right"
        else:
            continue                           # vertically displaced but horizontally over the box
        if d <= gap:
            cands.append({"id": c["id"], "side": side, "distance_px": int(d),
                          "bbox": c["bbox"], "px": c["px"]})

    return {"flag": bool(cands), "why": "measured", "gap_px": gap,
            "n_in_box": len(in_box), "candidates": cands,
            "band": [int(ytop), int(ybot)],
            "threshold": thr, "grey_levels": levels}


def assess(arr, box):
    u"""Both checks over one crop.  They are reported side by side and neither overrides the other:
    a crop can pass the gate and still be flagged for a possible excluded glyph, which is exactly
    p428:n0's case and the reason item 4 was asked for."""
    g = gate(arr, box)
    x = excluded_glyph(arr, box)
    return {"gate": g, "excluded_glyph": x,
            "sendable": bool(g["sendable"]),
            "needs_a_human": bool(g["held"] or x["flag"]
                                  or g["verdict"] in (NO_INK, NO_BOX_INK, NO_CONTRAST))}


def box_for_pad(box_wh, pad):
    u"""The box rect in crop coordinates for a crop cut with a symmetric pad: (pad, pad, pad+w,
    pad+h).  Only correct when the cut did NOT clamp at a page boundary -- 0 of the 45 did, and
    the caller must pass the realized origin when one does, never the requested pad."""
    w, h = box_wh
    return (int(pad), int(pad), int(pad + w), int(pad + h))
