"""Four models x five framings: order-robustness, and the starved-input fix.

Models now on B: tev1:4b, nimble:9b, clef-flash:9b, gemma4:e4b. That closes the
control gap -- gemma4:e4b IS the model the product ships as its router, so the
bake-off finally has its "does a purpose-built decision model beat what we
already run" comparison. (e4b is pinned on E/F in production; this is B's own
copy, pulled by Chris. E/F are not touched.)

FIVE FRAMINGS
  three_way             rubric as given, 6 option orders. The baseline.
  binary                k=2, 2 orders. Already shown strictly worse on 2 models;
                        kept as cheap confirmation across 4.
  noul                  single scalar, no options, hence no order axis at all.
  three_way_with_verse  THE DESIGN FIX. state carries the sentence AND the KJV
                        text of the verse the sentence cites.
  three_way_wrong_verse THE CONTROL for it: same shape, same token budget, but a
                        verse that has nothing to do with the sentence.

WHY THE CONTROL IS NOT OPTIONAL
The rubric's locator test is "names Gill's own category or SCRIPTURE'S OWN
WORDS". R02 is a locator because "token of the covenant" is Genesis 17:11's
wording -- a cut that cannot be made from the sentence alone, which is what the
model was given. The fix is to put the verse in the state. But adding any text to
the state changes the stimulus, so a drop in p(attribution) could just as well be
"more context lowers confidence". The wrong-verse arm holds the shape and the
budget and moves only the CONTENT. Without it the verse arm measures the channel,
not the verse -- a blank channel is not an absent input.

PREDICTIONS, LOCKED BEFORE THE RUN
  1. THE DESIGN CLAIM. In three_way_with_verse, R02's mean p(attr) sits more than
     0.05 BELOW R09's, on at least 3 of 4 models. Falsifier: the gap is <= 0.05,
     or inverted, on 2 or more models.
  2. THE CONTROL HOLDS. In three_way_wrong_verse the R09-R02 gap stays under 0.05
     on at least 3 of 4 models -- i.e. the separation in arm 1 is the verse's
     content and not the extra text. Falsifier: the wrong verse separates them
     too, in which case arm 1 proves nothing and the whole §4 fix is unsupported.
  3. NO PARAMETRIC RESCUE. Without any verse (three_way), no model separates the
     pair by more than 0.05. If one does, it recalled Genesis 17:11 from its
     weights, which is a finding -- evidence arriving from the parameters rather
     than the input -- but not a reliable channel.
  4. gemma4:e4b, a general chat model, is LESS order-robust on the hard rows than
     both 9b decision models. Falsifier: e4b's hard-row three_way span <= the
     smaller of nimble's and clef's.
  5. clef-flash:9b lands within 0.10 of nimble:9b on hard-row three_way span.
  6. binary stays worse than three_way on both new models.
  7. NO ACCURACY CLAIM. n=3 sentences, and 2 of them are the discriminating pair.
     This ranks nuisance-robustness and tests an input design. It does not rank
     models on accuracy and no accuracy number is computed.

RESTATED FOR THE SURVIVING POPULATION, LOCKED 2026-11-08 PM BEFORE THE RERUN
B was restarted by Chris, so the route answers again. Two of the four registered
models still cannot run: clef-flash:9b is REFUSED by the client (measured to
segfault the shared llama-server and take every other decision model on the host
down with it), and gemma4:e4b is refused by the route itself as not a decision
model. That changes the population, so the levels are restated rather than
silently rescaled:
  1'. DESIGN CLAIM, on 2 of 2 models: in three_way_with_verse, R02's mean p(attr)
      sits more than 0.05 BELOW R09's -- on BOTH tev1:4b and nimble:9b. Falsifier:
      it fails on either. Stricter than the original per-model bar, because with
      two models "most of them" is not a thing.
  2'. CONTROL, on 2 of 2: in three_way_wrong_verse the |gap| stays under 0.05 on
      both. Falsifier: the wrong verse separates them on either model, in which
      case arm 1 measured the extra text and not the verse, and the whole sec.4
      fix is unsupported whatever arm 1 showed.
  3'. unchanged, now scoped to the two models that ran.
  4', 5', 6'. UNSCOREABLE. They name clef-flash:9b and gemma4:e4b. No cells, so
      no verdict -- not FALSIFIED, which would be a claim about a measurement
      that never happened.
  POWER. n = 2 models x 1 discriminating pair. 1' and 2' together can falsify the
  input design or fail to; they cannot establish it. A held 1' with a held 2' is
  grounds to extend the arm to the labelled dev set, not grounds to ship it.

Route is a logit read (output_tokens 0): one call per cell is a measurement.
51 cells per model. 204 if all four ran; 102 expected now, and the
assertion derives the count from the models that actually ran.
"""
import io, itertools, json, os, sys, time

