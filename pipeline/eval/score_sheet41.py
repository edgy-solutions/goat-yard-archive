# -*- coding: utf-8 -*-
"""Scorer for blind sheet 96393150d0e2, locked before any verdict existed.

Registered in, and bound by:
  LOCK_SCORER_sheet41_96393150d0e2_20261128_laneA1.md            (dr-voluminous)
  LOCK_SCORER_sheet41_96393150d0e2_ADDENDUM_1_20261128_laneA1.md

Every rule below is from that lock. Nothing here was chosen after seeing a verdict: at
the time this file was written no verdict file existed, which the lock records and the
commit history dates.

Two things it deliberately does NOT do:
  - it emits no prevalence, precision, recall or F over the sheet, which is enriched by
    construction, under any flag;
  - it takes no side on whether a stored hand label is right. Disagreement with the
    stored label is recorded three-way for Chris to adjudicate.

Unit of analysis is the SENTENCE. 464 draws over 41 judgments would manufacture a
denominator of 328; the headline denominator is the count of judgments.

Usage:
    python score_sheet41.py --preflight
    python score_sheet41.py --verdicts PATH --out DIR
"""
from __future__ import print_function

import argparse
import collections
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time

# --------------------------------------------------------------------------- paths

DV = os.environ.get("GYA_DV_ROOT", r"C:\Users\cnogr\git\dr-voluminous")
INBOX = os.path.join(DV, "body_shadow_vol1", "advisor_inbox")
LADDER = os.path.join(DV, "body_shadow_vol1", "ladder")

SHEET = os.path.join(INBOX, "SHEET_41_BLIND_20261126_laneA1_96393150d0e2.md")
KEY = os.path.join(INBOX, "SHEET_41_BLIND_20261126_laneA1_96393150d0e2.KEY.md")
BUILD = os.path.join(INBOX, "SHEET_41_BLIND_20261126_laneA1_96393150d0e2.BUILD.json")
ITEMS = os.path.join(LADDER, "ladder_items.json")
CELLS = os.path.join(LADDER, "evalout", "binary_scored_cells_20261126T151945Z.jsonl")
SUMMARY = os.path.join(LADDER, "evalout", "binary_scored_summary_20261126T151945Z.json")

# ------------------------------------------------------------ the lock, as constants

RUN_ID = "binary_scored_20261126T151945Z"

# Lock section 1. A scorer that trusted "the latest scored run" would score Chris's
# verdicts against the Gemma 31b/e4b arms of 2026-11-27, which this sheet is not about.
#
# Digests are pinned by ROLE and paths are held separately, so a test can point the
# scorer at a synthetic fixture without being able to loosen a digest by accident: a
# fixture must replace both tables, and replacing PINNED_SHA256 is visible in the test.
PATHS = {"sheet": SHEET, "key": KEY, "build": BUILD,
         "items": ITEMS, "cells": CELLS, "summary": SUMMARY}

PINNED_SHA256 = {
    "sheet":   "96393150d0e2013d25ed4f21988e0394f0cb9808cb3dfae8c78df4fbfb37386f",
    "key":     "5db4b75193d1d4dcb37b51e7310a2b4dd2dbe2205cb0595c8bce104fda8d1fe4",
    "build":   "98db160f412f415282f0bbf22fc68e7083333267a20e1638a1ab1a5dd107f304",
    "items":   "3004e10f8b9d326eca277a4286051f519c562ae8d72a2301523cf0b407b3f9a9",
    "cells":   "466a6ef46cf1aa1da964e5365d962f6c6dc369fde051b685f0402bd8c8375c39",
    "summary": "f5de3d36803a84a74e67dfced5d7a5e04f710e45889da6ed013ad7e52f2be8f4",
}

N_ROWS = 41
# Lock section 3. Confirmed against population.n_positives == 21 in the run record.
PARTITION = (21, 19, 1)
# By position against PARTITION. 'census' is the whole positive class and may carry no
# rate; 'draw' is the only rate-bearing population; 'disputed' is in no denominator.
POPULATION_NAMES = ("census", "draw", "disputed")
MARKS = ("yes", "no", "unclear")

# Lock section 6. The population this floor governs is the 19-row stratified draw and
# nothing else. 12 is not a power calculation: it is the point past which more than a
# third of the only rate-bearing population is missing. Stated so it cannot be moved.
RATE_FLOOR = 12
RATE_FLOOR_POPULATION = "the 19-row stratified draw"

# Addendum 1 section 1. V38, split 'sealed', run by nobody and named rather than silently
# absent. It is the sheet's disputed row and was already out of every denominator.
UNANSWERED_ROW = "b708ef"
UNANSWERED_SID = "real_justification_001#00"

# Addendum 1 section 2. Recorded in the run as leaked_text_sha16; the sheet says nothing.
LEAKED_ROWS = ("87c315", "de05f6")

