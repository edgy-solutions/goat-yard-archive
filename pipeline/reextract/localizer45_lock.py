# -*- coding: utf-8 -*-
u"""Write the methods lock for the LOCALIZER draw: is the stored box on the Hebrew at all?

Lane B / session 50612c81.  ALL PAGE NUMBERS ARE FILE pages (printed = file - 88).

Chris, 2026-11-22 (overnight, item 2): "Write the lock for the next localizer draw (about 45 spans,
guard-passed crops, Opus bare and Qwen bare, scored once), with the cost estimate.  It runs only
after the second sitting is ingested and Chris approves the spend."

NOTHING HERE SENDS ANYTHING.  This module writes a prediction record and exits.  The lock is
content-addressed by its own body -- strip `self_sha16`, canonical JSON, UTF-8 bytes,
`ensure_ascii=False` -- which is the recipe GATE 0S re-implements, and the point is that a
prediction cannot be edited after the numbers land.

WHY A LOCALIZER DRAW AND NOT ANOTHER READING DRAW.  Every scored draw in this lane so far has
graded a TRANSCRIPTION against a signed string, and the measured weak link is not the reader: 14 of
74 spans carry a signer's box-location complaint, the counting localizer was never wired up
(`n_before` 0 for 74 of 74), and GEOMETRY5 put five verdicts on hand-picked suspects -- 4
`box_off_by_lines`, 1 `no_hebrew_on_crop`.  Hand-picked suspects cannot give an incidence.  No drawn
population has ever been asked the prior question: DOES THE CROP CARRY THE HEBREW AT ALL.  That
question needs no text truth, which is why it can be asked of the population that currently ships.

THE ONE DESIGN DECISION WORTH READING.  A draw of 41 clean spans that comes back "Hebrew present"
41 times proves nothing on its own: it is equally consistent with 41 good boxes and with an arm
that never says "absent".  So the draw carries four spans the signer himself marked in pass 1 --
p257:n3, p399:n5, p426:n1 (`fault: not-hebrew-or-blank`) and p677:n13 ("crop showing different
hebrew from glyph") -- as a POSITIVE CONTROL for the absent channel.  All four crops are inked
(ink fraction 0.117-0.248 measured), so an arm cannot get them right by noticing blankness.  Those
marks were made 2026-10-04, before this draw existed, so the stratum does not presuppose the
hypothesis.  If the control stratum reads "present" on both arms, the clean stratum's number is
UNSCOREABLE -- a gate must be able to see the failure.

The generator was removed on 2026-12-17 (RULING c414ef89): run without --pin it refuses
loudly.  --pin prints the population digest and touches nothing.
"""
import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score45_run as S                    # canon / sha16_bytes / the pinned constants
import send_refusal as SR                  # law 8: the refusal predicate and the sidecar loader

OUT_DIR = S.A
CUT = "0401b636ffa7bf1a"
SHEET41 = "CONTACT_SHEET_scoring45_adb9a26835533dbc_c26745f4be489471bd.json"
SHEET41_SHA = "ad1ccbe4e7bbbc8b"           # the bytes Chris approved on 2026-11-08
CROPS = Path(str(S.CROP_ROOT)) / ("truthset74_crops_%s" % CUT)   # the data root, not the audits folder
CONTROL = ("p257:n3", "p399:n5", "p426:n1", "p677:n13")

# Pinned 2026-11-22 by `population_digest()` over the 45 realized crop files.  A crop that is
# recut, renamed or re-padded moves this digest and the run ABORTS on it rather than sending a
# different population under this lock's numbers.
PINNED_DIGEST = "93c398cd1c1d2267"     # measured 2026-11-22 by --pin over the 45 realized crops

# DERIVED 2026-11-30, not chosen: the largest naturally-stopping opus completion ever measured on
# these crops with this prompt is 552 (run 501ab577a18a6785, n=45), so twice that is 1104; the two
# measurement calls of CAPMEASURE_localizer45_723938a75e01a148 stopped at 217 and 227.  1150 clears
# the doubled maximum and stays strictly under the sender default S.MAX_TOKENS (1200), which
# `run_params` requires.  It was 700, and on the very first call of the first paid attempt 700 was a
# content bound: the model spent all 700 on the `reason` field, the JSON never closed, and the reply
# was correctly refused as `unparsed` (CAPDIAG_localizer45_928b65f4c105d63a).  Raising the cap costs
# nothing per call -- a reply is billed for the tokens it emits, not for the cap -- it raises only
# the bound, which is restated under `cost` and was approved by Chris on 2026-11-30.
MAX_TOKENS_PINNED = 1150                   # this draw, not S.MAX_TOKENS (1200); see `cost` below


