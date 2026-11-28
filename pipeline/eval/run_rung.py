"""The rung runner. Ruling 14 item 5, built against LOCK_ladder_ADDENDUM_3.

Lane A1. One rung = 944 cells on 59 items: an ORDER arm (8 draws, one per order)
and a NULL arm (8 draws, all at RUNG_ORDERS[0]). Arms disjoint, matched at 8
draws each, every row carrying a typed `arm` field.

WHAT THIS MODULE DOES, and why each piece is the way it is:

* THE ITEM LIST IS VERIFIED, NOT TRUSTED. `item_list_sha256` used to be a bare
  constant with no file behind it in any repo. The list is now loaded from a path
  and its sha RECOMPUTED by the recipe the builder stated; a mismatch refuses the
  run. A constant that nobody can re-derive records nothing.

* THE PARSE RULE IS THE LOCK'S, NOT THE CLIENT'S. `rubric_chat.parse_label` is a
  looser extractor (it will pull an enum word out of prose). Addendum 2 §3 fixed a
  STRICTER rule before rung 1 could spend a cell: strip, lower, drop trailing
  punctuation, then EXACT match or `unparsed`. The runner scores on that rule and
  records the client's own outcome beside it, with the disagreement COUNTED -- if
  the runner inherited the looser label, the rule in the lock would be decoration.

* THE ARMS ARE INTERLEAVED PER ITEM. All 16 of an item's draws are adjacent in
  time. Running the order arm to completion and then the null arm would make TIME
  the difference between the arms, and the one thing that may differ between them
  is whether the order varied.

* RESULTS ARE WRITTEN AT THE END, ON PURPOSE. A 429 or a burst of dead calls is a
  RUN-level fault: the run aborts and writes no results, because a spliced run is
  not a run. The client's append-only trace is a trace, not a result, and it stays.

* THE HEAD IS CHECKED. A faulted first reply makes every later cell unmeasured
  rather than fine, so cell 0 must come back http 200 with a `done_reason`.

* EVICTION IS A WITNESS, NOT AN INFERENCE. `load_duration` is read off each
  response. Any cell after the first that paid for a load was served a model that
  had been evicted mid-rung.

WHAT THIS MODULE DOES NOT DO:

* It does not retry. One call per cell; a 5xx under the client's consecutive-
  failure threshold lands as an item row and stays in the denominator.
* It does not tune the parse rule, the strata, or k. Those are locked.
* It does not decide the eviction threshold from the data it collects. The
  threshold below is POLICY with a stated basis; the full `load_duration`
  distribution is reported so the midpoint-between-modes rule can be applied to
  rung 1's own numbers afterwards, by someone looking at two populated modes.
* It does not audit the 31 unaudited labels, so every agreement table it prints
  carries the provisional line.
* It does not watch residency between cells by polling. `load_duration` sees an
  eviction that was PAID FOR by a later cell; it cannot see one reloaded quickly
  enough to look trivial.
"""
import hashlib
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from systemone_client import (RunFault, _check_endpoint, _git_dirty, _git_head,
                              code_repo_root, eval_out_root)
from rubric_chat import (ChatClassifier, CANARY_SENTENCE, canary_thinking_off,
                         LABELS)
from rung_header import (NULL_ARM_ORDER_INDEX, RUNG_ORDERS, build_rung_header,
                         compare_tags, enforce_rung_gate, enforce_tags_invariant,
                         load_tags_baseline, precheck_free_disk, ps_snapshot,
                         precheck_device_witness, check_rate_floor,
                         tags_snapshot, ASOF_UNKNOWN,
                         write_header)

_ENDPOINT_URL = "http://192.168.1.198:11434"   # B4 (LXC 116 on landinator, Vulkan)
# B4, not B3: the card was bound to vfio-pci on the Proxmox host from
# 2026-11-14 23:00:06 CST to 2026-11-22 ~12:00 CST and Ollama ran on
# llvmpipe. Rung 1 of 2026-11-15 is inside that window. See gpu-servers.md.


def guarded_endpoint():
    """The only name this script has for its endpoint. Guarded on every read.

    `_check_endpoint` ran only inside ChatClassifier's constructor
    (rubric_chat.py), and in this script that construction is line ~876 while
    the first `ps_snapshot` is ~851 and `tags_snapshot` ~859 -- so a refused
    host had already received TWO requests by the time the guard spoke. The
    guard was real; it was in the wrong place. A gate belongs at the earliest
    point its inputs exist, and the only input this one needs is the URL.

    So the guard runs on every READ of the URL rather than once at a call site
    a later edit can get in front of, and the constant is private: a call site
    written as `ps_snapshot(ENDPOINT)` is a NameError at import, not a silent
    bypass. This is the same guard OBJECT as systemone_client's, not a copy of
    its rules -- the born-test asserts that identity, because a second copy of
    FORBIDDEN_HOSTS is a second thing to forget to update. Its two statements
    are the same two as rung1_canary's twin (the docstrings differ), which is
    one copy too many; the collapse into a shared module is A2's, requested
    2026-11-27. The born-test asserts the two bodies stay equal so they cannot
    drift apart while waiting.
    """
    _check_endpoint(_ENDPOINT_URL)
    return _ENDPOINT_URL
TEMPERATURE = 0.0
NUM_CTX = 4096
NUM_PREDICT = 64
SEED = 7

# The rung registry. LOCK_ladder_20261114.md:188-191 names each rung model and
# thinking state; this is that table. The runner RESOLVES the pair from a rung
# id rather than accepting a --model string beside a --rung label: two free
# inputs that can disagree is how a run_id ends up naming one model while the
# request names another, and the id is what every artifact is filed under.
#
# Before 2026-11-16 the model and the rung were module CONSTANTS. Running rung 2
# meant editing them, which makes the tree dirty at run time and every rung after
# the first provisional by Chris own rule -- the edit that enables the run is the
# edit that invalidates it.
RUNGS = {
    "rung1": {"model": "gemma4:e4b", "think": False},
    "rung2": {"model": "gemma4:31b", "think": False},
    "rung3": {"model": "qwen3.8:27b", "think": False},
}

# Rung 4, the CEILING (gemma4:31b with thinking ON), is deliberately ABSENT.
# Chris ruling of 2026-11-16 item 3 defers it until rungs 2 and 3 report, and a
# registry entry is a licence to spend 472 cells. Naming it refuses by the same
# path an unknown id refuses, so the deferral is executable rather than a note.


def rung_slug(rung_id, model, think):
    """The run_id rung component, DERIVED from the pair it names.

    A hand-written label can read thinkoff over a thinking run. This cannot:
    the thinking state in the slug is the one that is sent.
    """
    return "%s-%s-think%s" % (rung_id, model.replace(":", "-").replace(".", "-"),
                              "on" if think else "off")


def resolve_rung(rung_id):
    """Rung id -> {model, think, slug}. An unlisted id is refused, not run."""
    spec = RUNGS.get(rung_id)
    if spec is None:
        raise RunFault(
            "%r is not a rung this runner will run. The lock names %s. Rung 4, "
            "the thinking-ON ceiling, is deferred by the ruling of 2026-11-16 "
            "item 3 and is absent on purpose: a registry entry is a licence to "
            "spend 472 cells." % (rung_id, ", ".join(sorted(RUNGS))))
    return {"model": spec["model"], "think": spec["think"],
            "slug": rung_slug(rung_id, spec["model"], spec["think"])}

# The full digest, not the 16-char prefix. The prefix is what the header and the
# lock quote; the verification compares the whole thing, because a prefix match is
# a weaker claim than the one this check is making.
ITEM_LIST_SHA256_FULL = (
    "f5b91eac61fe4bdad46d3eec2e25cc7037f492b27b71776f5639686f002a47fc")
ITEM_LIST_SHA256 = ITEM_LIST_SHA256_FULL[:16]
ITEM_COUNT = 59
STRATA_EXPECTED = {"attribution": 21, "locator": 21, "own_voice": 17}

# Ruling 14 item 2 (Chris, 2026-11-15): matched arms. Written out rather than
# defaulted, because an implicit number is how the unmatched 531-cell plan
# survived three documents.
NULL_DRAWS = len(RUNG_ORDERS)
CELLS_EXPECTED = len(RUNG_ORDERS) * ITEM_COUNT + NULL_DRAWS * ITEM_COUNT   # 944

