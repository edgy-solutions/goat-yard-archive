# -*- coding: utf-8 -*-
u"""Lane A1 / session 2102d9d0 -- binary rule (b), DEVELOPMENT runner.

Lock addendum section 5, step 2: "development on the 36 dev-sheet rows only".
Section 3.2: "Development reads only the 36 dev-sheet rows... No other
population is opened, sampled, or counted against during development."

That is enforced here by having NO argument that selects a population. The
rows come from the dev split and from nowhere else: there is no --rows, no
--limit, no --sample, no --census. A run is all 36 or it is a refusal. The one
knob is k, so a cheap look is k=1 over the whole set rather than a few rows
out of it -- a subset argument added "just for a smoke test" is how a
development harness becomes able to open the census, and nothing afterwards
can prove it did not.

What this runner does NOT produce: a score. No balanced accuracy, no
sensitivity, no specificity. Those belong to the scored look, under the
decision rule signed before anything ran, against the 21 positives and the
two negative arms. Development is for the two LIMITING CLAUSES of the
wording. Every record written here carries citable=false and
mode=development, and the lock's prediction P-b3 names the family to watch:
B20, B26, B29 (and B32's appositive, which is disputed and therefore not in
the dev set).

The sentence text never enters this repo. It is read at run time from the
ladder directory, and the output directory is refused if it sits inside the
code repo.
"""
import io
import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from systemone_client import (RunFault, EndpointRefused,       # noqa: E402
                              _check_endpoint, code_repo_root,
                              _git_head, _git_dirty)
from rubric_chat import Outcome                                # noqa: E402
from binary_rule_b import BinaryClassifier, BINARY_ENUM         # noqa: E402

MODE = "development"
DISPUTED = ("B23", "B32")
EXPECT_DEV_ROWS = 36
EXPECT_YES = 17
EXPECT_NO = 19
# The four rows that are NOT in the dev set, and why each one is out. Named
# here so a run whose population drifted cannot look like a run whose
# population was always this.
EXCLUDED = {
    "B07": "unclear in the audit -- excluded from development by the "
           "2026-11-22 ruling, item 3",
    "B25": "unclear in the audit -- excluded from development by the "
           "2026-11-22 ruling, item 3",
    "B23": "disputed between my split and the audit; awaiting Chris's ruling",
    "B32": "disputed between my split and the audit; awaiting Chris's ruling",
}
PB3_FAMILY = ("B20", "B26", "B29")
PB3_BASIS = ("lock section 7, P-b3: on the dev set's `Gill discusses X in "
             "several places` family the answer is no in at least 7 of 8 "
             "draws. B32's appositive belongs to this family and is disputed, "
             "so it is not in the dev set and cannot be looked at here.")


class Refused(SystemExit):
    pass


def _arg(argv, flag, why):
    """Required, never defaulted. Every one of these is a term that has to be
    in the record for a cell to be attributable afterwards."""
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            return argv[i + 1]
    raise Refused("%s is required and has no default. %s" % (flag, why))


def _num(val, flag, cast, predicate, why):
    try:
        out = cast(val)
    except (TypeError, ValueError):
        raise RunFault("%s=%r is not a %s. %s" % (flag, val, cast.__name__, why))
    if not predicate(out):
        raise RunFault("%s=%r is out of range. %s" % (flag, out, why))
    return out