def population():
    u"""(clean_ids, control_ids) -- derived from the committed sheet and the law-8 sidecar.

    Derived, not transcribed: a hand-copied list of 45 ids is a snapshot pin, and a snapshot pin
    cannot tell a legitimate change from a mistake.  The REFUSAL SET is the thing that must not
    move silently, so it is derived here from the sidecar and compared with the pinned 4 below.
    """
    sheet = json.loads(io.open(str(Path(str(OUT_DIR)) / SHEET41), encoding="utf-8").read())
    drawn = [r["span_id"] for r in sheet["rows"]]
    flags = SR.load_span_flags(str(Path(str(OUT_DIR)) / SR.SIDECAR_NAME))
    clean, refused = SR.partition(drawn, flags)
    assert sorted(refused) == ["p190:n0", "p493:n3", "p594:n0", "p803:n0"], \
        ("the law-8 refusal set over the scoring-45 sheet moved: %r.  The denominators in this "
         "lock are no longer the denominators -- write a NEW lock, never relax the pin."
         % sorted(refused))
    ctrl, ctrl_refused = SR.partition(list(CONTROL), flags)
    assert not ctrl_refused, \
        ("law 8 refuses %r, which is the CONTROL stratum.  A refusal set that eats exactly the "
         "informative subpopulation has happened in this lane before; the draw is not scoreable "
         "without its control, so it does not run." % sorted(ctrl_refused))
    return sorted(clean), sorted(ctrl)


def crop_path(span_id):
    pg, ni = span_id.split(":")
    return CROPS / ("%s_%s_A2_spanbox.png" % (pg, ni))


def population_digest():
    u"""sha16 over the REALIZED bytes of the 45 crops, keyed by span.  Not the requested pad, not
    the box: the bytes an arm would be shown.  (requested-vs-realized: persist what was applied.)"""
    clean, ctrl = population()
    items = []
    for sid in clean + ctrl:
        p = crop_path(sid)
        if not p.exists():
            raise RuntimeError("crop missing for %s at %s -- re-cut from the manifest (cut %s) "
                               "before anything is pinned" % (sid, p, CUT))
        items.append([sid, hashlib.sha256(p.read_bytes()).hexdigest()[:16]])
    items.sort()
    return S.sha16_bytes(S.canon(items).encode("utf-8")), items



# THE GENERATOR IS REMOVED (RULING c414ef89ec667300, 2026-12-17: "A file that is dead or laptop-only
# is marked so it refuses loudly").  `body()` built the lock's text, and it was dead: run on
# 2026-12-17 it emitted self_sha16 93bfde3ca858e1d3, which is neither the lock Chris approved by name
# (07f354144286024d, dr-voluminous reextract_vol1/audits/PREDICTIONS_localizer45_07f354144286024d.json)
# nor its predecessor 1ba83cb786a4a604.  Its text, with the address literals it held, remains in
# history at goat-yard-archive 64ba258.  What stays is what other modules import: the constants,
# population(), crop_path(), population_digest(), and --pin, which measures and writes nothing.
STALE_GENERATOR_EMITTED = "93bfde3ca858e1d3"
APPROVED_LOCK = "07f354144286024d"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pin", action="store_true",
                    help="print the population digest and exit (what PINNED_DIGEST is set from)")
    a = ap.parse_args()
    if a.pin:
        dig, items = population_digest()
        print("population_digest: %s over %d crops" % (dig, len(items)))
        for sid, sha in items:
            print("  %-10s %s" % (sid, sha))
        return 0
    print("REFUSED: localizer45_lock.py no longer writes a lock.  Its generator was dead: it emitted "
          "%s, not the approved %s (nor its predecessor).  The approved lock is the record "
          "PREDICTIONS_localizer45_%s.json in dr-voluminous; the generator text is in history at "
          "goat-yard-archive 64ba258.  --pin still measures the population digest."
          % (STALE_GENERATOR_EMITTED, APPROVED_LOCK, APPROVED_LOCK), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
