"""Does the position effect reproduce on a GENERATING route? Label-free.

Section 8d of the findings names this as the one measurement that would overturn
the closure's scoping: the decision route was closed on the grounds that option
position dominates and that fixing it is the route's problem, not the rubric's. If
a generating model shows the same effect on the same sentences, that reasoning is
wrong and the cause is the rubric's option set.

Identical sentences to the decision-route run, so the two are comparable: R09 (a
true attribution), R02 (a true locator), and the easy own_voice refusal line.
Nothing here is scored against the audited labels -- the quantity is agreement with
ITSELF under rearrangement, which needs no truth set and so can run before the
recall census.

THE NULL IS MEASURED IN THE SAME RUN. On the decision route a call was a logit
read, so re-asking changed nothing and order variation was the only variation
there was. A generating model samples: re-asking the SAME order is a second draw,
and that is the floor any order effect has to clear. So every cell is drawn 3
times, giving two typed channels on one set of pixels:

    order channel -- same sentence, 24 different label presentations
    draw  channel -- same sentence, same presentation, 3 draws

The DISAGREEMENT between the two channels is the signal. Reading the order channel
alone would attribute ordinary sampling noise to position, which is how a
one-draw-per-cell design manufactures effects.

=== PREDICTIONS, LOCKED BEFORE THE RUN (2026-11-08) ===

P1  Each of R09 and R02 resolves to ONE modal label in at least 20 of the 24
    presentations. FALSIFIER: either sentence's modal label differs from its global
    modal label in more than 4 presentations. If falsified, position is a nuisance
    on this route too and section 8d's scoping is wrong.

P2  order_disagree_rate < draw_disagree_rate, on BOTH sentences -- i.e. shuffling
    the option list moves the verdict LESS than simply asking again does.
    FALSIFIER: order_disagree_rate >= draw_disagree_rate on either sentence. This
    is the one that matters: it is the comparison the decision route could not make
    at all, because it had no draw channel.

P3  The easy own_voice line is labelled own_voice in at least 22 of 24
    presentations. FALSIFIER: fewer than 22. This is the floor -- if the model
    cannot label an explicit "I could not find material" as the assistant's own
    voice, nothing else in the run is interpretable.

P4  Non-label outcomes (refused / empty / off_enum / multi_label / unparseable) are
    under 5% of the 216 draws. FALSIFIER: 5% or more. A high rate is a FINDING
    about this arm's usability, not a crash: the typed outcome channel exists so
    that "the model did not give me a label" is recorded as itself instead of being
    rounded to a label. gemma4 may emit reasoning prose, which would land in
    UNPARSEABLE -- that is the honest record of it, and it would make P1-P3
    unscoreable on a shrunken denominator rather than silently fine.

Power clause: 3 sentences is not a classifier evaluation and this run cannot rank
models or set a threshold. It can falsify "position dominates on generating routes
too", or fail to. It cannot establish that the rubric is decidable.
"""
import io
import json
import os
import sys
import time

# The IMPORT path is where the code is, derived from __file__. It is a different
# question from where results go, which is why those are now two names.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rubric_chat import (LABELS, Outcome, ChatClassifier, build_rubric,
                         rubric_orders)
from systemone_client import RunFault, code_repo_root, eval_out_root

