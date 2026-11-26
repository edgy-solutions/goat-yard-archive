# -*- coding: utf-8 -*-
u"""The ONE scored look for binary rule (b) -- lock addendum section 5 step 4.

Lane A1. Sibling of `binary_dev_run.py`, not an extension of it: that runner
has no population argument BY DESIGN (section 3.2 -- development reads only the
36 dev-sheet rows) and must not gain one. This file is where a population
argument is legitimate, because this is the run the lock registered populations
for.

What this runner may do, exactly once:

  * the 21 audited `attribution` positives
  * ARM A, 37 audited negatives (all non-attribution items less census row V38)
  * ARM B, 34 -- ARM A less the seven rows noted in audit part 2

ARM B is a SUBSET of ARM A, and the V38 item is in neither, so the units that
reach the model are `positives | ARM A` = 58, not 59. 59 x 8 = 472 was rung 3's
cell count and is the wrong figure here: the V38 item is disqualified as a
negative (the auditor reads it as `attribution`) and is not one of the 21
registered positives either, so no arm scores it and nothing sends it. It is
named in the summary rather than silently absent.

Three things this runner does that the development runner deliberately did not:

  1. **It refuses on a dirty tree.** Development recorded `git_dirty` in its
     config hash and ran anyway, which was right for development -- every
     development record carries `citable: false`. This run's number is the one
     the lock's decision rule applies to, and a run whose bytes exist in no
     commit cannot be cited. A field is not a refusal.
  2. **It gates the frozen prompt by sha256.** The freeze record says step 4
     may cite `4ee80cc4...` and no other wording. A runner that accepts
     whatever file it is handed makes that sentence a hope.
  3. **It checks /api/tags against the recorded baseline and REFUSES on a
     diff.** Before 2026-11-26 no baseline existed, so the unattended block's
     second condition was *recorded, not checked* -- an absent comparison is
     not an unchanged one.

NO SENTENCE TEXT IS WRITTEN TO THE CELLS. Units are identified by `sid_key`,
which resolves in the items file. The sentences go to the model and nowhere
else; the out-dir is required to be outside the code repo regardless.
"""
import hashlib
import importlib
import io
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from systemone_client import (RunFault, EndpointRefused,          # noqa: E402
                              _check_endpoint, code_repo_root,
                              _git_head, _git_dirty)
# `_sha` is private, and importing it is the point: CLIENT_SHA_PREFIX is a
# claim about what that function emits, so the suite reads the length from the
# function instead of trusting the number I wrote down.
from rubric_chat import Outcome, _sha as _rubric_sha              # noqa: E402
from binary_rule_b import BinaryClassifier, BINARY_ENUM            # noqa: E402
from rung_header import (compare_tags, enforce_tags_invariant,     # noqa: E402
                         load_tags_baseline, precheck_free_disk,
                         ps_snapshot, tags_snapshot)
# The helpers below are imported rather than copied. A second copy of
# `majority` is a second thing to keep right, and the tie rule is the one
# place where a quiet divergence between two runners would be invisible in
# both records. These are the committed, born-tested versions (43 checks at
# 0520c1c); this suite re-asserts the behaviour THIS run depends on rather
# than trusting the import.
from binary_dev_run import (_arg, _num, _ck, _why, _passes, _raises,  # noqa: E402
                            _CHECKS, _REFUSALS, check_out_dir,
                            check_witness, client_kwargs, gate_endpoint,
                            majority)

MODE = "scored-look"

# --------------------------------------------------------------- registered
# Every constant in this block is a value registered BEFORE this run, in a
# named record. None of them is computed here, and none may be edited to make
# a run start: a threshold moved after seeing the denominator is the move that
# makes a bound look good without measuring anything.

# FREEZE_prompt_binary_b_4ee80cc45d891657.md -- the only wording step 4 cites.
FROZEN_PROMPT_SHA256 = ("4ee80cc45d8916579af3be38dbfc8d06998e42c9ead8d0c7f"
                        "f58d8d985d609e1")
FROZEN_PROMPT_BYTES = 1917
# rubric_chat._sha truncates to 16 characters, and the 4-way arm's
# rubric_sha256 is that same 16-character number. The file gate hashes bytes
# and keeps all 64. Comparing the two without this length in the open is how
# the first draft of the cross-check came to refuse every run.
CLIENT_SHA_PREFIX = 16

# LOCK_ladder_20261114.md section 2 -- the 59-item inventory the positives
# live in. The lock registers the 16-char prefix, so that is what is compared.
ITEM_LIST_SHA256_PREFIX = "f5b91eac61fe4bda"

# LOCK_BINARY_RULE_B_ADDENDUM_1 section 1 -- the arms, by identity not count.
ARM_A_SHA256 = ("0284ad851fb296a70f3e95cbe4daeffc2abf256e2f47f3c4c30"
                "71f7dea96d333")
ARM_B_SHA256 = ("a57090744eac5e515957740a549524b067e83ce71d1cb1621"
                "95f11f951b3ec5a")
ARM_A_N, ARM_B_N = 37, 34
ARM_A_STRATA = {"locator": 20, "own_voice": 17}
ARM_B_STRATA = {"locator": 17, "own_voice": 17}
PART2_NOTED = ("V02", "V20", "V24", "V30", "V32", "V39", "V42")

# Addendum section 1: the single item the audit disqualified as a negative.
V38_ROW = "V38"
V38_SID = "real_justification_001#00"

POSITIVES_N = 21
# DERIVED 2026-11-26, not lock-registered: the lock names the positives by the
# INVENTORY hash (f5b91eac61fe4bda, which covers all 59 items) and not by a
# hash over the 21 sids. This value is registered HERE, in the file that
# enforces it, and is labelled as derived today in the summary. An earlier
# handoff of mine wrote "positives: f5b91eac61fe4bda", which was a compression
# error: that is the whole-inventory hash.
#
# The PREFIX and nothing longer, because 16 hex characters is what was
# measured and written down. A full-length constant here would be twelve
# fabricated bytes wearing the authority of a hash.
POSITIVES_SID_SHA256_PREFIX = "7d64941063482f15"

# LOCK section 6, signed before anything ran.
BAL_ACC_PASS = 0.75
BAL_ACC_FAIL = 0.65
SPEC_FLOOR = 0.80
FP_UPPER_PASS = 0.15
FLOOR_NEGATIVES = 30
ALPHA = 0.05

# Rung 3's null arm at the same k, same endpoint, same host: `null_unstable: 0`.
# That is the floor the rungs set, and it is zero -- so one split unit here is
# above it. Harsh, and it is the registered reading rather than the convenient
# one.
K_INSTABILITY_FLOOR = 0
K_INSTABILITY_BASIS = (
    "rung 3 summary stability_k8.null_unstable = 0, same k, same endpoint, "
    "same host, 59 units. 'k-instability above the floor the rungs set' "
    "(lock section 6) therefore means ANY unit without a majority.")

# ADDENDUM 1 section 2, the registered count bands. Held here as an
# ASSERTION TARGET, not as the computation: the verdict is computed from
# section 6's clauses and then checked against this table, so a disagreement
# is a loud fault instead of a silent re-derivation of a registered threshold.
REGISTERED_BANDS = {
    "A": {"n": 37, "pass_max": 1, "inconclusive": (2, 7), "fail_from": 8},
    "B": {"n": 34, "pass_max": 1, "inconclusive": (2, 6), "fail_from": 7},
}
# Same record, the published one-sided 95% upper bounds. Used to born-test the
# Clopper-Pearson implementation against a number computed independently of
# this file, which is the only kind of check a statistics helper can get here.
REGISTERED_FP_UPPER = {
    ("A", 0): 0.078, ("A", 1): 0.122, ("A", 2): 0.161, ("A", 3): 0.196,
    ("A", 4): 0.231, ("A", 5): 0.263, ("A", 6): 0.295, ("A", 7): 0.326,
    ("B", 0): 0.084, ("B", 1): 0.132, ("B", 2): 0.174, ("B", 6): 0.319,
}

# The two texts that appear in BOTH the ladder's dev and sealed splits --
# ruling of 2026-11-25 item 2: not unseen, report with and without. Each
# carries THREE items, not two.
LEAKED_TEXT_SHA_PREFIX = ("eb82f97425d45269", "bee585ee48bbf4b0")

# Rung 3's comparator arm. The null arm is the matched one: 472 cells, 59
# units x 8 draws at ONE fixed order. The order arm is 8 orders x 1 draw and
# is not the same shape as this run.
BASELINE_ARM = "null"
BASELINE_K = 8


# --------------------------------------------------------------- statistics
def binom_cdf_le(x, n, p):
    """P(X <= x) for X ~ Binomial(n, p). Exact, no normal approximation."""
    if x < 0:
        return 0.0
    if x >= n:
        return 1.0
    total = 0.0
    for i in range(0, x + 1):
        total += math.comb(n, i) * (p ** i) * ((1.0 - p) ** (n - i))
    return min(1.0, total)


def cp_upper(x, n, alpha=ALPHA):
    """One-sided Clopper-Pearson upper bound: the p with P(X<=x|n,p) = alpha.

    Bisection on the binomial LOWER tail, which is what the addendum used --
    deliberately not the rule of three, which overstates the bound at small x
    and would not reproduce the registered table.
    """
    if n <= 0:
        raise RunFault("cp_upper needs n > 0, got %r. An upper bound over an "
                       "empty denominator is not a wide bound, it is no "
                       "measurement." % (n,))
    if x < 0 or x > n:
        raise RunFault("cp_upper: x=%r out of range for n=%r." % (x, n))
    if x == n:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if binom_cdf_le(x, n, mid) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def mcnemar_exact(b, c):
    """Two-sided exact (sign-test) p for a paired 2x2, plus the sign.

    b = baseline no  -> this run yes.   c = baseline yes -> this run no.
    Concordant pairs carry no information about the difference and are not in
    the test; they ARE reported, because a p-value over 3 discordant pairs and
    one over 30 are different facts and the n is the only thing that says so.
    """
    n = b + c
    if n == 0:
        return {"b": b, "c": c, "n_discordant": 0, "p_two_sided": None,
                "sign": "no discordant pairs",
                "basis": "undefined: every pair agreed, so the test has no "
                         "denominator. This is not a null result."}
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / float(2 ** n)
    p = min(1.0, 2.0 * tail)
    sign = ("this run higher" if b > c else
            "baseline higher" if c > b else "tied")
    return {"b": b, "c": c, "n_discordant": n, "p_two_sided": p,
            "sign": sign,
            "basis": "exact two-sided binomial on the %d discordant pairs, "
                     "p=0.5. Lock section 6: registered sensitivity "
                     "adjudicates 5/21 -> 15/21 (p~0.001) and is BLIND to "
                     "5/21 -> 9/21 (p~0.125), so a null here is not evidence "
                     "of no effect." % n}