# Lock section 7. The gate, not a flag.
DISCLOSURE_VALUES = ("blind", "read-miss-list", "read-report-not-miss-list")
DISCLOSURE_RE = re.compile(r"^\s*disclosure\s*:\s*([a-z-]+)\s*$", re.I)

# Addendum 1 section 3. Reproduce the report's comparison on its own terms: by item, two
# arms, never pooled.
ARM_TARGETS = {"arm_a": 0.7245817245817245, "arm_b": 0.7233893557422969}

SHEET_ROW_RE = re.compile(r"^\*\*`([0-9a-f]{6})`\*\*$")

# A key cell may name SEVERAL sids when one sentence is carried by several items (two
# rows do, with n_items 3). The cell's layout is markdown -- backticks, a comma, a '+' --
# so rather than model that punctuation, split on anything outside the sid alphabet and
# require the token count to equal the row's own n_items. That makes n_items a third
# channel on the join instead of a field nobody reads.
SID_TOKEN_RE = re.compile(r"[0-9A-Za-z_.#-]+")
VERDICT_RE = re.compile(r"^[`*\s]*([0-9a-f]{6})[`*\s]+([A-Za-z-]+)[`*\s]*$")


class Refused(Exception):
    """Fail loud. An abstention is a result; a silent drop is not."""


# --------------------------------------------------------------------------- helpers

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def text_sha16(sentence):
    """The run's own convention, confirmed against all 58 run items before use."""
    return hashlib.sha256(sentence.encode("utf-8")).hexdigest()[:16]


def _git(args, cwd):
    p = subprocess.Popen(["git"] + args, cwd=cwd, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE)
    out, err = p.communicate()
    # rstrip, never strip. `git status --porcelain` puts the index status in column 1 and
    # the worktree status in column 2, so a worktree-only change has a BLANK first column
    # and its line BEGINS with a space. Stripping the whole output eats that space on the
    # first line only; a caller then slicing the two status columns and their separator off
    # takes one character too many, silently, from one path, and only when the first dirty
    # entry happens to be worktree-only. For a sha or a path, which carry no leading
    # whitespace, rstrip and strip are identical, so nothing else changes.
    return (p.returncode,
            out.decode("utf-8", "replace").rstrip(),
            err.decode("utf-8", "replace").rstrip())


def committed_self_check(path):
    """Standing rule: the builder refuses unless its blob sha equals the committed blob.

    An uncommitted scorer produces no result. Returns the blob sha on success.
    """
    cwd = os.path.dirname(os.path.abspath(path))
    rc, disk, err = _git(["hash-object", os.path.abspath(path)], cwd)
    if rc != 0:
        raise Refused("cannot hash %s with git: %s" % (path, err))
    rel = os.path.relpath(os.path.abspath(path), _repo_root(cwd))
    rel = rel.replace(os.sep, "/")
    rc, committed, err = _git(["rev-parse", "HEAD:%s" % rel], cwd)
    if rc != 0:
        raise Refused(
            "%s is not committed at HEAD (%s). An uncommitted scorer produces no "
            "result." % (rel, err.splitlines()[0] if err else "no such path"))
    if disk != committed:
        raise Refused(
            "%s differs from its committed blob (disk %s, HEAD %s). Commit before "
            "scoring: a result from an uncommitted scorer cannot be cited."
            % (rel, disk[:12], committed[:12]))
    return disk


def _repo_root(cwd):
    rc, out, _ = _git(["rev-parse", "--show-toplevel"], cwd)
    if rc != 0:
        raise Refused("not inside a git repository: %s" % cwd)
    return out


def porcelain_paths(porcelain):
    """The paths out of `git status --porcelain`: two status columns, a space, the path.

    Its own function, with its own assertion, because the slice width is a deterministic
    property of git's output format and not something to re-derive at a call site. The
    defect this replaces corrupted ONE element -- the first -- by one byte, produced a
    path that still looked like a path, and travelled into a run record as provenance.

    Deliberately does not strip a line's left side: see the note in _git.
    """
    return [l[3:] for l in porcelain.splitlines() if l.strip()]


def git_state(cwd):
    """git_head over a dirty tree is decoration; carry git_dirty inside the record."""
    rc, head, _ = _git(["rev-parse", "HEAD"], cwd)
    rc2, porcelain, _ = _git(["status", "--porcelain"], cwd)
    if rc != 0 or rc2 != 0:
        raise Refused("cannot read git state in %s" % cwd)
    paths = porcelain_paths(porcelain)
    return {"git_head": head, "git_dirty": "dirty" if paths else "clean",
            "git_dirty_paths": paths}