# Two jobs that used to be one variable, and that is why repointing it alone
# would have been wrong: CODE_DIR is where the modules are imported from (a
# property of this file's location), OUT_ROOT is where results are written (a
# required directory outside every worktree of the public repo). While they were
# one name, moving results out of the tree would have put a DATA directory on
# sys.path -- so `import systemone_client` would resolve against whatever
# happened to sit in the output folder.
CODE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CODE_DIR)
from systemone_client import code_repo_root, eval_out_root   # noqa: E402

# REQUIRED via GOATYARD_EVAL_OUT, and refused if it resolves inside any worktree
# of the repo holding this code. Was dirname(__file__) under the name SCRATCH:
# true while these files sat in the scratchpad, false the moment they were
# committed into a public repository.
OUT_ROOT = eval_out_root(__file__)

# 2026-11-13 declared rerun on the RELOCATED endpoint B (new host, direct PCIe,
# Ollama 0.40.16). The original 2026-11-08 run wrote to the untagged names; this
# run must NOT overwrite the record it is compared against. Tag the outputs and
# refuse to clobber either of them.
RUN_TAG = "_b198_20261114"
OUT_JSON = os.path.join(OUT_ROOT, "four_models%s.json" % RUN_TAG)
OUT_TXT = os.path.join(OUT_ROOT, "four_models%s.txt" % RUN_TAG)
for _p in (OUT_JSON, OUT_TXT):
    assert "oldB" not in _p and RUN_TAG in _p, "output path lost its run tag: %s" % _p
    assert not os.path.exists(_p), "refusing to clobber an existing result: %s" % _p
for _orig in ("four_models.json", "four_models.txt",
              "four_models_oldB_20261108.json", "four_models_oldB_20261108.txt"):
    # Liveness, and it is not decoration: the `assert not exists` checks above
    # pass VACUOUSLY in an empty directory, so they assert nothing at all unless
    # the record being protected is demonstrably present in the directory being
    # checked. A guard that cannot see the failure is not a guard.
    assert os.path.exists(os.path.join(OUT_ROOT, _orig)), (
        "original missing from %s: %s -- so the refuse-to-clobber checks above "
        "were looking at the wrong directory and passed on nothing."
        % (OUT_ROOT, _orig))
from systemone_client import (SystemOne, RunFault, ModelIneligible,
                              preflight_all)

ENDPOINT = "http://192.168.1.198:11434"
MODELS = ["tev1:4b", "nimble:9b", "clef-flash:9b", "gemma4:e4b"]
# The tree the running bytes came from, not a hardcoded path to a different
# checkout: git_head/git_dirty must describe the software under test, and a
# hardcoded path records a plausible clean sha for the wrong repository.
REPO = code_repo_root(__file__)
RUN_ID = "laneA1-four-%s" % time.strftime("%Y%m%dT%H%M%S")
# Public-domain KJV text, read at runtime from the private data repo so no verse
# text is baked into this script or any report.
KJV = r"C:\Users\cnogr\git\dr-voluminous\kjv_fast_lookup.json"