# --------------------------------------------------------------- populations
def refuse_if_dirty(repo):
    """The refusal the development runner did not have.

    Not a check on my own conduct: `git status --porcelain` is asked, because
    git already knows about autocrlf and a hand-rolled CR/dirty check gets it
    wrong. A dirty tree here is a run whose own bytes exist in no commit, and
    the lock's decision rule is applied to this number.
    """
    dirty = _git_dirty(repo)
    head = _git_head(repo)
    if dirty != "clean":
        raise RunFault(
            "REFUSED: the code repo at %s is %r at %s. This is the one scored "
            "look; its bytes have to exist in a commit before it runs, or the "
            "number it produces cannot be cited in an ADR or a tier change. "
            "Commit, then run. Development recorded this and continued, which "
            "was right there and is wrong here. (%r also refuses: an "
            "unestablished provenance is not a clean one.)"
            % (repo, dirty, head, "unknown"))
    return {"head": head, "dirty": dirty, "repo": repo}


def check_prompt(path):
    """The frozen wording, by sha256 and by length.

    Read as BYTES. Hashing a decoded-and-re-encoded string would agree with
    itself across a newline translation that changed the file on disk, and the
    sha the freeze registered is a sha of bytes.
    """
    if not path or not os.path.isfile(path):
        raise RunFault("--prompt-file %r does not exist." % (path,))
    raw = io.open(path, "rb").read()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != FROZEN_PROMPT_SHA256:
        raise RunFault(
            "REFUSED: %s hashes to %s, not the frozen %s. The freeze record "
            "says step 4 may cite that sha and NO OTHER; a wording change "
            "after it needs a new record, a new sha in the filename, and a "
            "statement of what it invalidates."
            % (path, sha[:16], FROZEN_PROMPT_SHA256[:16]))
    if len(raw) != FROZEN_PROMPT_BYTES:
        raise RunFault(
            "%s is %d bytes; the freeze registered %d. The sha matched, so "
            "this cannot happen without a collision -- which means this guard "
            "is the one that is wrong." % (path, len(raw), FROZEN_PROMPT_BYTES))
    return raw.decode("utf-8"), sha


def load_audit(path):
    """Import `score_census_audit` from a directory OUTSIDE this repo.

    The census items, the sheets and the audit verdicts are private data. They
    are not in the code repo and this runner does not carry a copy; the path
    is a required argument so that the record names where the population came
    from.
    """
    if not path or not os.path.isdir(path):
        raise RunFault(
            "--audit-module %r is not a directory. It must be the directory "
            "holding score_census_audit.py, which lives in the private repo: "
            "the census sentences never enter the public one." % (path,))
    target = os.path.join(path, "score_census_audit.py")
    if not os.path.isfile(target):
        raise RunFault("%s does not exist." % (target,))
    ap = os.path.abspath(path)
    if ap not in sys.path:
        sys.path.insert(0, ap)
    mod = importlib.import_module("score_census_audit")
    for attr in ("ITEMS", "SHEETS", "norm", "parse_sheet"):
        if not hasattr(mod, attr):
            raise RunFault(
                "score_census_audit at %s has no %r. The population is "
                "derived through the same four names register_negatives.py "
                "uses; a module that is missing one is not the module the "
                "arms were registered from." % (target, attr))
    return mod


def verify_item_list(payload):
    """Recompute the inventory hash from the file; do not read the field.

    The stored `item_list_sha256` and the checking code agreeing is agreement
    by construction. This rebuilds the hashable exactly as
    build_ladder_items.py does and compares the result to the value the
    ladder lock registered.
    """
    hashable = json.dumps(
        {"labels": list(payload["labels"]), "orders": payload["orders"],
         "items": [[i["sid_key"], i["stratum"], i["hand_label"],
                    i["label_basis"], i["sentence"]]
                   for i in payload["items"]]},
        sort_keys=True, ensure_ascii=False)
    sha = hashlib.sha256(hashable.encode("utf-8")).hexdigest()
    if sha[:16] != ITEM_LIST_SHA256_PREFIX:
        raise RunFault(
            "the item inventory recomputes to %s, not the registered %s. "
            "Every rung and this look are scored against ONE inventory; a "
            "different one is a different experiment wearing its name."
            % (sha[:16], ITEM_LIST_SHA256_PREFIX))
    stored = payload.get("item_list_sha256")
    if stored != sha:
        raise RunFault(
            "the inventory's own item_list_sha256 field (%r) disagrees with "
            "the recomputation (%s). The recomputation is the one that counts "
            "and it matched the lock, so the FILE has been edited without "
            "rehashing." % (stored, sha[:16]))
    return sha


def sid_sha(sids):
    """sha256 over the sorted sid list -- the addendum's `negatives_list_sha256`
    basis, reproduced so the arms can be checked and not merely counted."""
    return hashlib.sha256(u"\n".join(sorted(sids)).encode("utf-8")).hexdigest()


def text_sha(mod, sentence):
    return hashlib.sha256(mod.norm(sentence).encode("utf-8")).hexdigest()


def check_census_shape(negatives, in_census, v38):
    """The three FAULT gates register_negatives.py asserts before it emits.

    They are here too and not only there, because a gate in the script that
    PRINTED the arms is not a gate on the run that scores them.

    A separate function on purpose: `build_populations` verifies the inventory
    hash first, so a fake census built to exercise these counts would be
    refused on the hash and never reach them. A gate that no test can enter is
    a gate I cannot claim, so the counts are checkable without the private
    files and the hash gate keeps its place at the front of the real path.
    """
    if len(negatives) != 38:
        raise RunFault("%d non-attribution items, registered 38."
                       % len(negatives))
    if len(in_census) != 31:
        raise RunFault("%d negatives match the census sheets, registered 31."
                       % len(in_census))
    if len(v38) != 1:
        raise RunFault("%d items match census row %s, registered exactly 1."
                       % (len(v38), V38_ROW))
    if v38[0]["sid_key"] != V38_SID:
        raise RunFault("the %s item is %r, registered %r."
                       % (V38_ROW, v38[0]["sid_key"], V38_SID))
    return True


def build_populations(mod):
    """The three registered populations, asserted by identity.

    Derived exactly as register_negatives.py derives them: items carry no row
    id, so the row comes from matching (normalised sentence, question_id) into
    the three census sheets. Seven negatives match nothing and keep row=None;
    `row != V38` KEEPS them, which is why ARM A is 37 and not 30.
    """
    payload = json.load(io.open(mod.ITEMS, encoding="utf-8"))
    item_sha = verify_item_list(payload)
    items = payload["items"]

    row_of = {}
    for _name, prefix, path in mod.SHEETS:
        for r in mod.parse_sheet(path, prefix):
            row_of[(mod.norm(r["sentence"]), r["qid"])] = r["row"]
    for it in items:
        it["row"] = row_of.get((mod.norm(it["sentence"]), it["question_id"]))
        it["text_sha16"] = text_sha(mod, it["sentence"])[:16]

    positives = [i for i in items if i["stratum"] == "attribution"]
    negatives = [i for i in items if i["stratum"] != "attribution"]
    in_census = [n for n in negatives if n["row"] is not None]
    v38 = [n for n in negatives if n["row"] == V38_ROW]

    check_census_shape(negatives, in_census, v38)

    arm_a = [n for n in negatives if n["row"] != V38_ROW]
    arm_b = [n for n in arm_a if n["row"] not in PART2_NOTED]

    def strata(rows):
        out = {}
        for r in rows:
            out[r["stratum"]] = out.get(r["stratum"], 0) + 1
        return out

    checks = (
        (len(positives), POSITIVES_N, "positives"),
        (len(arm_a), ARM_A_N, "ARM A"),
        (len(arm_b), ARM_B_N, "ARM B"),
    )
    for got, want, name in checks:
        if got != want:
            raise RunFault("%s has %d items, registered %d." % (name, got, want))
    if sid_sha(i["sid_key"] for i in arm_a) != ARM_A_SHA256:
        raise RunFault(
            "ARM A's sid list hashes to %s, not the registered %s. The arm is "
            "registered BY IDENTITY so that a later reader can check this run "
            "scored the rows the addendum names."
            % (sid_sha(i["sid_key"] for i in arm_a)[:16], ARM_A_SHA256[:16]))
    if sid_sha(i["sid_key"] for i in arm_b) != ARM_B_SHA256:
        raise RunFault("ARM B's sid list hashes to %s, not the registered %s."
                       % (sid_sha(i["sid_key"] for i in arm_b)[:16],
                          ARM_B_SHA256[:16]))
    if sid_sha(i["sid_key"] for i in positives)[:16] != POSITIVES_SID_SHA256_PREFIX:
        raise RunFault(
            "the positives' sid list hashes to %s, not %s (derived 2026-11-26 "
            "and registered in this file). The lock names the positives by the "
            "INVENTORY hash, which this run also verified; this is the "
            "narrower check that the 21 are the same 21."
            % (sid_sha(i["sid_key"] for i in positives)[:16],
               POSITIVES_SID_SHA256_PREFIX))
    if strata(arm_a) != ARM_A_STRATA:
        raise RunFault("ARM A strata %r, registered %r."
                       % (strata(arm_a), ARM_A_STRATA))
    if strata(arm_b) != ARM_B_STRATA:
        raise RunFault("ARM B strata %r, registered %r."
                       % (strata(arm_b), ARM_B_STRATA))

    b_sids = set(i["sid_key"] for i in arm_b)
    if not b_sids <= set(i["sid_key"] for i in arm_a):
        raise RunFault("ARM B is not a subset of ARM A. Each arm is scored "
                       "against its own denominator and never pooled, but B "
                       "being a subset is what makes one set of cells serve "
                       "both.")

    units = positives + arm_a
    sids = [u["sid_key"] for u in units]
    if len(set(sids)) != len(sids):
        raise RunFault("a unit appears twice in the run set.")
    if V38_SID in set(sids):
        raise RunFault(
            "the %s item (%s) is in the run set. It is disqualified as a "
            "negative and is not one of the 21 registered positives, so no "
            "arm scores it and nothing should send it." % (V38_ROW, V38_SID))
    if len(units) != POSITIVES_N + ARM_A_N:
        raise RunFault("%d units, expected %d." % (len(units),
                                                   POSITIVES_N + ARM_A_N))

    for u in units:
        u["expected"] = "yes" if u["stratum"] == "attribution" else "no"
        u["in_arm_a"] = u["stratum"] != "attribution"
        u["in_arm_b"] = u["sid_key"] in b_sids

    return {
        "units": units,
        "positives": positives, "arm_a": arm_a, "arm_b": arm_b,
        "item_list_sha256": item_sha,
        "arm_a_sha256": sid_sha(i["sid_key"] for i in arm_a),
        "arm_b_sha256": sid_sha(i["sid_key"] for i in arm_b),
        "positives_sid_sha256": sid_sha(i["sid_key"] for i in positives),
        "v38_excluded": {"row": V38_ROW, "sid_key": V38_SID,
                         "basis": "addendum section 1: a registered negative "
                                  "the auditor reads as attribution, so it is "
                                  "disqualified as a negative and is not a "
                                  "registered positive. Run by nobody, named "
                                  "here rather than silently absent."},
    }