def verify_inputs(paths=None, pinned=None):
    """Lock section 1. Refuse on any digest mismatch, naming the file.

    Both directions: a role with no pinned digest is refused too. A gate that checks only
    the digests it happens to hold would pass silently on an input nobody pinned.
    """
    paths = PATHS if paths is None else paths
    pinned = PINNED_SHA256 if pinned is None else pinned
    missing_pin = sorted(set(paths) - set(pinned))
    if missing_pin:
        raise Refused("input role(s) %s have no pinned digest; an unpinned input is an "
                      "unlocked input" % missing_pin)
    bad, out = [], {}
    for role in sorted(paths):
        path, want = paths[role], pinned[role]
        if not os.path.exists(path):
            bad.append("%s (%s): absent" % (role, os.path.basename(path)))
            continue
        got = sha256_file(path)
        if got != want:
            bad.append("%s (%s): sha256 %s, locked %s"
                       % (role, os.path.basename(path), got[:16], want[:16]))
            continue
        out[os.path.basename(path)] = want
    if bad:
        raise Refused("pinned input(s) do not match the lock:\n  " + "\n  ".join(bad))
    return out


# ----------------------------------------------------------------------- the sheet

def parse_sheet(path=SHEET):
    """Return [(row_id, sentence)] in file order.

    Refuses on any count but 41. A membership or scoring answer from a parser that finds
    40 or 42 rows is worthless, so the count is a precondition and not a statistic.
    """
    with io.open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    rows = []
    i = 0
    while i < len(lines):
        m = SHEET_ROW_RE.match(lines[i].strip())
        if not m:
            i += 1
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j >= len(lines) or not lines[j].strip().startswith(">"):
            raise Refused("sheet row %s at line %d has no quoted sentence beneath it"
                          % (m.group(1), i + 1))
        body = []
        while j < len(lines) and lines[j].strip().startswith(">"):
            body.append(lines[j].strip()[1:].strip())
            j += 1
        sentence = " ".join(x for x in body if x).strip()
        if not sentence:
            raise Refused("sheet row %s renders an empty sentence" % m.group(1))
        rows.append((m.group(1), sentence))
        i = j
    if len(rows) != N_ROWS:
        raise Refused("the sheet parser found %d rows, expected %d. The parser is wrong "
                      "and nothing derived from it may be used." % (len(rows), N_ROWS))
    ids = [r for r, _ in rows]
    if len(set(ids)) != len(ids):
        dupes = [k for k, v in collections.Counter(ids).items() if v > 1]
        raise Refused("the sheet prints a duplicate row id: %s" % dupes)
    if len(set(s for _, s in rows)) != N_ROWS:
        raise Refused("the sheet prints a duplicate sentence; rows are meant to be "
                      "distinct sentences")
    return rows


# ------------------------------------------------------------------------- the key

def parse_key(path=KEY):
    """Parse the sealed key's markdown table into {row_id: {column: value}}.

    The key is read here because scoring requires the join. Its contents are never
    printed by this module: only counts and derived figures leave it.
    """
    with io.open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    header = None
    cols = None
    out = {}
    for ln in lines:
        s = ln.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header is None:
            header = s
            cols = [c.replace(" ", "_").lower() for c in cells]
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if len(cells) != len(cols):
            raise Refused("key row has %d cells, header has %d" % (len(cells), len(cols)))
        rec = dict(zip(cols, cells))
        rid = rec.get("sheet_id", "").strip("`")
        if not re.match(r"^[0-9a-f]{6}$", rid):
            raise Refused("key row carries a sheet_id that is not six hex chars")
        if rid in out:
            raise Refused("key names sheet_id %s twice" % rid)
        sids = SID_TOKEN_RE.findall(rec.get("sid", ""))
        want = rec.get("n_items", "").strip("` ")
        if want.isdigit() and len(sids) != int(want):
            raise Refused(
                "key row %s names n_items=%s but its sid cell yields %d token(s). The "
                "split is wrong, or the row's multiplicity is, and the join depends on "
                "both." % (rid, want, len(sids)))
        rec["_sids"] = sids
        out[rid] = rec
    if cols is None:
        raise Refused("no markdown table found in the key")
    if len(out) != N_ROWS:
        raise Refused("the key describes %d rows, expected %d" % (len(out), N_ROWS))
    return cols, out


def discover_population_column(key_rows):
    """Find the key column that partitions the 41 rows as 21 / 19 / 1.

    Deriving the column rather than hardcoding a guess means the scorer is not relying on
    my memory of a label I was not allowed to read. But a function that derives its own
    input can fail silently, so this one refuses unless EXACTLY ONE column produces the
    partition, and it names the column it chose in the result record.
    """
    want = sorted(PARTITION, reverse=True)
    hits = []
    # Only columns the key actually prints. A field this module derived and attached is
    # not a column of the key and must not be able to win the discovery.
    for col in sorted(c for c in next(iter(key_rows.values())) if not c.startswith("_")):
        counts = collections.Counter(r.get(col, "") for r in key_rows.values())
        if sorted(counts.values(), reverse=True) == want and len(counts) == len(want):
            hits.append((col, dict(counts)))
    if len(hits) == 0:
        raise Refused(
            "no key column partitions the %d rows as %s. Either the key's shape changed "
            "or the sheet's stated populations did; both are findings, not defaults."
            % (N_ROWS, PARTITION))
    if len(hits) > 1:
        raise Refused(
            "%d key columns partition the rows as %s (%s). The population column is "
            "ambiguous and guessing it would decide every denominator."
            % (len(hits), PARTITION, ", ".join(c for c, _ in hits)))
    return hits[0]