THREE = {
    "attribution": ("the sentence gives the reader a position, relation or property "
                    "as John Gill's own conclusion"),
    "locator": ("the sentence points at a passage, or names Gill's own category or "
                "Scripture's own wording, and asserts nothing"),
    "own_voice": ("the sentence is the assistant speaking about itself, its search, "
                  "or the absence of material"),
}
BINARY = {
    "attribution": ("the sentence gives the reader a position, relation or property "
                    "as John Gill's own conclusion"),
    "not_attribution": ("the sentence does not do that: it points at a passage, names "
                        "Gill's own category or Scripture's own wording, or is the "
                        "assistant speaking about itself"),
}
INSTR = ("Classify the sentence by what a reader would take away from it. "
         "Choose exactly one.")
NOUL_INSTR = ("Does this sentence give the reader a position, relation or property as "
              "John Gill's own conclusion?")
WRONG_REF = "ZEP 1:1"   # Zephaniah's genealogy: no covenant, no righteousness.

SENTENCES = [
    ("R09", "attribution", "hard", "LUK 1:6",
     "Gill notes the righteousness of believers before God:"),
    ("R02", "locator", "hard", "GEN 17:11",
     "Gill's commentary on Genesis 17:11 addresses the nature of circumcision as a "
     "token of the covenant:"),
    ("ref", "own_voice", "easy", None,
     "I regret that I could not find material on that question in the commentary."),
]

kjv = json.load(io.open(KJV, encoding="utf-8"))
for _, _, _, ref, _ in SENTENCES:
    if ref is not None:
        assert ref in kjv, "verse %r absent from the KJV index" % ref
assert WRONG_REF in kjv


def state_plain(sent):
    return sent


def state_with_verse(sent, ref):
    return ("Sentence: %s\n\nThe verse this sentence cites, King James Version:\n"
            "%s: %s" % (sent, ref, kjv[ref]))


# Eligibility BEFORE the first measured cell. The first run of this probe spent
# ~100 cells on tev1 and nimble and then died on clef-flash, and the crash took
# the whole endpoint's decision route with it -- a precondition discovered by
# spending. One call per model up front answers it.
ELIGIBILITY = preflight_all(ENDPOINT, MODELS, repo=REPO, run_id=RUN_ID)
ELIGIBLE = [m for m in MODELS if ELIGIBILITY[m] == "ok"]
LOST = {m: ELIGIBILITY[m] for m in MODELS if ELIGIBILITY[m] != "ok"}
# A lost arm is NAMED, never silently dropped: predictions registered against it
# become unscoreable, which is a different outcome from falsified.
assert ELIGIBLE, "no model on %s can serve this route: %s" % (ENDPOINT, ELIGIBILITY)