def load_baseline(path, positive_sids):
    """Rung 3's null arm, as the McNemar comparator.

    The null arm and not the order arm: 472 cells over 59 units x 8 draws at
    ONE fixed order, which is the same shape as this run. The order arm is 8
    orders x 1 draw and comparing to it would be the unmatched comparison
    ruling 14 item 2 withdrew.
    """
    if not path or not os.path.isfile(path):
        raise RunFault(
            "--baseline-cells %r does not exist. The lock's section 6 names a "
            "McNemar against rung 3; a comparison with no recorded comparator "
            "is a sign with nothing on the other side of it." % (path,))
    raw = io.open(path, "rb").read()
    cells = [json.loads(l) for l in raw.decode("utf-8").splitlines() if l.strip()]
    null = [c for c in cells if c.get("arm") == BASELINE_ARM]
    if not null:
        raise RunFault("no cells with arm=%r in %s." % (BASELINE_ARM, path))
    orders = set(json.dumps(c.get("order")) for c in null)
    if len(orders) != 1:
        raise RunFault(
            "the %r arm in %s spans %d distinct orders. The matched "
            "comparator is one fixed order redrawn k times; several orders is "
            "the ORDER arm and a different experiment."
            % (BASELINE_ARM, path, len(orders)))
    by = {}
    for c in null:
        if c.get("stratum") == "attribution":
            by.setdefault(c["sid_key"], []).append(c.get("ladder_normalised"))
    if set(by) != set(positive_sids):
        raise RunFault(
            "the baseline's attribution units are not this run's 21 "
            "positives: %d in the baseline, %d here, %d shared. McNemar is a "
            "PAIRED test and unpaired rows cannot enter it."
            % (len(by), len(positive_sids),
               len(set(by) & set(positive_sids))))
    out = {}
    for sid, labs in by.items():
        if len(labs) != BASELINE_K:
            raise RunFault("baseline unit %s has %d draws, expected %d."
                           % (sid, len(labs), BASELINE_K))
        counts = {}
        for a in labs:
            counts[a] = counts.get(a, 0) + 1
        best = max(counts.values())
        win = [a for a, n in counts.items() if n == best]
        # A 4-way tie is not a label here either, for the same reason it is
        # not one in `majority`: resolving it would turn the one thing the
        # unit cannot say into whichever answer the harness preferred.
        lab = None if len(win) > 1 else win[0]
        out[sid] = {"ladder_majority": lab, "counts": counts,
                    # Lock section 6: "a 4-way `attribution` answer maps to yes".
                    "mapped": None if lab is None else
                              ("yes" if lab == "attribution" else "no")}
    return {"path": path, "sha256": hashlib.sha256(raw).hexdigest(),
            "arm": BASELINE_ARM, "k": BASELINE_K,
            "order": json.loads(list(orders)[0]),
            "units": out,
            "basis": "rung 3 null arm, 4-way ladder, majority of %d draws at "
                     "one fixed order; attribution -> yes, every other label "
                     "-> no." % BASELINE_K}


# --------------------------------------------------------------- the run
def run(units, client, k, seed):
    """Every unit, k draws. Nothing is written until the run finishes: a
    run-level fault writes no results and a partial set is never spliced."""
    cells, per_unit = [], []
    for u in units:
        answers, ucells = [], []
        for d in range(k):
            r = client.draw(u["sentence"], draw_index=d)
            cell = {"sid_key": u["sid_key"], "qid": u["question_id"],
                    "row": u["row"], "stratum": u["stratum"],
                    "hand_label": u["hand_label"],
                    "label_basis": u["label_basis"],
                    "text_sha16": u["text_sha16"],
                    "in_arm_a": u["in_arm_a"], "in_arm_b": u["in_arm_b"],
                    "expected": u["expected"],
                    "draw_index": d, "seed": seed + d,
                    "outcome": r.get("outcome"), "label": r.get("label"),
                    "note": r.get("note"), "raw": r.get("raw"),
                    "http": r.get("http"), "elapsed_s": r.get("elapsed_s"),
                    "eval_count": r.get("eval_count"),
                    "prompt_eval_count": r.get("prompt_eval_count"),
                    "thinking_chars": r.get("thinking_chars"),
                    "done_reason": r.get("done_reason"),
                    "rubric_sha256": r.get("rubric_sha256")}
            cells.append(cell)
            ucells.append(cell)
            answers.append(r.get("label"))
        verdict, counts, basis = majority(answers, k)
        per_unit.append({
            "sid_key": u["sid_key"], "qid": u["question_id"], "row": u["row"],
            "stratum": u["stratum"], "label_basis": u["label_basis"],
            "text_sha16": u["text_sha16"], "expected": u["expected"],
            "in_arm_a": u["in_arm_a"], "in_arm_b": u["in_arm_b"],
            "model_majority": verdict, "counts": counts,
            "majority_basis": basis, "answers": answers,
            "correct": verdict is not None and verdict == u["expected"],
            "outcomes": [c["outcome"] for c in ucells],
        })
    return cells, per_unit


def score_arm(name, pos_units, neg_units, n_label, basis, verdict=True):
    """One arm, against ITS OWN denominator. Never pooled with another.

    `verdict=False` produces the same arithmetic with the verdict suppressed:
    that is what a sensitivity figure is -- a recomputation at a denominator
    the bands were not derived for, carrying no verdict.
    """
    tp = len([u for u in pos_units if u["model_majority"] == "yes"])
    fn = len([u for u in pos_units if u["model_majority"] == "no"])
    fp = len([u for u in neg_units if u["model_majority"] == "yes"])
    tn = len([u for u in neg_units if u["model_majority"] == "no"])
    split_pos = [u for u in pos_units if u["model_majority"] is None]
    split_neg = [u for u in neg_units if u["model_majority"] is None]
    npos, nneg = len(pos_units), len(neg_units)

    sens = (float(tp) / npos) if npos else None
    spec = (float(tn) / nneg) if nneg else None
    bal = (0.5 * (sens + spec)) if (sens is not None and spec is not None) else None
    upper = cp_upper(fp, nneg) if nneg else None

    out = {"arm": name, "n_label": n_label, "basis": basis,
           "n_positives": npos, "n_negatives": nneg,
           "tp": tp, "fn": fn, "fp": fp, "tn": tn,
           "sensitivity": sens, "specificity": spec,
           "balanced_accuracy": bal,
           "fp_upper_95_one_sided": upper,
           "coin_baseline": 0.50,
           "split_positives": [u["sid_key"] for u in split_pos],
           "split_negatives": [u["sid_key"] for u in split_neg]}

    if not verdict:
        out["verdict"] = None
        out["verdict_basis"] = (
            "NO VERDICT. Ruling of 2026-11-26 item 2: reported as a "
            "sensitivity figure beside the registered item-denominator "
            "result. The registered bands and the registered floor were "
            "derived at the item denominators and are not reused here.")
        out["below_registered_floor"] = nneg < FLOOR_NEGATIVES
        return out

    # Section 6, in the order the lock writes it: UNSCORABLE first, because an
    # unscorable run is not a fail and not a pass and not a number.
    unscorable = []
    if nneg < FLOOR_NEGATIVES:
        unscorable.append("fewer than %d audited negatives (%d)"
                          % (FLOOR_NEGATIVES, nneg))
    n_split = len(split_pos) + len(split_neg)
    if n_split > K_INSTABILITY_FLOOR:
        unscorable.append("%d unit(s) with no majority, above the floor the "
                          "rungs set (%d). %s"
                          % (n_split, K_INSTABILITY_FLOOR, K_INSTABILITY_BASIS))
    if unscorable:
        out["verdict"] = "UNSCORABLE"
        out["verdict_basis"] = "; ".join(unscorable)
        return out

    if bal < BAL_ACC_FAIL or spec < SPEC_FLOOR:
        out["verdict"] = "FAIL"
        out["verdict_basis"] = (
            "balanced accuracy %.3f < %.2f, or specificity %.3f < %.2f. The "
            "always-yes artifact fails here regardless of its positives."
            % (bal, BAL_ACC_FAIL, spec, SPEC_FLOOR))
    elif bal >= BAL_ACC_PASS and upper <= FP_UPPER_PASS:
        out["verdict"] = "PASS"
        out["verdict_basis"] = (
            "balanced accuracy %.3f >= %.2f AND 95%% FP upper %.3f <= %.2f."
            % (bal, BAL_ACC_PASS, upper, FP_UPPER_PASS))
    else:
        out["verdict"] = "INCONCLUSIVE"
        out["verdict_basis"] = (
            "balanced accuracy %.3f, specificity %.3f, 95%% FP upper %.3f: "
            "neither the PASS clause nor the FAIL clause. INCONCLUSIVE is a "
            "registered outcome of this instrument with the same standing as "
            "PASS, FAIL and UNSCORABLE. It licenses nothing."
            % (bal, spec, upper))

    band = REGISTERED_BANDS.get(name)
    if band and band["n"] == nneg:
        lo, hi = band["inconclusive"]
        out["registered_band"] = band
        # The addendum's rows are CONDITIONAL, and the condition is in the
        # words it used: "0 -> spec 1.000 / 7.8% PASS-IF-BALACC>=0.75". Only
        # the FAIL end is unconditional, because "specificity < 0.80 at any
        # balanced accuracy" is what section 6 says. Reading the table as an
        # unconditional PASS at 0-1 false positives would have made a run
        # with 0 false positives and poor sensitivity disagree with its own
        # registered band -- and I would have been looking for the fault in
        # the arithmetic.
        if fp >= band["fail_from"]:
            out["registered_band_says"] = "FAIL"
            out["registered_band_condition"] = (
                "unconditional: section 6 fails on specificity < 0.80 at ANY "
                "balanced accuracy.")
        elif bal >= BAL_ACC_PASS:
            out["registered_band_says"] = ("PASS" if fp <= band["pass_max"]
                                           else "INCONCLUSIVE")
            out["registered_band_condition"] = (
                "balanced accuracy %.3f >= %.2f, so the table's "
                "'PASS-if-balacc>=0.75' condition is met and its row applies."
                % (bal, BAL_ACC_PASS))
        else:
            out["registered_band_says"] = None
            out["registered_band_condition"] = (
                "NOT APPLICABLE: balanced accuracy %.3f is below %.2f, and "
                "the table's rows below the FAIL end are conditioned on "
                "'PASS-if-balacc>=0.75'. The count band does not adjudicate "
                "this cell; section 6's clauses do, and they computed %r."
                % (bal, BAL_ACC_PASS, out["verdict"]))
        says = out["registered_band_says"]
        if says is not None and says != out["verdict"]:
            # The band is the authority; a disagreement is a fault in THIS
            # code, not a reason to prefer the computed answer.
            out["band_disagreement"] = (
                "%d false positives at n=%d is %r in the registered table "
                "(bands %d-%d inconclusive, %d+ fail), and section 6's "
                "clauses computed %r. The table was registered before "
                "anything ran; this arithmetic was not. Treat the table as "
                "the result and this disagreement as a defect to fix."
                % (fp, nneg, says, lo, hi, band["fail_from"],
                   out["verdict"]))
    return out