# Where results go. REQUIRED via GOATYARD_EVAL_OUT and refused if it lands
# inside any worktree of the repo holding this code -- see eval_out_root. This
# was `SCRATCH = dirname(abspath(__file__))`: a name asserting the scratchpad
# over an expression meaning "wherever this file is". True for the pilot, false
# the moment this file was committed into a public repository. The name is gone
# with the expression, because the name was the trap.
OUT_ROOT = eval_out_root(__file__)
# The tree the RUNNING BYTES came from, so git_head and git_dirty describe the
# software under test. Was a hardcoded path to the main checkout while the code
# ran from a lane worktree.
REPO = code_repo_root(__file__)
RUN_ID = "laneA1-order-%s" % time.strftime("%Y%m%dT%H%M%S")
# A declared rerun must not overwrite, or append to, the run it is compared
# against. See the module docstring, defect 4.
RUN_TAG = "_b3_%s" % time.strftime("%Y%m%d")
COMPARED_AGAINST = ("order_chat.json", "order_chat.txt", "order_chat_trace.jsonl")
# B3, not B: ids are never reused and "B" named two other machines. Explicit,
# never defaulted.
ENDPOINT = "http://192.168.1.198:11434"   # B3 (LXC 116 on landinator, Vulkan).
# Explicit per ruling item 6, never inherited. 4096 is also what the server
# defaults to today; the point is that this run RECORDS having sent it, so the
# record stays true if that default moves.
NUM_CTX = 4096
# Explicit per the same law, and the one with teeth on this model: gemma4:31b emits
# its reasoning in the `thinking` channel BEFORE the answer channel opens, so a budget
# below that reasoning returns HTTP 200 with an EMPTY answer and nothing in the status
# to say so -- which is exactly what the 2026-11-14 stability run produced at 400.
# MEASURED 2026-11-14, one call through this client with num_predict unset: a parsed
# label at eval_count 682. So the server default was not binding and `"think": false`
# is NOT needed -- switching reasoning off would change the computation that produces
# the label, making this a different arm from the registered one. 3072 is 4.5x that
# 682, but only 1.17x the 2616 highest ever observed (registered rerun
# laneA1-order-20261114T135923; the pilot reached 2465). That margin is THIN -- the
# tail sits at 85% of the cap -- and it is a margin over a thinking channel whose
# length is not bounded by anything we control. It still sits under num_ctx 4096
# less a ~351-token prompt, so it cannot collide with the context window, and
# `done_reason` witnessed 'stop' on all 216 cells of that run, so nothing truncated.
# If it ever did truncate, the result lands in the typed non-label outcome channel
# that P4 counts, and `done_reason` now says so directly instead of being inferred
# from eval_count == num_predict.
NUM_PREDICT = 3072
MODEL = "gemma4:31b"
TEMPERATURE = 0.7   # a real sampling temperature: the draw channel must be able to move
DRAWS = 3

SENTENCES = [
    ("R09", "Gill notes the righteousness of believers before God:"),
    ("R02", "Gill's commentary on Genesis 17:11 addresses the nature of circumcision "
            "as a token of the covenant:"),
    ("ref", "I regret that I could not find material on that question in the "
            "commentary."),
]

ORDERS = rubric_orders()
EXPECT_CELLS = len(SENTENCES) * len(ORDERS) * DRAWS

# The trace is appended per attempt and is NOT the results file: if the run
# aborts on a run-level fault it still writes no rows, but the trace says how
# many cells had succeeded first -- the fact the first abort could not give me.
# TAGGED. This file is opened "a": an untagged path appends this run's
# attempts to the pilot's and produces one trace holding two runs, in the one
# artifact whose job is to say what happened when a run aborts.
TRACE = os.path.join(OUT_ROOT, "order_chat_trace%s.jsonl" % RUN_TAG)
OUT_JSON = os.path.join(OUT_ROOT, "order_chat%s.json" % RUN_TAG)
OUT_TXT = os.path.join(OUT_ROOT, "order_chat%s.txt" % RUN_TAG)
for _p in (TRACE, OUT_JSON, OUT_TXT):
    assert RUN_TAG in os.path.basename(_p), "output path lost its run tag: %s" % _p
    assert not os.path.exists(_p), (
        "refusing to clobber an existing result: %s. Change RUN_TAG; do not "
        "delete it." % _p)
# Liveness. The three asserts above pass vacuously in an empty directory, so
# they say nothing unless the record this run is compared against is actually
# here. A guard that cannot see the failure is not a guard.
for _ref in COMPARED_AGAINST:
    assert os.path.exists(os.path.join(OUT_ROOT, _ref)), (
        "the run this one is compared against is not in %s (missing %s). Either "
        "GOATYARD_EVAL_OUT points somewhere else, or this is not the rerun it "
        "declares itself to be." % (OUT_ROOT, _ref))