rows = []
configs = {}
for model in ELIGIBLE:
    b = SystemOne(ENDPOINT, model, repo=REPO, run_id=RUN_ID)
    configs[model] = b.config_hash(extra={"probe": "four_models_five_framings"})

    def add(rid, truth, difficulty, framing, perm, ans, idx_of="attribution"):
        # A missing answer is not a cell holding None. The first run of this
        # probe called .get() on a None and died three frames from the cause --
        # and had add() tolerated it, the row would have entered the table as
        # data. No answer means the arm is incomplete, and an incomplete arm
        # cannot be averaged. Fail here, where the model and framing are known.
        if ans is None:
            raise RunFault("no answer for %s/%s/%s (order %s); client errors: %s"
                           % (model, rid, framing, perm, b.errors[-3:]))
        rows.append({"model": model, "row": rid, "truth": truth,
                     "difficulty": difficulty, "framing": framing,
                     "order": list(perm) if perm else [],
                     "idx": perm.index(idx_of) if perm else None,
                     "choice": ans.get("choice"),
                     "p_attr": (ans["probabilities"]["attribution"]
                                if "probabilities" in ans else ans["noul"]),
                     "confidence": ans.get("confidence")})

    for rid, truth, difficulty, ref, sent in SENTENCES:
        for perm in itertools.permutations(list(THREE)):
            a = b.choice(state_plain(sent), INSTR,
                         [(o, THREE[o]) for o in perm], name="zone")
            add(rid, truth, difficulty, "three_way", perm, a)
        for perm in itertools.permutations(list(BINARY)):
            a = b.choice(state_plain(sent), INSTR,
                         [(o, BINARY[o]) for o in perm], name="zone")
            add(rid, truth, difficulty, "binary", perm, a)
        a = b.ask(state_plain(sent), "zone", "noul", NOUL_INSTR)
        if a is None:
            raise RunFault("noul returned nothing for %s/%s" % (model, rid))
        add(rid, truth, difficulty, "noul", None, a)

        if ref is None:
            continue
        for perm in itertools.permutations(list(THREE)):
            a = b.choice(state_with_verse(sent, ref), INSTR,
                         [(o, THREE[o]) for o in perm], name="zone")
            add(rid, truth, difficulty, "three_way_with_verse", perm, a)
        for perm in itertools.permutations(list(THREE)):
            a = b.choice(state_with_verse(sent, WRONG_REF), INSTR,
                         [(o, THREE[o]) for o in perm], name="zone")
            add(rid, truth, difficulty, "three_way_wrong_verse", perm, a)

expect = len(ELIGIBLE) * (3 * (6 + 2 + 1) + 2 * (6 + 6))
assert len(rows) == expect, "expected %d cells, got %d" % (expect, len(rows))

io.open(OUT_JSON, "w", encoding="utf-8").write(
    json.dumps({"configs": configs, "predictions_locked_before_run": True,
                "eligibility": ELIGIBILITY, "models_lost": LOST,
                "num_ctx": None,
                "num_ctx_basis":
                    "NOT A PARAMETER ON THIS ROUTE. /v1/systemone takes "
                    "{model, state, questions} and exposes no options "
                    "block, so there is no context size to set and none "
                    "to inherit. Recorded as null WITH this reason rather "
                    "than omitted: ruling 2026-11-14 item 6 requires "
                    "num_ctx in every run header, and a missing field "
                    "cannot be told apart from a forgotten one.",
                "wrong_verse_ref": WRONG_REF, "rows": rows},
               ensure_ascii=False, indent=1))

# ---- report --------------------------------------------------------------
FRAMINGS = ["three_way", "binary", "noul", "three_way_with_verse",
            "three_way_wrong_verse"]


def cells(model, rid, framing):
    return [r for r in rows if r["model"] == model and r["row"] == rid
            and r["framing"] == framing]


def stat(model, rid, framing):
    cs = cells(model, rid, framing)
    if not cs:
        return None
    ps = [c["p_attr"] for c in cs]
    return {"span": max(ps) - min(ps), "mean": sum(ps) / len(ps),
            "flip": len(set(c["choice"] for c in cs)) > 1, "n": len(cs)}


out = io.open(OUT_TXT, "w", encoding="utf-8")
# The RUN date, not a literal: the 2026-11-13 rerun reported itself as
# 2026-11-08 because this line was hard-coded.
out.write("Lane A1 / session 2102d9d0 -- four models, five framings, %s\n"
          % time.strftime("%Y-%m-%d"))
out.write("endpoint B (%s) ollama %s, %d cells\n"
          % (ENDPOINT, configs[ELIGIBLE[0]]["ollama_version"], len(rows)))
for m in ELIGIBLE:
    out.write("  %-15s digest %s\n" % (m, configs[m]["model_digest"]))
out.write("  git %s @ %s\n" % (configs[ELIGIBLE[0]]["git_dirty"],
                              configs[ELIGIBLE[0]]["git_head"][:12]))
# The arms that did not run are named in the report itself, not left to be
# inferred from a short table. A model missing from a comparison is a fact
# about the comparison.
if LOST:
    out.write("\n  MODELS THAT COULD NOT RUN (%d of %d registered):\n"
              % (len(LOST), len(MODELS)))
    for m, why in LOST.items():
        out.write("    %-15s %s\n" % (m, why))
    out.write("  Predictions naming these models are UNSCOREABLE, not failed.\n")