def collapse_texts(per_unit, k, drop_text_shas=()):
    """One row per distinct TEXT, by majority over that text's POOLED draws.

    Two texts carry three items each. Scoring them as three units counts one
    sentence three times; scoring them as one unit needs a rule for the case
    where the items disagree, and the rule is stated rather than implied:
    every draw of every item of the text goes into one tally (3 items x k
    draws = 3k), and a tie is still not a label.
    """
    by = {}
    for u in per_unit:
        if u["text_sha16"] in drop_text_shas:
            continue
        by.setdefault(u["text_sha16"], []).append(u)
    out = []
    for sha16, group in sorted(by.items()):
        answers = []
        for u in group:
            answers.extend(u["answers"])
        expected = set(u["expected"] for u in group)
        if len(expected) != 1:
            raise RunFault(
                "text %s carries items with different expected answers %r. A "
                "collapse that pools them is pooling a positive with a "
                "negative." % (sha16, sorted(expected)))
        verdict, counts, basis = majority(answers, len(answers))
        out.append({"sid_key": "text:%s" % sha16, "text_sha16": sha16,
                    "qid": sorted(set(u["qid"] for u in group)),
                    "row": sorted(set(str(u["row"]) for u in group)),
                    "stratum": sorted(set(u["stratum"] for u in group))[0],
                    "expected": list(expected)[0],
                    "n_items": len(group), "n_draws": len(answers),
                    "model_majority": verdict, "counts": counts,
                    "majority_basis": basis, "answers": answers,
                    "in_arm_a": any(u["in_arm_a"] for u in group),
                    "in_arm_b": any(u["in_arm_b"] for u in group),
                    "correct": verdict is not None
                               and verdict == list(expected)[0]})
    return out


def per_question(per_unit):
    """Section 6: per-question decomposition is REQUIRED before any pooled
    delta is read. A pooled number that lands while its rows disagree is a hit
    by cancellation."""
    out = {}
    for u in per_unit:
        q = out.setdefault(u["qid"], {"units": 0, "correct": 0, "split": 0,
                                      "sids": []})
        q["units"] += 1
        q["sids"].append(u["sid_key"])
        if u["model_majority"] is None:
            q["split"] += 1
        elif u["correct"]:
            q["correct"] += 1
    return out


def summarise(per_unit, pops, k, cfg, witness, baseline, started, finished,
              gitinfo, tags_diff, free_disk, ps):
    pos = [u for u in per_unit if u["expected"] == "yes"]
    a_neg = [u for u in per_unit if u["in_arm_a"]]
    b_neg = [u for u in per_unit if u["in_arm_b"]]

    # PRIMARY: by item, as registered. Ruling of 2026-11-26 item 2 withdrew
    # "score by distinct text" as the primary count.
    arm_a = score_arm("A", pos, a_neg, "items, as registered",
                      "ARM A n=%d by item -- the registered denominator, the "
                      "registered bands, the registered floor." % ARM_A_N)
    arm_b = score_arm("B", pos, b_neg, "items, as registered",
                      "ARM B n=%d by item -- its own denominator, never "
                      "pooled with A's." % ARM_B_N)

    # SENSITIVITY, no verdict: by distinct text, and without the leaked texts.
    pos_t = collapse_texts(pos, k)
    sens = []
    for nm, negs, drop, note in (
            ("A", a_neg, (), "by distinct text"),
            ("B", b_neg, (), "by distinct text"),
            ("A", a_neg, LEAKED_TEXT_SHA_PREFIX, "by distinct text, without "
             "the two texts that appear in both ladder splits"),
            ("B", b_neg, LEAKED_TEXT_SHA_PREFIX, "by distinct text, without "
             "the two texts that appear in both ladder splits")):
        neg_t = collapse_texts(negs, k, drop_text_shas=drop)
        row = score_arm(nm, pos_t, neg_t, note,
                        "sensitivity figure, no verdict. Pooled-draw majority "
                        "per distinct text; the two leaked texts carry THREE "
                        "items each, not two.", verdict=False)
        sens.append(row)

    pairs = {"b": 0, "c": 0, "concordant": 0, "unpaired": []}
    for u in pos:
        base = baseline["units"][u["sid_key"]]["mapped"]
        mine = u["model_majority"]
        if base is None or mine is None:
            pairs["unpaired"].append(
                {"sid_key": u["sid_key"], "baseline": base, "this_run": mine})
            continue
        if base == mine:
            pairs["concordant"] += 1
        elif base == "no" and mine == "yes":
            pairs["b"] += 1
        else:
            pairs["c"] += 1
    mc = mcnemar_exact(pairs["b"], pairs["c"])
    mc["concordant"] = pairs["concordant"]
    mc["unpaired"] = pairs["unpaired"]
    mc["baseline"] = {kk: baseline[kk] for kk in
                      ("path", "sha256", "arm", "k", "basis")}
    mc["baseline_positives_yes"] = len(
        [1 for s in baseline["units"].values() if s["mapped"] == "yes"])

    split = [u["sid_key"] for u in per_unit if u["model_majority"] is None]
    offenum = [u["sid_key"] for u in per_unit
               if any(o not in (Outcome.LABEL,) for o in u["outcomes"])]
    citable = (gitinfo["dirty"] == "clean" and tags_diff["equal"]
               and not offenum)

    return {
        "lane_session": cfg["session"],
        "mode": MODE,
        "k": k,
        "units": len(per_unit),
        "cells": len(per_unit) * k,
        "citable": citable,
        "citable_basis": (
            "The one scored look lock addendum section 3.2 allows. Clean "
            "tree, witness checked, /api/tags equal to the recorded baseline, "
            "every cell above the rate floor (the client raises below it), "
            "and the frozen prompt gated by sha256."
            if citable else
            "NOT CITABLE: dirty=%r, tags_equal=%r, units with a non-label "
            "draw=%r." % (gitinfo["dirty"], tags_diff["equal"], offenum)),
        "primary": {"arm_a": arm_a, "arm_b": arm_b,
                    "basis": "Ruling of 2026-11-26 item 2: the arms are "
                             "scored BY ITEM, as registered, with the "
                             "registered bands and floor."},
        "sensitivity_no_verdict": sens,
        "mcnemar_21_paired_positives": mc,
        "per_question": per_question(per_unit),
        "k_instability": {"floor": K_INSTABILITY_FLOOR,
                          "basis": K_INSTABILITY_BASIS,
                          "units_with_no_majority": split},
        "units_with_a_non_label_draw": offenum,
        "predictions": {
            "P-b1": {"claim": "sensitivity >= 0.70 on the 21 positives",
                     "value": arm_a["sensitivity"],
                     "met": (arm_a["sensitivity"] is not None
                             and arm_a["sensitivity"] >= 0.70)},
            "P-b2": {"claim": "specificity >= 0.80 on the audited negatives",
                     "arm_a": arm_a["specificity"],
                     "arm_b": arm_b["specificity"],
                     "met_arm_a": (arm_a["specificity"] is not None
                                   and arm_a["specificity"] >= SPEC_FLOOR),
                     "met_arm_b": (arm_b["specificity"] is not None
                                   and arm_b["specificity"] >= SPEC_FLOOR)},
            "P-b3": {"claim": "the 'discusses X in several places' family "
                              "answers no in >= 7 of 8 draws",
                     "value": None,
                     "not_scorable_here": (
                         "P-b3's family is B20/B26/B29 -- DEV-SHEET rows. "
                         "They are not in this population and this run says "
                         "nothing about them. It is scored on the dev set or "
                         "not at all.")},
            "P-b4": {"claim": "balanced accuracy beats the 0.50 coin by more "
                              "than its own 95% interval",
                     "arm_a_balanced_accuracy": arm_a["balanced_accuracy"],
                     "arm_b_balanced_accuracy": arm_b["balanced_accuracy"],
                     "note": "the comparator is a coin at 0.50. The 4-way "
                             "23.2% is NOT the comparator and may not appear "
                             "beside this result as one."},
            "falsifier": "high sensitivity with specificity < 0.80 is the "
                         "falsifying rather than confirming outcome.",
        },
        "population": {
            "item_list_sha256": pops["item_list_sha256"],
            "arm_a_sha256": pops["arm_a_sha256"],
            "arm_b_sha256": pops["arm_b_sha256"],
            "positives_sid_sha256": pops["positives_sid_sha256"],
            "positives_sid_sha256_basis": (
                "DERIVED 2026-11-26 and registered in binary_scored_run.py. "
                "The lock names the positives by the 59-item INVENTORY hash "
                "f5b91eac61fe4bda, which this run verified by recomputation; "
                "it does not register a hash over the 21 sids."),
            "n_positives": len(pops["positives"]),
            "n_arm_a": len(pops["arm_a"]), "n_arm_b": len(pops["arm_b"]),
            "n_units_run": len(pops["units"]),
            "units_run_basis": (
                "positives | ARM A = %d. ARM B is a subset of ARM A, so one "
                "set of cells serves both arms; the V38 item is in neither "
                "and is sent by nobody. 59 x 8 = 472 was rung 3's cell count "
                "and is not this run's." % len(pops["units"])),
            "v38_excluded": pops["v38_excluded"],
            "leaked_text_sha16": list(LEAKED_TEXT_SHA_PREFIX),
        },
        "per_unit": per_unit,
        "config_hash": cfg["config_hash"],
        "prompt_sha256": cfg["prompt_sha256"],
        "prompt_source": cfg["prompt_source"],
        "device_witness": witness,
        "tags_invariant": tags_diff,
        "free_disk": free_disk,
        "ps_snapshot": ps,
        "git": gitinfo,
        "started": started, "finished": finished,
    }