# Addendum 2 §6: every rung also reports stability on orders 0-3 alone, so the
# ceiling rung (k=4) compares on exactly that square. The null is cut to the same
# 4 draws for that figure -- a 4-order count against an 8-draw null would be the
# unmatched comparison ruling 14 item 2 withdrew, in the other direction.
CEILING_K = 4

# POLICY, not a measurement. Nothing has been measured for it: no rung has run, so
# there is no distribution of load_duration on this host to take a midpoint
# between. 1 s is two orders of magnitude above the sub-10 ms figure a resident
# model reports and an order of magnitude below a cold load of this model, so it
# separates the two things it needs to separate without pretending to be derived.
# Cells in between are their own reported band -- an ambiguous cell is not a clean
# one, and silently binning it either way would be the answer, not the evidence.
LOAD_DURATION_EVICTION_NS = 1000 * 1000 * 1000
LOAD_DURATION_TRIVIAL_NS = 50 * 1000 * 1000

# How often progress goes to stdout. 944 cells of per-cell chatter is a log nobody
# reads; the per-cell record is in the JSONL.
PROGRESS_EVERY = 50

LADDER_LABELS = tuple(LABELS)
UNPARSED = "unparsed"
_TRAILING = " \t\r\n.,;:!?\"')]}*"

ARG_HELP = {
    "--rung": "Which rung to run: one of the ids in RUNGS, which resolves the "
              "model and the thinking state from the lock table. There is no "
              "--model flag on purpose -- a label and a model as separate "
              "inputs can disagree, and the label is what the artifacts are "
              "filed under.",
    "--items": "Path to ladder_items.json. The list is VERIFIED against "
               "ITEM_LIST_SHA256_FULL, not trusted -- the 59-item list behind "
               "the config hash lived only in a session temp directory until "
               "2026-11-15.",
    "--free-disk-gb": "gpu-servers.md: the Ollama API exposes no disk field, so "
                      "this figure comes from the operator or not at all. Under "
                      "10 GB free and the rung is refused.",
    "--free-disk-basis": "Who measured it and when, in words.",
    "--free-disk-asof": "The ISO instant the figure was read, WITH a UTC offset. "
                        "Ruling 14 item 4: a figure over the freshness limit is "
                        "refused and a naive timestamp is refused, not assumed. "
                        "In tags-invariant mode, the literal sentinel "
                        "'" + ASOF_UNKNOWN + "'.",
    "--free-disk-validity": "asof | tags-invariant | unattended-72h. Ruling of "
                            "2026-11-15 item 5: a figure with no read-instant is "
                            "valid provided /api/tags shows the same model list at "
                            "rung start. Ruling of 2026-11-25, unattended block "
                            "item 1: a figure that DOES carry an instant stays "
                            "valid 72 h provided /api/tags is unchanged at each "
                            "start, free disk was above 50 GB, and the rate floor "
                            "is active. The three modes are three different claims "
                            "about one number; the basis is stated, never inferred, "
                            "and a known instant may not be parked in "
                            "tags-invariant to dodge the 30-minute gate.",
    "--tags-baseline": "Path to the recorded /api/tags baseline this rung's disk "
                       "figure belongs to. REQUIRED IN EVERY MODE: a pull since "
                       "an asof figure was read would falsify that figure too, and "
                       "under unattended-72h an unchanged library is one of the "
                       "three conditions the 72 hours rest on.",
    "--device-witness": "Chris 2026-11-22 item 3: the vulkaninfo line, pasted. "
                        "The HTTP API exposes no device field, so the device "
                        "comes from the operator or not at all. B3 served eight "
                        "days on llvmpipe at 1.21 tok/s with /api/ps reporting "
                        "100%% on GPU, so no on-the-wire check can replace it.",
    "--device-basis": "Who read the probe, and on what host, in words.",
    "--device-asof": "The ISO instant the probe was read, WITH a UTC offset. "
                     "Limit is tighter than free disk: the vzdump of VM 206 "
                     "claims the card every Saturday 23:00 CST, so a witness "
                     "from earlier in the day proves nothing about now.",
    "--min-prompt-rate": "Chris 2026-11-22 item 3: the per-request prompt-eval "
                         "floor in tok/s. Below it the rung ABORTS. Registered "
                         "in the lock, never defaulted here. Measured modes: "
                         "llvmpipe 1.21-1.25, GPU 269.5-547.9; the geometric "
                         "midpoint is 18.1 tok/s.",
}


def arg(name, argv=None):
    """A required CLI argument. No defaults, no inference, no environment."""
    argv = sys.argv if argv is None else argv
    flag = "--" + name.replace("_", "-")
    if flag not in argv:
        raise RunFault("%s is required and has no default. %s"
                       % (flag, ARG_HELP.get(flag, "")))
    i = argv.index(flag)
    if i + 1 >= len(argv):
        raise RunFault("%s given with no value" % flag)
    return argv[i + 1]


# --------------------------------------------------------------------------- items