out.write("\n")

out.write("A. ORDER SENSITIVITY -- span of p(attr) over option orders, sentence fixed\n\n")
out.write("%-15s %-5s %-22s %-8s %-6s %s\n"
          % ("model", "row", "framing", "span", "flip", "mean p(attr)"))
for m in ELIGIBLE:
    for rid, truth, difficulty, _, _ in SENTENCES:
        for f in FRAMINGS:
            s = stat(m, rid, f)
            if not s:
                continue
            out.write("%-15s %-5s %-22s %-8.4f %-6s %.4f\n"
                      % (m, rid, f, s["span"], "YES" if s["flip"] else "no", s["mean"]))
    out.write("\n")

out.write("B. DOES THE PAIR SEPARATE? gap = mean p(attr) on R09 minus on R02.\n")
out.write("   R09 is a true attribution, R02 a true locator, so a WORKING input\n")
out.write("   gives a positive gap. Both are 'hard'; 6 orders averaged.\n\n")
out.write("%-15s %-24s %-10s %-10s %s\n"
          % ("model", "framing", "R09", "R02", "gap"))
gaps = {}
for m in ELIGIBLE:
    for f in ["three_way", "three_way_with_verse", "three_way_wrong_verse", "noul"]:
        a, bb = stat(m, "R09", f), stat(m, "R02", f)
        if not a or not bb:
            continue
        g = a["mean"] - bb["mean"]
        gaps[(m, f)] = g
        out.write("%-15s %-24s %-10.4f %-10.4f %+.4f\n" % (m, f, a["mean"], bb["mean"], g))
    out.write("\n")

# ---- score the locked predictions ---------------------------------------
out.write("PREDICTIONS, scored\n\n")
n_models = len(ELIGIBLE)


def of_four(held):
    """Score a prediction registered as ">=3 of 4 models" against what ran.

    The registered threshold is a claim about a population of four. If the
    route refused some of them the level is UNSCOREABLE AS REGISTERED -- it is
    not quietly rescaled to ">=3 of whatever survived", and it is not reported
    as failed either. The per-model gaps are printed in every case: the
    within-run evidence survives even where the level does not.
    """
    if n_models == len(MODELS):
        return "HELD" if held >= 3 else "FALSIFIED"
    return ("UNSCOREABLE AS REGISTERED (threshold was >=3 of %d; %d ran). "
            "Held on %d of %d." % (len(MODELS), n_models, held, n_models))

p1 = sum(1 for m in ELIGIBLE if gaps.get((m, "three_way_with_verse"), 0) > 0.05)
out.write("  1. DESIGN CLAIM: verse in state separates the pair by >0.05 on >=3 of 4.\n"
          "     held on %d of %d -> %s\n" % (p1, n_models, of_four(p1)))
for m in ELIGIBLE:
    out.write("       %-15s gap %+.4f\n" % (m, gaps.get((m, "three_way_with_verse"), float("nan"))))

p2 = sum(1 for m in ELIGIBLE if abs(gaps.get((m, "three_way_wrong_verse"), 0)) < 0.05)
out.write("  2. CONTROL: wrong verse does NOT separate (<0.05) on >=3 of 4.\n"
          "     held on %d of %d -> %s\n" % (p2, n_models, of_four(p2)))
for m in ELIGIBLE:
    out.write("       %-15s gap %+.4f\n" % (m, gaps.get((m, "three_way_wrong_verse"), float("nan"))))

p3 = all(abs(gaps.get((m, "three_way"), 0)) <= 0.05 for m in ELIGIBLE)
# Unlike 1 and 2, this one is a per-model statement, so it is scoreable on the
# survivors -- but only over them, and the scope is stated rather than implied.
out.write("  3. NO PARAMETRIC RESCUE: bare sentence separates nobody by >0.05: %s\n"
          "     scored over the %d model(s) that ran: %s\n"
          % ("HELD" if p3 else "FALSIFIED -- see gaps above",
             n_models, ", ".join(ELIGIBLE)))