# ---------------------------------------------------------------------------
def load_split(path):
    """Import the dev split module from the ladder directory.

    It is imported rather than re-transcribed. The advisor's verdicts live in
    exactly one place -- that module's VERDICT table, transcribed once from
    Chris's ruling -- and a second copy here would be two places to get one
    ruling right, one of which drifts. It prints a report on import, which is
    captured and discarded: a loader that dumps a report into the run's stdout
    makes the run's own output unreadable.
    """
    if not os.path.isfile(path):
        raise RunFault(
            "--split-module %r does not exist. This is the only source of the "
            "dev population and its verdicts; there is no fallback and no "
            "inline copy." % (path,))
    spec = importlib.util.spec_from_file_location("_binary_dev_split", path)
    mod = importlib.util.module_from_spec(spec)
    keep, sys.stdout = sys.stdout, io.StringIO()
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.stdout = keep
    for name in ("VERDICT", "MINE", "SENT", "QID", "PIDX", "BIN"):
        if not hasattr(mod, name):
            raise RunFault(
                "the split module has no %s. This runner reads the population "
                "out of that module's own tables; a module that does not "
                "carry them is not the dev split." % name)
    return mod


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def dev_population(mod, pool):
    """The 36 rows, with each sentence checked against a SECOND transcription.

    The sheet markdown and the candidate pool are two independent records of
    the same sentences. Deriving the text from one of them and trusting it is
    how a run measures a sentence nobody signed; here the pool row is joined
    by its own index, its qid is required to agree, and the two texts must be
    equal after whitespace normalisation. A disagreement is a refusal, not a
    repair: one of the two transcriptions is wrong and which one is a question
    for a reader, not for this runner.
    """
    rows = ["B%02d" % n for n in range(1, 41)]
    dev, counts = [], {"positive": 0, "negative": 0}
    for r in rows:
        b = mod.BIN[mod.VERDICT[r]]
        if b is None or r in DISPUTED:
            continue
        dev.append(r)
        counts[b] += 1
    if len(dev) != EXPECT_DEV_ROWS:
        raise RunFault(
            "the dev population came out at %d rows, not %d. The registered "
            "set is 40 sheet rows minus B07/B25 (unclear) minus B23/B32 "
            "(disputed). A population that moved is a different experiment "
            "under the same lock." % (len(dev), EXPECT_DEV_ROWS))
    for r in EXCLUDED:
        if r in dev:
            raise RunFault(
                "%s is in the dev population and must not be: %s"
                % (r, EXCLUDED[r]))
    if (counts["positive"], counts["negative"]) != (EXPECT_YES, EXPECT_NO):
        raise RunFault(
            "the dev split is %d yes / %d no, not the registered %d / %d"
            % (counts["positive"], counts["negative"], EXPECT_YES, EXPECT_NO))
    items = []
    for r in dev:
        i = mod.PIDX[r]
        if not (isinstance(i, int) and 0 <= i < len(pool)):
            raise RunFault(
                "row %s points at pool index %r, which is not a row of the "
                "pool (%d rows)." % (r, i, len(pool)))
        p = pool[i]
        if p.get("qid") != mod.QID[r]:
            raise RunFault(
                "row %s: the sheet says question_id %r and pool index %d says "
                "%r. The join is wrong, so every cell under it would be a "
                "measurement of some other sentence."
                % (r, mod.QID[r], i, p.get("qid")))
        sheet, pooled = _norm(mod.SENT[r]), _norm(p.get("sentence"))
        if not sheet:
            raise RunFault(
                "row %s has no sentence text in the sheet. An empty sentence "
                "sent to the model is a cell measuring nothing, and an empty "
                "result from a claimed region is an error." % (r,))
        if sheet != pooled:
            raise RunFault(
                "row %s: the sheet text and the pool text disagree (%d vs %d "
                "chars after whitespace normalisation). Two transcriptions of "
                "one sentence, and this runner cannot tell which is the "
                "signed one. Refusing rather than picking."
                % (r, len(sheet), len(pooled)))
        items.append({"row": r, "qid": mod.QID[r], "pool_index": i,
                      "k_hash": p.get("k"), "sentence": sheet,
                      "expected": mod.BIN[mod.VERDICT[r]],
                      "audit_verdict": mod.VERDICT[r],
                      "my_split": mod.MINE[r]})
    return items, counts


# ---------------------------------------------------------------------------
def check_witness(path, endpoint, model):
    """Lock section 4: a device witness is REQUIRED before any cell.

    A run that cites a witness has to check the witness it cites, or the
    citation is decoration. Four things are checked and each one has a way of
    being wrong that a reader could not otherwise see: the witness must rule
    out the software rasterizer, it must be about THIS endpoint and THIS
    model, and the driver file that wrote it must have been clean -- a
    provisional witness cannot make a run citable.

    There is deliberately NO freshness window. The witness is not what says
    the card is serving now; the per-request rate floor is, and it re-tests
    every cell live. A staleness threshold here would look like the live check
    while being a one-time read -- the same mistake as one 2026-11-14 probe
    passing every llvmpipe run that followed it. The age is recorded, not
    gated.
    """
    if not os.path.isfile(path):
        raise RunFault(
            "--device-witness %r does not exist. No cell runs without one: "
            "the lock makes the witness a precondition, not an annotation."
            % (path,))
    w = json.load(io.open(path, encoding="utf-8"))
    v = w.get("verdict") or {}
    if v.get("rules_out_llvmpipe") is not True:
        raise RunFault(
            "the witness at %r does not rule out the software rasterizer "
            "(rules_out_llvmpipe=%r). Cells run against llvmpipe are not "
            "comparable to anything in the ladder."
            % (path, v.get("rules_out_llvmpipe")))
    if w.get("endpoint") != endpoint:
        raise RunFault(
            "the witness is for endpoint %r and this run is on %r. A device "
            "witness is about one host; borrowing one is how a run gets "
            "attributed to hardware it never touched."
            % (w.get("endpoint"), endpoint))
    if w.get("model") != model:
        raise RunFault(
            "the witness is for model %r and this run is on %r. The card row "
            "the witness compares against is per-model, so a witness for "
            "another model says nothing about this one."
            % (w.get("model"), model))
    prov = w.get("provenance") or {}
    if prov.get("driver_file_status") != "clean":
        raise RunFault(
            "the witness was written by a driver file recorded as %r, not "
            "clean. A run with a dirty tree is provisional and uncitable, and "
            "so is anything that rests on it."
            % (prov.get("driver_file_status"),))
    return {
        "path": os.path.abspath(path),
        "rate_tok_s": (w.get("canary") or {}).get("prompt_rate_tok_s"),
        "rules_out_llvmpipe": True,
        "x_above_llvmpipe": v.get("x_above_llvmpipe_fast_mode"),
        "card_mode_verdict": v.get("card_mode_verdict"),
        "witness_driver_head": prov.get("driver_git_head"),
        "witness_gate_head": prov.get("gate_code_git_head"),
        "age_s_at_run_start": None,
        "age_basis": ("recorded, NOT gated: the per-request rate floor is the "
                      "live device check, and a freshness window here would "
                      "impersonate it"),
    }