def item_list_sha(payload):
    """Recompute the item-list digest by the recipe build_ladder_items.py states.

    Kept here as code rather than quoted in a comment so the verification below is
    an independent recomputation of the same rule, not a stored number compared
    with itself.
    """
    hashable = json.dumps(
        {"labels": list(payload["labels"]),
         "orders": payload["orders"],
         "items": [[i["sid_key"], i["stratum"], i["hand_label"],
                    i["label_basis"], i["sentence"]] for i in payload["items"]]},
        sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(hashable.encode("utf-8")).hexdigest()


def load_items(path):
    """Load and VERIFY the item list. Refuses on any mismatch, loudly."""
    if not os.path.isfile(path):
        raise RunFault(
            "no item list at %r. It is a required path, not a default: the list "
            "behind item_list_sha256 is the rung's load-bearing input." % (path,))
    with io.open(path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    for key in ("labels", "orders", "items"):
        if key not in payload:
            raise RunFault("item list has no %r key: keys=%r"
                           % (key, sorted(payload.keys())))
    got = item_list_sha(payload)
    if got != ITEM_LIST_SHA256_FULL:
        raise RunFault(
            "item list sha256 is %s, expected %s. The list this rung would score "
            "is NOT the list the lock, the canary header and every config hash "
            "name. Rerun nothing and reconcile the file." % (got, ITEM_LIST_SHA256_FULL))
    items = payload["items"]
    if len(items) != ITEM_COUNT:
        raise RunFault("item list has %d items, expected %d" % (len(items), ITEM_COUNT))
    if len(set(i["sid_key"] for i in items)) != ITEM_COUNT:
        raise RunFault("item list has duplicate sid_keys")
    strata = {}
    for i in items:
        strata[i["stratum"]] = strata.get(i["stratum"], 0) + 1
    if strata != STRATA_EXPECTED:
        raise RunFault("strata are %r, locked at %r" % (strata, STRATA_EXPECTED))
    orders = [list(o) for o in payload["orders"]]
    if orders != [list(o) for o in RUNG_ORDERS]:
        raise RunFault(
            "the item list's orders are not RUNG_ORDERS. The sha covers the orders, "
            "so this cannot happen without the sha moving -- which means one of the "
            "two was edited and the other was not.")
    if tuple(payload["labels"]) != LADDER_LABELS:
        raise RunFault("labels are %r, locked at %r"
                       % (payload["labels"], list(LADDER_LABELS)))
    return items


# ---------------------------------------------------------------------- parse rule

def ladder_label(raw):
    """Addendum 2 §3, exactly: strip, lower, drop trailing punctuation, then an
    EXACT match against one of the four label strings, or `unparsed`.

    Returns (label_or_UNPARSED, normalised_text). Nothing else is normalised:
    "attribution." parses, "Attribution (zone 3)" does not, "the label is
    attribution" does not. `unclear` is a REAL label and `unparsed` is the harness
    unable to read what was said -- different facts, never one bucket.
    """
    if raw is None:
        return UNPARSED, ""
    if not isinstance(raw, str):
        return UNPARSED, repr(raw)
    s = raw.strip().lower().rstrip(_TRAILING)
    return (s if s in LADDER_LABELS else UNPARSED), s


# ----------------------------------------------------------------------- cell plan

def cell_plan(items, orders, null_draws, null_order_index=NULL_ARM_ORDER_INDEX):
    """The 944 cells, in execution order, each one typed.

    Per item: the 8 order cells, then the 8 null cells. Interleaved per item so
    that the two arms are adjacent in TIME -- the arms must differ in whether the
    order varied and in nothing else, and a drifting server over a multi-hour rung
    would otherwise make lateness the difference.
    """
    k = len(orders)
    if null_draws != k:
        raise RunFault(
            "null_draws=%d against k=%d. Ruling 14 item 2 approved MATCHED arms; "
            "'not all draws agree' is monotone in the number of draws, so an "
            "unmatched null is a smaller sample of the same thing and not a floor."
            % (null_draws, k))
    plan = []
    for item in items:
        for oi in range(k):
            plan.append({"arm": "order", "sid_key": item["sid_key"],
                         "order_index": oi, "draw_index": oi})
        for d in range(null_draws):
            plan.append({"arm": "null", "sid_key": item["sid_key"],
                         "order_index": null_order_index, "draw_index": d})
    for seq, cell in enumerate(plan):
        cell["cell_seq"] = seq
    return plan


# ------------------------------------------------------------------- the cell loop

# ---- every client field must be ROUTED, or dropped on purpose ---------
# run_cells copies fields out of the client's row by hand. The two fields the
# rate gate added in 8c5b00e went into rubric_chat.ROW_KEYS and never reached
# this file: the gate compared a live value on all 2832 cells of rungs 1-3 and
# persisted none of the readings, and the defect was invisible because the
# RETURN value carried them and rubric_chat's suite asserts the return value.
# A measurement not persisted is a comment.
#
# So every ROW_KEYS entry is declared here with the name it is persisted under,
# or None to drop it deliberately. A new client field that nobody has routed is
# a decision nobody made, and it fails loud before the run spends anything.
CLIENT_FIELD_DESTINATION = {
    # The client's looser reading, recorded BESIDE the lock's rule and never
    # instead of it -- hence the rename rather than a straight copy.
    "outcome": "client_outcome",
    "label": "client_label",
    "raw": "raw",
    "http": "http",
    "elapsed_s": "elapsed_s",
    "t_start_iso": "t_start_iso",
    "order": None,              # taken from the PLAN, not from the reply: the
                                # order a cell was planned at is the fact, and a
                                # reply echoing it back is not independent.
    "rubric_sha256": "rubric_sha256",
    "draw_index": None,         # likewise from the plan.
    "eval_count": "eval_count",
    "prompt_eval_count": "prompt_eval_count",
    "done_reason": "done_reason",
    "load_duration": "load_duration",
    "prompt_eval_duration": "prompt_eval_duration",
    "eval_duration": "eval_duration",
    "total_duration": "total_duration",
    "thinking_chars": "thinking_chars",
    "note": None,               # subsumed by raw.
    "thinking": None,           # thinking_chars is the recorded fact and the
                                # rung aborts on any of it; the text is not kept.
    "fault": "fault",
    # The gate's own reading, per cell, passing or not. Absent from rungs 1-3.
    # Found UNROUTED by this gate on its very first run, 2026-11-22: retries was
    # in ROW_KEYS and in no persisted row of rungs 1-3 either. It is 0 by
    # construction today -- the client has no retry loop and RETRIES_BASIS says
    # so -- which is precisely why it has to be written down. A column that is
    # always 0 because nothing retried is a different artifact from a column
    # that is absent because nobody looked, and only one of the two can be
    # checked afterwards. Count every retry.
    "retries": "retries",
    "prompt_rate_tok_s": "prompt_rate_tok_s",
    "prompt_rate_basis": "prompt_rate_basis",
}


def check_client_fields_routed():
    """Refuse before the run if any client field is unrouted. Returns the map.

    Both directions, because each is a different silent failure: an unrouted
    ROW_KEYS entry is a field that vanishes, and a destination for a field the
    client no longer produces is a column of Nones that reads as measured-and-
    empty.
    """
    unrouted = [k for k in ChatClassifier.ROW_KEYS
                if k not in CLIENT_FIELD_DESTINATION]
    if unrouted:
        raise RunFault(
            "client row field(s) %r are in rubric_chat.ROW_KEYS and are not "
            "routed in CLIENT_FIELD_DESTINATION. Declare the name each is "
            "persisted under, or None to drop it on purpose. This is the defect "
            "that cost rungs 1-3 their per-cell rate readings: the field existed "
            "on the returned row, the suite asserted the returned row, and the "
            "file got nothing." % (unrouted,))
    stale = [k for k in CLIENT_FIELD_DESTINATION
             if k not in ChatClassifier.ROW_KEYS]
    if stale:
        raise RunFault(
            "CLIENT_FIELD_DESTINATION routes %r, which the client no longer "
            "produces. A destination for a field nobody sends is a column of "
            "Nones that reads as measured and empty." % (stale,))
    return CLIENT_FIELD_DESTINATION


def run_cells(client, items, plan, orders, on_progress=None):
    """Execute the plan. Returns rows; raises RunFault on a RUN-level fault.

    The client raises on a 429 and on a burst of consecutive dead calls, and this
    function adds the head check: a faulted FIRST reply makes every later cell
    unmeasured rather than fine, so it aborts instead of scoring 943 cells against
    a load that never came up.
    """
    by_sid = dict((i["sid_key"], i) for i in items)
    rows = []
    for cell in plan:
        item = by_sid[cell["sid_key"]]
        order = tuple(orders[cell["order_index"]])
        r = client.draw(item["sentence"], order=order,
                        draw_index=cell["draw_index"])
        label, norm = ladder_label(r.get("raw"))
        row = dict(cell)
        row.update({
            # The typed arm field, beside order_index and never instead of it.
            # Nine of this item's rows sit at order 0; which arm a row belongs to
            # is a field, not a position in the file.
            "stratum": item["stratum"],
            "hand_label": item["hand_label"],
            "label_basis": item["label_basis"],
            "order": list(order),
            # The lock's rule...
            "ladder_label": label,
            "ladder_normalised": norm,
            # ...and the client's looser one, recorded beside it so the two can be
            # compared instead of one silently standing in for the other.
            "client_outcome": r.get("outcome"),
            "client_label": r.get("label"),
            "http": r.get("http"),
            "elapsed_s": r.get("elapsed_s"),
            "t_start_iso": r.get("t_start_iso"),
            "eval_count": r.get("eval_count"),
            "prompt_eval_count": r.get("prompt_eval_count"),
            "done_reason": r.get("done_reason"),
            "load_duration": r.get("load_duration"),
            # The term that decides feasibility: this rung sends 361
            # prompt tokens and takes 2-4 back, so a cell costs what the
            # model spends READING. Rung 1 did not persist it.
            "prompt_eval_duration": r.get("prompt_eval_duration"),
            "eval_duration": r.get("eval_duration"),
            "total_duration": r.get("total_duration"),
            "thinking_chars": r.get("thinking_chars"),
            "rubric_sha256": r.get("rubric_sha256"),
            "fault": r.get("fault"),
            "raw": r.get("raw"),
            # The rate gate's own reading, per cell, passing or not.
            # Absent from every row of rungs 1-3: the gate compared it live
            # and the file kept no trace, so the readings had to be derived
            # back out of prompt_eval_count/prompt_eval_duration after the
            # fact. None with a reason in prompt_rate_basis means the cell
            # could not speak to the rate -- a cache hit, not a pass.
            "prompt_rate_tok_s": r.get("prompt_rate_tok_s"),
            "prompt_rate_basis": r.get("prompt_rate_basis"),
            # 0 by construction, and recorded anyway: see the note on retries
            # in CLIENT_FIELD_DESTINATION.
            "retries": r.get("retries"),
        })
        if cell["cell_seq"] == 0:
            # The declaration can be right while the copy is missing, which
            # is exactly how rungs 1-3 lost their rate readings. Checked on
            # the first row actually built, against the declared map.
            dropped = [dst for dst in CLIENT_FIELD_DESTINATION.values()
                       if dst is not None and dst not in row]
            if dropped:
                raise RunFault(
                    "the cell row is MISSING %r, which CLIENT_FIELD_DESTINATION "
                    "says is persisted. The declaration and the copy have drifted "
                    "apart; the run aborts before writing 944 rows with a hole "
                    "in them." % (dropped,))
            if row["http"] != 200 or row["done_reason"] is None:
                raise RunFault(
                    "the FIRST cell faulted (http=%r done_reason=%r outcome=%r). A "
                    "faulted head makes every later cell unmeasured, not fine: the "
                    "run aborts and writes no results. Rerun from the top."
                    % (row["http"], row["done_reason"], row["client_outcome"]))
        if row["thinking_chars"]:
            raise RunFault(
                "cell %d came back with %d characters of thinking on a rung whose "
                "canary passed. The thinking-off arm is not thinking-off, and the "
                "rung is invalid from this cell onward."
                % (cell["cell_seq"], row["thinking_chars"]))
        rows.append(row)
        if on_progress and (len(rows) % PROGRESS_EVERY == 0):
            on_progress(len(rows), len(plan), row)
    if len(rows) != len(plan):
        raise RunFault("ran %d of %d planned cells" % (len(rows), len(plan)))
    return rows


# -------------------------------------------------------------------- the scoring

def _median(xs):
    s = sorted(x for x in xs if x is not None)
    if not s:
        return None
    m = len(s) // 2
    return s[m] if len(s) % 2 else round((s[m - 1] + s[m]) / 2.0, 3)


def _pct(xs, p):
    s = sorted(x for x in xs if x is not None)
    if not s:
        return None
    i = int(round((p / 100.0) * (len(s) - 1)))
    return s[i]


def _unstable(labels):
    """`not all draws agree`, the one statistic both arms are scored on.

    An `unparsed` draw beside a parsed one IS a disagreement: the question is
    whether the eight draws agree, and a draw the harness could not read is not
    the same answer as one it could. Stated here because treating `unparsed` as
    missing would quietly shrink the comparison on exactly the rows that are
    hardest.
    """
    return len(set(labels)) > 1


def stability(rows, arm, k=None, items=None):
    """Per-item stability for one arm, optionally cut to the first k draws."""
    per_item = {}
    for r in rows:
        if r["arm"] != arm:
            continue
        if k is not None and r["draw_index"] >= k:
            continue
        per_item.setdefault(r["sid_key"], []).append(
            (r["draw_index"], r["ladder_label"]))
    out = {}
    for sid, pairs in per_item.items():
        labels = [l for _, l in sorted(pairs)]
        out[sid] = {"draws": len(labels), "labels": labels,
                    "unstable": _unstable(labels)}
    if items is not None:
        missing = [i["sid_key"] for i in items if i["sid_key"] not in out]
        if missing:
            raise RunFault("arm %r is missing %d items: %r"
                           % (arm, len(missing), missing[:5]))
    return out


def readability(order_unstable, null_unstable):
    """Addendum 3 §3: P1 and the readability rule, on matched arms."""
    unreadable = (null_unstable > 0) and (null_unstable >= order_unstable)
    if null_unstable == 0 and order_unstable == 0:
        verdict = "readable -- stable 59/59"
        p1 = "unscored (null is zero; 0 > 0 would read as a falsification by the "
        p1 += "best possible outcome)"
    elif null_unstable == 0:
        verdict = "readable -- the order effect has no noise floor under it"
        p1 = "unscored (null is zero)"
    elif unreadable:
        verdict = "UNREADABLE -- the rung is unscored for correctness"
        p1 = "falsified (order <= null)"
    else:
        verdict = "readable -- the order effect exceeds the floor"
        p1 = "confirmed on this rung (order > null)"
    return {"order_unstable": order_unstable, "null_unstable": null_unstable,
            "unreadable": unreadable, "verdict": verdict, "p1": p1,
            "caution": ("a matched null makes P1 FAIR, not STRONG: at n=59, one "
                        "rung and no test beside it, a confirmed P1 is a single "
                        "draw of a comparison this project has watched reverse "
                        "between two replicates of itself. The sign has to repeat "
                        "across rungs before it is read as a result.")}


def paired_discordance(order_stab, null_stab):
    """Items where the two arms disagree about whether the item was stable.

    Both directions, separately. A pooled delta on this project has already hidden
    per-question flips that cancelled, so the two directions are never summed into
    one number.
    """
    only_order, only_null, both, neither = [], [], [], []
    for sid in sorted(order_stab):
        o = order_stab[sid]["unstable"]
        n = null_stab[sid]["unstable"]
        if o and n:
            both.append(sid)
        elif o:
            only_order.append(sid)
        elif n:
            only_null.append(sid)
        else:
            neither.append(sid)
    return {"unstable_order_only": len(only_order),
            "unstable_null_only": len(only_null),
            "unstable_both": len(both), "unstable_neither": len(neither),
            "discordant": len(only_order) + len(only_null),
            "sids_order_only": only_order, "sids_null_only": only_null}


def agreement(rows, arm, stab):
    """Per-class agreement. Order-unstable items are a CLASS, never a drop.

    Two tables, because they answer different questions: cell-level agreement over
    every draw in the arm, and item-level agreement where an order-unstable item is
    scored as `order_unstable` and STAYS IN ITS DENOMINATOR. A denominator that
    shrinks when the classifier gets worse would make instability look like
    accuracy.
    """
    cells = {}
    items = {}
    for r in rows:
        if r["arm"] != arm:
            continue
        c = cells.setdefault(r["stratum"], {"n": 0, "correct": 0,
                                            "unclear": 0, "unparsed": 0})
        c["n"] += 1
        if r["ladder_label"] == UNPARSED:
            c["unparsed"] += 1
        elif r["ladder_label"] == "unclear":
            c["unclear"] += 1
        if r["ladder_label"] == r["hand_label"]:
            c["correct"] += 1
    seen = {}
    for r in rows:
        if r["arm"] != arm or r["sid_key"] in seen:
            continue
        seen[r["sid_key"]] = True
        it = items.setdefault(r["stratum"], {"n": 0, "correct": 0,
                                             "order_unstable": 0, "unclear": 0,
                                             "unparsed": 0})
        it["n"] += 1
        st = stab[r["sid_key"]]
        if st["unstable"]:
            it["order_unstable"] += 1
            continue
        only = st["labels"][0]
        if only == UNPARSED:
            it["unparsed"] += 1
        elif only == "unclear":
            it["unclear"] += 1
        if only == r["hand_label"]:
            it["correct"] += 1
    return {"cell_level": cells, "item_level": items,
            "status": ("PROVISIONAL: 31 of 59 hand labels are unaudited (14 "
                       "locator, 17 own_voice). Locator and own_voice agreement "
                       "is provisional on every table until the recall census is "
                       "audited. Order-stability needs no ground truth and is not "
                       "affected.")}


def evictions(rows):
    """Ruling 14 item 4 (Chris): a non-trivial load_duration on any cell AFTER the
    first means the model was evicted mid-rung. Flagged, counted, and the band in
    between is reported rather than binned."""
    flagged, ambiguous, absent = [], [], 0
    for r in rows:
        ld = r.get("load_duration")
        if ld is None:
            absent += 1
            continue
        if r["cell_seq"] == 0:
            continue
        if ld >= LOAD_DURATION_EVICTION_NS:
            flagged.append({"cell_seq": r["cell_seq"], "sid_key": r["sid_key"],
                            "arm": r["arm"], "load_duration": ld,
                            "t_start_iso": r["t_start_iso"]})
        elif ld > LOAD_DURATION_TRIVIAL_NS:
            ambiguous.append({"cell_seq": r["cell_seq"], "load_duration": ld})
    lds = [r.get("load_duration") for r in rows if r["cell_seq"] > 0]
    return {"evicted_cells": len(flagged), "evicted": flagged,
            "ambiguous_band_cells": len(ambiguous), "ambiguous": ambiguous[:20],
            "load_duration_absent_cells": absent,
            "first_cell_load_duration": rows[0].get("load_duration") if rows else None,
            "threshold_ns": LOAD_DURATION_EVICTION_NS,
            "trivial_ns": LOAD_DURATION_TRIVIAL_NS,
            "threshold_basis": ("POLICY, not measured: no rung had run, so there "
                                "was no distribution to take a midpoint between. "
                                "The percentiles below are rung 1's own numbers "
                                "and are what a derived threshold must come from."),
            "load_duration_median_ns": _median(lds),
            "load_duration_p90_ns": _pct(lds, 90),
            "load_duration_max_ns": max([x for x in lds if x is not None] or [None])
            if any(x is not None for x in lds) else None,
            "note": ("a run that overlapped another lane's large load is DISCARDED, "
                     "not scored -- gpu-servers.md. This detects it after the fact; "
                     "it cannot prevent it, and it cannot see an eviction reloaded "
                     "fast enough to look trivial.")}


def summarise(rows, items):
    order_stab = stability(rows, "order", items=items)
    null_stab = stability(rows, "null", items=items)
    order_unstable = sum(1 for v in order_stab.values() if v["unstable"])
    null_unstable = sum(1 for v in null_stab.values() if v["unstable"])
    ceil_order = stability(rows, "order", k=CEILING_K, items=items)
    ceil_null = stability(rows, "null", k=CEILING_K, items=items)

    outcomes = {}
    for r in rows:
        outcomes[r["client_outcome"]] = outcomes.get(r["client_outcome"], 0) + 1
    rule_disagree = [r["cell_seq"] for r in rows
                     if (r["ladder_label"] == UNPARSED) != (r["client_label"] is None)]
    lat = [r["elapsed_s"] for r in rows]
    return {
        "cells": len(rows),
        "cells_expected": CELLS_EXPECTED,
        "arms": {"order": sum(1 for r in rows if r["arm"] == "order"),
                 "null": sum(1 for r in rows if r["arm"] == "null")},
        "stability_k8": readability(order_unstable, null_unstable),
        "stability_k4": readability(
            sum(1 for v in ceil_order.values() if v["unstable"]),
            sum(1 for v in ceil_null.values() if v["unstable"])),
        "k4_note": ("addendum 2 §6: the orders-0-3 figure is the only one "
                    "comparable to the ceiling rung, and its null is cut to the "
                    "same 4 draws -- a 4-order count against an 8-draw null would "
                    "be the unmatched comparison ruling 14 item 2 withdrew."),
        "paired": paired_discordance(order_stab, null_stab),
        "parse": {
            "unparsed_cells": sum(1 for r in rows if r["ladder_label"] == UNPARSED),
            "unclear_cells": sum(1 for r in rows if r["ladder_label"] == "unclear"),
            "empty_cells": sum(1 for r in rows if r["client_outcome"] == "empty"),
            "http_error_cells": sum(1 for r in rows if r["http"] != 200),
            "client_outcomes": outcomes,
            "lock_rule_vs_client_rule_disagreements": len(rule_disagree),
            "disagreement_cells": rule_disagree[:20],
            "note": ("unparsed is IN the denominator -- not an error, not a retry, "
                     "not dropped. `unclear` is one of the four labels and is its "
                     "own column: the model declining to decide and the harness "
                     "unable to read it are different facts."),
        },
        "latency": {"median_s": _median(lat), "p90_s": _pct(lat, 90),
                    "max_s": max([x for x in lat if x is not None] or [0]),
                    "total_s": round(sum(x for x in lat if x is not None), 1)},
        "residency": evictions(rows),
        "agreement_order_arm": agreement(rows, "order", order_stab),
        "agreement_null_arm": agreement(rows, "null", null_stab),
    }


# ------------------------------------------------------------------------- the run

def main():
    # First, because it is the cheapest gate in the function: an unlisted rung
    # id is refused before a file is opened or a socket is created.
    rung_id = arg("rung")
    spec = resolve_rung(rung_id)
    print("rung: %s -> model %s, think %r"
          % (rung_id, spec["model"], spec["think"]))

    items_path = arg("items")
    free_disk_gb = float(arg("free_disk_gb"))
    free_disk_basis = arg("free_disk_basis")
    free_disk_asof = arg("free_disk_asof")
    free_disk_validity = arg("free_disk_validity")
    tags_baseline_path = arg("tags_baseline")
    device_witness = arg("device_witness")
    device_basis = arg("device_basis")
    device_asof = arg("device_asof")
    min_prompt_rate = check_rate_floor(arg("min_prompt_rate"))

    # Chris 2026-11-22 item 3, and FIRST of the gates for the same reason the
    # free-disk one moved here: its inputs exist as soon as the command line
    # is parsed, and it is the only gate that can see a software rasterizer.
    # /api/ps reported size_vram == size and "100.0% on GPU" through eight
    # days of llvmpipe, so a run that reaches the network before checking the
    # device has already spent another lane's resident model to learn nothing.
    # The SAME validity the free-disk figure stands on: both figures came out
    # of one operator command line, and judging them under different rules is
    # how one record ends up holding two claims about one read.
    dev = precheck_device_witness(device_witness, device_basis, device_asof,
                                  validity=free_disk_validity)
    print("device: %s -- %s (%d device(s) enumerated%s, %.0f s old, basis: %s)"
          % (dev["device_type"], dev["device_name"], dev["device_count"],
             (", also " + ", ".join(dev["device_rasterizers"])
              if dev["device_rasterizers"] else ""),
             dev["device_age_s"], dev["device_basis"]))
    print("rate floor: %.2f tok/s per request; below it the rung aborts"
          % min_prompt_rate)

    # The baseline is a FILE READ, so it is gated here with the rest of the
    # pre-network checks: a missing or empty baseline is found before B3 is
    # touched, not after the canary has spent a model call.
    baseline = load_tags_baseline(tags_baseline_path)
    print("tags baseline: %d models from %s (recorded %s)"
          % (baseline["model_count"], tags_baseline_path, baseline["recorded"]))

    # The free-disk refusals fire HERE, before ps_snapshot and before the
    # canary. A gate belongs at the earliest point its inputs exist, and these
    # three exist now: refused any later and a stale figure would already have
    # cost another lane its resident model and this rung a model call.
    pre = precheck_free_disk(free_disk_gb, free_disk_basis, free_disk_asof,
                             validity=free_disk_validity)
    age = pre["free_disk_age_s"]
    print("free disk: %.1f GB, %s (basis: %s)"
          % (pre["free_disk_gb"],
             ("%.0f s old" % age) if age is not None
             else "no read-instant; valid on the tags invariant",
             free_disk_basis))

    repo = code_repo_root(__file__)
    dirty = _git_dirty(repo)
    if dirty != "clean":
        raise RunFault(
            "the tree is %r. A run over a dirty tree records git_dirty: dirty and "
            "is provisional -- it cannot be cited in an ADR or a tier change. "
            "Commit first." % (dirty,))

    items = load_items(items_path)
    plan = cell_plan(items, RUNG_ORDERS, NULL_DRAWS)
    if len(plan) != CELLS_EXPECTED:
        raise RunFault("plan is %d cells, expected %d" % (len(plan), CELLS_EXPECTED))

    out_root = eval_out_root(__file__)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    run_id = "laneA1-%s-%s" % (spec["slug"], stamp)

    ps_before = ps_snapshot(guarded_endpoint())
    print("ps before: %d resident %r" % (ps_before["resident_count"],
                                         ps_before["resident_names"]))

    # Ruling of 2026-11-15 item 5. The library read, the comparison, and the
    # refusal -- all three BEFORE the canary, because a library that has moved
    # invalidates the disk figure this rung was authorised on, and a refusal
    # that arrives after the canary has already cost a model call.
    tags_now = tags_snapshot(guarded_endpoint())
    tags_diff = compare_tags(baseline, tags_now)
    print("tags at start: %d models, %.2f GB installed; vs baseline: %s"
          % (tags_now["model_count"], tags_now["library_gb"],
             "UNCHANGED" if tags_diff["equal"] else "MOVED"))
    enforce_tags_invariant(tags_diff)

    # The resolved model must be IN the library just read. The canary would
    # discover an absent model one model call later; this costs nothing and
    # names the model instead of reporting a status code from a request.
    if spec["model"] not in tags_now["names"]:
        raise RunFault(
            "%s is not installed on %s. Present: %r. This runner does not "
            "pull -- gpu-servers.md forbids pulling or creating models through "
            "these endpoints, so an absent model is a refusal, not a download."
            % (spec["model"], guarded_endpoint(), tags_now["names"]))

    client = ChatClassifier(
        endpoint=guarded_endpoint(), model=spec["model"], temperature=TEMPERATURE,
        num_ctx=NUM_CTX, num_predict=NUM_PREDICT, think=spec["think"],
        seed=SEED, repo=repo, run_id=run_id,
        min_prompt_rate=min_prompt_rate,
        trace_path=os.path.join(out_root,
                                "%s_trace_%s.jsonl" % (rung_id, stamp)))

    canary = canary_thinking_off(client)
    print("canary: %r" % canary)

    ps_after = ps_snapshot(guarded_endpoint())
    print("ps after: %d resident %r" % (ps_after["resident_count"],
                                        ps_after["resident_names"]))

    header = build_rung_header(
        rung=spec["slug"], client=client, orders=RUNG_ORDERS,
        free_disk_gb=free_disk_gb, free_disk_basis=free_disk_basis,
        free_disk_asof=free_disk_asof, free_disk_validity=free_disk_validity,
        tags_at_start=tags_now, tags_diff=tags_diff,
        ps_before=ps_before, ps_after=ps_after, canary=canary,
        item_list_sha256=ITEM_LIST_SHA256, item_count=ITEM_COUNT,
        null_draws=NULL_DRAWS,
        notes=["canary sentence: %s" % CANARY_SENTENCE,
               # The witness is recorded in notes rather than as a typed
               # header field: build_rung_header's signature and its own
               # suite are a separate change and this is the honest
               # placement until it is made. NAMED LIMIT, not a silent one.
               "device_witness: %s" % dev["device_witness"],
               "device_type: %s, basis: %s, asof: %s (%.0f s old)"
               % (dev["device_type"], dev["device_basis"],
                  dev["device_asof"], dev["device_age_s"]),
               "min_prompt_rate_tok_s: %.2f (per request; RunFault below it)"
               % min_prompt_rate,
               "num_predict=%d, seed=%d, think=%r"
               % (NUM_PREDICT, SEED, spec["think"]),
               "git_head=%s git_dirty=%s" % (_git_head(repo)[:12], dirty),
               "item list VERIFIED from %s (sha recomputed, not trusted)" % items_path,
               "parse rule: addendum 2 §3, strict exact match; the client's looser "
               "extractor is recorded beside it and the disagreement counted",
               "arms interleaved per item, so time is not what differs between them",
               "free-disk validity: %s; library at start compared to %s"
               % (free_disk_validity, tags_baseline_path)])

    header_path = write_header(header, os.path.join(
        out_root, "%s_header_%s.json" % (rung_id, stamp)))
    print("header -> %s" % header_path)
    print("cells_planned=%d (%s)"
          % (header["cells_planned"],
             ", ".join("%s:%d" % (a["arm"], a["cells"])
                       for a in header["arm_plan"]["arms"])))
    print("rung_may_start=%r blocking=%r refusals=%r"
          % (header["rung_may_start"], header["blocking"], header["refusals"]))

    # The gate fires after the header is written: a refused rung leaves no RESULTS
    # and still leaves its HEADER, or the refusal itself is unauditable.
    enforce_rung_gate(header)

    t0 = time.time()

    def progress(done, total, row):
        print("  %4d/%d  %.0fs elapsed  last=%s/%s %r"
              % (done, total, time.time() - t0, row["arm"],
                 row["order_index"], row["ladder_label"]))

    # Before the spend, not after it: a field that will not be persisted is
    # knowable the moment the client class is imported.
    check_client_fields_routed()
    rows = run_cells(client, items, plan, RUNG_ORDERS, on_progress=progress)

    summary = summarise(rows, items)
    rows_path = os.path.join(out_root, "%s_cells_%s.jsonl" % (rung_id, stamp))
    with io.open(rows_path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")
    res_path = os.path.join(out_root, "%s_results_%s.json" % (rung_id, stamp))
    with io.open(res_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"header": header, "summary": summary,
                             "run_id": run_id, "cells_path": rows_path},
                            indent=2, sort_keys=True, ensure_ascii=False))
    print(json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False))
    print("\ncells -> %s\nresults -> %s" % (rows_path, res_path))