def classify_populations(col, key_rows):
    """Name the three populations by size, not by reading their labels.

    census = 21 (the whole positive class), draw = 19 (the only rate-bearing subset),
    disputed = 1 (excluded from every denominator).
    """
    by_val = collections.defaultdict(list)
    for rid, rec in key_rows.items():
        by_val[rec[col]].append(rid)
    sizes = {v: len(ids) for v, ids in by_val.items()}
    # Names come from PARTITION by position, not a second hardcoded table. A table keyed
    # on the literal sizes 21/19/1 would silently stop naming anything the day the
    # partition changed, and the names decide which figure may carry a rate.
    want = dict(zip(PARTITION, POPULATION_NAMES))
    if sorted(sizes.values(), reverse=True) != sorted(PARTITION, reverse=True):
        raise Refused("population sizes %s do not match %s" % (sizes, PARTITION))
    pops = {}
    for val, ids in by_val.items():
        pops[want[len(ids)]] = sorted(ids)
    return pops


# ------------------------------------------------------------------- model answers

def load_cells(path=CELLS):
    recs = []
    with io.open(path, encoding="utf-8") as fh:
        for ln in fh:
            ln = ln.strip()
            if ln:
                recs.append(json.loads(ln))
    if not recs:
        raise Refused("no cells in %s" % path)
    return recs


def collapse_model_by_sentence(cells):
    """Lock section 4. Majority over all draws of all items carrying the sentence.

    An exact tie is 'split', which is NOT an answer: it enters no numerator and no
    denominator. The raw counts travel with every row so the collapse can be re-derived
    and disputed. Draw agreement is NOT reported as confidence -- that reading was
    retracted on 2026-09-28 and is not reinstated here.
    """
    by_text = collections.defaultdict(list)
    for r in cells:
        by_text[r["text_sha16"]].append(r)
    out = {}
    for th, rs in by_text.items():
        labels = [r.get("label") for r in rs]
        yes = sum(1 for l in labels if l == "yes")
        no = sum(1 for l in labels if l == "no")
        other = [l for l in labels if l not in ("yes", "no")]
        if other:
            raise Refused("text %s carries %d draw(s) with a label outside yes/no: %s"
                          % (th, len(other), sorted(set(map(str, other)))))
        if yes > no:
            ans = "yes"
        elif no > yes:
            ans = "no"
        else:
            ans = "split"
        out[th] = {"answer": ans, "yes": yes, "no": no, "draws": len(rs),
                   "sid_keys": sorted(set(r["sid_key"] for r in rs))}
    return out


def _item_answers(cells):
    """Collapse cells to one answer per item. A tie is 'split' and is not an answer."""
    by_sid = collections.defaultdict(list)
    for r in cells:
        by_sid[r["sid_key"]].append(r)
    out = {}
    for sid, rs in by_sid.items():
        exp = rs[0]["expected"]
        if any(r["expected"] != exp for r in rs):
            raise Refused("item %s carries two different expected values" % sid)
        yes = sum(1 for r in rs if r["label"] == "yes")
        no = sum(1 for r in rs if r["label"] == "no")
        ans = "split" if yes == no else ("yes" if yes > no else "no")
        out[sid] = {"answer": ans, "expected": exp, "draws": len(rs),
                    "in_arm_a": bool(rs[0].get("in_arm_a")),
                    "in_arm_b": bool(rs[0].get("in_arm_b"))}
    return out


