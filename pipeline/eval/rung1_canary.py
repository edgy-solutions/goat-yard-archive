"""Fire rung 1's canary and write the rung header. Scores nothing.

Ruling 12 item 1: "Fire the rung 1 canary; report the canary record and rung
header before any scoring." This script does exactly that and stops. It makes
TWO model-free GETs (/api/version, /api/tags, via config_hash), two /api/ps
reads, and ONE generating request -- the canary itself.

Rung 1's config is the ladder lock's, not this file's invention:
  model gemma4:e4b | think OFF | temperature 0 | num_ctx 4096 |
  num_predict 64 (sized for a one-word label, not 3072) | seed 7 |
  endpoint B3, 192.168.1.198:11434, native /api/chat.

THE FREE-DISK FIGURE IS A REQUIRED ARGUMENT AND IS NOT IN THIS FILE.
gpu-servers.md: the Ollama API exposes no disk field, so the figure comes from
the operator or not at all, and an advisor estimate was once wrong by 53 GB. A
literal in a committed script would be an operator measurement with no as-of
time, which is the same defect one layer along -- it would read as current on
every later run. Hence --free-disk-gb and --free-disk-basis, both required, both
recorded verbatim in the header.

It refuses over a dirty tree. A run whose config hash records `git_dirty: dirty`
is provisional and cannot be cited, and this record is going in front of the
advisor.
"""
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from systemone_client import (RunFault, _check_endpoint, _git_dirty, _git_head,
                              code_repo_root, eval_out_root)
from rubric_chat import ChatClassifier, canary_thinking_off, CANARY_SENTENCE
from rung_header import (RUNG_ORDERS, build_rung_header, enforce_rung_gate,
                         ps_snapshot, write_header)

RUNG = "rung1-gemma4-e4b-thinkoff"
_ENDPOINT_URL = "http://192.168.1.198:11434"   # B3 (LXC 116 on landinator, Vulkan)


def guarded_endpoint():
    """The only name this script has for its endpoint. Guarded on every read.

    `_check_endpoint` ran only inside ChatClassifier's constructor
    (rubric_chat.py), and in this script that construction happens AFTER the
    first `ps_snapshot(ENDPOINT)` -- so a refused host had already received
    bytes by the time the guard spoke. The guard was real; it was in the wrong
    place. A gate belongs at the earliest point its inputs exist, and the only
    input this one needs is the URL itself.

    So the guard runs on every READ of the URL rather than once at a call site
    a later edit can get in front of, and the constant is private: a call site
    written as `ps_snapshot(ENDPOINT)` is a NameError at import, not a silent
    bypass. This is the same guard OBJECT as systemone_client's, not a copy of
    its rules -- the born-test asserts that identity, because a second copy of
    FORBIDDEN_HOSTS is a second thing to forget to update.
    """
    _check_endpoint(_ENDPOINT_URL)
    return _ENDPOINT_URL
MODEL = "gemma4:e4b"
TEMPERATURE = 0.0
NUM_CTX = 4096
NUM_PREDICT = 64
SEED = 7
THINK = False
ITEM_LIST_SHA256 = "f5b91eac61fe4bda"
ITEM_COUNT = 59
# Ruling 14 item 2 (Chris, 2026-11-15): the null arm gets the SAME number of
# draws as the order arm, all at RUNG_ORDERS[0]. 8 x 59 + 8 x 59 = 944 cells
# per rung. Written here rather than defaulted inside the builder, because an
# implicit number is how the unmatched 531-cell plan survived three documents.
NULL_DRAWS = len(RUNG_ORDERS)


def arg(name):
    """A required CLI argument, with no default and no inference."""
    flag = "--" + name.replace("_", "-")
    if flag not in sys.argv:
        raise RunFault(
            "%s is required and has no default. %s" % (flag, {
                "--free-disk-gb": "gpu-servers.md: the Ollama API exposes no disk "
                                  "field, so this figure comes from the operator "
                                  "or not at all.",
                "--free-disk-basis": "Who measured it and when. A bare number with "
                                     "no as-of time reads as a live measurement.",
                "--free-disk-asof": "The ISO instant the figure was read, WITH a "
                                    "UTC offset. Ruling 14 item 4: it must be a "
                                    "fresh read at rung start -- this canary's "
                                    "own figure was ~7 hours old. A naive "
                                    "timestamp is refused, not assumed.",
            }.get(flag, "")))
    i = sys.argv.index(flag)
    if i + 1 >= len(sys.argv):
        raise RunFault("%s given with no value" % flag)
    return sys.argv[i + 1]