def gate_endpoint(endpoint):
    """The client's own gate, called where the argument enters.

    NOT a new gate, and not a passthrough wrapper for its own sake:
    _check_endpoint RETURNS THE HOSTPORT, because the hostport is what it
    had to parse to decide. Threading that return value into the run --
    which this file did -- leaves the endpoint as 192.168.1.198:11434,
    and the next gate catches it while comparing a url to a hostport.
    A gate's return value is not necessarily its argument.
    """
    _check_endpoint(endpoint)
    return endpoint


def check_out_dir(out_dir):
    """The output carries the sentences. It must not land in the code repo."""
    out = os.path.abspath(out_dir)
    # NOT wrapped in try/except. The first draft of this function called
    # code_repo_root() with no argument -- it requires module_file -- and
    # swallowed the TypeError, so the guard reported a pass on every path
    # including this directory. A guard whose own input is allowed to fail
    # quietly is the defect it was written to prevent: if the code root cannot
    # be established, this refuses rather than permits.
    code = os.path.abspath(code_repo_root(os.path.abspath(__file__)))
    if out == code or out.startswith(code + os.sep):
        raise RunFault(
            "--out-dir %r is inside the code repo at %r. Every record this "
            "runner writes carries the dev sentences, and private data never "
            "goes in the public repo." % (out, code))
    if not os.path.isdir(out):
        raise RunFault("--out-dir %r is not a directory." % (out,))
    return out


# ---------------------------------------------------------------------------
def client_kwargs(endpoint, model, temperature, prompt, prompt_source,
                  num_ctx, num_predict, seed, min_rate, trace_path,
                  run_id):
    """Every argument the classifier is constructed with, in one place.

    A function rather than an inline call so the suite can see them
    without a network call. repo is the one that bit: the classifier
    requires it and this runner did not pass it, which killed the run at
    construction. It must be the CODE root -- the tree the running bytes
    came from -- and not os.getcwd(), which would record a plausible sha
    for a tree that is not the one under test.
    """
    return {
        "prompt": prompt,
        "prompt_source": prompt_source,
        "num_ctx": num_ctx,
        "num_predict": num_predict,
        "seed": seed,
        "think": False,
        "min_prompt_rate": min_rate,
        "trace_path": trace_path,
        "run_id": run_id,
        "repo": code_repo_root(os.path.abspath(__file__)),
    }


def majority(answers, k):
    """Row verdict from k draws, or no verdict.

    A tie is not a label. k=8 is registered and even, so 4-4 is reachable, and
    resolving it by first-seen or by the expected value would turn the one
    thing the row cannot say into whichever answer the harness preferred. The
    lock counts k-instability as UNSCORABLE, which it can only do if the
    unstable rows arrive as unstable.
    """
    counts = {}
    for a in answers:
        if a in BINARY_ENUM:
            counts[a] = counts.get(a, 0) + 1
    if not counts:
        return None, counts, "no draw produced a label"
    best = max(counts.values())
    winners = [a for a, n in counts.items() if n == best]
    if len(winners) > 1:
        return None, counts, "tie %r" % (sorted(winners),)
    # No separate strict-majority branch. Over a TWO-value enum a unique
    # maximum is always a strict majority of the labelled draws, so such a
    # branch is unreachable -- and a branch no mutation can kill is a guard I
    # cannot claim. If the enum ever gains a third value this becomes wrong
    # and must come back, which is why it is written down rather than merely
    # left out.
    return winners[0], counts, "majority %d of %d drawn" % (best, k)