# ------------------------------------------------------------------- born-tests

class _FakeClient(object):
    """Answers from a script. No network: `scripted` is a list of raws or dicts."""

    def __init__(self, scripted):
        self.scripted = list(scripted)
        self.calls = []

    def draw(self, sentence, order=None, draw_index=None):
        self.calls.append((sentence, tuple(order or ()), draw_index))
        s = self.scripted[(len(self.calls) - 1) % len(self.scripted)]
        if isinstance(s, dict):
            r = dict(s)
        else:
            r = {"raw": s}
        r.setdefault("http", 200)
        r.setdefault("done_reason", "stop")
        r.setdefault("outcome", "label")
        r.setdefault("label", r["raw"].strip().lower()
                     if isinstance(r.get("raw"), str) else None)
        r.setdefault("elapsed_s", 1.0)
        r.setdefault("load_duration", 1000)
        r.setdefault("prompt_eval_duration", 2000)
        r.setdefault("eval_duration", 3000)
        r.setdefault("total_duration", 6000)
        r.setdefault("thinking_chars", 0)
        r.setdefault("t_start_iso", "2026-11-15T12:00:00")
        return r


def _items(n=ITEM_COUNT):
    strata = (["attribution"] * 21 + ["locator"] * 21 + ["own_voice"] * 17)[:n]
    return [{"sid_key": "s%03d" % i, "stratum": strata[i],
             "hand_label": strata[i], "label_basis": "audit_confirmed",
             "sentence": "sentence %d" % i} for i in range(n)]