def balanced_accuracy_by_item(cells, arm, recorded):
    """Addendum 1 section 3. Recompute the report's comparison on ITS OWN terms.

    Measured from the run, not assumed: `in_arm_a` / `in_arm_b` mark an item's membership
    among that arm's NEGATIVES. The 21 positives are shared by both arms and carry
    in_arm_a == in_arm_b == False, which is what the run means by "ARM B is a subset of
    ARM A, so one set of cells serves both arms". A first version of this function
    filtered on the flag alone, got one expected class, and refused -- the flag's sense is
    not guessable from its name, so the identity below is asserted rather than trusted.

    Reproduction is asserted on tp / fn / fp / tn as well as the two rates. Four integers
    cannot agree with the record by coincidence; one float can.
    """
    field = "in_arm_" + arm.lower()
    items = _item_answers(cells)
    flagged = sorted(s for s, v in items.items() if v[field])
    wrong_class = [s for s in flagged if items[s]["expected"] != "no"]
    if wrong_class:
        raise Refused(
            "%d item(s) carry %s but are not negatives, so the flag does not mean what "
            "this recomputation assumes it means (%s). Every denominator below would be "
            "wrong." % (len(wrong_class), field, "arm membership among the negatives"))
    positives = sorted(s for s, v in items.items() if v["expected"] == "yes")
    unflagged_negatives = [s for s, v in items.items()
                           if v["expected"] == "no" and not v[field]]
    if any(items[s][field] for s in positives):
        raise Refused("a positive carries %s; the arms are not negatives-only" % field)

    tp = sum(1 for s in positives if items[s]["answer"] == "yes")
    fn = sum(1 for s in positives if items[s]["answer"] == "no")
    tn = sum(1 for s in flagged if items[s]["answer"] == "no")
    fp = sum(1 for s in flagged if items[s]["answer"] == "yes")
    split_pos = sorted(s for s in positives if items[s]["answer"] == "split")
    split_neg = sorted(s for s in flagged if items[s]["answer"] == "split")

    n_pos, n_neg = len(positives), len(flagged)
    if not n_pos or not n_neg:
        raise Refused("arm %s has %d positive(s) and %d negative(s); balanced accuracy "
                      "needs both classes" % (arm, n_pos, n_neg))
    sens = tp / float(n_pos)
    spec = tn / float(n_neg)
    got = {"arm": arm.upper(), "n_positives": n_pos, "n_negatives": n_neg,
           "tp": tp, "fn": fn, "tn": tn, "fp": fp,
           "n_split_positives": len(split_pos), "n_split_negatives": len(split_neg),
           "sensitivity": sens, "specificity": spec,
           "balanced_accuracy": (sens + spec) / 2.0,
           "negatives_outside_this_arm": len(unflagged_negatives),
           "unit": "item", "pooled_with_other_arm": False}

    # Three-way: recomputed from the cells, recorded in the summary, and locked as a
    # constant in this file. A summary swap that somehow passed its digest still cannot
    # move the target, and the locked constant cannot drift from the summary unnoticed.
    disagree = []
    for k in ("tp", "fn", "tn", "fp", "n_positives", "n_negatives"):
        if int(recorded.get(k, -1)) != got[k]:
            disagree.append("%s: recomputed %d, recorded %r" % (k, got[k], recorded.get(k)))
    for k in ("sensitivity", "specificity", "balanced_accuracy"):
        if abs(float(recorded.get(k, -1)) - got[k]) > 1e-12:
            disagree.append("%s: recomputed %.17g, recorded %r" % (k, got[k], recorded.get(k)))
    locked = ARM_TARGETS["arm_" + arm.lower()]
    if abs(locked - got["balanced_accuracy"]) > 1e-12:
        disagree.append("balanced_accuracy: recomputed %.17g, locked constant %.17g"
                        % (got["balanced_accuracy"], locked))
    got["recorded_balanced_accuracy"] = recorded.get("balanced_accuracy")
    got["locked_balanced_accuracy"] = locked
    got["reproduces_report"] = not disagree
    got["disagreements"] = disagree
    return got


def load_summary(path=SUMMARY):
    with io.open(path, encoding="utf-8") as fh:
        s = json.load(fh)
    for k in ("primary", "population"):
        if k not in s:
            raise Refused("the pinned summary has no %r block" % k)
    for arm in ("arm_a", "arm_b"):
        if arm not in s["primary"]:
            raise Refused("the pinned summary's primary block has no %r" % arm)
    return s


def recompute_arms(cells, summary):
    """Both arms, by item, never pooled. Reads only aggregate blocks of the summary."""
    arms = {}
    for name, letter in (("arm_a", "a"), ("arm_b", "b")):
        arms[name] = balanced_accuracy_by_item(cells, letter, summary["primary"][name])
    pop = summary["population"]
    for name, key in (("arm_a", "n_arm_a"), ("arm_b", "n_arm_b")):
        if key in pop and int(pop[key]) != arms[name]["n_negatives"]:
            raise Refused(
                "%s: recomputed %d negatives, population.%s records %r. The arm's "
                "denominator is in dispute and no figure over it may be reported."
                % (name, arms[name]["n_negatives"], key, pop[key]))
    if "n_positives" in pop and int(pop["n_positives"]) != arms["arm_a"]["n_positives"]:
        raise Refused("population.n_positives is %r but %d positives were found; the "
                      "census partition the scorer relies on is not confirmed"
                      % (pop["n_positives"], arms["arm_a"]["n_positives"]))
    if not (set(_arm_sids(cells, "b")) <= set(_arm_sids(cells, "a"))):
        raise Refused("arm B is not a subset of arm A, which the run states it is")
    return arms


def _arm_sids(cells, letter):
    field = "in_arm_" + letter
    return sorted(set(r["sid_key"] for r in cells if r.get(field)))


# ----------------------------------------------------------------------- verdicts