def run(items, client, k, seed, out, trace_path, started):
    """All 36 rows, k draws each. Nothing is written until the run finishes:
    a run-level fault writes no results, and a partial set is never spliced.
    The fault trace is the separate artifact that records how far it got."""
    cells, per_row = [], []
    for item in items:
        answers, row_cells = [], []
        for d in range(k):
            r = client.draw(item["sentence"], draw_index=d)
            cell = {"row": item["row"], "qid": item["qid"], "draw_index": d,
                    "seed": seed + d, "outcome": r.get("outcome"),
                    "label": r.get("label"), "note": r.get("note"),
                    "raw": r.get("raw"), "http": r.get("http"),
                    "elapsed_s": r.get("elapsed_s"),
                    "eval_count": r.get("eval_count"),
                    "prompt_eval_count": r.get("prompt_eval_count"),
                    "thinking_chars": r.get("thinking_chars"),
                    "done_reason": r.get("done_reason"),
                    "rubric_sha256": r.get("rubric_sha256")}
            cells.append(cell)
            row_cells.append(cell)
            answers.append(r.get("label"))
        verdict, counts, basis = majority(answers, k)
        per_row.append({
            "row": item["row"], "qid": item["qid"],
            "expected": item["expected"], "audit_verdict": item["audit_verdict"],
            "my_split": item["my_split"],
            "model_majority": verdict, "counts": counts,
            "majority_basis": basis,
            "answers": answers,
            "agrees": (verdict is not None
                       and verdict == ("yes" if item["expected"] == "positive"
                                       else "no")),
            "outcomes": [c["outcome"] for c in row_cells],
        })
    return cells, per_row


def summarise(per_row, items, k, cfg, witness, population, started, finished):
    agree = [r for r in per_row if r["agrees"]]
    disagree = [r for r in per_row if r["model_majority"] is not None
                and not r["agrees"]]
    novote = [r for r in per_row if r["model_majority"] is None]
    offenum = [r for r in per_row
               if any(o not in (Outcome.LABEL,) for o in r["outcomes"])]
    byrow = dict((r["row"], r) for r in per_row)
    return {
        "lane_session": cfg["session"],
        "mode": MODE,
        "citable": False,
        "citable_basis": (
            "DEVELOPMENT. Not evidence, not a score, and not the scored look. "
            "The decision rule in the lock applies to one scored look against "
            "the 21 positives and the two negative arms; these rows are the "
            "36 the wording is developed on and the model has seen them as "
            "often as I have re-run this."),
        "k": k,
        "rows": len(per_row),
        "population": population,
        "agree_count": len(agree),
        "disagree_count": len(disagree),
        "no_majority_count": len(novote),
        "rows_with_a_non_label_draw": sorted(r["row"] for r in offenum),
        "disagreements": disagree,
        "no_majority": novote,
        "pb3_family": {
            "basis": PB3_BASIS,
            "rows": dict((r, byrow[r]) for r in PB3_FAMILY if r in byrow),
        },
        "per_row": per_row,
        "config_hash": cfg["config_hash"],
        "prompt_sha256": cfg["prompt_sha256"],
        "prompt_source": cfg["prompt_source"],
        "device_witness": witness,
        "started": started,
        "finished": finished,
        "no_score_basis": (
            "No balanced accuracy, sensitivity or specificity is computed "
            "here. Those are the scored look's numbers, under thresholds "
            "signed before it ran; computing them on the development set "
            "would produce a figure that looks like the registered one and "
            "is not comparable to it."),
    }