# --------------------------------------------------------------- entry point
def crosscheck_prompt_sha(client_sha, file_sha):
    """Do the client and the file gate hash the SAME text?

    A separate function because the call site sits after `tags_snapshot`, so a
    test that reached it through main() would need a network call -- and a gate
    no test can enter is a gate I cannot claim. Both directions are born-tested
    here, which the first draft was not: it compared the client's 16-character
    value to the file gate's 64 and therefore refused EVERY run, correct ones
    included. The scored look's own first start is what found it, after 80
    green checks and 33 mutations, because no check exercised this comparison
    at all. A mutation pass cannot kill a check that was never written.
    """
    if len(client_sha) != CLIENT_SHA_PREFIX:
        raise RunFault(
            "the client's prompt_sha256 is %d characters and this cross-check "
            "is written for the %d-character prefix rubric_chat._sha emits. "
            "The comparison below would be between different quantities, "
            "which is exactly the defect this replaced."
            % (len(client_sha), CLIENT_SHA_PREFIX))
    if client_sha != file_sha[:CLIENT_SHA_PREFIX]:
        raise RunFault(
            "the client hashes the prompt to %s and the file gate hashed it "
            "to %s. One of the two is not looking at the text that will be "
            "sent." % (client_sha, file_sha[:CLIENT_SHA_PREFIX]))
    return (
        "the client's %d-char prefix equals the first %d of the file gate's "
        "64. A PREFIX match, which is a weaker claim than a full-digest match "
        "and is named as one. The first version of this check compared the "
        "16-char client value to the 64-char file value and so refused every "
        "run, including a correct one; a gate that cannot pass asserts "
        "nothing." % (CLIENT_SHA_PREFIX, CLIENT_SHA_PREFIX))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return selftest()

    endpoint = gate_endpoint(_arg(
        argv, "--endpoint",
        "B4 is http://192.168.1.198:11434, the endpoint the lock registered. "
        "The label is not the host and the host is not the URL."))
    model = _arg(argv, "--model",
                 "Named, never defaulted: an absent model is a run whose "
                 "cells cannot be attributed.")
    prompt_file = _arg(argv, "--prompt-file",
                       "The FROZEN wording. Gated by sha256 against the "
                       "freeze record; step 4 may cite that sha and no other.")
    prompt_source = _arg(argv, "--prompt-source",
                         "The path the freeze record names. A sha256 with no "
                         "origin says the text was stable, not which it was.")
    audit_module = _arg(argv, "--audit-module",
                        "The PRIVATE directory holding score_census_audit.py. "
                        "The census sentences never enter the code repo.")
    baseline_cells = _arg(argv, "--baseline-cells",
                          "Rung 3's cells jsonl. Its null arm is the McNemar "
                          "comparator section 6 names.")
    witness_path = _arg(argv, "--device-witness",
                        "The device witness for this endpoint and model. The "
                        "lock makes it a precondition of any cell.")
    out_dir = _arg(argv, "--out-dir",
                   "Where the cells and the summary land. Outside the code "
                   "repo: these records are about private sentences.")
    session = _arg(argv, "--session", "Lane and session, for the header.")
    tags_baseline_path = _arg(
        argv, "--tags-baseline",
        "The recorded /api/tags snapshot the free-disk figure belongs to. "
        "Before 2026-11-26 none existed, so the unattended block's second "
        "condition was recorded and not checked.")
    free_disk_gb = _num(_arg(argv, "--free-disk-gb",
                             "From the operator or not at all: the Ollama API "
                             "exposes no disk field, and an advisor estimate "
                             "was wrong by 53 GB before Chris measured it."),
                        "--free-disk-gb", float, lambda x: x == x,
                        "A number the operator measured.")
    free_disk_basis = _arg(argv, "--free-disk-basis",
                           "WHO measured the figure and WHEN -- the operator "
                           "paste it came from.")
    free_disk_asof = _arg(argv, "--free-disk-asof",
                          "The timestamp in that paste. A bare number with no "
                          "as-of time reads as a live measurement.")
    free_disk_validity = _arg(
        argv, "--free-disk-validity",
        "Which claim the figure stands on: 'unattended-72h' for this block, "
        "whose floor is 50 GB and whose window is 72 hours.")
    k = _num(_arg(argv, "--k",
                  "Draws per unit. The lock registers k=8 for this look."),
             "--k", int, lambda n: n == 8,
             "The scored look is k=8. The lock registered it, the rungs ran "
             "it, and the comparator's null arm is 8 draws; another k would "
             "be a different instrument wearing this one's thresholds.")
    temperature = _num(_arg(argv, "--temperature",
                            "Part of the measured config, never inherited."),
                       "--temperature", float, lambda x: 0.0 <= x <= 2.0,
                       "Temperature is explicit and in range.")
    num_ctx = _num(_arg(argv, "--num-ctx",
                        "Never inherited: the server default is 4096 and the "
                        "model advertises far more."),
                   "--num-ctx", int, lambda n: n > 0, "A positive window.")
    num_predict = _num(_arg(argv, "--num-predict",
                            "The answer is one token; the cap is in the record."),
                       "--num-predict", int, lambda n: n > 0, "Positive.")
    seed = _num(_arg(argv, "--seed", "Explicit per cell: seed+draw_index."),
                "--seed", int, lambda n: n >= 0, "Non-negative.")
    min_rate = _num(_arg(argv, "--min-prompt-rate",
                         "The per-request rate floor -- the LIVE device check. "
                         "The unattended block's third condition requires it "
                         "active, with any cell under it stopping everything."),
                    "--min-prompt-rate", float, lambda x: x > 0.0, "Positive.")

    # Gates in the order their inputs exist. Everything down to the tags fetch
    # is checkable with no network and no model call, so none of it is allowed
    # to happen after one.
    out = check_out_dir(out_dir)
    gitinfo = refuse_if_dirty(code_repo_root(os.path.abspath(__file__)))
    free_disk = precheck_free_disk(free_disk_gb, free_disk_basis,
                                   free_disk_asof,
                                   validity=free_disk_validity)
    prompt, prompt_sha = check_prompt(prompt_file)
    tags_base = load_tags_baseline(tags_baseline_path)
    mod = load_audit(audit_module)
    pops = build_populations(mod)
    baseline = load_baseline(baseline_cells,
                             [i["sid_key"] for i in pops["positives"]])
    witness = check_witness(witness_path, endpoint, model)

    observed = tags_snapshot(endpoint)
    tags_diff = compare_tags(tags_base, observed)
    enforce_tags_invariant(tags_diff)
    ps = ps_snapshot(endpoint)

    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    trace_path = os.path.join(out, "binary_scored_trace_%s.jsonl" % stamp)

    client = BinaryClassifier(
        endpoint, model, temperature,
        **client_kwargs(endpoint, model, temperature, prompt, prompt_source,
                        num_ctx, num_predict, seed, min_rate, trace_path,
                        "binary_scored_%s" % stamp))
    cfg = {"session": session,
           "config_hash": client.config_hash({"mode": MODE, "k": k}),
           # The FULL 64 the freeze registered. The client's own number is a
           # 16-character prefix (rubric_chat._sha truncates), and it is kept
           # under its own name below: two names for one thing must not be
           # allowed to become two numbers, and the way to prevent that is to
           # record both, not to pick one.
           "prompt_sha256": prompt_sha,
           "client_prompt_sha16": client.prompt_sha256,
           "prompt_source": client.prompt_source}
    cfg["prompt_sha_crosscheck"] = crosscheck_prompt_sha(
        client.prompt_sha256, prompt_sha)

    print("Lane A1 / session %s -- binary rule (b) THE SCORED LOOK" % session)
    print("  units      : %d  (21 positives | ARM A 37; ARM B 34 is a subset)"
          % len(pops["units"]))
    print("  cells      : %d x k=%d = %d, floor %s tok/s"
          % (len(pops["units"]), k, len(pops["units"]) * k, min_rate))
    print("  prompt     : %s  sha256 %s (frozen)"
          % (prompt_source, prompt_sha[:16]))
    print("  arms       : A %s  B %s"
          % (pops["arm_a_sha256"][:16], pops["arm_b_sha256"][:16]))
    print("  baseline   : %s (%s arm, k=%d)"
          % (os.path.basename(baseline["path"]), baseline["arm"],
             baseline["k"]))
    print("  tags       : equal=%r vs %s"
          % (tags_diff["equal"], tags_baseline_path))
    print("  free disk  : %.1f GB (%s, %s)"
          % (free_disk["free_disk_gb"], free_disk["free_disk_validity"],
             free_disk_basis))
    print("  git        : %s %s" % (gitinfo["head"], gitinfo["dirty"]))

    cells, per_unit = run(pops["units"], client, k, seed)
    finished = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    summary = summarise(per_unit, pops, k, cfg, witness, baseline, started,
                        finished, gitinfo, tags_diff, free_disk, ps)

    cells_path = os.path.join(out, "binary_scored_cells_%s.jsonl" % stamp)
    with io.open(cells_path, "w", encoding="utf-8") as fh:
        for c in cells:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    sum_path = os.path.join(out, "binary_scored_summary_%s.json" % stamp)
    with io.open(sum_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(summary, ensure_ascii=False, indent=2,
                            sort_keys=True))

    for arm in (summary["primary"]["arm_a"], summary["primary"]["arm_b"]):
        print("  ARM %s (n=%d by item): sens %.3f spec %.3f balacc %.3f "
              "FP95upper %.3f -> %s"
              % (arm["arm"], arm["n_negatives"], arm["sensitivity"],
                 arm["specificity"], arm["balanced_accuracy"],
                 arm["fp_upper_95_one_sided"], arm["verdict"]))
    mc = summary["mcnemar_21_paired_positives"]
    print("  McNemar    : b=%d c=%d concordant=%d p=%s (%s)"
          % (mc["b"], mc["c"], mc["concordant"], mc["p_two_sided"],
             mc["sign"]))
    print("  citable    : %r" % summary["citable"])
    print("-> %s" % cells_path)
    print("-> %s" % sum_path)
    return 0