def parse_verdicts(path):
    """Lock section 8. Six refusals, each naming what it saw.

    A partial sheet is not scored partially: an incomplete return is a finding to bring
    back, not a smaller census.
    """
    with io.open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    marks = {}
    disclosure = None
    seen_order = []
    for n, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        d = DISCLOSURE_RE.match(s)
        if d:
            val = d.group(1).lower()
            if val not in DISCLOSURE_VALUES:
                raise Refused("line %d: disclosure %r is not one of %s"
                              % (n, val, ", ".join(DISCLOSURE_VALUES)))
            if disclosure is not None and disclosure != val:
                raise Refused("the file carries two different disclosure values: %r and %r"
                              % (disclosure, val))
            disclosure = val
            continue
        m = VERDICT_RE.match(s)
        if not m:
            raise Refused("line %d is neither a verdict nor a disclosure line: %r"
                          % (n, raw[:80]))
        rid, mark = m.group(1), m.group(2).lower()
        if mark not in MARKS:
            raise Refused("line %d: mark %r for row %s is not one of %s"
                          % (n, mark, rid, ", ".join(MARKS)))
        if rid in marks:
            raise Refused(
                "row %s is answered twice (line %d). A repeated row means the sheet was "
                "answered twice and I will not guess which pass is current -- even when "
                "both marks agree." % (rid, n))
        marks[rid] = mark
        seen_order.append(rid)
    return marks, disclosure, seen_order


def check_verdict_ids(marks, sheet_ids):
    unknown = sorted(set(marks) - set(sheet_ids))
    if unknown:
        raise Refused("verdict file names %d id(s) not on the sheet: %s"
                      % (len(unknown), unknown))
    missing = sorted(set(sheet_ids) - set(marks))
    if missing:
        raise Refused(
            "verdict file answers %d of %d rows; %d missing: %s. A partial sheet is not "
            "scored partially." % (len(marks), N_ROWS, len(missing), missing))


# ------------------------------------------------------------------------ pairings

def _agree(pairs):
    """pairs = [(mine, theirs)]; abstentions must already be removed."""
    n = len(pairs)
    agree = sum(1 for a, b in pairs if a == b)
    return {"n": n, "agree": agree,
            "rate": (agree / float(n)) if n else None,
            "rate_basis": None if n else "no comparable rows"}


def population_figure(name, rows, left, right, pop_kind, leaked, allow_rate):
    """One figure, carrying its own caveats. A caveat in a header is lost the moment a
    number is quoted on its own, so every limit rides on the figure itself."""
    usable, abstain, unscorable_rows = [], [], []
    for rid in rows:
        a, b = left.get(rid), right.get(rid)
        if a in ("unclear", None) or b in ("unclear", None, "split"):
            if a == "unclear":
                abstain.append(rid)
            else:
                unscorable_rows.append(rid)
            continue
        usable.append((a, b))
    fig = _agree(usable)
    fig.update({
        "figure": name,
        "population": pop_kind,
        "unit": "sentence",
        "abstained_rows": sorted(abstain),
        "no_comparable_value_rows": sorted(unscorable_rows),
        "leaked_rows_included": sorted(set(rows) & set(leaked)),
        "is_rate_legal": bool(allow_rate),
    })
    if not allow_rate:
        fig["rate"] = None
        fig["rate_basis"] = (
            "this population is a census of its class; a rate implies a sample it is not "
            "drawn from. Counts only.")
    elif fig["n"] < RATE_FLOOR:
        fig["rate"] = None
        fig["rate_basis"] = (
            "unscorable: %d of %d rows retained, below the locked floor of %d for %s. "
            "Refusals have before now been exactly the hard strata, so a rate over the "
            "easy remainder is a different measurement wearing the same name."
            % (fig["n"], len(rows), RATE_FLOOR, RATE_FLOOR_POPULATION))
    return fig


def adjudication_rows(rows, chris, stored, basis_by_row):
    """Pairing B is an adjudication, never a score. Three-way, with no verdict from me."""
    out = []
    for rid in sorted(rows):
        a, b = chris.get(rid), stored.get(rid)
        if a is None or b is None or a == "unclear" or a == b:
            continue
        out.append({"row": rid, "chris": a, "stored_label": b,
                    "label_basis": basis_by_row.get(rid),
                    "resolution": None,
                    "resolution_choices": ["keep", "take", "neither"],
                    "note": "open for Chris. The scorer takes no side: a tally cannot "
                            "audit its own standard."})
    return out


# ----------------------------------------------------------------------------- run