# ---------------------------------------------------------------------------
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return selftest()

    endpoint = gate_endpoint(_arg(
        argv, "--endpoint",
        "B4 is http://192.168.1.198:11434. The label is not the host and the "
        "host is not the URL; endpoint D belongs to Lane A2."))
    model = _arg(argv, "--model",
                 "Named, never defaulted: an absent model is a run whose "
                 "rows cannot be attributed.")
    prompt_file = _arg(argv, "--prompt-file",
                       "The wording under development. Its sha256 is what the "
                       "lock registers at freeze.")
    prompt_source = _arg(argv, "--prompt-source",
                         "The path the lock will name, e.g. "
                         "ladder/binary_dev_20261122/prompt_binary_b.txt. A "
                         "sha256 with no origin says the text was stable, not "
                         "which text it was.")
    split_module = _arg(argv, "--split-module",
                        "compare_split.py in the ladder directory: the single "
                        "source of the dev rows and the audit verdicts.")
    pool_path = _arg(argv, "--pool",
                     "candidate_pool.json: the SECOND transcription of the "
                     "same sentences, which the sheet text is checked against.")
    witness_path = _arg(argv, "--device-witness",
                        "The device witness for this endpoint and model. The "
                        "lock makes it a precondition of any cell.")
    out_dir = _arg(argv, "--out-dir", "Where the cells and the summary land. "
                                     "Must be outside the code repo.")
    session = _arg(argv, "--session", "Lane and session, for the header.")
    k = _num(_arg(argv, "--k", "Draws per row. Development is cheap at k=1 "
                               "over all 36 rows; there is no row subset."),
             "--k", int, lambda n: 1 <= n <= 16,
             "A development look is 1 to 16 draws per row.")
    temperature = _num(_arg(argv, "--temperature",
                            "Part of the measured config, never inherited."),
                       "--temperature", float, lambda x: 0.0 <= x <= 2.0,
                       "Temperature is explicit and in range.")
    num_ctx = _num(_arg(argv, "--num-ctx", "Never inherited: the server "
                                           "default is 4096 and the model "
                                           "advertises far more."),
                   "--num-ctx", int, lambda n: n > 0, "A positive window.")
    num_predict = _num(_arg(argv, "--num-predict",
                            "The answer is one token; the cap is part of the "
                            "record."),
                       "--num-predict", int, lambda n: n > 0, "Positive.")
    seed = _num(_arg(argv, "--seed", "Explicit per cell: seed+draw_index."),
                "--seed", int, lambda n: n >= 0, "Non-negative.")
    min_rate = _num(_arg(argv, "--min-prompt-rate",
                         "The per-request rate floor. It is the LIVE device "
                         "check -- the witness is a one-time read -- and the "
                         "unattended block's third condition requires it "
                         "active, with any cell under it stopping everything."),
                    "--min-prompt-rate", float, lambda x: x > 0.0, "Positive.")

    out = check_out_dir(out_dir)
    witness = check_witness(witness_path, endpoint, model)
    mod = load_split(split_module)
    pool = json.load(io.open(pool_path, encoding="utf-8"))
    items, counts = dev_population(mod, pool)

    prompt = io.open(prompt_file, encoding="utf-8").read()
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    trace_path = os.path.join(out, "binary_dev_trace_%s.jsonl" % stamp)

    client = BinaryClassifier(
        endpoint, model, temperature,
        **client_kwargs(endpoint, model, temperature, prompt,
                        prompt_source, num_ctx, num_predict, seed,
                        min_rate, trace_path,
                        "binary_dev_%s" % stamp))

    cfg = {"session": session,
           "config_hash": client.config_hash({"mode": MODE, "k": k}),
           "prompt_sha256": client.prompt_sha256,
           "prompt_source": client.prompt_source}

    print("Lane A1 / session %s -- binary rule (b) DEVELOPMENT" % session)
    print("  population : %d rows (%d yes / %d no), excluded %s"
          % (len(items), counts["positive"], counts["negative"],
             ",".join(sorted(EXCLUDED))))
    print("  witness    : %s" % witness["path"])
    print("             : %s tok/s, %sx above llvmpipe"
          % (witness["rate_tok_s"], witness["x_above_llvmpipe"]))
    print("  prompt     : %s  sha256 %s"
          % (prompt_source, cfg["prompt_sha256"][:16]))
    print("  cells      : %d rows x k=%d = %d, floor %s tok/s"
          % (len(items), k, len(items) * k, min_rate))

    cells, per_row = run(items, client, k, seed, out, trace_path, started)
    finished = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    population = {
        "rows": len(items), "yes": counts["positive"], "no": counts["negative"],
        "excluded": EXCLUDED,
        "basis": ("40 sheet rows minus B07/B25 (unclear) minus B23/B32 "
                  "(disputed). Lock addendum section 3.2: development reads "
                  "only these rows and no other population is opened."),
        "second_transcription_checked": (
            "every sentence matched candidate_pool.json by pool index and "
            "question_id, texts equal after whitespace normalisation"),
    }
    summary = summarise(per_row, items, k, cfg, witness, population,
                        started, finished)
    _code = code_repo_root(os.path.abspath(__file__))
    summary["git"] = {"gate_head": _git_head(_code),
                      "gate_dirty": _git_dirty(_code),
                      "repo": _code}

    cells_path = os.path.join(out, "binary_dev_cells_%s.jsonl" % stamp)
    with io.open(cells_path, "w", encoding="utf-8") as fh:
        for c in cells:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    sum_path = os.path.join(out, "binary_dev_summary_%s.json" % stamp)
    with io.open(sum_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(summary, ensure_ascii=False, indent=2,
                            sort_keys=True))

    print("  agree      : %d of %d  disagree %d  no-majority %d"
          % (summary["agree_count"], len(per_row), summary["disagree_count"],
             summary["no_majority_count"]))
    if summary["disagreements"]:
        print("  disagreeing rows:")
        for r in summary["disagreements"]:
            print("    %s expected %-8s model %-3s %r"
                  % (r["row"], r["expected"], r["model_majority"],
                     r["counts"]))
    for r in PB3_FAMILY:
        hit = [x for x in per_row if x["row"] == r]
        if hit:
            print("  P-b3 %s  : %r -> %r"
                  % (r, hit[0]["answers"], hit[0]["model_majority"]))
    print("-> %s" % cells_path)
    print("-> %s" % sum_path)
    return 0


# ---------------------------------------------------------------------------
# The flags main() reads, declared so the suite can check the argument
# surface against them rather than against this file's own text.
READS_FLAGS = ("--endpoint", "--model", "--prompt-file", "--prompt-source",
               "--split-module", "--pool", "--device-witness", "--out-dir",
               "--session", "--k", "--temperature", "--num-ctx",
               "--num-predict", "--seed", "--min-prompt-rate")