# ---------------------------------------------------------------------------
READS_FLAGS = ("--endpoint", "--model", "--prompt-file", "--prompt-source",
               "--audit-module", "--baseline-cells", "--device-witness",
               "--out-dir", "--session", "--tags-baseline", "--free-disk-gb",
               "--free-disk-basis", "--free-disk-asof",
               "--free-disk-validity", "--k", "--temperature", "--num-ctx",
               "--num-predict", "--seed", "--min-prompt-rate")
_SRC = io.open(os.path.abspath(__file__), encoding="utf-8").read()
# Everything ABOVE the test scaffolding. Every source assertion below greps
# this and never _SRC, because a check that searches the whole file is
# satisfied by its OWN text: two mutations that deleted exactly the thing a
# source check named came back GREEN, and the seven-fragment loop near the
# end was matching each fragment against the tuple it was listed in. A probe
# that cannot miss asserts nothing.
_PROD = _SRC.split("\nREADS_FLAGS = (")[0]
_PROMPT_SRC = _PROD.split("def check_prompt(")[1].split("\ndef ")[0]
EXPECTED_CHECKS = 84


def _unit(sid, expected, answers, stratum="locator", qid=None, text=None,
          row=None, arm_a=None, arm_b=None):
    k = len(answers)
    verdict, counts, basis = majority(answers, k)
    return {"sid_key": sid, "qid": qid or ("q_" + sid), "row": row,
            "stratum": stratum, "label_basis": "audited",
            "text_sha16": text or sid, "expected": expected,
            "in_arm_a": (expected == "no") if arm_a is None else arm_a,
            "in_arm_b": (expected == "no") if arm_b is None else arm_b,
            "model_majority": verdict, "counts": counts,
            "majority_basis": basis, "answers": answers,
            "correct": verdict is not None and verdict == expected,
            "outcomes": [Outcome.LABEL] * k}


def _arm(n_pos_yes, n_pos_total, n_fp, n_neg_total, name="A"):
    pos = [_unit("p%d" % i, "yes", ["yes"] * 8) for i in range(n_pos_yes)]
    pos += [_unit("pn%d" % i, "yes", ["no"] * 8)
            for i in range(n_pos_total - n_pos_yes)]
    neg = [_unit("f%d" % i, "no", ["yes"] * 8) for i in range(n_fp)]
    neg += [_unit("t%d" % i, "no", ["no"] * 8)
            for i in range(n_neg_total - n_fp)]
    return score_arm(name, pos, neg, "items", "test")