def preflight(paths=None, pinned=None):
    """Prove the whole input chain before any verdict exists. Aggregates only."""
    paths = PATHS if paths is None else paths
    res = {"mode": "preflight", "run_id": RUN_ID}
    res["inputs_sha256"] = verify_inputs(paths, pinned)
    rows = parse_sheet(paths["sheet"])
    res["sheet_rows"] = len(rows)
    cols, key_rows = parse_key(paths["key"])
    res["key_columns"] = cols
    col, counts = discover_population_column(key_rows)
    res["population_column"] = col
    res["population_sizes"] = sorted(counts.values(), reverse=True)
    pops = classify_populations(col, key_rows)
    res["population_counts"] = {k: len(v) for k, v in pops.items()}

    cells = load_cells(paths["cells"])
    res["cells"] = len(cells)
    model = collapse_model_by_sentence(cells)
    res["model_sentences"] = len(model)

    # Primary join: by text, computed from the sheet's own printed sentence.
    joined, unjoined = {}, []
    for rid, sent in rows:
        th = text_sha16(sent)
        if th in model:
            joined[rid] = th
        else:
            unjoined.append(rid)
    res["rows_joined_to_model"] = len(joined)
    res["rows_without_model_answer"] = sorted(unjoined)
    if sorted(unjoined) != [UNANSWERED_ROW]:
        raise Refused(
            "expected exactly one row with no model answer (%s, V38, registered as run "
            "by nobody) and found %s. The run's population or the sheet changed."
            % (UNANSWERED_ROW, sorted(unjoined) or "none"))

    # Second channel: the key's own sid(s) must be exactly the items the text join found.
    # Set equality, not membership -- a row whose key names two of three carrying items
    # would pass a membership test while the collapse pooled a third item's draws.
    mismatched = []
    for rid, th in joined.items():
        want = set(key_rows[rid]["_sids"])
        got = set(model[th]["sid_keys"])
        if want and want != got:
            mismatched.append({"row": rid, "n_key_sids": len(want),
                               "n_joined_sids": len(got),
                               "n_key_only": len(want - got),
                               "n_join_only": len(got - want)})
    res["key_sid_disagrees_with_text_join"] = mismatched
    if mismatched:
        raise Refused(
            "for %d row(s) the key's sid set is not the set the text join found (%s). "
            "Two channels disagree about which items a row is, and a scorer cannot pick "
            "one." % (len(mismatched), [m["row"] for m in mismatched]))
    res["rows_with_multiple_items"] = sorted(
        rid for rid, th in joined.items() if len(model[th]["sid_keys"]) > 1)

    res["draws_per_row"] = dict(collections.Counter(
        model[th]["draws"] for th in joined.values()))
    res["model_split_rows"] = sorted(r for r, th in joined.items()
                                     if model[th]["answer"] == "split")
    res["leaked_rows_on_sheet"] = sorted(LEAKED_ROWS)
    arms = recompute_arms(cells, load_summary(paths["summary"]))
    res["arms"] = arms
    res["arms_reproduce_report"] = all(a["reproduces_report"] for a in arms.values())
    return res


def score(verdicts_path, paths=None, pinned=None):
    paths = PATHS if paths is None else paths
    res = {"mode": "score", "run_id": RUN_ID,
           "verdicts_file": os.path.basename(verdicts_path),
           "verdicts_sha256": sha256_file(verdicts_path)}
    res["inputs_sha256"] = verify_inputs(paths, pinned)

    rows = parse_sheet(paths["sheet"])
    sentences = dict(rows)
    cols, key_rows = parse_key(paths["key"])
    col, _ = discover_population_column(key_rows)
    pops = classify_populations(col, key_rows)
    res["population_column"] = col
    res["population_counts"] = {k: len(v) for k, v in pops.items()}

    cells = load_cells(paths["cells"])
    model = collapse_model_by_sentence(cells)

    marks, disclosure, _ = parse_verdicts(verdicts_path)
    check_verdict_ids(marks, list(sentences))
    res["disclosure"] = disclosure
    res["marks_tally"] = dict(collections.Counter(marks.values()))

    # model answer per sheet row, by text
    model_by_row, draws_by_row = {}, {}
    for rid, sent in rows:
        th = text_sha16(sent)
        if th in model:
            model_by_row[rid] = model[th]["answer"]
            draws_by_row[rid] = {"yes": model[th]["yes"], "no": model[th]["no"],
                                 "draws": model[th]["draws"]}
    res["rows_without_model_answer"] = sorted(set(sentences) - set(model_by_row))
    res["draws_by_row"] = draws_by_row

    # stored hand label, expressed in the sheet's yes/no space
    stored_by_row, basis_by_row = {}, {}
    by_text_exp = {}
    for r in cells:
        by_text_exp.setdefault(r["text_sha16"], (r["expected"], r.get("label_basis")))
    for rid, sent in rows:
        th = text_sha16(sent)
        if th in by_text_exp:
            stored_by_row[rid], basis_by_row[rid] = by_text_exp[th]

    figures = []
    # Lock section 7: the gate. Pairing A is withheld entirely without disclosure.
    if disclosure is None:
        res["pairing_a"] = {
            "withheld": True,
            "reason": ("the verdict file carries no 'disclosure:' line, so pairing A is "
                       "not emitted. Recording the flag is not acting on it."),
            "expected_line": "disclosure: %s" % " | ".join(DISCLOSURE_VALUES)}
    else:
        a_figs = []
        for kind, allow_rate in (("census", False), ("draw", True)):
            rows_in = [r for r in pops[kind] if r != UNANSWERED_ROW]
            f = population_figure("A: Chris vs the model", rows_in, marks, model_by_row,
                                  kind, LEAKED_ROWS, allow_rate)
            f["excluded_rows"] = ([UNANSWERED_ROW] if UNANSWERED_ROW in pops[kind] else [])
            if f["excluded_rows"]:
                f["excluded_basis"] = (
                    "%s is V38, registered as run by nobody; it has no model answer. "
                    "Denominator reported as n-1 with the reason attached, never "
                    "silently as a smaller N." % UNANSWERED_ROW)
            f["disclosure"] = disclosure
            f["informed"] = (disclosure != "blind")
            f["reader_comparison_only"] = (
                "two readers on a stated rule. NOT a measurement of the frozen prompt.")
            a_figs.append(f)
            if f["leaked_rows_included"]:
                g = population_figure(
                    "A: Chris vs the model, leaked rows dropped",
                    [r for r in rows_in if r not in LEAKED_ROWS],
                    marks, model_by_row, kind, (), allow_rate)
                g["disclosure"] = disclosure
                g["informed"] = (disclosure != "blind")
                g["variant_of"] = f["figure"] + " / " + kind
                a_figs.append(g)
        res["pairing_a"] = {"withheld": False, "figures": a_figs}

    b_figs = []
    for kind, allow_rate in (("census", False), ("draw", True)):
        f = population_figure("B: Chris vs the stored hand label", pops[kind], marks,
                              stored_by_row, kind, LEAKED_ROWS, allow_rate)
        f["not_a_score_of_chris"] = (
            "an adjudication of the stored ground truth. The stored label is a claim, "
            "not a standard.")
        b_figs.append(f)
    res["pairing_b"] = {
        "figures": b_figs,
        "adjudications": adjudication_rows(sorted(sentences), marks, stored_by_row,
                                           basis_by_row),
    }

    arms = recompute_arms(cells, load_summary(paths["summary"]))
    res["pairing_c"] = {
        "arms_by_item": arms,
        "never_pooled": "arm B is a subset of arm A; their denominators are separate.",
        "by_sentence_separate_quantity": population_figure(
            "C: model vs the stored hand label, by sentence",
            [r for r in sentences if r != UNANSWERED_ROW],
            model_by_row, stored_by_row, "sheet-rows-minus-unanswered", LEAKED_ROWS, False),
    }
    if not all(a["reproduces_report"] for a in arms.values()):
        res["pairing_c"]["WARNING"] = (
            "a recomputed arm does not match the scored-look report. Either the pinned "
            "run is not the run that report describes, or the report is wrong. Both are "
            "findings, not rounding.")

    res["cannot_measure"] = [
        "not the frozen prompt: every figure is two readers on a stated rule",
        "no prevalence, precision, recall or F over the sheet, which is enriched",
        "not the model's answer to row %s, which does not exist" % UNANSWERED_ROW,
        "not whether the stored hand labels are right",
        "no rate over the census class, which is a census and not a sample",
        "no model call and no network call was made",
    ]
    return res