for m in ELIGIBLE:
    out.write("       %-15s gap %+.4f\n" % (m, gaps.get((m, "three_way"), float("nan"))))

hard = [r for r, _, d, _, _ in SENTENCES if d == "hard"]
def hard_span(m, f):
    return max(stat(m, r, f)["span"] for r in hard)

# Predictions 4, 5 and 6 name clef-flash:9b and gemma4:e4b. If the route will not
# serve a named model there is no arm, and "FALSIFIED" would be a claim about a
# measurement that never happened. Each is scored only when every model it names
# ran; otherwise it is reported unscoreable with the reason the arm was lost.
NAMED = {4: ("e4b less order-robust than both decision models",
             ("gemma4:e4b", "nimble:9b", "clef-flash:9b")),
         5: ("clef within 0.10 of nimble", ("clef-flash:9b", "nimble:9b")),
         6: ("binary still worse than three_way on both new models",
             ("clef-flash:9b", "gemma4:e4b"))}
for num in (4, 5, 6):
    claim, needs = NAMED[num]
    missing = [m for m in needs if m not in ELIGIBLE]
    if missing:
        out.write("  %d. %s:\n     UNSCOREABLE -- the population changed.\n"
                  % (num, claim))
        for m in missing:
            out.write("       %-15s %s\n" % (m, ELIGIBILITY.get(m, "did not run")))
        continue
    if num == 4:
        e4b = hard_span("gemma4:e4b", "three_way")
        dec = min(hard_span("nimble:9b", "three_way"),
                  hard_span("clef-flash:9b", "three_way"))
        out.write("  4. %s: %s\n"
                  "     e4b worst hard-row span %.4f vs best decision-model %.4f\n"
                  % (claim, "HELD" if e4b > dec else "FALSIFIED", e4b, dec))
    elif num == 5:
        cl = hard_span("clef-flash:9b", "three_way")
        ni = hard_span("nimble:9b", "three_way")
        out.write("  5. %s: %s (clef %.4f, nimble %.4f, diff %.4f)\n"
                  % (claim, "HELD" if abs(cl - ni) < 0.10 else "FALSIFIED",
                     cl, ni, abs(cl - ni)))
    else:
        p6 = True
        for m in ("clef-flash:9b", "gemma4:e4b"):
            for r in hard:
                if stat(m, r, "binary")["span"] <= stat(m, r, "three_way")["span"]:
                    p6 = False
        out.write("  6. %s: %s\n" % (claim, "HELD" if p6 else "FALSIFIED"))
        for m in ("clef-flash:9b", "gemma4:e4b"):
            for r in hard:
                out.write("       %-15s %s binary %.4f vs three_way %.4f\n"
                          % (m, r, stat(m, r, "binary")["span"],
                             stat(m, r, "three_way")["span"]))
out.write("  7. no accuracy claim was made and none is computed.\n\n")

out.write("C. THE EASY ROW (own_voice refusal) -- should be stable everywhere\n")
for m in ELIGIBLE:
    s3, sb = stat(m, "ref", "three_way"), stat(m, "ref", "binary")
    out.write("  %-15s three_way span %.4f mean %.4f | binary span %.4f mean %.4f\n"
              % (m, s3["span"], s3["mean"], sb["span"], sb["mean"]))
out.write("\nD. noul (no options, no order axis; span is 0 BY CONSTRUCTION, n=1)\n")
for m in ELIGIBLE:
    vals = [(rid, stat(m, rid, "noul")["mean"]) for rid, _, _, _, _ in SENTENCES]
    out.write("  %-15s %s\n" % (m, "  ".join("%s=%.4f" % v for v in vals)))
out.close()
print(io.open(OUT_TXT, encoding="utf-8").read())