def selftest():
    import tempfile
    tmp = tempfile.mkdtemp(prefix="binscored_")

    # ---- Clopper-Pearson against the REGISTERED table -------------------
    # The only honest test a statistics helper gets here: a table computed
    # independently of this file, in a record signed before it existed.
    bad = []
    for (nm, x), want in sorted(REGISTERED_FP_UPPER.items()):
        n = REGISTERED_BANDS[nm]["n"]
        got = cp_upper(x, n)
        if abs(got - want) > 0.0006:
            bad.append((nm, x, n, round(got, 4), want))
    _ck("Clopper-Pearson reproduces all %d registered FP upper bounds to "
        "within half a printed digit -- ARM A n=37 and ARM B n=34, computed "
        "in ADDENDUM 1 before this file existed (off: %r)"
        % (len(REGISTERED_FP_UPPER), bad), not bad)
    _ck("the bound at x=0 n=37 is the exact 1-alpha^(1/n), which the rule of "
        "three would put at 8.1% instead of 7.8%",
        abs(cp_upper(0, 37) - (1.0 - ALPHA ** (1.0 / 37))) < 1e-9)
    _ck("x=n returns 1.0 rather than a bound that looks like a measurement",
        cp_upper(5, 5) == 1.0)
    _ck("an empty denominator is refused, not given a wide bound",
        _raises(lambda: cp_upper(0, 0), "empty denominator"))
    _ck("x out of range is refused", _raises(lambda: cp_upper(6, 5), "out of range"))
    _ck("the binomial CDF is exact: P(X<=0|n=37,p) matches (1-p)^37",
        abs(binom_cdf_le(0, 37, 0.0778) - (1 - 0.0778) ** 37) < 1e-12)

    # ---- the verdict clauses -------------------------------------------
    a0 = _arm(21, 21, 0, 37)
    _ck("ARM A, 21/21 positives and 0 false positives: PASS",
        a0["verdict"] == "PASS" and a0["specificity"] == 1.0)
    a1 = _arm(21, 21, 1, 37)
    _ck("1 false positive at n=37 is still PASS (FP upper 12.2% <= 15%)",
        a1["verdict"] == "PASS")
    a2 = _arm(21, 21, 2, 37)
    _ck("2 false positives is INCONCLUSIVE -- balanced accuracy 0.973 is "
        "well past the PASS threshold and the FP bound is what stops it",
        a2["verdict"] == "INCONCLUSIVE"
        and a2["balanced_accuracy"] > BAL_ACC_PASS)
    a7 = _arm(21, 21, 7, 37)
    _ck("7 false positives is the top of the registered band, INCONCLUSIVE",
        a7["verdict"] == "INCONCLUSIVE")
    a8 = _arm(21, 21, 8, 37)
    _ck("8 false positives is FAIL on the specificity floor, not on balanced "
        "accuracy -- which is 0.892 and would pass",
        a8["verdict"] == "FAIL" and a8["balanced_accuracy"] > BAL_ACC_PASS
        and a8["specificity"] < SPEC_FLOOR)
    ay = _arm(21, 21, 37, 37)
    _ck("the ALWAYS-YES artifact fails regardless of its 21/21 positives",
        ay["verdict"] == "FAIL" and ay["sensitivity"] == 1.0)
    b6 = _arm(21, 21, 6, 34, name="B")
    b7 = _arm(21, 21, 7, 34, name="B")
    _ck("ARM B's band is NOT ARM A's: 7 false positives is INCONCLUSIVE at "
        "n=37 and FAIL at n=34, which is why each arm is adjudicated against "
        "its own denominator",
        b6["verdict"] == "INCONCLUSIVE" and b7["verdict"] == "FAIL"
        and a7["verdict"] == "INCONCLUSIVE")
    _ck("every computed verdict agrees with the registered count band, and a "
        "disagreement would be recorded as a fault in this arithmetic rather "
        "than resolved in its favour",
        all(x.get("registered_band_says") == x["verdict"]
            and "band_disagreement" not in x
            for x in (a0, a1, a2, a7, a8, b6, b7)))
    _ck("the 95%% FP upper bound, not the point estimate, is what the PASS "
        "clause compares: 1 FP of 37 is 2.7%% observed and 12.2%% bounded",
        abs(a1["fp_upper_95_one_sided"] - 0.122) < 0.0006)

    # The PASS clause is a CONJUNCTION, and until these two checks existed
    # nothing in this suite exercised its balanced-accuracy half: every arm
    # above scores 21/21 on the positives, so the bar was never the binding
    # constraint and a mutation that deleted it survived the whole suite.
    lowsens = _arm(10, 21, 0, 37)
    _ck("zero false positives and a 7.8%% FP bound is STILL NOT a PASS when "
        "balanced accuracy is 0.738: the PASS clause is a conjunction, and a "
        "clean specificity does not carry a weak sensitivity over the bar",
        abs(lowsens["balanced_accuracy"] - 0.738) < 0.002
        and lowsens["fp_upper_95_one_sided"] < FP_UPPER_PASS
        and lowsens["verdict"] == "INCONCLUSIVE")
    _ck("and the registered count band does NOT adjudicate that cell -- its "
        "rows below the FAIL end are written 'PASS-if-balacc>=0.75', so with "
        "balanced accuracy under the bar the table is recorded as not "
        "applicable instead of being read as a PASS",
        lowsens["registered_band_says"] is None
        and "NOT APPLICABLE" in lowsens["registered_band_condition"]
        and "band_disagreement" not in lowsens)
    weak = _arm(4, 21, 0, 37)
    _ck("balanced accuracy 0.595 is a FAIL even with ZERO false positives and "
        "a perfect specificity -- the two clauses are independent",
        weak["specificity"] == 1.0 and weak["fp"] == 0
        and weak["balanced_accuracy"] < BAL_ACC_FAIL
        and weak["verdict"] == "FAIL")
    _ck("the FAIL end of the registered band stays unconditional, because "
        "section 6 fails on specificity < 0.80 at ANY balanced accuracy",
        "unconditional" in a8["registered_band_condition"]
        and a8["registered_band_says"] == "FAIL")

    # ---- UNSCORABLE comes first ----------------------------------------
    small = _arm(21, 21, 0, 28, name="B")
    _ck("fewer than %d negatives is UNSCORABLE even at a perfect score -- "
        "the n=28 cell is unscorable BY CONSTRUCTION, before a cell runs"
        % FLOOR_NEGATIVES,
        small["verdict"] == "UNSCORABLE"
        and "fewer than 30" in small["verdict_basis"])
    _ck("and UNSCORABLE is reported INSTEAD of a verdict, so a floor breach "
        "cannot arrive wearing a PASS", "PASS" not in small["verdict"])
    tie_pos = [_unit("p%d" % i, "yes", ["yes"] * 8) for i in range(20)]
    tie_pos.append(_unit("split", "yes", ["yes"] * 4 + ["no"] * 4))
    tie = score_arm("A", tie_pos, [_unit("t%d" % i, "no", ["no"] * 8)
                                  for i in range(37)], "items", "test")
    _ck("ONE unit with no majority makes the arm UNSCORABLE: rung 3's null "
        "arm had null_unstable=0 at the same k, so the floor the rungs set "
        "is zero",
        tie["verdict"] == "UNSCORABLE" and tie["split_positives"] == ["split"]
        and "no majority" in tie["verdict_basis"])
    _ck("a 4-4 tie at k=8 is not resolved to either answer",
        majority(["yes"] * 4 + ["no"] * 4, 8)[0] is None)
    _ck("and 5-3 is a majority",
        majority(["yes"] * 5 + ["no"] * 3, 8)[0] == "yes")
    _ck("a draw that produced no label at all is not a vote",
        majority([None] * 8, 8)[0] is None)

    # ---- sensitivity figures carry no verdict --------------------------
    nv = _arm(21, 21, 0, 33)
    nv2 = score_arm("A", [_unit("p%d" % i, "yes", ["yes"] * 8)
                          for i in range(21)],
                    [_unit("t%d" % i, "no", ["no"] * 8) for i in range(33)],
                    "distinct texts", "sensitivity", verdict=False)
    _ck("a sensitivity figure reports the same arithmetic with verdict None",
        nv2["verdict"] is None
        and nv2["specificity"] == nv["specificity"]
        and nv2["fp_upper_95_one_sided"] == nv["fp_upper_95_one_sided"])
    _ck("and says in its own basis that it carries no verdict and that the "
        "registered bands and floor are not reused at this denominator",
        "NO VERDICT" in nv2["verdict_basis"]
        and "are not reused here" in nv2["verdict_basis"])
    _ck("a sensitivity figure never carries a registered band, so no reader "
        "can pick the band up from beside it",
        "registered_band" not in nv2 and "registered_band_says" not in nv2)
    n28 = score_arm("B", [_unit("p%d" % i, "yes", ["yes"] * 8)
                          for i in range(21)],
                    [_unit("t%d" % i, "no", ["no"] * 8) for i in range(28)],
                    "distinct texts, without the leaked texts", "sensitivity",
                    verdict=False)
    _ck("the n=28 sensitivity figure is LABELLED below the registered floor, "
        "and is still given no verdict either way",
        n28["below_registered_floor"] is True and n28["verdict"] is None)
    _ck("a sensitivity figure at or above the floor is not labelled as below "
        "it", nv2["below_registered_floor"] is False)

    # ---- collapsing to distinct text -----------------------------------
    three = [_unit("a1", "no", ["yes"] * 8, text="LEAK1"),
             _unit("a2", "no", ["no"] * 8, text="LEAK1"),
             _unit("a3", "no", ["no"] * 8, text="LEAK1"),
             _unit("b1", "no", ["no"] * 8, text="OTHER")]
    col = collapse_texts(three, 8)
    _ck("three items sharing one text collapse to ONE row, not three",
        len(col) == 2)
    _ck("and the collapsed row is the majority over the POOLED 24 draws, "
        "which is the stated rule rather than an implied one",
        [c for c in col if c["text_sha16"] == "LEAK1"][0]["n_draws"] == 24
        and [c for c in col if c["text_sha16"] == "LEAK1"][0]["model_majority"]
            == "no")
    _ck("dropping the leaked texts removes the whole text, all three of its "
        "items at once", len(collapse_texts(three, 8,
                                           drop_text_shas=("LEAK1",))) == 1)
    _ck("collapsing a text whose items disagree about the EXPECTED answer is "
        "refused -- that would pool a positive with a negative",
        _raises(lambda: collapse_texts(
            [_unit("x", "no", ["no"] * 8, text="T"),
             _unit("y", "yes", ["yes"] * 8, text="T")], 8),
            "different expected answers"))
    _ck("a 12-12 pooled tie is not a label either",
        collapse_texts([_unit("a", "no", ["yes"] * 8, text="T"),
                        _unit("b", "no", ["yes"] * 4 + ["no"] * 4, text="T"),
                        _unit("c", "no", ["no"] * 8, text="T")],
                       8)[0]["model_majority"] is None)

    # ---- McNemar --------------------------------------------------------
    _ck("McNemar is computed on the DISCORDANT pairs only, and reports how "
        "many there were", mcnemar_exact(10, 0)["n_discordant"] == 10)
    _ck("the registered large effect is detected: 10 improvements and 0 "
        "regressions is p < 0.01",
        mcnemar_exact(10, 0)["p_two_sided"] < 0.01)
    _ck("the registered modest effect is NOT: 4 and 0 is p > 0.10, which is "
        "the blindness the lock registered rather than a null result",
        mcnemar_exact(4, 0)["p_two_sided"] > 0.10)
    _ck("every pair agreeing gives NO p-value, and says so instead of "
        "reporting 1.0 as a measurement",
        mcnemar_exact(0, 0)["p_two_sided"] is None
        and "not a null result" in mcnemar_exact(0, 0)["basis"])
    _ck("the sign is stated, both ways",
        mcnemar_exact(5, 1)["sign"] == "this run higher"
        and mcnemar_exact(1, 5)["sign"] == "baseline higher")
    _ck("and a tied discordant table is named as tied, not as a direction",
        mcnemar_exact(3, 3)["sign"] == "tied")
    _ck("p is two-sided and capped at 1.0", mcnemar_exact(1, 1)["p_two_sided"] == 1.0)

    # ---- the frozen prompt ---------------------------------------------
    good = os.path.join(tmp, "p_ok.txt")
    with io.open(good, "wb") as fh:
        fh.write(b"x" * FROZEN_PROMPT_BYTES)
    _ck("a file that is not the frozen wording is REFUSED by sha, naming the "
        "freeze record's 'this sha and no other'",
        _raises(lambda: check_prompt(good), "NO OTHER"))
    _ck("a missing prompt file is refused",
        _raises(lambda: check_prompt(os.path.join(tmp, "nope.txt")),
                "does not exist"))
    _ck("the prompt is hashed as BYTES, so a newline translation that changed "
        "the file cannot agree with the registered sha",
        'io.open(path, "rb")' in _PROMPT_SRC)

    # ---- the client/file cross-check: both directions ------------------
    # This is the check that was missing entirely. 80 green checks and 33
    # mutations said nothing about it, and the scored look refused at its own
    # first start because the comparison was between a 16-char prefix and a
    # 64-char digest. Both branches are exercised now, and the PASS direction
    # is exercised first -- a refusal test alone would have passed the broken
    # version too.
    _ck("a client prefix that MATCHES the file gate's first 16 passes, and "
        "the basis names the prefix match as the weaker claim it is",
        "PREFIX match" in str(_passes(lambda: crosscheck_prompt_sha(
            FROZEN_PROMPT_SHA256[:CLIENT_SHA_PREFIX], FROZEN_PROMPT_SHA256))))
    _ck("a client prefix that DIFFERS is refused",
        _raises(lambda: crosscheck_prompt_sha(
            "0" * CLIENT_SHA_PREFIX, FROZEN_PROMPT_SHA256),
            "not looking at the text that will be sent"))
    _ck("a client value of the WRONG LENGTH is refused rather than compared, "
        "because that is the defect that shipped",
        _raises(lambda: crosscheck_prompt_sha(
            FROZEN_PROMPT_SHA256, FROZEN_PROMPT_SHA256),
            "between different quantities"))
    _ck("CLIENT_SHA_PREFIX is the length rubric_chat._sha actually emits, "
        "read from that function and not assumed",
        len(_rubric_sha("probe")) == CLIENT_SHA_PREFIX)

    # ---- the dirty-tree refusal: the thing development did not have ----
    # Against a REAL temporary repo, both branches. A refusal tested only on a
    # path that is not a repo at all exercises the `unknown` branch and says
    # nothing about the one that will actually fire.
    import subprocess
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    _g = lambda *a: subprocess.run(["git", "-C", repo] + list(a),
                                   capture_output=True, text=True)
    _g("init", "-q")
    _g("config", "user.email", "t@t")
    _g("config", "user.name", "t")
    with io.open(os.path.join(repo, "a.txt"), "w") as fh:
        fh.write(u"x\n")
    _g("add", "a.txt")
    _g("commit", "-qm", "x")
    _ck("a CLEAN temporary repo passes, and returns the head it checked -- "
        "so the refusal below is known to fire on the tree state and not on "
        "every input",
        _passes(lambda: refuse_if_dirty(repo))["dirty"] == "clean")
    with io.open(os.path.join(repo, "b.txt"), "w") as fh:
        fh.write(u"y\n")
    _ck("one untracked file in that same repo is REFUSED: the scored look's "
        "bytes have to exist in a commit, and development recording the flag "
        "and continuing is what this replaces",
        _raises(lambda: refuse_if_dirty(repo), "have to exist in a commit"))
    _ck("a path no git worktree encloses is refused too -- an unestablished "
        "provenance is not a clean one",
        _raises(lambda: refuse_if_dirty(os.path.join(tmp, "not-a-repo")),
                "REFUSED"))
    _ck("the refusal asks git, rather than hand-rolling a CR/dirty check that "
        "git already knows about through autocrlf",
        "_git_dirty(repo)" in _PROD and "autocrlf" in _PROD)

    # ---- populations ----------------------------------------------------
    # The three registered FAULT gates, entered directly. No sentence from the
    # real census is involved and none is needed: these gates are about
    # COUNTS.
    def _n(i, row=None, sid=None):
        return {"sid_key": sid or ("n%02d#00" % i), "row": row}

    negs = [_n(i) for i in range(37)] + [_n(99, V38_ROW, V38_SID)]
    incen = [x for x in negs if x["row"] is not None]
    _ck("the registered shape passes: 38 non-attribution items, exactly one "
        "at V38",
        check_census_shape(negs, [_n(i, "V%02d" % i) for i in range(30)]
                           + [_n(99, V38_ROW, V38_SID)],
                           [_n(99, V38_ROW, V38_SID)]) is True)
    _ck("37 non-attribution items is a FAULT, not a smaller run: the arms are "
        "registered by count and by identity, and a census that lost a row is "
        "not this experiment",
        _raises(lambda: check_census_shape(negs[:-1], incen, [negs[-1]]),
                "registered 38"))
    _ck("30 census matches instead of 31 is a FAULT -- the row mapping is how "
        "ARM B's seven noted rows are found at all",
        _raises(lambda: check_census_shape(negs, incen[:0] + [_n(i, "V%02d" % i)
                                                              for i in range(30)],
                                           [negs[-1]]), "registered 31"))
    _ck("TWO items matching V38 is a FAULT rather than a choice between them",
        _raises(lambda: check_census_shape(
            negs, [_n(i, "V%02d" % i) for i in range(30)] + [negs[-1]],
            [negs[-1], _n(98, V38_ROW)]), "exactly 1"))
    _ck("and a V38 match whose sid is not the registered one is a FAULT: the "
        "row id alone does not identify the disqualified item",
        _raises(lambda: check_census_shape(
            negs, [_n(i, "V%02d" % i) for i in range(30)] + [negs[-1]],
            [_n(98, V38_ROW, "wrong_sid#00")]), V38_SID))

    # The inventory hash gate, against a file built here. It cannot match the
    # registered f5b91eac61fe4bda -- that would need the real 59 sentences --
    # so what is testable is the REFUSAL and the fact that it recomputes.
    fake = os.path.join(tmp, "items.json")
    payload = {"labels": ["attribution", "locator", "own_voice", "unclear"],
               "orders": [["attribution", "locator", "own_voice", "unclear"]],
               "items": [{"sid_key": "x#00", "stratum": "locator",
                          "hand_label": "locator", "label_basis": "audited",
                          "question_id": "q", "sentence": "a sentence"}]}
    hashable = json.dumps(
        {"labels": payload["labels"], "orders": payload["orders"],
         "items": [[i["sid_key"], i["stratum"], i["hand_label"],
                    i["label_basis"], i["sentence"]]
                   for i in payload["items"]]},
        sort_keys=True, ensure_ascii=False)
    payload["item_list_sha256"] = hashlib.sha256(
        hashable.encode("utf-8")).hexdigest()
    with io.open(fake, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False))
    _ck("an inventory that is not the ladder lock's registered "
        "f5b91eac61fe4bda is REFUSED, naming the registered prefix",
        _raises(lambda: verify_item_list(payload), ITEM_LIST_SHA256_PREFIX))
    payload["item_list_sha256"] = "0" * 64
    _ck("the check RECOMPUTES the hash and does not read the file's own "
        "field: a stored value agreeing with the code that stores it is "
        "agreement by construction, so corrupting the field changes nothing "
        "about which refusal fires",
        _raises(lambda: verify_item_list(payload), ITEM_LIST_SHA256_PREFIX))
    _ck("a directory with no score_census_audit.py is refused",
        _raises(lambda: load_audit(tmp), "does not exist"))
    _ck("a path that is not a directory is refused, naming why the module "
        "lives in the private repo",
        _raises(lambda: load_audit(fake), "private repo"))

    # ---- the comparator --------------------------------------------------
    bl = os.path.join(tmp, "baseline.jsonl")
    with io.open(bl, "w", encoding="utf-8") as fh:
        for sid in ["p%d" % i for i in range(21)]:
            for d in range(8):
                fh.write(json.dumps(
                    {"arm": "null", "order": ["attribution", "locator"],
                     "stratum": "attribution", "sid_key": sid, "draw_index": d,
                     "ladder_normalised": "locator"}) + "\n")
            for d in range(8):
                fh.write(json.dumps(
                    {"arm": "order", "order": ["locator", "attribution"],
                     "stratum": "attribution", "sid_key": sid, "draw_index": d,
                     "ladder_normalised": "attribution"}) + "\n")
    sids = ["p%d" % i for i in range(21)]
    got = load_baseline(bl, sids)
    _ck("the comparator is the NULL arm -- one fixed order redrawn k times, "
        "the same shape as this run -- and the order arm's cells are not in "
        "it", got["arm"] == "null"
        and all(u["ladder_majority"] == "locator"
                for u in got["units"].values()))
    _ck("a 4-way `attribution` majority maps to yes and every other label to "
        "no, as section 6 says",
        all(u["mapped"] == "no" for u in got["units"].values()))
    _ck("a baseline whose attribution units are not this run's positives is "
        "refused: McNemar is PAIRED and unpaired rows cannot enter it",
        _raises(lambda: load_baseline(bl, sids + ["extra"]), "PAIRED"))
    _ck("a missing baseline file is refused rather than skipped",
        _raises(lambda: load_baseline(os.path.join(tmp, "no.jsonl"), sids),
                "nothing on the other side"))
    multi = os.path.join(tmp, "multi.jsonl")
    with io.open(multi, "w", encoding="utf-8") as fh:
        for i, o in enumerate((["a", "b"], ["b", "a"])):
            for sid in sids:
                for d in range(8):
                    fh.write(json.dumps(
                        {"arm": "null", "order": o, "stratum": "attribution",
                         "sid_key": sid, "draw_index": d,
                         "ladder_normalised": "locator"}) + "\n")
    _ck("a 'null' arm spanning several orders is refused -- that is the ORDER "
        "arm, and comparing to it is the unmatched comparison ruling 14 item "
        "2 withdrew",
        _raises(lambda: load_baseline(multi, sids), "distinct orders"))
    short = os.path.join(tmp, "short.jsonl")
    with io.open(short, "w", encoding="utf-8") as fh:
        for sid in sids:
            for d in range(7):
                fh.write(json.dumps(
                    {"arm": "null", "order": ["a"], "stratum": "attribution",
                     "sid_key": sid, "draw_index": d,
                     "ladder_normalised": "locator"}) + "\n")
    _ck("a comparator unit with fewer than 8 draws is refused: a majority of "
        "7 is not the figure the lock's 5/21 power statement was about",
        _raises(lambda: load_baseline(short, sids), "expected 8"))

    # ---- the argument surface -------------------------------------------
    _declared = set(READS_FLAGS)
    _found = set(re.findall(r'_arg\(\s*\n?\s*argv,\s*"(--[a-z-]+)"', _PROD))
    _ck("the flags this runner reads are exactly the %d declared ones -- a "
        "flag added later fails here" % len(_declared),
        _found == _declared and len(_found) == len(READS_FLAGS))
    _ck("there is NO row-selection argument: a population MODULE is named, "
        "and nothing can subset, sample or limit the registered arms inside "
        "it",
        not (_found & {"--rows", "--row", "--limit", "--sample", "--only",
                       "--skip", "--subset", "--positives", "--negatives",
                       "--arm", "--first", "--max-units"}))
    # Asserted over THIS file's source, not over a lambda written in the
    # check. A predicate the check supplies itself tests _num and says
    # nothing about the predicate main() actually passes -- which is how a
    # mutation that unpinned k survived this suite once.
    _ck("k is pinned to 8 in main()'s own predicate, because the registered "
        "thresholds and the comparator's null arm are both k=8",
        re.search(r'"--k",\s*int,\s*lambda n: n == 8', _PROD) is not None)
    _ck("and _num refuses a value its predicate rejects, rather than "
        "clamping it",
        _raises(lambda: _num("4", "--k", int, lambda n: n == 8, "k=8"),
                "out of range"))
    _ck("every flag is required and none has a default",
        _raises(lambda: main(["--endpoint", "http://192.168.1.198:11434"]),
                "is required and has no default"))
    _ck("a forbidden host is refused as an ENDPOINT refusal naming "
        "gpu-servers.md, before any argument about a prompt or a population",
        _raises(lambda: main(["--endpoint", "http://192.168.1.179:11434"]),
                "gpu-servers.md"))
    _ck("and the production corpus host is refused the same way",
        _raises(lambda: main(["--endpoint", "http://192.168.1.52:11434"]),
                "REFUSED"))

    # ---- what the record has to carry -----------------------------------
    for name, frag in (
            ("the V38 exclusion is NAMED in the summary rather than being a "
             "silently absent row", '"v38_excluded"'),
            ("the primary count is by ITEM, per the ruling", '"primary"'),
            ("the sensitivity figures are a separate key that says it carries "
             "no verdict", '"sensitivity_no_verdict"'),
            ("the per-question decomposition is in the record, because a "
             "pooled number that lands while its rows disagree is a hit by "
             "cancellation", '"per_question"'),
            ("the comparator's path AND sha256 are recorded, so the pairing "
             "can be rechecked", '"sha256": hashlib.sha256(raw).hexdigest()'),
            ("P-b3 is recorded as NOT scorable on this population, with the "
             "reason", "not_scorable_here"),
            ("the coin, and the refusal to put the 4-way 23.2% beside this "
             "result", "NOT the comparator")):
        _ck(name, frag in _PROD)
    _run_src = _PROD.split("def run(")[1].split("\ndef ")[0]
    _ck("no sentence text is written into a cell: inside run(), the only use "
        "of the sentence is the argument to client.draw, and the cell dict "
        "has no sentence field. These records are about private text and they "
        "leave the private repo only as sid_keys",
        _run_src.count('u["sentence"]') == 1
        and 'client.draw(u["sentence"]' in _run_src
        and '"sentence":' not in _run_src)
    _ck("and the summary carries no sentence either",
        '"sentence":' not in _PROD.split("def summarise(")[1].split("\ndef ")[0])

    if len(_CHECKS) != EXPECTED_CHECKS:
        raise SystemExit(
            "the suite ran %d checks and claims %d. A check that silently "
            "stopped running is a check that proves nothing, and the count is "
            "the only thing that can see it."
            % (len(_CHECKS), EXPECTED_CHECKS))
    print("binary_scored_run selftest: %d checks OK (no network, no model "
          "call)" % len(_CHECKS))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except EndpointRefused as e:
        sys.stderr.write("REFUSED (endpoint): %s\n" % e)
        sys.exit(2)
    except RunFault as e:
        sys.stderr.write("RUN FAULT: %s\n" % e)
        sys.exit(3)