def _raises(name, names, fn, msg):
    try:
        fn()
    except RunFault as e:
        if msg not in str(e):
            raise AssertionError("%s: raised, but %r not in: %s" % (name, msg, e))
        names.append(name)
        return
    raise AssertionError("%s: did NOT raise" % name)


# Bumped DELIBERATELY, in the same commit as the checks it counts: a count
# recomputed from the suite could not catch the thing it exists for (an
# exception ending the run early and reading as a pass).
EXPECTED_CHECKS = 72


def selftest():
    names = []

    # ---- the parse rule, addendum 2 §3 ----
    assert ladder_label("attribution")[0] == "attribution"
    names.append("a bare label parses")
    assert ladder_label("  Attribution.  ")[0] == "attribution"
    names.append("strip, lower and ONE trailing stop parse -- the three steps, in order")
    assert ladder_label("UNCLEAR")[0] == "unclear"
    names.append("unclear is a REAL label, not a parse failure")
    assert ladder_label("Attribution (zone 3)")[0] == UNPARSED
    names.append("a parenthetical is UNPARSED -- nothing is normalised beyond the three steps")
    assert ladder_label("the label is attribution")[0] == UNPARSED
    names.append("prose containing a label word is UNPARSED, unlike the client's extractor")
    assert ladder_label("")[0] == UNPARSED and ladder_label("   ")[0] == UNPARSED
    names.append("empty and whitespace are UNPARSED")
    assert ladder_label(None)[0] == UNPARSED
    names.append("a None answer is UNPARSED, not a crash")
    assert ladder_label(17)[0] == UNPARSED
    names.append("a non-string answer is UNPARSED, and its repr is kept")
    assert ladder_label("attribution!?")[0] == "attribution"
    names.append("several trailing punctuation marks come off")
    assert ladder_label("own_voice")[0] == "own_voice"
    names.append("the underscore label is not mangled by the rule")
    assert ladder_label("own voice")[0] == UNPARSED
    names.append("a SPACE instead of the underscore is UNPARSED, not repaired")

    # ---- the cell plan ----
    its = _items()
    plan = cell_plan(its, RUNG_ORDERS, NULL_DRAWS)
    assert len(plan) == 944, len(plan)
    names.append("the plan is 944 cells -- ruling 14 item 2, NOT 472 and NOT 531")
    assert sum(1 for c in plan if c["arm"] == "order") == 472
    assert sum(1 for c in plan if c["arm"] == "null") == 472
    names.append("the arms are MATCHED at 472 cells each")
    assert all(c["arm"] in ("order", "null") for c in plan)
    names.append("every cell carries a TYPED arm field, never a position")
    assert set(c["order_index"] for c in plan if c["arm"] == "null") == {0}
    names.append("every null cell sits at the pre-registered order 0")
    assert sorted(c["order_index"] for c in plan
                  if c["arm"] == "order" and c["sid_key"] == "s000") == list(range(8))
    names.append("an item's order cells cover all eight orders exactly once")
    assert len(set((c["arm"], c["sid_key"], c["draw_index"]) for c in plan)) == 944
    names.append("no two cells share (arm, item, draw) -- the arms are DISJOINT")
    first16 = [c["sid_key"] for c in plan[:16]]
    assert set(first16) == {"s000"} and [c["arm"] for c in plan[:16]] == \
        ["order"] * 8 + ["null"] * 8
    names.append("the arms are INTERLEAVED per item, so lateness is not what "
                 "differs between them")
    # ---- the persisted row, not the returned row ----------------------
    # The defect this replaces: prompt_rate_tok_s was in ROW_KEYS, rubric_chat's
    # suite asserted it was on the row the client RETURNS, and run_cells' hand
    # list never copied it -- so 2832 cells of rungs 1-3 carry no rate reading.
    # These checks are about the row that reaches the FILE.
    assert set(CLIENT_FIELD_DESTINATION) == set(ChatClassifier.ROW_KEYS), (
        sorted(set(CLIENT_FIELD_DESTINATION) ^ set(ChatClassifier.ROW_KEYS)))
    names.append("every client ROW_KEYS field is ROUTED: persisted under a "
                 "declared name or dropped on purpose, never by omission")
    assert check_client_fields_routed() is CLIENT_FIELD_DESTINATION
    names.append("check_client_fields_routed passes on the shipped map")
    _real = ChatClassifier.ROW_KEYS
    try:
        ChatClassifier.ROW_KEYS = _real + ("a_field_nobody_routed",)
        try:
            check_client_fields_routed()
            raise AssertionError("an unrouted client field was accepted")
        except RunFault as e:
            assert "a_field_nobody_routed" in str(e), str(e)
            assert "ROW_KEYS" in str(e), str(e)
        ChatClassifier.ROW_KEYS = tuple(k for k in _real
                                        if k != "prompt_rate_tok_s")
        try:
            check_client_fields_routed()
            raise AssertionError("a stale destination was accepted")
        except RunFault as e:
            assert "prompt_rate_tok_s" in str(e), str(e)
            assert "no longer" in str(e), str(e)
    finally:
        ChatClassifier.ROW_KEYS = _real
    names.append("a NEW client field with no destination is refused, and a "
                 "destination for a field the client stopped sending is too -- "
                 "both before the run spends anything")
    assert CLIENT_FIELD_DESTINATION["prompt_rate_tok_s"] == "prompt_rate_tok_s"
    assert CLIENT_FIELD_DESTINATION["prompt_rate_basis"] == "prompt_rate_basis"
    names.append("the rate gate's two fields are routed to the persisted row, "
                 "which is the specific thing rungs 1-3 did not have")
    # Read UNCONDITIONALLY, and slice on anchors asserted to exist: a guarded
    # source check that quietly skips is a check that passes on nothing, the
    # same class of defect as the one it is here to protect against.
    _src = io.open(os.path.abspath(__file__), encoding="utf-8").read()
    assert "def run_cells(" in _src and "def _median(" in _src
    _body = _src[_src.index("def run_cells("):_src.index("def _median(")]
    _body = "\n".join(l for l in _body.splitlines()
                       if not l.lstrip().startswith("#"))
    for _k in ("prompt_rate_tok_s", "prompt_rate_basis"):
        assert '"%s": r.get("%s")' % (_k, _k) in _body, _k
    assert "CLIENT_FIELD_DESTINATION.values()" in _body
    names.append("run_cells COPIES both fields into the row and asserts the "
                 "declared destinations are present on the first one -- the "
                 "declaration being right is not the copy being there")

    assert [c["cell_seq"] for c in plan] == list(range(944))
    names.append("cell_seq is dense and ordered, so 'after the first' is well defined")
    _raises("an unmatched plan is refused by the planner too", names,
            lambda: cell_plan(its, RUNG_ORDERS, 1), "MATCHED arms")

    # ---- the readability rule, addendum 3 §3 ----
    r = readability(0, 0)
    assert r["unreadable"] is False and "stable 59/59" in r["verdict"]
    assert "unscored" in r["p1"]
    names.append("0 and 0 is STABLE 59/59 and P1 is UNSCORED, not falsified")
    assert readability(5, 0)["unreadable"] is False
    names.append("a zero null is readable with no floor under the order figure")
    assert readability(5, 5)["unreadable"] is True
    names.append("null == order is UNREADABLE")
    assert readability(4, 5)["unreadable"] is True
    names.append("null > order is UNREADABLE")
    assert "confirmed" in readability(9, 3)["p1"] and \
        readability(9, 3)["unreadable"] is False
    names.append("order > null > 0 is readable and P1 is confirmed ON THIS RUNG")
    assert "repeat across rungs" in readability(9, 3)["caution"]
    names.append("the verdict carries the caution that one rung is one draw")

    # ---- stability and the unparsed question ----
    assert _unstable(["a", "a", "a"]) is False
    assert _unstable(["a", "a", UNPARSED]) is True
    names.append("an UNPARSED draw beside a parsed one IS a disagreement")

    # ---- a whole fake rung, scored ----
    fake = _FakeClient(["attribution"])
    rows = run_cells(fake, its, plan, RUNG_ORDERS)
    assert len(rows) == 944 and len(fake.calls) == 944
    names.append("the loop runs exactly the planned cells, no more and no fewer")
    assert all(rows[0].get(k) is not None for k in
               ("prompt_eval_duration", "eval_duration",
                "total_duration")), rows[0]
    names.append("every cell persists prompt_eval_duration, eval_duration "
                 "and total_duration -- rung 1 kept load_duration and "
                 "elapsed_s only, so the prompt-eval rate that decides "
                 "whether a model can run this rung at all was in no "
                 "artifact, and rung 2 found it by timing out")
    s = summarise(rows, its)
    assert s["stability_k8"]["order_unstable"] == 0
    assert s["stability_k8"]["null_unstable"] == 0
    assert "stable 59/59" in s["stability_k8"]["verdict"]
    names.append("a perfectly stable fake rung reports stable 59/59, not a falsified P1")
    assert s["arms"] == {"order": 472, "null": 472}
    names.append("the scored arms are the planned arms")
    assert s["agreement_order_arm"]["item_level"]["attribution"]["n"] == 21
    assert s["agreement_order_arm"]["item_level"]["locator"]["n"] == 21
    assert s["agreement_order_arm"]["item_level"]["own_voice"]["n"] == 17
    names.append("the per-class denominators are the locked 21/21/17")
    assert "PROVISIONAL" in s["agreement_order_arm"]["status"]
    names.append("every agreement table carries the 31-unaudited provisional line")

    # an order-unstable item stays in its denominator
    alt = _FakeClient([{"raw": "attribution"}] * 7 + [{"raw": "locator"}]
                      + [{"raw": "attribution"}] * 8)
    rows2 = run_cells(alt, its, plan, RUNG_ORDERS)
    s2 = summarise(rows2, its)
    assert s2["stability_k8"]["order_unstable"] == 59
    assert s2["stability_k8"]["null_unstable"] == 0
    names.append("an order-only disagreement moves the ORDER count and not the null")
    il = s2["agreement_order_arm"]["item_level"]
    assert il["attribution"]["n"] == 21 and il["attribution"]["order_unstable"] == 21
    names.append("order-unstable items STAY in the per-class denominator as a class")
    assert il["attribution"]["correct"] == 0
    names.append("an unstable item is not also counted correct -- one record, one verdict")
    assert s2["paired"]["unstable_order_only"] == 59
    assert s2["paired"]["unstable_null_only"] == 0
    names.append("the paired discordance reports the two directions SEPARATELY")
    assert s2["stability_k4"]["order_unstable"] == 0
    names.append("the k=4 figure is cut to orders 0-3 and does not see the 8th order's flip")

    # the parse-rule disagreement is counted, not inherited
    pros = _FakeClient([{"raw": "I would say attribution", "label": "attribution",
                         "outcome": "label"}])
    rows3 = run_cells(pros, its, plan, RUNG_ORDERS)
    s3 = summarise(rows3, its)
    assert s3["parse"]["unparsed_cells"] == 944
    names.append("prose is UNPARSED under the lock's rule even when the client read it")
    assert s3["parse"]["lock_rule_vs_client_rule_disagreements"] == 944
    names.append("the lock's rule and the client's looser rule are COMPARED, not merged")

    # ---- the head check and the thinking tripwire ----
    bad = _FakeClient([{"raw": "attribution", "http": 500, "done_reason": None,
                        "outcome": "http_error"}])
    _raises("a faulted FIRST cell aborts the run", names,
            lambda: run_cells(bad, its, plan, RUNG_ORDERS), "faulted head")
    think = _FakeClient([{"raw": "attribution"},
                         {"raw": "attribution", "thinking_chars": 12}])
    _raises("thinking on any cell of a thinking-off rung aborts", names,
            lambda: run_cells(think, its, plan, RUNG_ORDERS), "not thinking-off")

    # ---- evictions ----
    ev = evictions(rows)
    assert ev["evicted_cells"] == 0
    names.append("a rung whose cells all paid 1 us flags NO evictions")
    rows_ev = [dict(r) for r in rows]
    rows_ev[0]["load_duration"] = 9 * 10 ** 9
    rows_ev[500]["load_duration"] = 3 * 10 ** 9
    rows_ev[600]["load_duration"] = 200 * 10 ** 6
    ev2 = evictions(rows_ev)
    assert ev2["ambiguous_band_cells"] == 1
    names.append("a load between trivial and the threshold is its own reported band, "
                 "not binned either way")
    assert ev2["evicted_cells"] == 1 and ev2["evicted"][0]["cell_seq"] == 500
    names.append("a load on a LATER cell is an eviction; the cold FIRST cell is not")
    assert "POLICY, not measured" in ev2["threshold_basis"]
    names.append("the threshold says in the record that it is policy, not derived")
    assert ev2["load_duration_p90_ns"] is not None
    names.append("the load_duration distribution is reported, so a DERIVED threshold "
                 "can come from rung 1's own numbers")

    # ---- the gate ORDERING, asserted over this file's own source ----
    # Comments are stripped first. A comment explaining the ordering contains
    # the very words an assertion about the ordering looks for, so an
    # unstripped check would be satisfied by its own documentation.
    src = io.open(os.path.abspath(__file__), encoding="utf-8").read()
    code = "\n".join(l.split("#")[0] for l in src.splitlines())
    body = code.split("def main(")[1].split("def selftest")[0]
    required = ("precheck_free_disk(", "ps_snapshot(", "canary_thinking_off(",
                "write_header(", "enforce_rung_gate(", "run_cells(",
                "load_tags_baseline(", "tags_snapshot(", "enforce_tags_invariant(",
                "precheck_device_witness(", "check_rate_floor(")
    missing = [c for c in required if c not in body]
    assert not missing, (
        "main() does not call %r. Every ordering check below is a body.index() "
        "pair, and .index() on an absent call RAISES -- which ends a hand-rolled "
        "suite silently instead of failing a named check, so the liveness "
        "count has to cover every name the pairs use." % (missing,))
    names.append("main() calls every one of the nine stages the ordering checks "
                 "compare -- an absent call would ABORT the suite, not fail it")
    assert body.index("precheck_free_disk(") < body.index("ps_snapshot(")
    names.append("the free-disk gate fires BEFORE the first network call")
    assert body.index("precheck_device_witness(") < body.index("ps_snapshot(")
    names.append("the DEVICE gate fires BEFORE the first network call -- it is "
                 "the only gate that can see a software rasterizer, and no "
                 "on-the-wire check can replace it")
    assert body.index("precheck_device_witness(") < body.index("canary_thinking_off(")
    names.append("the DEVICE gate fires BEFORE the canary spends a model call")
    assert body.index("check_rate_floor(") < body.index("canary_thinking_off(")
    names.append("the rate FLOOR is validated before the canary -- a floor that "
                 "cannot discriminate is refused before it is relied on")
    assert body.index("precheck_free_disk(") < body.index("canary_thinking_off(")
    names.append("the free-disk gate fires BEFORE the canary spends a model call")
    assert body.index("load_tags_baseline(") < body.index("ps_snapshot(")
    names.append("the tags BASELINE is loaded before the first network call -- a "
                 "missing baseline file is a file-system fault, found for free")
    assert body.index("tags_snapshot(") < body.index("canary_thinking_off(")
    names.append("the library is READ before the canary spends a model call")
    assert body.index("enforce_tags_invariant(") < body.index("canary_thinking_off(")
    names.append("a MOVED library refuses the rung before the canary, not after "
                 "-- ruling of 2026-11-15 item 5 is a gate, not a note")
    assert body.index("write_header(") < body.index("enforce_rung_gate(")
    names.append("the header is WRITTEN before the gate refuses, so a refused "
                 "rung still leaves its header")
    assert body.index("enforce_rung_gate(") < body.index("run_cells(")
    names.append("the gate fires BEFORE the first cell")

    # ---- the rung registry: one input, resolved, ceiling still deferred ----
    assert resolve_rung("rung1")["slug"] == "rung1-gemma4-e4b-thinkoff"
    names.append("rung 1 resolves to the EXACT slug the executed rung 1 ran "
                 "under, so the derivation cannot rename a run that happened")
    _r2 = resolve_rung("rung2")
    assert _r2["model"] == "gemma4:31b" and _r2["think"] is False
    names.append("rung 2 resolves to the lock row: gemma4:31b, thinking off")
    _r3 = resolve_rung("rung3")
    assert _r3["model"] == "qwen3.8:27b" and _r3["think"] is False
    names.append("rung 3 resolves to the lock row: qwen3.8:27b, thinking off")
    _raises("an unlisted rung id refuses instead of running something", names,
            lambda: resolve_rung("rung9"), "is not a rung")
    _raises("rung 4, the thinking-ON ceiling, refuses while it is deferred",
            names, lambda: resolve_rung("rung4"), "deferred")
    assert rung_slug("rungX", "gemma4:31b", True).endswith("-thinkon")
    names.append("the slug carries the thinking state that is SENT, so a "
                 "thinking rung cannot be filed under thinkoff")
    for _rid in RUNGS:
        assert _rid.isalnum() and _rid == _rid.lower(), (
            "rung id %r is not a bare lowercase alphanumeric token. The id "
            "BECOMES a filename, so 'rung1 ' would write "
            "'rung1 _cells_*.jsonl' while reading as rung1 to a human."
            % (_rid,))
    names.append("every rung id is a bare lowercase token -- the id becomes a "
                 "filename, and a slug-uniqueness assert could not catch that: "
                 "the slug embeds the id, so distinct keys are distinct slugs "
                 "by construction and that check could never fail")
    assert "rung1_" not in body, (
        "main() still builds an output path from the literal 'rung1_'. Rung 2 "
        "cells would land in a file whose NAME says rung 1.")
    names.append("no output path in main() is the literal rung1_ -- every "
                 "artifact is named for the rung that produced it")

    # ---- the item list is verified, not trusted ----
    _raises("a missing item list refuses", names,
            lambda: load_items(os.path.join(os.path.dirname(__file__),
                                            "no_such_items.json")),
            "required path")

    assert len(set(names)) == len(names), (
        "two checks share a name: %r"
        % sorted(n for n in set(names) if names.count(n) > 1))
    assert len(names) == EXPECTED_CHECKS, (
        "ran %d checks, expected %d -- the count is asserted because an exception "
        "in a hand-rolled suite ends the run silently and a partial run looks like "
        "a pass" % (len(names), EXPECTED_CHECKS))
    return names


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        out_path = os.path.join(eval_out_root(__file__), "run_rung_selftest.txt")
        out = io.open(out_path, "w", encoding="utf-8")
        out.write("Lane A1 / session 2102d9d0 -- run_rung.py self-test, %s\n"
                  % time.strftime("%Y-%m-%d"))
        out.write("No network calls: every check runs against pure functions or a\n"
                  "scripted fake client. Nothing here measures a model.\n\n")
        try:
            ran = selftest()
        except Exception as exc:
            out.write("FAILED: %r\n" % (exc,))
            out.close()
            raise
        for i, n in enumerate(ran, 1):
            out.write("%3d. %s\n" % (i, n))
        out.write("\n%d/%d checks passed.\n" % (len(ran), EXPECTED_CHECKS))
        out.close()
        print("%d/%d checks passed -> %s" % (len(ran), EXPECTED_CHECKS, out_path))
    else:
        main()