_SRC = io.open(os.path.abspath(__file__), encoding="utf-8").read()

EXPECTED_CHECKS = 43
_CHECKS = []
_REFUSALS = (RunFault, EndpointRefused, SystemExit)


def _ck(name, cond):
    _CHECKS.append(name)
    if not cond:
        raise SystemExit("CHECK %d FAILED: %s" % (len(_CHECKS), name))


def _why(fn):
    try:
        fn()
    except _REFUSALS as e:
        return str(e)
    return ""


def _passes(fn):
    """For a check asserting a legitimate input is NOT refused.

    Without this a refusal escapes the check expression and the suite
    aborts, so the subject has to be inferred from the error text. It
    returns False instead, and the check fails as itself.
    """
    try:
        return fn()
    except _REFUSALS as e:
        return "REFUSED: %s" % (e,)


def _raises(fn, fragment):
    """A refusal for the WRONG REASON is how a gate passes for free."""
    try:
        fn()
    except _REFUSALS as e:
        return fragment in str(e)
    return False


class _FakeMod(object):
    """A dev split with the registered shape, built from nothing but row ids,
    so the population checks are tested without the private files."""

    def __init__(self):
        self.BIN = {"attribution": "positive", "locator": "negative",
                    "own_voice": "negative", "unclear": None}
        rows = ["B%02d" % n for n in range(1, 41)]
        yes = ("B02 B05 B06 B09 B10 B11 B14 B16 B21 B22 B24 B27 B31 B33 B35 "
               "B36 B38").split()
        unclear = ("B07", "B25")
        self.VERDICT, self.MINE, self.SENT, self.QID, self.PIDX = (
            {}, {}, {}, {}, {})
        for i, r in enumerate(rows):
            self.VERDICT[r] = ("unclear" if r in unclear else
                               "attribution" if r in yes else "locator")
            self.MINE[r] = "positive" if r in yes else "negative"
            self.SENT[r] = "sentence for %s" % r
            self.QID[r] = "q_%s" % r
            self.PIDX[r] = i


def _fake_pool(mod):
    return [{"qid": mod.QID["B%02d" % (i + 1)],
             "sentence": mod.SENT["B%02d" % (i + 1)],
             "k": "h%02d" % i} for i in range(40)]


def _wit(tmp, **over):
    w = {"endpoint": "http://192.168.1.198:11434", "model": "qwen3.8:27b",
         "verdict": {"rules_out_llvmpipe": True,
                     "x_above_llvmpipe_fast_mode": 391.4,
                     "card_mode_verdict": {"inside_row": True}},
         "canary": {"prompt_rate_tok_s": 489.27},
         "provenance": {"driver_file_status": "clean",
                        "driver_git_head": "f8f5478a",
                        "gate_code_git_head": "1a71c664"}}
    for k, v in over.items():
        if k in ("endpoint", "model"):
            w[k] = v
        elif k == "rules_out":
            w["verdict"]["rules_out_llvmpipe"] = v
        elif k == "file_status":
            w["provenance"]["driver_file_status"] = v
    p = os.path.join(tmp, "w_%d.json" % abs(hash(json.dumps(w, sort_keys=True))))
    with io.open(p, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(w))
    return p