def write_result(res, out_dir, scorer_sha, test_sha, repo_root):
    """A measurement not persisted is a comment."""
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    res["scorer"] = {"path": "pipeline/eval/score_sheet41.py", "blob_sha1": scorer_sha,
                     "test_blob_sha1": test_sha}
    res["lock"] = ["LOCK_SCORER_sheet41_96393150d0e2_20261128_laneA1.md",
                   "LOCK_SCORER_sheet41_96393150d0e2_ADDENDUM_1_20261128_laneA1.md"]
    res["code_git"] = git_state(repo_root)
    res["dv_git"] = git_state(DV)
    res["written_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cfg = json.dumps({k: res[k] for k in ("run_id", "inputs_sha256", "code_git", "dv_git")},
                     sort_keys=True)
    res["config_sha256"] = hashlib.sha256(cfg.encode("utf-8")).hexdigest()[:16]
    name = "score_sheet41_%s_%s.json" % (res["mode"], res["config_sha256"])
    path = os.path.join(out_dir, name)
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False))
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preflight", action="store_true",
                    help="prove the input chain without any verdict file")
    ap.add_argument("--verdicts", help="path to Chris's returned marks")
    ap.add_argument("--out", help="directory for the result record")
    ap.add_argument("--allow-uncommitted", action="store_true",
                    help="skip the committed-blob check. Results so produced are "
                         "provisional and may not be cited.")
    a = ap.parse_args(argv)
    if bool(a.preflight) == bool(a.verdicts):
        ap.error("pass exactly one of --preflight or --verdicts")

    here = os.path.abspath(__file__)
    repo_root = _repo_root(os.path.dirname(here))
    scorer_sha = test_sha = None
    if not a.allow_uncommitted:
        scorer_sha = committed_self_check(here)
        tpath = os.path.join(os.path.dirname(here), "test_score_sheet41.py")
        if os.path.exists(tpath):
            test_sha = committed_self_check(tpath)

    try:
        res = preflight() if a.preflight else score(a.verdicts)
    except Refused as e:
        sys.stderr.write("REFUSED: %s\n" % e)
        return 2

    res["provisional"] = bool(a.allow_uncommitted)
    if a.out:
        path = write_result(res, a.out, scorer_sha, test_sha, repo_root)
        print("result: %s" % path)
    else:
        print(json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
