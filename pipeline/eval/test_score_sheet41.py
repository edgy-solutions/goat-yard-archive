# -*- coding: utf-8 -*-
u"""Born-tests for score_sheet41.py. Lane A1 / session 2102d9d0.

Run: python -B pipeline/eval/test_score_sheet41.py

This file is INSIDE the scorer's committed-blob gate: score_sheet41.py checks its own
blob AND this file's against their committed blobs, so the proof that the gate refuses
cannot be edited away after the gate has been satisfied.

Every refusal is proved BY MUTATION, not by green. This session has already produced a
born-test that passed green over the exact hardcoded endpoint it existed to find, and a
check that reported a host which does not exist. So:

  - each refusal in the lock's section 8 is shown to FIRE on a crafted input;
  - the disclosure gate of section 7 is shown to WITHHOLD pairing A;
  - the unscorable branch of section 6 is shown to FIRE below the floor;
  - the live checks run against the REAL pinned inputs, so a parser that works only on
    the fixture cannot pass.

Two populations of check, and the difference matters:

  LIVE checks read the six pinned files and assert against the run's own recorded
  figures. These are the ones that can catch a real defect.

  FIXTURE checks run the whole scorer over a small synthetic sheet/key/cells triple whose
  recorded summary this file computes from the same synthetic data. That channel agrees
  by construction and is NOT evidence about the arms -- it exists to drive branches that
  the real data does not reach. The real adjudication of the arms is the live check
  t_both_arms_reproduce_the_report_three_ways.

A synthetic verdict file is used only against the FIXTURE. Running one against the real
sheet would make the adjudication block name every row whose stored label differs from
the fabricated mark, which is a leak of class membership, and Chris's constraint is that
the pool stays unlabelled until he has answered.

An exception in a hand-rolled suite ENDS THE RUN SILENTLY, which has cost two runs on
this project. Each check runs in its own try/except, every result is recorded, and the
last line asserts that the number of results equals the number of REGISTERED checks.

No model call, no network call, and no write outside a temporary directory.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_sheet41 as S   # noqa: E402

CHECKS = []
ASSERTS = [0]


def check(fn):
    CHECKS.append(fn)
    return fn


def eq(got, want, what):
    ASSERTS[0] += 1
    if got != want:
        raise AssertionError("%s: got %r, want %r" % (what, got, want))


def truth(cond, what):
    ASSERTS[0] += 1
    if not cond:
        raise AssertionError("%s: false" % what)


def close(got, want, what, tol=1e-12):
    ASSERTS[0] += 1
    if abs(got - want) > tol:
        raise AssertionError("%s: got %.17g, want %.17g" % (what, got, want))


def refuses(fn, needle, what):
    """fn() must raise S.Refused, and the message must name the cause.

    'Refused with some message' is weaker than 'refused for this reason': a refusal
    raised by an unrelated earlier check would satisfy the former and tell us nothing
    about the branch under test.
    """
    ASSERTS[0] += 1
    try:
        fn()
    except S.Refused as e:
        if needle.lower() not in str(e).lower():
            raise AssertionError("%s: refused, but message %r lacks %r"
                                 % (what, str(e), needle))
        return
    raise AssertionError("%s: did NOT refuse" % what)


def h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@contextlib.contextmanager
def patched(**kw):
    """Temporarily replace module constants, restoring them even on failure."""
    old = {}
    for k, v in kw.items():
        if not hasattr(S, k):
            raise AssertionError("cannot patch %r: the scorer has no such name" % k)
        old[k] = getattr(S, k)
        setattr(S, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(S, k, v)


# =========================================================================== fixture

# (row id, origin, expected, model answer, in arm A, in arm B, n items)
FIXTURE_ROWS = [
    ("aa0001", "CENSUS",   "yes", "yes", False, False, 1),
    ("aa0002", "CENSUS",   "yes", "no",  False, False, 1),
    ("aa0003", "CENSUS",   "yes", "yes", False, False, 1),
    ("aa0004", "CENSUS",   "yes", "no",  False, False, 1),
    ("aa0005", "CENSUS",   "no",  "no",  True,  True,  1),
    ("aa0006", "DRAW",     "no",  "no",  True,  True,  1),
    ("aa0007", "DRAW",     "no",  "yes", True,  False, 1),
    ("aa0008", "DRAW",     "no",  "no",  True,  True,  1),
    ("aa0009", "DRAW",     "no",  "no",  True,  True,  2),
    ("aa000a", "DISPUTED", None,  None,  False, False, 1),
]
FIXTURE_PARTITION = (5, 4, 1)
FIXTURE_UNANSWERED = "aa000a"
FIXTURE_LEAKED = ("aa0007",)
FIXTURE_DRAWS = 4


def _sentence(rid):
    return (u"Fixture sentence for row %s, long enough to look like a real one on the "
            u"page." % rid)


def build_fixture(tmp, sheet_rows=None, key_rows=None, cells=None):
    """Write a synthetic sheet/key/cells/summary triple and return (paths, pinned).

    Overrides let a check corrupt exactly one input and leave the others valid, so a
    refusal is attributable to the thing that was changed.
    """
    rows = FIXTURE_ROWS if sheet_rows is None else sheet_rows
    os.makedirs(tmp, exist_ok=True)

    # --- sheet
    out = [u"# Fixture sheet\n"]
    for rid, _, _, _, _, _, _ in rows:
        out.append(u"**`%s`**\n" % rid)
        out.append(u"> %s\n" % _sentence(rid))
    sheet_path = os.path.join(tmp, "sheet.md")
    io.open(sheet_path, "w", encoding="utf-8", newline="\n").write(u"\n".join(out))

    # --- cells, one record per item per draw
    recs = []
    for rid, _, expected, answer, in_a, in_b, n_items in rows:
        if expected is None:
            continue
        for i in range(n_items):
            sid = u"fixture_%s#%02d" % (rid, i)
            for d in range(FIXTURE_DRAWS):
                recs.append({"sid_key": sid, "text_sha16": h16(_sentence(rid)),
                             "expected": expected, "label": answer,
                             "label_basis": "audit_confirmed", "draw_index": d,
                             "in_arm_a": in_a, "in_arm_b": in_b})
    if cells is not None:
        recs = cells
    cells_path = os.path.join(tmp, "cells.jsonl")
    with io.open(cells_path, "w", encoding="utf-8", newline="\n") as fh:
        for r in recs:
            fh.write(json.dumps(r, sort_keys=True) + u"\n")

    # --- key
    hdr = u"| sheet_id | stratum | origin | census row | split | n_items | sid | retired row |"
    sep = u"|---|---|---|---|---|---|---|---|"
    lines = [u"# Fixture key\n", hdr, sep]
    for rid, origin, expected, _, _, _, n_items in rows:
        sids = u" + ".join(u"`fixture_%s#%02d`" % (rid, i) for i in range(n_items))
        lines.append(u"| `%s` | st | %s | C01 | live | %d | %s | - |"
                     % (rid, origin, n_items, sids))
    if key_rows is not None:
        lines = key_rows
    key_path = os.path.join(tmp, "key.md")
    io.open(key_path, "w", encoding="utf-8", newline="\n").write(u"\n".join(lines) + u"\n")

    # --- summary, computed from the same synthetic data: agrees by construction
    items = {}
    for r in recs:
        items.setdefault(r["sid_key"], []).append(r)
    primary = {}
    for arm, field in (("arm_a", "in_arm_a"), ("arm_b", "in_arm_b")):
        pos = [s for s, rs in items.items() if rs[0]["expected"] == "yes"]
        neg = [s for s, rs in items.items() if rs[0].get(field)]
        tp = sum(1 for s in pos if items[s][0]["label"] == "yes")
        fn = sum(1 for s in pos if items[s][0]["label"] == "no")
        tn = sum(1 for s in neg if items[s][0]["label"] == "no")
        fp = sum(1 for s in neg if items[s][0]["label"] == "yes")
        sens, spec = tp / float(len(pos)), tn / float(len(neg))
        primary[arm] = {"arm": arm[-1].upper(), "tp": tp, "fn": fn, "tn": tn, "fp": fp,
                        "n_positives": len(pos), "n_negatives": len(neg),
                        "sensitivity": sens, "specificity": spec,
                        "balanced_accuracy": (sens + spec) / 2.0}
    summary = {"primary": primary,
               "population": {"n_positives": primary["arm_a"]["n_positives"],
                              "n_arm_a": primary["arm_a"]["n_negatives"],
                              "n_arm_b": primary["arm_b"]["n_negatives"]}}
    summary_path = os.path.join(tmp, "summary.json")
    io.open(summary_path, "w", encoding="utf-8", newline="\n").write(
        json.dumps(summary, indent=1, sort_keys=True))

    for name in ("build.json", "items.json"):
        io.open(os.path.join(tmp, name), "w", encoding="utf-8",
                newline="\n").write(u'{"fixture": true}')

    paths = {"sheet": sheet_path, "key": key_path, "cells": cells_path,
             "summary": summary_path, "build": os.path.join(tmp, "build.json"),
             "items": os.path.join(tmp, "items.json")}
    pinned = {k: S.sha256_file(v) for k, v in paths.items()}
    targets = {a: primary[a]["balanced_accuracy"] for a in primary}
    return paths, pinned, targets


@contextlib.contextmanager
def fixture(unanswered=FIXTURE_UNANSWERED, **kw):
    tmp = tempfile.mkdtemp(prefix="score41_")
    try:
        paths, pinned, targets = build_fixture(tmp, **kw)
        # N_ROWS stays at the full fixture width even when a check writes a short sheet:
        # that is what makes the short sheet refuse.
        with patched(N_ROWS=len(FIXTURE_ROWS), PARTITION=FIXTURE_PARTITION,
                     UNANSWERED_ROW=unanswered, LEAKED_ROWS=FIXTURE_LEAKED,
                     ARM_TARGETS=targets):
            yield paths, pinned, tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def verdict_file(tmp, marks=None, disclosure="blind", name="verdicts.md", extra=None):
    lines = []
    if disclosure is not None:
        lines.append(u"disclosure: %s" % disclosure)
    if marks is None:
        marks = [(rid, "yes") for rid, _, _, _, _, _, _ in FIXTURE_ROWS]
    for rid, mark in marks:
        lines.append(u"%s %s" % (rid, mark))
    if extra:
        lines.extend(extra)
    path = os.path.join(tmp, name)
    io.open(path, "w", encoding="utf-8", newline="\n").write(u"\n".join(lines) + u"\n")
    return path


# ============================================================= LIVE: the real inputs

@check
def t_the_six_pinned_inputs_are_present_and_unchanged():
    """The live detector. If this fails, nothing else about the real data means anything."""
    got = S.verify_inputs()
    eq(len(got), 6, "pinned inputs verified")
    eq(sorted(S.PINNED_SHA256), ["build", "cells", "items", "key", "sheet", "summary"],
       "pinned roles")
    eq(sorted(S.PATHS), sorted(S.PINNED_SHA256), "every path has a pinned digest")


@check
def t_the_real_sheet_parses_to_exactly_41_distinct_rows():
    rows = S.parse_sheet()
    eq(len(rows), 41, "sheet rows")
    eq(len(set(r for r, _ in rows)), 41, "distinct row ids")
    eq(len(set(s for _, s in rows)), 41, "distinct sentences")
    truth(all(len(s) > 20 for _, s in rows), "every row renders a real sentence")


@check
def t_the_population_column_is_unique_and_partitions_21_19_1():
    _, key_rows = S.parse_key()
    eq(len(key_rows), 41, "key rows")
    col, counts = S.discover_population_column(key_rows)
    eq(sorted(counts.values(), reverse=True), [21, 19, 1], "the partition")
    pops = S.classify_populations(col, key_rows)
    eq({k: len(v) for k, v in pops.items()},
       {"census": 21, "draw": 19, "disputed": 1}, "named populations")
    # Independent confirmation from the run, which never saw the key.
    pop = S.load_summary()["population"]
    eq(int(pop["n_positives"]), 21, "population.n_positives confirms the census size")


@check
def t_the_key_sid_set_and_n_items_agree_with_the_text_join_on_every_joined_row():
    res = S.preflight()
    eq(res["key_sid_disagrees_with_text_join"], [], "three channels agree")
    eq(res["rows_joined_to_model"], 40, "rows joined by text")
    eq(res["rows_without_model_answer"], [S.UNANSWERED_ROW], "the one unanswered row")
    eq(res["rows_with_multiple_items"], sorted(S.LEAKED_ROWS),
       "the multi-item rows are exactly the rows the run records as leaked")
    # keyed by int in process; the JSON record stringifies them. Assert the value.
    eq(res["draws_per_row"], {8: 38, 24: 2}, "draws pooled per sentence")


@check
def t_both_arms_reproduce_the_report_three_ways():
    """Recomputed from the cells, recorded in the summary, locked as a constant here.

    Asserted on tp/fn/fp/tn as well as the rates: four integers cannot agree by accident,
    one float can. This is the check that would catch a wrong pinned run.
    """
    cells = S.load_cells()
    arms = S.recompute_arms(cells, S.load_summary())
    eq(arms["arm_a"]["disagreements"], [], "arm A disagreements")
    eq(arms["arm_b"]["disagreements"], [], "arm B disagreements")
    eq((arms["arm_a"]["tp"], arms["arm_a"]["fn"], arms["arm_a"]["tn"],
        arms["arm_a"]["fp"]), (10, 11, 36, 1), "arm A confusion counts")
    eq((arms["arm_b"]["tp"], arms["arm_b"]["fn"], arms["arm_b"]["tn"],
        arms["arm_b"]["fp"]), (10, 11, 33, 1), "arm B confusion counts")
    eq((arms["arm_a"]["n_negatives"], arms["arm_b"]["n_negatives"]), (37, 34),
       "the arms' own denominators")
    close(arms["arm_a"]["balanced_accuracy"], 0.7245817245817245, "arm A balanced acc")
    close(arms["arm_b"]["balanced_accuracy"], 0.7233893557422969, "arm B balanced acc")
    truth(not arms["arm_a"]["pooled_with_other_arm"], "arm A is not pooled")
    eq(arms["arm_b"]["negatives_outside_this_arm"], 3, "arm A has 3 negatives arm B lacks")


@check
def t_the_shared_positives_are_not_flagged_into_either_arm():
    """Measured, not assumed: in_arm_* marks negatives, and the 21 positives carry False.

    A first version of the recomputation filtered on the flag, saw one class and refused.
    The flag's sense is not guessable from its name, so it is asserted here.
    """
    cells = S.load_cells()
    items = S._item_answers(cells)
    pos = [s for s, v in items.items() if v["expected"] == "yes"]
    eq(len(pos), 21, "positives")
    truth(not any(items[s]["in_arm_a"] or items[s]["in_arm_b"] for s in pos),
          "no positive carries an arm flag")
    flagged_a = [s for s, v in items.items() if v["in_arm_a"]]
    truth(all(items[s]["expected"] == "no" for s in flagged_a),
          "every in_arm_a item is a negative")
    truth(set(s for s, v in items.items() if v["in_arm_b"]) <= set(flagged_a),
          "arm B's negatives are a subset of arm A's")


# ============================================= digest and provenance refusals (sec 1)

@check
def t_a_changed_byte_in_a_pinned_input_refuses_and_names_the_role():
    with fixture() as (paths, pinned, tmp):
        with io.open(paths["sheet"], "a", encoding="utf-8") as fh:
            fh.write(u"\nan added line\n")
        refuses(lambda: S.verify_inputs(paths, pinned), "sheet",
                "a changed sheet refuses, naming the role")


@check
def t_an_absent_pinned_input_refuses():
    with fixture() as (paths, pinned, tmp):
        os.remove(paths["cells"])
        refuses(lambda: S.verify_inputs(paths, pinned), "absent",
                "an absent input refuses")


@check
def t_an_input_with_no_pinned_digest_refuses():
    """Both directions. A gate that checks only the digests it holds passes on the rest."""
    with fixture() as (paths, pinned, tmp):
        thin = dict(pinned)
        del thin["summary"]
        refuses(lambda: S.verify_inputs(paths, thin), "no pinned digest",
                "an unpinned input role refuses")


@check
def t_the_committed_blob_gate_refuses_when_the_file_is_not_committed():
    tmp = tempfile.mkdtemp(prefix="score41_git_")
    try:
        _git_init(tmp)
        p = os.path.join(tmp, "thing.py")
        io.open(p, "w", encoding="utf-8", newline="\n").write(u"x = 1\n")
        refuses(lambda: S.committed_self_check(p), "not committed",
                "an uncommitted file refuses")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@check
def t_the_committed_blob_gate_refuses_when_disk_differs_from_head():
    tmp = tempfile.mkdtemp(prefix="score41_git_")
    try:
        _git_init(tmp)
        p = os.path.join(tmp, "thing.py")
        io.open(p, "w", encoding="utf-8", newline="\n").write(u"x = 1\n")
        _git(["add", "thing.py"], tmp)
        _git(["commit", "-m", "add"], tmp)
        eq(len(S.committed_self_check(p)), 40, "a committed file returns its blob sha")
        io.open(p, "w", encoding="utf-8", newline="\n").write(u"x = 2\n")
        refuses(lambda: S.committed_self_check(p), "differs from its committed blob",
                "an edited committed file refuses")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@check
def t_the_gate_covers_this_test_file_too():
    src = io.open(os.path.abspath(__file__).replace("test_score_sheet41.py",
                                                    "score_sheet41.py"),
                  encoding="utf-8").read()
    body = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    truth("test_score_sheet41.py" in body,
          "the scorer gates this test file's blob as well as its own")
    truth("committed_self_check(here)" in body, "the scorer gates itself")


def _git(args, cwd):
    return subprocess.call(["git"] + args, cwd=cwd,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _git_init(tmp):
    _git(["init", "-q"], tmp)
    _git(["config", "user.email", "t@example.invalid"], tmp)
    _git(["config", "user.name", "t"], tmp)
    _git(["config", "commit.gpgsign", "false"], tmp)


# ================================================== sheet and key parser refusals (8)

@check
def t_a_sheet_with_the_wrong_row_count_refuses():
    with fixture(sheet_rows=FIXTURE_ROWS[:-1]) as (paths, pinned, tmp):
        refuses(lambda: S.parse_sheet(paths["sheet"]), "expected %d" % len(FIXTURE_ROWS),
                "a short sheet refuses")


@check
def t_a_duplicate_row_id_refuses():
    rows = list(FIXTURE_ROWS)
    rows[1] = ("aa0001",) + rows[1][1:]
    with fixture(sheet_rows=rows) as (paths, pinned, tmp):
        refuses(lambda: S.parse_sheet(paths["sheet"]), "duplicate row id",
                "a repeated row id refuses")


@check
def t_a_duplicate_sentence_refuses():
    with fixture() as (paths, pinned, tmp):
        src = io.open(paths["sheet"], encoding="utf-8").read()
        src = src.replace(_sentence("aa0002"), _sentence("aa0001"))
        io.open(paths["sheet"], "w", encoding="utf-8", newline="\n").write(src)
        refuses(lambda: S.parse_sheet(paths["sheet"]), "duplicate sentence",
                "two rows printing one sentence refuses")


@check
def t_a_row_with_no_quoted_sentence_refuses():
    with fixture() as (paths, pinned, tmp):
        src = io.open(paths["sheet"], encoding="utf-8").read()
        src = src.replace(u"> " + _sentence("aa0003"), u"not a quoted sentence")
        io.open(paths["sheet"], "w", encoding="utf-8", newline="\n").write(src)
        refuses(lambda: S.parse_sheet(paths["sheet"]), "no quoted sentence",
                "a row with no sentence refuses")


@check
def t_n_items_disagreeing_with_the_sid_cell_refuses():
    """The third channel. This is the defect that stopped the first preflight."""
    with fixture() as (paths, pinned, tmp):
        src = io.open(paths["key"], encoding="utf-8").read()
        src = src.replace(u"| 2 | `fixture_aa0009#00` + `fixture_aa0009#01` |",
                          u"| 3 | `fixture_aa0009#00` + `fixture_aa0009#01` |")
        io.open(paths["key"], "w", encoding="utf-8", newline="\n").write(src)
        refuses(lambda: S.parse_key(paths["key"]), "n_items",
                "a row whose n_items contradicts its sid cell refuses")


@check
def t_a_key_naming_a_row_twice_refuses():
    with fixture() as (paths, pinned, tmp):
        lines = io.open(paths["key"], encoding="utf-8").read().splitlines()
        row = [l for l in lines if l.startswith("| `aa0005`")][0]
        io.open(paths["key"], "w", encoding="utf-8", newline="\n").write(
            u"\n".join(lines + [row]) + u"\n")
        refuses(lambda: S.parse_key(paths["key"]), "twice",
                "a key naming one row twice refuses")


@check
def t_a_key_with_the_wrong_row_count_refuses():
    with fixture() as (paths, pinned, tmp):
        lines = io.open(paths["key"], encoding="utf-8").read().splitlines()
        keep = [l for l in lines if not l.startswith("| `aa0005`")]
        io.open(paths["key"], "w", encoding="utf-8", newline="\n").write(
            u"\n".join(keep) + u"\n")
        refuses(lambda: S.parse_key(paths["key"]), "describes",
                "a key missing a row refuses")


@check
def t_a_multi_sid_cell_splits_on_the_key_s_own_punctuation():
    with fixture() as (paths, pinned, tmp):
        _, krows = S.parse_key(paths["key"])
        eq(krows["aa0009"]["_sids"],
           ["fixture_aa0009#00", "fixture_aa0009#01"], "both sids recovered")
        eq(krows["aa0001"]["_sids"], ["fixture_aa0001#00"], "a single sid cell")


# ======================================== population discovery refusals (sec 3 and 11)

@check
def t_no_column_with_the_partition_refuses():
    rows = [(r[0], "SAME") + r[2:] for r in FIXTURE_ROWS]
    with fixture(sheet_rows=FIXTURE_ROWS) as (paths, pinned, tmp):
        _, krows = S.parse_key(paths["key"])
        for rec in krows.values():
            rec["origin"] = "SAME"
        refuses(lambda: S.discover_population_column(krows), "no key column",
                "a key with no partitioning column refuses")


@check
def t_two_columns_with_the_partition_refuses():
    with fixture() as (paths, pinned, tmp):
        _, krows = S.parse_key(paths["key"])
        for rec in krows.values():
            rec["stratum"] = rec["origin"]
        refuses(lambda: S.discover_population_column(krows), "ambiguous",
                "two columns producing the partition refuses")


@check
def t_a_derived_field_cannot_win_the_column_discovery():
    """_sids is attached by this module and is not a column of the key."""
    with fixture() as (paths, pinned, tmp):
        _, krows = S.parse_key(paths["key"])
        col, _ = S.discover_population_column(krows)
        eq(col, "origin", "the discovered column")
        truth(not col.startswith("_"), "a derived field did not win")


@check
def t_classify_names_the_populations_by_size_not_by_label():
    with fixture() as (paths, pinned, tmp):
        _, krows = S.parse_key(paths["key"])
        pops = S.classify_populations("origin", krows)
        eq({k: len(v) for k, v in pops.items()},
           {"census": 5, "draw": 4, "disputed": 1}, "fixture populations")
        # The names come from PARTITION by position, so a 5/4/1 fixture is named by the
        # same rule as the real 21/19/1 sheet. No second size table to drift.
        eq(S.POPULATION_NAMES, ("census", "draw", "disputed"), "the names are positional")
        origins = dict((name, sorted(set(krows[r]["origin"] for r in rs)))
                       for name, rs in pops.items())
        eq(origins, {"census": ["CENSUS"], "draw": ["DRAW"], "disputed": ["DISPUTED"]},
           "each population is exactly one value of the discovered column")


# ========================================================= collapse and arm refusals

@check
def t_majority_collapses_and_an_exact_tie_is_split():
    cells = ([{"sid_key": "a#0", "text_sha16": "t1", "label": "yes"}] * 3 +
             [{"sid_key": "a#0", "text_sha16": "t1", "label": "no"}] * 2 +
             [{"sid_key": "b#0", "text_sha16": "t2", "label": "yes"}] * 2 +
             [{"sid_key": "b#0", "text_sha16": "t2", "label": "no"}] * 2)
    got = S.collapse_model_by_sentence(cells)
    eq(got["t1"]["answer"], "yes", "3 yes to 2 no collapses to yes")
    eq((got["t1"]["yes"], got["t1"]["no"], got["t1"]["draws"]), (3, 2, 5),
       "the raw counts travel with the collapse")
    eq(got["t2"]["answer"], "split", "an exact tie is split, not an answer")


@check
def t_a_label_outside_yes_no_refuses_rather_than_being_dropped():
    cells = [{"sid_key": "a#0", "text_sha16": "t1", "label": "yes"},
             {"sid_key": "a#0", "text_sha16": "t1", "label": "maybe"}]
    refuses(lambda: S.collapse_model_by_sentence(cells), "outside yes/no",
            "an unexpected label refuses")


@check
def t_a_positive_flagged_into_an_arm_refuses():
    with fixture() as (paths, pinned, tmp):
        cells = S.load_cells(paths["cells"])
        for r in cells:
            if r["expected"] == "yes":
                r["in_arm_a"] = True
        summary = S.load_summary(paths["summary"])
        refuses(lambda: S.balanced_accuracy_by_item(cells, "a", summary["primary"]["arm_a"]),
                "not negatives",
                "a positive carrying an arm flag refuses")


@check
def t_a_tampered_recorded_block_is_reported_as_a_disagreement():
    with fixture() as (paths, pinned, tmp):
        cells = S.load_cells(paths["cells"])
        summary = S.load_summary(paths["summary"])
        rec = dict(summary["primary"]["arm_a"])
        rec["tp"] = rec["tp"] + 1
        got = S.balanced_accuracy_by_item(cells, "a", rec)
        truth(not got["reproduces_report"], "a wrong recorded tp does not reproduce")
        truth(any("tp" in d for d in got["disagreements"]),
              "the disagreement names tp")


@check
def t_a_denominator_in_dispute_refuses_rather_than_reporting():
    with fixture() as (paths, pinned, tmp):
        cells = S.load_cells(paths["cells"])
        summary = S.load_summary(paths["summary"])
        summary["population"]["n_arm_a"] = 99
        refuses(lambda: S.recompute_arms(cells, summary), "denominator is in dispute",
                "a disputed arm denominator refuses")


@check
def t_a_locked_constant_that_drifts_from_the_data_is_a_disagreement():
    with fixture() as (paths, pinned, tmp):
        cells = S.load_cells(paths["cells"])
        summary = S.load_summary(paths["summary"])
        with patched(ARM_TARGETS={"arm_a": 0.123, "arm_b": 0.456}):
            got = S.balanced_accuracy_by_item(cells, "a", summary["primary"]["arm_a"])
        truth(not got["reproduces_report"], "a drifted locked constant is caught")
        truth(any("locked constant" in d for d in got["disagreements"]),
              "the disagreement names the locked constant")


# ================================================= verdict parser refusals (sec 8)

@check
def t_the_verdict_parser_reads_marks_and_the_disclosure_line():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp, marks=[("aa0001", "yes"), ("aa0002", "no"),
                                     ("aa0003", "unclear")])
        marks, disc, order = S.parse_verdicts(v)
        eq(marks, {"aa0001": "yes", "aa0002": "no", "aa0003": "unclear"}, "marks")
        eq(disc, "blind", "disclosure")
        eq(order, ["aa0001", "aa0002", "aa0003"], "file order preserved")


@check
def t_a_repeated_row_refuses_even_when_the_two_marks_agree():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp, marks=[("aa0001", "yes"), ("aa0001", "yes")])
        refuses(lambda: S.parse_verdicts(v), "answered twice",
                "a repeated row refuses even when the marks agree")


@check
def t_an_unknown_mark_refuses():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp, marks=[("aa0001", "probably")])
        refuses(lambda: S.parse_verdicts(v), "is not one of",
                "a mark outside yes/no/unclear refuses")


@check
def t_an_unparseable_line_refuses_rather_than_being_skipped():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp, marks=[("aa0001", "yes")],
                         extra=[u"I think row aa0002 is probably fine"])
        refuses(lambda: S.parse_verdicts(v), "neither a verdict nor a disclosure",
                "a prose line refuses")


@check
def t_two_different_disclosure_values_refuse():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp, marks=[("aa0001", "yes")],
                         extra=[u"disclosure: read-miss-list"])
        refuses(lambda: S.parse_verdicts(v), "two different disclosure",
                "contradictory disclosure lines refuse")


@check
def t_an_unregistered_disclosure_value_refuses():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp, marks=[("aa0001", "yes")], disclosure="partly")
        refuses(lambda: S.parse_verdicts(v), "is not one of",
                "an unregistered disclosure value refuses")


@check
def t_an_id_not_on_the_sheet_refuses():
    with fixture() as (paths, pinned, tmp):
        rows = S.parse_sheet(paths["sheet"])
        refuses(lambda: S.check_verdict_ids({"ffffff": "yes"}, [r for r, _ in rows]),
                "not on the sheet", "an unknown row id refuses")


@check
def t_a_partial_sheet_is_not_scored_partially():
    with fixture() as (paths, pinned, tmp):
        rows = [r for r, _ in S.parse_sheet(paths["sheet"])]
        refuses(lambda: S.check_verdict_ids({r: "yes" for r in rows[:4]}, rows),
                "partial sheet", "a partially answered sheet refuses")


# =========================================== the disclosure gate (sec 7) and figures

@check
def t_pairing_a_is_withheld_entirely_without_a_disclosure_line():
    """The gate. Recording a flag is not acting on it."""
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp, disclosure=None)
        res = S.score(v, paths, pinned)
        eq(res["pairing_a"]["withheld"], True, "pairing A withheld")
        truth("figures" not in res["pairing_a"],
              "no pairing A figure is emitted at all")
        truth("disclosure" in res["pairing_a"]["reason"].lower(),
              "the withholding names its cause")
        truth(res["pairing_b"]["figures"], "pairing B is still emitted")


@check
def t_pairing_a_is_emitted_with_a_disclosure_line_and_carries_it():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp, disclosure="read-miss-list")
        res = S.score(v, paths, pinned)
        eq(res["pairing_a"]["withheld"], False, "pairing A emitted")
        figs = res["pairing_a"]["figures"]
        truth(figs, "at least one figure")
        truth(all(f["disclosure"] == "read-miss-list" for f in figs),
              "every figure carries the disclosure value")
        truth(all(f["informed"] for f in figs),
              "a non-blind return marks every figure informed")


@check
def t_the_unanswered_row_is_excluded_from_pairing_a_with_its_reason():
    """On the real sheet the unanswered row is the disputed one, which pairing A never
    scores, so the exclusion branch is unreachable there. The fixture moves it into the
    draw population to make the branch fire: a denominator reported as n-1 WITH the
    reason attached, never silently as a smaller N.
    """
    rows = [r for r in FIXTURE_ROWS if r[0] not in ("aa0008", "aa000a")]
    rows.append(("aa0008", "DRAW", None, None, False, False, 1))
    rows.append(("aa000a", "DISPUTED", "no", "no", False, False, 1))
    rows.sort()
    with fixture(sheet_rows=rows, unanswered="aa0008") as (paths, pinned, tmp):
        v = verdict_file(tmp, marks=[(r[0], "yes") for r in rows])
        res = S.score(v, paths, pinned)
        eq(res["rows_without_model_answer"], ["aa0008"],
           "the scorer names the row with no model answer")
        draw = [f for f in res["pairing_a"]["figures"]
                if f["population"] == "draw" and not f.get("variant_of")]
        eq(len(draw), 1, "one primary draw figure")
        f = draw[0]
        eq(f["excluded_rows"], ["aa0008"], "the unanswered row is excluded by name")
        truth("run by nobody" in f["excluded_basis"],
              "the exclusion carries its reason, not just its effect")
        eq(f["n"], 3, "the draw denominator is 4 minus the excluded row")
        truth("aa0008" not in f["abstained_rows"] + f["no_comparable_value_rows"],
              "the excluded row is not also counted as an abstention")


@check
def t_leaked_rows_are_emitted_both_ways():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp)
        res = S.score(v, paths, pinned)
        figs = res["pairing_a"]["figures"]
        withl = [f for f in figs if f["leaked_rows_included"]]
        variants = [f for f in figs if f.get("variant_of")]
        truth(withl, "a figure including a leaked row is emitted")
        truth(variants, "the same population is emitted again without the leaked rows")
        for f in variants:
            eq(f["leaked_rows_included"], [], "the variant drops the leaked rows")


@check
def t_unclear_enters_no_denominator():
    rows = ["r%d" % i for i in range(20)]
    left = dict((r, "unclear" if i < 5 else "yes") for i, r in enumerate(rows))
    right = dict((r, "yes") for r in rows)
    f = S.population_figure("t", rows, left, right, "draw", (), True)
    eq(f["n"], 15, "the five unclear rows are out of the denominator")
    eq(len(f["abstained_rows"]), 5, "they are named as abstentions")
    eq(f["agree"], 15, "and out of the numerator")


@check
def t_a_split_model_answer_is_not_comparable():
    rows = ["r%d" % i for i in range(20)]
    left = dict((r, "yes") for r in rows)
    right = dict((r, "split" if i < 4 else "yes") for i, r in enumerate(rows))
    f = S.population_figure("t", rows, left, right, "draw", (), True)
    eq(f["n"], 16, "a split model answer is not comparable")
    eq(len(f["no_comparable_value_rows"]), 4, "and is named")


@check
def t_the_unscorable_branch_fires_below_the_floor():
    """Section 6. A gate that has never been seen to refuse is not known to be a gate."""
    rows = ["r%d" % i for i in range(19)]
    left = dict((r, "unclear" if i >= 11 else "yes") for i, r in enumerate(rows))
    right = dict((r, "yes") for r in rows)
    f = S.population_figure("t", rows, left, right, "draw", (), True)
    eq(f["n"], 11, "11 rows retained, below the floor of 12")
    eq(f["rate"], None, "no rate is reported")
    truth("unscorable" in f["rate_basis"], "the basis says unscorable")
    truth(str(S.RATE_FLOOR) in f["rate_basis"], "the basis names the floor")
    truth(S.RATE_FLOOR_POPULATION in f["rate_basis"],
          "the basis names the population the floor governs")
    # and one row more is scorable, so the floor is a boundary and not a blanket
    left["r11"] = "yes"
    g = S.population_figure("t", rows, left, right, "draw", (), True)
    eq(g["n"], 12, "12 rows retained")
    truth(g["rate"] is not None, "at the floor a rate is reported")


@check
def t_a_census_population_reports_counts_and_no_rate():
    rows = ["r%d" % i for i in range(21)]
    left = dict((r, "yes") for r in rows)
    right = dict((r, "yes" if i else "no") for i, r in enumerate(rows))
    f = S.population_figure("t", rows, left, right, "census", (), False)
    eq(f["rate"], None, "a census carries no rate")
    truth("census" in f["rate_basis"], "the basis says why")
    eq(f["n"], 21, "the counts are still reported")
    eq(f["agree"], 20, "and the agreement count")
    eq(f["is_rate_legal"], False, "the figure says a rate is not legal over it")


@check
def t_pairing_b_is_an_adjudication_and_takes_no_side():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp)
        res = S.score(v, paths, pinned)
        adj = res["pairing_b"]["adjudications"]
        truth(adj, "the all-yes fixture return disagrees with some stored label")
        for a in adj:
            eq(a["resolution"], None, "the scorer records no resolution")
            eq(a["resolution_choices"], ["keep", "take", "neither"], "three-way")
        for f in res["pairing_b"]["figures"]:
            truth("adjudication" in f["not_a_score_of_chris"].lower(),
                  "every pairing B figure says on its own record what it is not")
            truth("not a standard" in f["not_a_score_of_chris"].lower(),
                  "and says the stored label is a claim")


@check
def t_pairing_c_recomputes_both_arms_and_reports_by_sentence_separately():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp)
        res = S.score(v, paths, pinned)
        c = res["pairing_c"]
        eq(sorted(c["arms_by_item"]), ["arm_a", "arm_b"], "both arms recomputed")
        truth(all(a["unit"] == "item" for a in c["arms_by_item"].values()),
              "the arms are by item")
        eq(c["by_sentence_separate_quantity"]["unit"], "sentence",
           "the by-sentence figure declares its own unit")
        bys = c["by_sentence_separate_quantity"]
        eq(bys["population"], "sheet-rows-minus-unanswered",
           "the by-sentence quantity names its own population")
        eq(bys["rate"], None, "and is emitted as counts, claiming no rate")
        truth(bys["n"] != c["arms_by_item"]["arm_a"]["n_negatives"] +
              c["arms_by_item"]["arm_a"]["n_positives"],
              "the by-sentence quantity does not share arm A's denominator")
        truth("never_pooled" in c, "pairing C states that the arms are never pooled")
        truth("WARNING" not in c, "the fixture arms reconcile")


# ======================================================================== hygiene

@check
def t_git_state_refuses_outside_a_repository():
    """It must refuse, not record a blank head. A git_head over an unknown tree is
    decoration, and a result record carrying one would be citable by mistake."""
    tmp = tempfile.mkdtemp(prefix="score41_norepo_")
    try:
        refuses(lambda: S.git_state(tmp), "cannot read git state",
                "git_state refuses outside a repository")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@check
def t_porcelain_paths_keeps_the_whole_first_path_of_a_worktree_only_change():
    """The defect this exists for lost ONE byte from ONE path and stayed plausible.

    `git status --porcelain` puts the index status in column 1 and the worktree status in
    column 2, so a worktree-only change has a blank first column and its line begins with
    a space. Reading the output through a whole-output strip() eats that space on the
    first line only, and the two-column-plus-separator slice then cuts into the path --
    'body_shadow_vol1/...' came back as 'ody_shadow_vol1/...' in a real run record.

    Every status shape is asserted, not just the broken one: a fix aimed at the first line
    could just as easily break the untracked and staged forms.
    """
    porcelain = (u" M body_shadow_vol1/driver/dr_q4.py\n"
                 u" M body_shadow_vol1/driver/dr_rb.py\n"
                 u"?? body_shadow_vol1/advisor_inbox/REPORT.md\n"
                 u"M  pipeline/eval/score_sheet41.py\n"
                 u"MM pipeline/eval/both.py\n"
                 u"A  pipeline/eval/added.py\n")
    eq(S.porcelain_paths(porcelain),
       [u"body_shadow_vol1/driver/dr_q4.py",
        u"body_shadow_vol1/driver/dr_rb.py",
        u"body_shadow_vol1/advisor_inbox/REPORT.md",
        u"pipeline/eval/score_sheet41.py",
        u"pipeline/eval/both.py",
        u"pipeline/eval/added.py"],
       "every status shape yields its whole path, the first line included")
    # the instrument, proved on the shape that broke: a leading space must survive
    eq(S.porcelain_paths(u" M a/b.py\n"), [u"a/b.py"],
       "a worktree-only change as the ONLY line keeps its whole path")
    eq(S.porcelain_paths(u""), [], "a clean tree names no path")
    eq(S.porcelain_paths(u"\n   \n"), [], "blank lines are not paths")


@check
def t_git_state_records_a_dirty_tree_s_paths_exactly():
    """The direction the clean-tree check could not see.

    t_the_result_record_carries_every_digest_and_the_dirty_flag asserts
    git_dirty_paths == [] over a freshly committed repo. An empty list is the one value
    that cannot exhibit a corrupted path, so that check passed for the whole life of the
    defect. A gate has to be able to see the failure, which means exercising BOTH
    directions: here the tree is dirty, and the first dirty entry is deliberately a
    worktree-only modification -- the shape that was being truncated.

    What binds, measured and not assumed: the eq() on the path list. A mutation arm that
    reinstated the defect AND removed the existence loop below was still caught, so the
    existence loop is NOT what catches this -- an earlier draft of this docstring claimed
    it was, and the arm falsified that. The loop stays as a weaker invariant that does not
    depend on the expected list being written out literally, and so survives a later
    reader relaxing the eq() to a count or a set; it is belt-and-braces, not the gate.

    This check and the synthetic one above are not redundant, also measured: reverting
    _git to strip the whole output reddens THIS check only, because the synthetic one
    hands porcelain_paths a string and never goes through _git. Deleting either leaves a
    half of the fix unguarded.
    """
    tmp = tempfile.mkdtemp(prefix="score41_dirty_")
    try:
        _git_init(tmp)
        os.makedirs(os.path.join(tmp, "body_shadow_vol1"))
        tracked = os.path.join("body_shadow_vol1", "dr_q4.py")
        io.open(os.path.join(tmp, tracked), "w", encoding="utf-8",
                newline="\n").write(u"x = 1\n")
        _git(["add", tracked.replace(os.sep, "/")], tmp)
        _git(["commit", "-m", "c"], tmp)

        clean = S.git_state(tmp)
        eq(clean["git_dirty"], "clean", "the committed tree is clean")
        eq(clean["git_dirty_paths"], [], "and names no path")

        # Now dirty it: a worktree-only edit FIRST (alphabetically and in git's order),
        # then an untracked file, so the record carries both shapes.
        io.open(os.path.join(tmp, tracked), "w", encoding="utf-8",
                newline="\n").write(u"x = 2\n")
        io.open(os.path.join(tmp, "zz_untracked.md"), "w", encoding="utf-8",
                newline="\n").write(u"note\n")

        dirty = S.git_state(tmp)
        eq(dirty["git_dirty"], "dirty", "an edited tree is recorded dirty")
        eq(dirty["git_dirty_paths"],
           [u"body_shadow_vol1/dr_q4.py", u"zz_untracked.md"],
           "both dirty paths are recorded whole, the worktree-only one first")
        eq(dirty["git_head"], clean["git_head"],
           "dirtying the tree does not move the head")
        for rel in dirty["git_dirty_paths"]:
            truth(os.path.exists(os.path.join(tmp, rel.replace("/", os.sep))),
                  "the recorded dirty path %r names a file that exists" % rel)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@check
def t_the_two_arm_flag_guards_are_co_extensive_not_two_layers():
    """Measured, and it corrects something this file implied.

    balanced_accuracy_by_item has two guards on the same identity: `wrong_class` (a
    flagged item that is not a negative) and a second check that no positive carries the
    flag. On data whose expected class is only yes/no these are the SAME predicate --
    wrong_class is non-empty exactly when a positive is flagged. The mutation run found
    this: disabling the first guard alone left the second to refuse, so the refusal check
    passed and said nothing about the guard that was broken.

    They are redundancy, not two independent layers, and this check records that rather
    than letting the suite imply coverage it does not have.
    """
    with fixture() as (paths, pinned, tmp):
        cells = S.load_cells(paths["cells"])
        items = S._item_answers(cells)
        classes = sorted(set(v["expected"] for v in items.values()))
        eq(classes, ["no", "yes"], "the expected class is binary, so the two guards "
                                   "cannot differ")


@check
def t_the_scorer_makes_no_network_or_model_call():
    src = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "score_sheet41.py"), encoding="utf-8").read()
    body = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    for bad in ("requests", "urllib", "httpx", "socket", "ollama", "11434",
                "openai", "/api/chat", "baml"):
        truth(bad not in body, "no %s in the scorer" % bad)
    truth("subprocess" in body, "git is the only subprocess")


@check
def t_the_scorer_emits_no_prevalence_precision_or_f_score():
    """Section 10. The sheet is enriched by construction, so these would be meaningless.

    Banned as emitted KEYS, not as words: the scorer says "no prevalence, precision,
    recall or F over the sheet, which is enriched" in its own cannot_measure list, and a
    ban on the word would force it to stop saying what it cannot measure. A key is what
    gets quoted as a number later, so a key is what must not exist.
    """
    src = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "score_sheet41.py"), encoding="utf-8").read()
    body = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    for bad in ("prevalence", "precision", "recall", "f1", "f_score", "fbeta"):
        for form in ('"%s":' % bad, "'%s':" % bad, '"%s"]' % bad, "%s=" % bad):
            truth(form not in body.lower(), "no %s emitted by the scorer" % form)
    # and the disclaimer itself is present, so this check cannot pass by the scorer
    # having simply gone quiet about it
    truth("no prevalence, precision, recall or F" in body,
          "the scorer still states which figures it will not produce")
    run = S.preflight()
    truth(not any(k in json.dumps(run).lower()
                  for k in ('"prevalence"', '"precision"', '"f1"')),
          "no such key in a real preflight record")


@check
def t_the_result_record_carries_every_digest_and_the_dirty_flag():
    with fixture() as (paths, pinned, tmp):
        v = verdict_file(tmp)
        res = S.score(v, paths, pinned)
        out = os.path.join(tmp, "out")
        # Its OWN repository, not the one the suite happens to be sitting in: this check
        # once went red under every mutation because it was asking git_state about a
        # temporary copy directory that is not a repository.
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        _git_init(repo)
        io.open(os.path.join(repo, "f.txt"), "w", encoding="utf-8",
                newline="\n").write(u"x\n")
        _git(["add", "f.txt"], repo)
        _git(["commit", "-m", "c"], repo)
        path = S.write_result(res, out, "deadbeef", "cafebabe", repo)
        rec = json.load(io.open(path, encoding="utf-8"))
        eq(len(rec["inputs_sha256"]), 6, "all six input digests travel with the result")
        truth(rec["verdicts_sha256"], "the verdict file's own digest")
        for k in ("git_head", "git_dirty"):
            truth(k in rec["code_git"], "code_git carries %s" % k)
            truth(k in rec["dv_git"], "dv_git carries %s" % k)
        eq(rec["code_git"]["git_dirty"], "clean",
           "a freshly committed repo records clean")
        eq(rec["code_git"]["git_dirty_paths"], [], "and names no dirty path")
        truth(rec["dv_git"]["git_dirty"] in ("clean", "dirty"),
              "the data repo's state is decided, whichever it is")
        truth(rec["config_sha256"] in os.path.basename(path),
              "the config hash names the file, so two runs cannot overwrite each other")
        truth(rec["lock"] and all("LOCK_SCORER" in l for l in rec["lock"]),
              "the result names the lock it was built under")
        eq(rec["run_id"], S.RUN_ID, "the pinned run travels with the result")


@check
def t_the_cli_refuses_both_modes_at_once_and_neither():
    for argv in ([], ["--preflight", "--verdicts", "x"]):
        ASSERTS[0] += 1
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                S.main(argv)
        except SystemExit as e:
            if e.code in (0,):
                raise AssertionError("main(%r) exited 0; it should have errored" % argv)
            continue
        raise AssertionError("main(%r) did not exit" % argv)


def main():
    results = []
    for fn in CHECKS:
        try:
            fn()
            results.append((fn.__name__, "PASS", ""))
        except AssertionError as e:
            results.append((fn.__name__, "FAIL", str(e)))
        except Exception:
            results.append((fn.__name__, "ERROR",
                            traceback.format_exc().strip().splitlines()[-1]))
    print("=== Lane A1 / session 2102d9d0 -- score_sheet41 tests ===")
    for name, verdict, msg in results:
        print("  %-7s %-62s %s" % (verdict, name, msg[:110]))
    bad = [r for r in results if r[1] != "PASS"]
    if len(results) != len(CHECKS):
        print("\nUNRUN: %d of %d checks produced no result"
              % (len(CHECKS) - len(results), len(CHECKS)))
        return 3
    print("\n%d checks, %d assertions, %d not passing"
          % (len(results), ASSERTS[0], len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