def main():
    free_disk_gb = float(arg("free_disk_gb"))
    free_disk_basis = arg("free_disk_basis")
    free_disk_asof = arg("free_disk_asof")

    repo = code_repo_root(__file__)
    dirty = _git_dirty(repo)
    if dirty != "clean":
        raise RunFault(
            "the tree is %r. A run over a dirty tree records git_dirty: dirty and "
            "is provisional -- it cannot be cited in an ADR or a tier change, and "
            "this canary record is going to the advisor. Commit first." % (dirty,))

    out_root = eval_out_root(__file__)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    run_id = "laneA1-%s-%s" % (RUNG, stamp)

    # 1. /api/ps BEFORE anything else: ruling 9 item 5. B3 is shared, and a rung
    #    that overlapped another lane's large load is discarded, not scored -- so
    #    what was resident at the start has to be on the record before this
    #    script's own canary changes it.
    ps_before = ps_snapshot(guarded_endpoint())
    print("ps before: %d resident %r" % (ps_before["resident_count"],
                                         ps_before["resident_names"]))

    cl = ChatClassifier(
        endpoint=guarded_endpoint(), model=MODEL, temperature=TEMPERATURE,
        num_ctx=NUM_CTX, num_predict=NUM_PREDICT, think=THINK, seed=SEED,
        repo=repo, run_id=run_id,
        trace_path=os.path.join(out_root, "rung1_canary_trace_%s.jsonl" % stamp))

    # 2. the canary. It raises CanaryFailed on a non-200, on an empty answer and
    #    on any thinking at all, so there is no branch here that records a pass.
    canary = canary_thinking_off(cl)
    print("canary: %r" % canary)

    # 3. /api/ps AFTER the canary: the canary is what makes the model resident, so
    #    this is the first point at which a realized context_length exists to read.
    ps_after = ps_snapshot(guarded_endpoint())
    print("ps after: %d resident %r" % (ps_after["resident_count"],
                                        ps_after["resident_names"]))

    header = build_rung_header(
        rung=RUNG, client=cl, orders=RUNG_ORDERS,
        free_disk_gb=free_disk_gb, free_disk_basis=free_disk_basis,
        free_disk_asof=free_disk_asof,
        ps_before=ps_before, ps_after=ps_after, canary=canary,
        item_list_sha256=ITEM_LIST_SHA256, item_count=ITEM_COUNT,
        null_draws=NULL_DRAWS,
        notes=["canary sentence: %s" % CANARY_SENTENCE,
               "num_predict=%d, seed=%d, think=%r" % (NUM_PREDICT, SEED, THINK),
               "git_head=%s git_dirty=%s" % (_git_head(repo)[:12], dirty),
               "NOTHING IS SCORED by this script: no cell ran."])

    path = write_header(header, os.path.join(
        out_root, "rung1_header_%s.json" % stamp))
    print(json.dumps(header, indent=2, sort_keys=True))
    print("\nheader -> %s" % path)
    print("rung_may_start=%r blocking=%r refusals=%r"
          % (header["rung_may_start"], header["blocking"], header["refusals"]))
    print("cells_planned=%d (%s)"
          % (header["cells_planned"],
             ", ".join("%s:%d" % (a["arm"], a["cells"])
                       for a in header["arm_plan"]["arms"])))

    # The gate fires AFTER the header is written and its path printed. A
    # refused rung must leave no RESULTS; it must still leave its HEADER, or
    # the refusal itself is unauditable. This is the gate's live caller today:
    # a flag with no consumer is its own named defect, and `refusals` was a
    # field nothing read until this line existed.
    enforce_rung_gate(header)
    print("gate: passed -- no hard refusals. (Still no cell ran: this is the "
          "canary, not the rung.)")


if __name__ == "__main__":
    main()