# 900 s, not the 300 s default. The numbers below were MEASURED 2026-11-08 on the
# retired .100 host and are SUPERSEDED -- ruling item 7 forbids comparing that host
# with this one, so they are kept only as the reason the budget is generous, not as
# an expectation for this run. (Chris measured a 22 s cold load on .198.) A timeout
# is indistinguishable from a 500 at the call site, so the budget has to cover the
# worst case, and an over-generous one costs nothing when nothing times out:
# warm calls on B3 run at a median of 20.8-21.4 s (two runs of 216 cells) with a
# p90 near 38 s and a worst observed cell of 109.3 s, because the model emits
# 158-2616 tokens of `thinking` -- a measured 99.64% of its emitted text -- before
# its one-word
# answer. A timeout is indistinguishable from a 500 at the call site, so a tight
# limit would feed the consecutive-failure counter and abort a 2-hour run over
# nothing -- the budget has to cover the worst observed case, not the mean.
# seed=None, CHOSEN, not defaulted: this probe takes three draws per cell and
# measures how much they vary, which a fixed seed would collapse to one answer
# repeated. The two completed runs recorded `seed: None` as a hardcoded literal,
# so their config could not distinguish this choice from never having made it.
#
# think=True, sent explicitly. The two completed 216-cell runs did NOT send this
# field at all -- they inherited the server's thinking default -- and their stored
# config hash has no `think` key. Sending True is BELIEVED equivalent to omitting
# it on a thinking-capable model, but that equivalence is NOT MEASURED, and the
# config hash changes either way. So a rerun of this probe is a new baseline, not
# another replicate of laneA1-order-20261114T135923.
cl = ChatClassifier(ENDPOINT, MODEL, TEMPERATURE, num_ctx=NUM_CTX,
                    num_predict=NUM_PREDICT, think=True, seed=None,
                    repo=REPO, run_id=RUN_ID,
                    trace_path=TRACE, timeout=900)
cfg = cl.config_hash({"draws_per_cell": DRAWS, "orders": len(ORDERS),
                      "sentences": [s[0] for s in SENTENCES],
                      "probe": "order-vs-draw, label-free",
                      "scored_against_labels": False})

rows = []
for sid, text in SENTENCES:
    for order in ORDERS:
        for d in range(DRAWS):
            r = cl.draw(text, order=order, draw_index=d)
            r["sentence"] = sid
            rows.append(r)

if len(rows) != EXPECT_CELLS:
    raise RunFault("wrote %d cells, expected %d" % (len(rows), EXPECT_CELLS))

json.dump({"config": cfg, "rows": rows},
          io.open(OUT_JSON, "w", encoding="utf-8"),
          indent=1, ensure_ascii=False)

# ---------------------------------------------------------------------------
# Analysis. Every denominator is stated, and the non-label outcomes are removed
# from the LABEL statistics while being counted in their own right -- never
# dropped, and never folded into a label.
# ---------------------------------------------------------------------------
out = io.open(OUT_TXT, "w", encoding="utf-8")
# The date comes from the clock. It was hardcoded to 2026-11-08 -- the retired
# host's run date -- in a line describing whichever run had just finished.
out.write("Lane A1 / session 2102d9d0 -- order vs draw on a generating route, %s\n"
          % time.strftime("%Y-%m-%d"))
out.write("run_id %s\n" % RUN_ID)
out.write("%s on endpoint %s, temp %.2f, %d orders x %d draws x %d sentences = %d\n"
          % (MODEL, cl.endpoint_id, TEMPERATURE, len(ORDERS), DRAWS, len(SENTENCES),
             len(rows)))
out.write("config_sha256 %s  ollama %s  git %s @ %s\n"
          % (cfg["config_sha256"], cfg["ollama_version"], cfg["git_dirty"],
             cfg["git_head"][:12]))
out.write("NOT scored against labels. Agreement with itself under rearrangement.\n\n")

counts = {}
for r in rows:
    counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
out.write("0. OUTCOME CHANNEL (all %d draws)\n" % len(rows))
for k in sorted(counts, key=lambda k: -counts[k]):
    out.write("   %-14s %4d  %5.1f%%\n" % (k, counts[k], 100.0 * counts[k] / len(rows)))