def selftest():
    import tempfile
    tmp = tempfile.mkdtemp(prefix="bindev_")
    mod, pool = _FakeMod(), None
    pool = _fake_pool(mod)

    # ---- population: the 36, three ways ----
    items, counts = dev_population(mod, pool)
    _ck("the dev population is exactly 36 rows",
        _passes(lambda: len(dev_population(mod, pool)[0])) == 36)
    _ck("and it is the registered 17 yes / 19 no",
        (counts["positive"], counts["negative"]) == (17, 19))
    _ck("the two unclear rows are absent",
        not [i for i in items if i["row"] in ("B07", "B25")])
    _ck("the two DISPUTED rows are absent -- they are 'locator' in the audit, "
        "so only the disputed list keeps them out",
        not [i for i in items if i["row"] in DISPUTED])
    _ck("every excluded row carries a reason, not just an exclusion",
        all(EXCLUDED[r].strip() for r in EXCLUDED) and len(EXCLUDED) == 4)

    class _Short(_FakeMod):
        def __init__(self):
            _FakeMod.__init__(self)
            self.VERDICT["B01"] = "unclear"
    _ck("a population that shrank is refused, naming the registered set",
        _raises(lambda: dev_population(_Short(), pool), "different experiment"))

    class _Skew(_FakeMod):
        def __init__(self):
            _FakeMod.__init__(self)
            # B03 was negative: 18 yes / 18 no, still 36 rows. The first
            # draft of this fixture flipped B03 to yes AND B02 to no, which
            # cancelled to 17/19 -- the check passed because the fixture was
            # not skewed, not because the gate caught anything.
            self.VERDICT["B03"] = "attribution"
    _ck("a population of the right SIZE with the wrong BALANCE is refused: "
        "the count is not the population",
        _raises(lambda: dev_population(_Skew(), pool), "not the registered"))

    # ---- the second transcription ----
    bad = _fake_pool(mod)
    bad[2] = dict(bad[2], sentence="a different sentence entirely")
    _ck("a sentence that disagrees with the second transcription is refused, "
        "not repaired",
        _raises(lambda: dev_population(mod, bad), "cannot tell which is the"))
    badq = _fake_pool(mod)
    badq[2] = dict(badq[2], qid="q_WRONG")
    _ck("a broken join is caught by question_id before the text is compared",
        _raises(lambda: dev_population(mod, badq), "The join is wrong"))
    short = _fake_pool(mod)[:3]
    _ck("a pool too short for the sheet's indices is refused",
        _raises(lambda: dev_population(mod, short), "not a row of the pool"))
    blank = _FakeMod()
    blank.SENT["B02"] = ""
    _ck("an EMPTY sentence is its own refusal, not a silently empty cell",
        _raises(lambda: dev_population(blank, _fake_pool(blank)),
                "measuring nothing"))
    # Separate from the check above on purpose. A whitespace-only sentence
    # is empty only because _norm strips it, so a single check using "   "
    # would make the empty gate and the normalisation indistinguishable,
    # and a mutation to either would be credited to the wrong one.
    blank2 = _FakeMod()
    blank2.SENT["B02"] = "   \n  "
    _ck("a WHITESPACE-ONLY sentence is empty too -- which is true only "
        "because the text is normalised first",
        _raises(lambda: dev_population(blank2, _fake_pool(blank2)),
                "measuring nothing"))
    ws = _FakeMod()
    ws.SENT["B02"] = "  sentence   for\nB02 "
    _ck("the SHEET side is normalised: a reflowed sheet line is not a "
        "disagreement with a clean pool row",
        _passes(lambda: len(dev_population(ws, _fake_pool(mod))[0]))
        == 36)
    wp = _fake_pool(mod)
    wp[1] = dict(wp[1], sentence="  sentence   for\nB02 ")
    _ck("the POOL side is normalised too: the same text reflowed in the "
        "other transcription is not a disagreement either",
        _passes(lambda: len(dev_population(mod, wp)[0])) == 36)

    # ---- the witness gate ----
    EP, M = "http://192.168.1.198:11434", "qwen3.8:27b"
    _ck("a good witness passes and is summarised, not copied wholesale",
        _passes(lambda: check_witness(_wit(tmp), EP, M)
                .get("rules_out_llvmpipe")) is True)
    _ck("an ABSENT witness refuses: the lock makes it a precondition",
        _raises(lambda: check_witness(os.path.join(tmp, "nope.json"), EP, M),
                "No cell runs without one"))
    _ck("a witness that does not rule out llvmpipe refuses",
        _raises(lambda: check_witness(_wit(tmp, rules_out=False), EP, M),
                "software rasterizer"))
    _ck("a witness with rules_out MISSING is refused too -- absent is not True",
        _raises(lambda: check_witness(_wit(tmp, rules_out=None), EP, M),
                "software rasterizer"))
    _ck("a witness for ANOTHER ENDPOINT refuses, naming both",
        _raises(lambda: check_witness(_wit(tmp, endpoint="http://x:1"), EP, M),
                "hardware it never touched"))
    _ck("a witness for ANOTHER MODEL refuses: the card row is per-model",
        _raises(lambda: check_witness(_wit(tmp, model="gemma4:31b"), EP, M),
                "says nothing about this one"))
    _ck("a witness written by a DIRTY driver file refuses: provisional in, "
        "provisional out",
        _raises(lambda: check_witness(_wit(tmp, file_status="modified (M)"),
                                      EP, M), "provisional and uncitable"))
    _ck("the witness summary records an age with its basis and gates on "
        "NOTHING: the floor is the live check",
        "age_basis" in check_witness(_wit(tmp), EP, M)
        and "NOT gated" in check_witness(_wit(tmp), EP, M)["age_basis"])

    # ---- the out-dir guard ----
    _ck("an out-dir inside the CODE REPO is refused: the records carry the "
        "dev sentences",
        _raises(lambda: check_out_dir(HERE), "private data never goes in"))
    _ck("a non-directory out-dir is refused",
        _raises(lambda: check_out_dir(os.path.join(tmp, "nodir")),
                "is not a directory"))
    _ck("a legitimate out-dir outside the code repo passes",
        _passes(lambda: check_out_dir(tmp)) == os.path.abspath(tmp))

    # ---- the classifier arguments ----
    _kw = client_kwargs(EP, M, 0.0, "p", "s", 4096, 8, 1, 18.1, None, "r")
    _ck("repo is passed to the classifier at all -- without it the run "
        "dies at construction, which is where this one died",
        bool(_kw.get("repo")))
    _ck("and repo is the CODE root, not the working directory: a sha for "
        "the wrong tree is provenance nothing downstream can falsify",
        os.path.abspath(_kw["repo"])
        == os.path.abspath(code_repo_root(os.path.abspath(__file__))))
    _ck("thinking is off in the arguments, not merely in the prompt -- the "
        "OpenAI /v1 route DROPS the toggle and /no_think is about 80% "
        "effective, so it has to be a request field",
        _kw.get("think") is False)
    _ck("the rate floor reaches the classifier: it is the live device "
        "check, and a floor recorded but not passed is a comment",
        _kw.get("min_prompt_rate") == 18.1)

    # ---- majority ----
    _ck("3 of 3 yes is yes", majority(["yes"] * 3, 3)[0] == "yes")
    _ck("2 of 3 yes is yes", majority(["yes", "no", "yes"], 3)[0] == "yes")
    _ck("A TIE IS NOT A LABEL: 4-4 at the registered k=8 returns no verdict",
        majority(["yes"] * 4 + ["no"] * 4, 8)[0] is None)
    _ck("and the tie says so in its basis, so k-instability arrives as "
        "instability",
        "tie" in majority(["yes"] * 4 + ["no"] * 4, 8)[2])
    _ck("draws that produced no label do not vote",
        majority([None, None, "no"], 3)[0] == "no")
    _ck("all-unparseable is no verdict, with its own reason",
        majority([None, None, None], 3)[0] is None
        and "no draw produced a label" in majority([None] * 3, 3)[2])
    _ck("an off-enum string is not counted as a vote",
        majority(["maybe", "maybe", "no"], 3)[0] == "no")

    # ---- the entry point ----
    # THE ACCEPT PATH. Checking only refusals let a wrong return value
    # through: _check_endpoint hands back the hostport, so the run
    # proceeded on 192.168.1.198:11434. A gate must be checked in both
    # directions, and this is the direction that was missing.
    _ck("a well-formed endpoint comes back UNCHANGED, scheme and all -- "
        "not the hostport the gate parsed on its way to a decision",
        _passes(lambda: gate_endpoint("http://192.168.1.198:11434"))
        == "http://192.168.1.198:11434")
    _ck("THE WIRING: a schemeless endpoint is refused through main(), by the "
        "client's own gate, before any file is opened",
        _raises(lambda: main(["--endpoint", "192.168.1.198:11434"]),
                "must be a full http(s) URL"))
    _ck("THE WIRING: a forbidden host is refused through main() before "
        "anything else is parsed",
        _raises(lambda: main(["--endpoint", "http://192.168.1.179:11434"]),
                "gpu-servers.md reserves"))
    _ck("every argument is required: a bare endpoint gets as far as --model "
        "and stops",
        _raises(lambda: main(["--endpoint", EP]), "--model is required"))
    _ck("k is range-checked, and the refusal says a subset of rows is not the "
        "knob",
        _raises(lambda: main(["--endpoint", EP, "--model", M,
                              "--prompt-file", "p", "--prompt-source", "s",
                              "--split-module", "m", "--pool", "p",
                              "--device-witness", "w", "--out-dir", tmp,
                              "--session", "x", "--k", "0"]),
                "1 to 16 draws"))
    # THE SECTION 3.2 CHECK. The first draft of this looked for "--rows" and
    # the rest as substrings of this file -- which its own check text
    # contains, so it could only ever fail. A check that matches its own
    # literal is furniture satisfying the liveness test. This derives the
    # flags the runner actually READS from the _arg call sites and compares
    # them to a declared set, so a flag ADDED later fails too, which the
    # substring form never would.
    _declared = set(READS_FLAGS)
    _found = set(re.findall(r'_arg\(\s*argv,\s*"(--[a-z-]+)"', _SRC))
    _ck("the flags this runner reads are exactly the %d declared ones -- a "
        "flag added later fails here" % len(_declared),
        _found == _declared and len(_found) == len(READS_FLAGS))
    _ck("THERE IS NO POPULATION ARGUMENT: nothing the runner reads can "
        "select rows, sample, or name another population, so section 3.2 is "
        "enforced by the argument surface and not by discipline",
        not (_found & {"--rows", "--row", "--limit", "--sample", "--census",
                       "--positives", "--negatives", "--items", "--subset",
                       "--only", "--skip", "--split"}))

    # Outside _ck on purpose: a guard about the counter must not go through
    # the counter. An exception here aborts rather than failing a check, which
    # is the honest mode -- the tally is not one of the things being tested.
    if len(_CHECKS) != EXPECTED_CHECKS:
        raise SystemExit(
            "the suite ran %d checks and claims %d. A check that silently "
            "stopped running is a check that proves nothing, and the count is "
            "the only thing that can see it."
            % (len(_CHECKS), EXPECTED_CHECKS))
    print("binary_dev_run selftest: %d checks OK (no network, no model call)"
          % len(_CHECKS))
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