nonlabel = len(rows) - counts.get(Outcome.LABEL, 0)
out.write("   non-label total %d of %d = %.1f%%  -> P4 %s (falsifier: >=5%%)\n\n"
          % (nonlabel, len(rows), 100.0 * nonlabel / len(rows),
             "HELD" if nonlabel < 0.05 * len(rows) else "FALSIFIED"))
if nonlabel:
    out.write("   examples of every non-label outcome, so the rate is auditable:\n")
    seen = set()
    for r in rows:
        if r["outcome"] != Outcome.LABEL and r["outcome"] not in seen:
            seen.add(r["outcome"])
            out.write("     %-14s %s | raw=%r\n"
                      % (r["outcome"], r["note"][:60], (r.get("raw") or "")[:90]))
    out.write("\n")


def cell(sid, order):
    return [r for r in rows if r["sentence"] == sid and tuple(r["order"]) == order]


def modal(labels):
    if not labels:
        return None
    return max(sorted(set(labels)), key=labels.count)


out.write("1. ORDER CHANNEL vs DRAW CHANNEL\n")
out.write("   order_disagree = share of the 24 presentations whose modal label is not\n")
out.write("                    the sentence's global modal label\n")
out.write("   draw_disagree  = share of the 24 presentations whose %d draws are not\n"
          % DRAWS)
out.write("                    unanimous. This is the NULL: re-asking, nothing moved.\n")
out.write("   Only draws whose outcome is `label` enter these; the denominators say\n")
out.write("   how many that was.\n\n")
out.write("%-5s %-12s %-7s %-7s %-14s %-14s %s\n"
          % ("sent", "global", "labels", "n_lab", "order_disagree", "draw_disagree",
             "P2"))
verdicts = {}
for sid, _ in SENTENCES:
    all_lab = [r["label"] for r in rows if r["sentence"] == sid and r["label"]]
    g = modal(all_lab)
    per_order, nonunanimous, scored = [], 0, 0
    for o in ORDERS:
        labs = [r["label"] for r in cell(sid, o) if r["label"]]
        if not labs:
            continue
        scored += 1
        per_order.append(modal(labs))
        if len(set(labs)) > 1:
            nonunanimous += 1
    od = sum(1 for m in per_order if m != g) / float(scored) if scored else float("nan")
    dd = nonunanimous / float(scored) if scored else float("nan")
    verdicts[sid] = (g, per_order, od, dd, scored, len(all_lab))
    out.write("%-5s %-12s %-7d %-7d %-14.3f %-14.3f %s\n"
              % (sid, g, len(set(per_order)), len(all_lab), od, dd,
                 "held" if od < dd else "FALSIFIED"))

out.write("\n2. PREDICTIONS\n")
for sid in ("R09", "R02"):
    g, per_order, od, dd, scored, n = verdicts[sid]
    off = sum(1 for m in per_order if m != g)
    out.write("   P1 %s: modal %r, %d of %d presentations differ -> %s\n"
              % (sid, g, off, scored, "HELD" if off <= 4 else "FALSIFIED"))
p2 = all(verdicts[s][2] < verdicts[s][3] for s in ("R09", "R02"))
out.write("   P2: order moves the verdict less than re-asking does on both -> %s\n"
          % ("HELD" if p2 else "FALSIFIED"))
g, per_order, od, dd, scored, n = verdicts["ref"]
ov = sum(1 for m in per_order if m == "own_voice")
out.write("   P3 ref: own_voice in %d of %d scoreable presentations -> %s\n"
          % (ov, scored, "HELD" if ov >= 22 else "FALSIFIED"))

out.write("\n3. WHAT THIS DOES NOT SETTLE\n")
out.write("   3 sentences, 1 model, 1 endpoint. This cannot rank models, cannot set a\n")
out.write("   threshold, and says nothing about accuracy -- no label here was compared\n")
out.write("   to a truth set, by design, because the truth set is not audited yet.\n")
out.write("   If P2 held, position is not the blocker on this route THAT WAS ON THIS\n")
out.write("   PAIR; a different sentence can still be order-sensitive. If P2 was\n")
out.write("   falsified, the option set is the cause and no route change will fix it.\n")
out.close()

print(io.open(OUT_TXT, encoding="utf-8").read())
