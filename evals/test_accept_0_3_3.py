#!/usr/bin/env python
"""Born-tests for `accept_0_3_3.py` -- the acceptance script, exercised.

    python evals/test_accept_0_3_3.py

No cluster, no network. Two kinds of check:

1. **Anti-drift.** The script hard-codes three things that live somewhere else:
   the SID regex (backend/main.py) and the two image digests
   (charts/goat-yard-archive/values-frontend.yaml). A copied constant that
   silently diverges from its source is how an acceptance script comes to accept
   a release other than the one being shipped. These checks make the copy fail
   loudly rather than quietly describe the wrong artefact.

2. **Behaviour of the witness predicates.** `witness_draw` decides whether a
   draw is a release failure. 0.3.2's acceptance script had no tests at all, and
   an unexercised acceptance script is a gate whose PASS asserts nothing
   demonstrated. Each refusal branch is driven here, including the two that
   exist to stop a VACUOUS pass (empty context, no cited SID).
"""
from __future__ import annotations

import ast
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import accept_0_3_3 as acc  # noqa: E402

EXPECTED_CHECKS = 98
checks = []


def check(name: str, got, want) -> None:
    checks.append((name, got == want, got, want))


def read(rel: str) -> str:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


# --- 1. anti-drift: the copied constants still match their sources ----------
main_py = read("backend/main.py")
bot_py = read("backend/bot.py")


def _module_assigns(tree, name):
    out = []
    for n in tree.body:
        if isinstance(n, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
                out.append(n)
        elif isinstance(n, ast.AnnAssign):
            if isinstance(n.target, ast.Name) and n.target.id == name and n.value:
                out.append(n)
    return out


def _eval_node(node, ns):
    return eval(compile(ast.Expression(node.value), "<source>", "eval"), ns)


def _module_funcs(tree, name):
    return [n for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == name]


def _body_dump(fn):
    body = list(fn.body)
    if (body and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        body = body[1:]
    return ast.dump(ast.Module(body=body, type_ignores=[]))


main_tree = ast.parse(main_py)
bot_tree = ast.parse(bot_py)

# a probe that misses must fail, not pass: each source is found exactly once
_m_label = _module_assigns(main_tree, "_SID_LABEL")
_m_re = _module_assigns(main_tree, "_SID_IN_ANSWER_RE")
check("backend/main.py assigns _SID_LABEL exactly once (the probe did not miss)",
      len(_m_label), 1)
check("backend/main.py assigns _SID_IN_ANSWER_RE exactly once (the probe did not "
      "miss)", len(_m_re), 1)
_main_label = _main_re = None
if len(_m_label) == 1 and len(_m_re) == 1:
    _main_label = _eval_node(_m_label[0], {"re": re})
    _main_re = _eval_node(_m_re[0], {"re": re, "_SID_LABEL": _main_label})
check("acc._SID_LABEL is still backend/main.py's _SID_LABEL",
      acc._SID_LABEL == _main_label and _main_label is not None, True)
check("SID_RE is still backend/main.py's pattern",
      _main_re is not None and acc.SID_RE.pattern == _main_re.pattern, True)

_b_max = _module_assigns(bot_tree, "MAX_CITE_RANGE")
_b_parse = _module_assigns(bot_tree, "_CITE_LABEL_PARSE_RE")
check("backend/bot.py assigns MAX_CITE_RANGE exactly once", len(_b_max), 1)
check("backend/bot.py assigns _CITE_LABEL_PARSE_RE exactly once",
      len(_b_parse), 1)
_bot_max = _bot_parse = None
if len(_b_max) == 1 and len(_b_parse) == 1:
    _bot_max = _eval_node(_b_max[0], {"re": re})
    _bot_parse = _eval_node(_b_parse[0], {"re": re})
check("MAX_CITE_RANGE is still backend/bot.py's value",
      _bot_max is not None and acc.MAX_CITE_RANGE == _bot_max, True)
check("_CITE_LABEL_PARSE_RE is still backend/bot.py's pattern",
      _bot_parse is not None
      and acc._CITE_LABEL_PARSE_RE.pattern == _bot_parse.pattern, True)

_b_any = _module_assigns(bot_tree, "_ANY_CITE_RE")
_b_sign = _module_assigns(bot_tree, "_CITE_SIGN_RE")
check("backend/bot.py assigns _ANY_CITE_RE exactly once", len(_b_any), 1)
check("backend/bot.py assigns _CITE_SIGN_RE exactly once", len(_b_sign), 1)
_bot_any = _bot_sign = None
if len(_b_any) == 1 and len(_b_sign) == 1:
    _bot_any = _eval_node(_b_any[0], {"re": re})
    _bot_sign = _eval_node(_b_sign[0], {"re": re})
check("_ANY_CITE_RE is still backend/bot.py's pattern",
      _bot_any is not None and acc._ANY_CITE_RE.pattern == _bot_any.pattern, True)
check("_CITE_SIGN_RE is still backend/bot.py's pattern",
      _bot_sign is not None and acc._CITE_SIGN_RE.pattern == _bot_sign.pattern, True)

_bot_fn = _module_funcs(bot_tree, "expand_cite_labels")
_acc_fn = _module_funcs(ast.parse(read("evals/accept_0_3_3.py")),
                        "expand_cite_labels")
check("backend/bot.py defines expand_cite_labels exactly once", len(_bot_fn), 1)
check("evals/accept_0_3_3.py defines expand_cite_labels exactly once",
      len(_acc_fn), 1)
check("expand_cite_labels body (docstring aside) is still backend/bot.py's",
      len(_bot_fn) == 1 and len(_acc_fn) == 1
      and _body_dump(_bot_fn[0]) == _body_dump(_acc_fn[0]), True)

vf = read("charts/goat-yard-archive/values-frontend.yaml")
check("API_DIGEST matches the prod chart pin", acc.API_DIGEST in vf, True)
check("UI_DIGEST matches the prod chart pin", acc.UI_DIGEST in vf, True)

# --- the deployable frame -------------------------------------------------
# Measured 2026-11-29 by rendering the chart under both release names:
#   prod : name=gya-frontend-api  instance=gya-frontend
#   test : name=gya-frontend-api  instance=gya-frontend-test
# The NAMES are identical, because values-frontend.yaml:14 sets
# fullnameOverride "gya-frontend". So the instance label is the whole
# discriminator, and these checks exist because a selector built from a
# literal would have matched prod-shaped pods in whichever namespace it was
# pointed at and reported PASSes about the wrong cluster.
check("both frames are declared", sorted(acc.ENVIRONMENTS), ["prod", "test"])
check("the two frames differ by INSTANCE, which is the only discriminator",
      acc.ENVIRONMENTS["prod"]["instance"]
      != acc.ENVIRONMENTS["test"]["instance"], True)
check("...and by namespace",
      acc.ENVIRONMENTS["prod"]["namespace"]
      != acc.ENVIRONMENTS["test"]["namespace"], True)
check("no literal instance= survives in the selector (that was the bug)",
      'app.kubernetes.io/instance=gya-frontend"' in read("evals/accept_0_3_3.py"),
      False)
check("the selector interpolates the resolved INSTANCE",
      "% (selector_name, INSTANCE)" in read("evals/accept_0_3_3.py"), True)

# THE PIN COMMIT CANNOT BE HALF-DONE. The gate's test digests and the
# chart's test pins move together or this fails. Asserted in BOTH
# directions: a guard that only notices one of the two accidents is a guard
# against one accident.
vt = read("charts/goat-yard-archive/values-test.yaml")
if acc.TEST_API_DIGEST:
    check("TEST_API_DIGEST matches the gya-test chart pin",
          acc.TEST_API_DIGEST in vt, True)
    check("TEST_UI_DIGEST matches the gya-test chart pin",
          acc.TEST_UI_DIGEST in vt, True)
else:
    # Unpinned gate. Then the CHART must still carry the 0.3.3 pins -- if it
    # has been repinned to 0.3.4 while these constants stayed empty, the
    # gate would refuse a frame the cluster is already running, or worse be
    # "fixed" by deleting the refusal.
    check("gate unpinned for test, so the chart must still carry the 0.3.3 "
          "api pin -- otherwise the pin commit was half done",
          acc.API_DIGEST in vt, True)
    check("...and the 0.3.3 ui pin",
          acc.UI_DIGEST in vt, True)
check("...and the chart really pins by digest (the probe did not miss)",
      vf.count("digest:") >= 2, True)

api_dep = read("charts/goat-yard-archive/templates/api-deployment.yaml")
# The reason item 3 reads the container's environment instead of the pod spec.
# If this ever becomes false, the comment in accept_0_3_3.py is wrong and the
# cheaper jsonpath probe becomes available.
check("the api container still gets the flag via envFrom, not explicit env",
      "envFrom" in api_dep and "GILL_STRUCTURED_ANSWER" not in api_dep, True)
# INVERTED for 0.3.4, with the commit named. Through 0.3.3 this asserted
# that api-deployment.yaml carried NO checksum/config -- D-007 unfixed, and
# the stated reason item 3 reads the container's own environment. 7f68d52
# fixed D-007 on both consumers, so the old assertion FAILED when this
# born-test was next run, which is the whole point of pinning a
# precondition instead of writing it in a comment. Item 3 is unchanged:
# "the deployment rolled" and "this process started with that value" are
# different claims, and only the container's environment answers the second.
check("api-deployment.yaml now carries checksum/config -- D-007 is FIXED "
      "on 0.3.4 (7f68d52)", "checksum/config" in api_dep, True)
check("...and checksum/secret with it, the other half of 7f68d52",
      "checksum/secret" in api_dep, True)

# D-010. REGRET_PREFIX is a COPY of the sentence backend/structured_answer.py
# owns; the chapter item uses it as a denylist, so a drifted copy would make
# that item pass on silence.
sa_py = read("backend/structured_answer.py")
check("one of REGRET_PREFIXES is still backend/structured_answer.py's sentence",
      any(p in sa_py for p in acc.REGRET_PREFIXES), True)
check("...and structured_answer.py really defines the template (the probe "
      "did not miss)", "FLAT_REFUSAL_TEMPLATE" in sa_py, True)

# RANGE_EXPECT and CHAPTER_KIND are DERIVED from the module that decides
# them, not restated beside it. If backend/verse_ref_query.py changes the
# ref spelling or the refusal kind, the gate is describing a release that no
# longer exists and these two checks say so.
sys.path.insert(0, os.path.join(ROOT, "backend"))
import verse_ref_query as vrq  # noqa: E402

check("RANGE_EXPECT is what backend/verse_ref_query.py actually enumerates "
      "for the range query",
      vrq.parse_verse_query(acc.RANGE_QUERY).refs, acc.RANGE_EXPECT)
try:
    vrq.parse_verse_query(acc.CHAPTER_QUERY)
    _chapter_kind = None       # it did not refuse at all
except vrq.VerseQueryRefused as _exc:
    _chapter_kind = _exc.kind
check("CHAPTER_KIND is the kind backend/verse_ref_query.py raises for the "
      "chapter query", _chapter_kind, acc.CHAPTER_KIND)


# --- 2. context_sids ------------------------------------------------------
def doc(answer="x", sids=("ABC_S1",), verified=True, refused=False, key="sentence_id"):
    return {
        "answer": answer,
        "verified": verified,
        "refused": refused,
        "evidence": [{"sentence_data": [{key: s} for s in sids]}],
    }


check("context_sids reads sentence_id",
      acc.context_sids(doc(sids=("ABC_S1", "ABC_S2"))), {"ABC_S1", "ABC_S2"})
check("context_sids also reads the `sid` spelling",
      acc.context_sids(doc(sids=("ABC_S9",), key="sid")), {"ABC_S9"})
check("context_sids strips brackets",
      acc.context_sids(doc(sids=("[ABC_S3]",))), {"ABC_S3"})
check("context_sids on a response with no evidence is EMPTY, not an error",
      acc.context_sids({"evidence": []}), set())


# --- 3. witness_draw, branch by branch -----------------------------------
fault, obs = acc.witness_draw(doc(answer="Gill says [ABC_S1] plainly.",
                                  sids=("ABC_S1", "ABC_S2")))
check("a clean draw is no fault", fault, None)
check("...and the observation records what was cited", obs["cited"], ["ABC_S1"])

fault, _ = acc.witness_draw(doc(
    answer="Error generating answer: litellm.AuthenticationError"))
check("a D-006 error string in `answer` is a FAULT, not a 200",
      fault is not None and "D-006" in fault, True)

# The two vacuous-pass guards. Without them `cited <= context` is 0 <= 0.
fault, _ = acc.witness_draw({"answer": "[ABC_S1]", "verified": True,
                             "evidence": []})
check("empty retrieved context is a FAULT (the subset check would pass on "
      "nothing)", fault is not None and "pass on nothing" in fault, True)

fault, _ = acc.witness_draw(doc(answer="I cannot answer from Gill.",
                                refused=True))
check("an answer citing no SID is a FAULT", fault is not None and
      "cites no sentence id" in fault, True)

fault, _ = acc.witness_draw(doc(answer="see [ZZZ_S7]", sids=("ABC_S1",)))
check("a cited SID absent from the context is a FAULT naming ADR-0006",
      fault is not None and "ADR-0006" in fault, True)

fault, _ = acc.witness_draw(doc(answer="Gill says [ABC_S1].", verified=False))
check("verified=False is a FAULT even when every cited SID resolves",
      fault is not None and "verified=False" in fault, True)

# F5: a chapter-end label is mixed case (NUMBERS_10_End_S1). The verifier in
# backend/main.py reads it, so this copy must too: an answer citing only one is
# a clean draw, not "cites no sentence id".
fault, obs = acc.witness_draw(doc(answer="Gill says [NUMBERS_10_End_S1].",
                                  sids=("NUMBERS_10_End_S1",)))
check("an answer citing only a chapter-end label is a clean draw (F5)", fault, None)
check("...and that label is recorded as cited", obs["cited"], ["NUMBERS_10_End_S1"])

# F22: groups, ranges, mixed case, padding. A range "S1-S2" is zero-padded to
# at least two digits by expand_cite_labels, so the context must hold ABC_S01
# and ABC_S02 (not ABC_S1, ABC_S2) for it to resolve.
fault, obs = acc.witness_draw(doc(answer="Gill says [ABC_S1, ABC_S2].",
                                  sids=("ABC_S1", "ABC_S2")))
check("a group [ABC_S1, ABC_S2] is a clean draw", fault, None)
check("...and both labels are listed as cited", obs["cited"],
      ["ABC_S1", "ABC_S2"])

fault, obs = acc.witness_draw(doc(answer="Gill says [ABC_S1-S2].",
                                  sids=("ABC_S01", "ABC_S02")))
check("a range [ABC_S1-S2] is clean when the context holds the padded labels",
      fault, None)
check("...and the range is listed expanded and padded", obs["cited"],
      ["ABC_S01", "ABC_S02"])

fault, _ = acc.witness_draw(doc(answer="Gill says [ABC_S1-S2].",
                                sids=("ABC_S1", "ABC_S2")))
check("...but a range against UNPADDED context labels is a FAULT (exact "
      "spelling)", fault is not None and "cited_sid_not_in_context" in fault,
      True)

fault, obs = acc.witness_draw(doc(answer="Gill says [NUMBERS_10_End_S01].",
                                  sids=("NUMBERS_10_End_S01",)))
check("a mixed-case chapter-end label is a clean draw", fault, None)
check("...and it is listed as written", obs["cited"], ["NUMBERS_10_End_S01"])

fault, obs = acc.witness_draw(doc(answer="Gill says [ ABC_S1 ].",
                                  sids=("ABC_S1",)))
check("a padded bracket [ ABC_S1 ] is a clean draw", fault, None)
check("...and the padding is not part of the label", obs["cited"], ["ABC_S1"])

fault, obs = acc.witness_draw(doc(answer="Gill says [ABC_S3-S1].",
                                  sids=("ABC_S1", "ABC_S2", "ABC_S3")))
check("an unreadable bracket (reversed range) is a FAULT, not a pass",
      fault is not None and "cited_sid_not_in_context" in fault, True)
check("...and the unreadable text is what is listed as cited", obs["cited"],
      ["ABC_S3-S1"])

for _ans in ("Gill says [ABC_S01]. Also [ABC_S01 XYZ_S09].",
             "Gill says [ABC_S01]. Also [ABC_S01,].",
             "Gill says [ABC_S01]. Also [ABC_S01,,XYZ_S09].",
             "Gill says [ABC_S01]. Also [ABC_S01 - S02].",
             "Gill says [ABC_S01]. Also [ABC_S01-S02-S03]."):
    fault, _ = acc.witness_draw(doc(answer=_ans, sids=("ABC_S01", "ABC_S02")))
    check("a bracket only bot.py reads (%s) is a FAULT" % _ans,
          fault is not None and "cited_sid_not_in_context" in fault, True)

fault, _ = acc.witness_draw(doc(answer="Gill says [ABC_S01]. See [Vol 1, p. 900] "
                                       "and [End_note].",
                                sids=("ABC_S01", "ABC_S02")))
check("a bracket with no _S<digit> is not a citation: clean draw", fault, None)


# --- 4. image_id_check: an empty selector must FAIL, not pass -------------
class FakeRun:
    def __init__(self, stdout="", returncode=0, stderr="", fault=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr
        self.fault = fault


def with_kubectl(stdout, returncode=0, fault=""):
    original, acc.results[:] = acc.kubectl, []
    acc.kubectl = lambda *a, **k: FakeRun(stdout, returncode, "", fault)
    try:
        acc.image_id_check("probe", "gya-frontend-api", acc.API_REPO, acc.API_DIGEST)
        return acc.results[-1][1]
    finally:
        acc.kubectl = original
        acc.results[:] = []


check("no pod matching the selector FAILS (a probe that misses passes on "
      "nothing)", with_kubectl(""), False)
check("a pod on the wrong digest FAILS",
      with_kubectl("pod-a ghcr.io/x/backend@sha256:deadbeef|"), False)
check("a pod on the signed digest PASSES",
      with_kubectl("pod-a ghcr.io/x/backend@" + acc.API_DIGEST + "|"), True)


# --- 5. the decode layer: the cp1252 crash, and the None stream ----------
# 2026-11-15, prod, item 5: `text=True` with no encoding= decoded with the
# platform codec (cp1252 here) and raised on byte 0x9d. Items 5 and 6 got no
# verdict at all on a release that was already live.
check("a UTF-8 curly quote decodes -- its third byte 0x9d is the byte that "
      "killed the prod run under cp1252",
      acc.decode("Gill\u201ds word".encode("utf-8"), "stdout"),
      ("Gill\u201ds word", ""))

text, fault = acc.decode(b"\xff\xfe\x00bad", "stdout")
check("undecodable output is a FAULT naming the byte, not an exception",
      fault.startswith("stdout is not valid UTF-8: byte 0xff at offset 0"), True)
check("a decode fault yields empty text, never a repaired string", text, "")
check("the fault says the platform codec was NOT used as a fallback",
      "platform codec" in fault, True)

text, fault = acc.decode(None, "stdout")
check("a None stream is a FAULT, not an empty string", bool(fault), True)
check("the None fault distinguishes itself from empty",
      "not the same as" in fault, True)
check("a None stream still yields a str, so r.stdout.strip() cannot crash",
      text, "")

r = acc.run(["gya-no-such-binary-exists"])
check("an absent binary is a fault naming PATH, and stdout is str",
      (bool(r.fault), r.stdout, r.stderr), (True, "", ""))

r = acc.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=2)
check("a timeout is a fault, not a raise, and both streams are str",
      (bool(r.fault), isinstance(r.stdout, str), isinstance(r.stderr, str)),
      (True, True, True))
check("the timeout fault says partial output is not a verdict",
      "not a verdict" in r.fault, True)

r = acc.run([sys.executable, "-c",
             "import sys; sys.stdout.buffer.write(b'\\xff\\xfe')"])
check("a real subprocess emitting undecodable bytes returns a fault instead "
      "of raising inside subprocess.run", bool(r.fault), True)


# --- 6. a fault is NOT OBSERVABLE at the call sites, never a FAIL --------
check("image_id_check records NOT OBSERVABLE (None) on a fault, because a "
      "stream this script cannot read is not cluster drift",
      with_kubectl("", fault="stdout was never captured (None)"), None)

original = acc.kubectl
try:
    acc.kubectl = lambda *a, **k: FakeRun("", 0, "", "boom")
    status, text, fault = acc.in_pod_http("/health/stages")
    check("in_pod_http returns status None when it never reached the endpoint, "
          "so no caller can compare it to 200", status, None)
    check("in_pod_http carries the reason up", "boom" in fault, True)
finally:
    acc.kubectl = original


# --- 7. the defect cannot come back by source -----------------------------
# Comments and docstrings in accept_0_3_3.py NAME the defect, so the assertion
# is made over code tokens with COMMENT and STRING dropped -- a comment
# documenting a fix matches an assert forbidding it (2026-11-14, four times in
# one session).
import tokenize  # noqa: E402

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "accept_0_3_3.py"), "rb") as _fh:
    _code = " ".join(t.string for t in tokenize.tokenize(_fh.readline)
                     if t.type not in (tokenize.COMMENT, tokenize.STRING))

check("no `text=True` survives in code (prose about it does)",
      "text = True" in _code, False)
check("no `capture_output` survives in code", "capture_output" in _code, False)
check("the explicit decode call is in code, not only in a comment (the "
      "encoding literal is a STRING token and dropped here)",
      "raw . decode" in _code, True)

# --- 8. the D-010 items, driven through main() with the cluster replaced --
#
# accept_0_3_3.py's items live inside main(), so the only honest way to
# exercise one is to call main() and stub what it talks to. Re-deriving the
# behaviour from the source would pass while dispatch did the opposite.
import io  # noqa: E402
import json  # noqa: E402


def ev(ref, cid, printed):
    return {"verse_ref": ref, "chunk_id": cid, "printed_page": printed,
            "citation": "[Vol 1, p. %s]" % printed, "content": "Gill ..."}


GOOD_RANGE = {"answer": "Gill on Numbers 6:4 and 6:5 ...", "refused": False,
              "unsupported_query": None, "verified": True,
              "evidence": [ev("NUMBERS 6:4", "c1", 730),
                           ev("NUMBERS 6:5", "c2", 731)]}

GOOD_CHAPTER = {"answer": "A whole chapter is not supported yet: Numbers 6. "
                          "Ask for a verse (Numbers 6:1) or a range inside "
                          "the chapter (Numbers 6:1-5).",
                "refused": True, "unsupported_query": "chapter",
                "verified": False, "evidence": []}

# The response gya-test actually served on 2026-11-29, for BOTH "num 6:4-5"
# and "num 6": twelve chunks, none of them from Numbers, plus the stock
# refusal sentence. This is the defect, in a fixture.
AS_MEASURED = {
    "answer": acc.REGRET_PREFIX + " from the Doctor's writings do not "
              "appear to address this specific inquiry.",
    "refused": True, "unsupported_query": None, "verified": False,
    "evidence": [ev(r, "x%d" % i, 100 + i) for i, r in enumerate(
        ["EXODUS 23:5", "EXODUS 38:24", "GENESIS 18:28", "GENESIS 25:13",
         "LEVITICUS 15:1", "LUKE 9:50", "MARK 10", "MATTHEW 18:4"])]}

REVERSED_RANGE = dict(GOOD_RANGE,
                      evidence=[ev("NUMBERS 6:5", "c2", 731),
                                ev("NUMBERS 6:4", "c1", 730)])

DUPLICATED_RANGE = dict(GOOD_RANGE,
                        evidence=[ev("NUMBERS 6:4", "c1", 730),
                                  ev("NUMBERS 6:5", "c1", 731)])

SILENT_CHAPTER = dict(GOOD_CHAPTER, unsupported_query=None)


def drive(g, responses, argv=("--env", "prod", "--skip-witness")):
    """Run g['main'] with kubectl and in_pod_http replaced; return the
    (name, ok, detail) tuple of the D-010 item.

    `g` is a module __dict__, so the same driver works on the real module
    and on a mutated copy of its source.
    """
    saved = {k: g.get(k) for k in ("kubectl", "in_pod_http")}
    g["results"][:] = []

    def fake_kubectl(*a, **k):
        return FakeRun("", 1, "", "no cluster in a born-test")

    def fake_http(path, method="GET", body=None, timeout=120):
        if path == "/health/stages":
            return 200, json.dumps({"stages": {"retrieval": True},
                                    "not_observable": ["answer",
                                                       "verifier"]}), ""
        body = body or {}
        if body.get("debug"):
            return 403, "GYA_DEBUG_STAGES is 0", ""
        r = responses.get(body.get("query"))
        if r is None:
            raise AssertionError("the item asked for %r, which this case "
                                 "does not answer" % (body.get("query"),))
        if isinstance(r, tuple):
            return r
        return 200, json.dumps(r), ""

    g["kubectl"], g["in_pod_http"] = fake_kubectl, fake_http
    buf, out = io.StringIO(), sys.stdout
    sys.stdout = buf
    try:
        g["main"](list(argv))
    finally:
        sys.stdout = out
        g.update(saved)
        items = [r for r in g["results"] if r[0].startswith("D-010")]
        g["results"][:] = []
    assert len(items) == 1, ("the D-010 item did not run exactly once: %r"
                             % (items,))
    return items[0]


ok = drive(vars(acc), {acc.RANGE_QUERY: GOOD_RANGE,
                       acc.CHAPTER_QUERY: GOOD_CHAPTER})
check("a served range and a named refusal PASS", ok[1], True)
check("...and the PASS message names both verses it served",
      "NUMBERS 6:4" in ok[2] and "NUMBERS 6:5" in ok[2], True)

bad = drive(vars(acc), {acc.RANGE_QUERY: AS_MEASURED,
                        acc.CHAPTER_QUERY: GOOD_CHAPTER})
check("D-010 AS MEASURED on gya-test FAILS the gate", bad[1], False)
check("...and the message shows the books it wrongly returned",
      "EXODUS 23:5" in bad[2], True)

rev = drive(vars(acc), {acc.RANGE_QUERY: REVERSED_RANGE,
                        acc.CHAPTER_QUERY: GOOD_CHAPTER})
check("the right two verses in the WRONG order FAIL -- \"in order\" is "
      "part of the claim", rev[1], False)

dup = drive(vars(acc), {acc.RANGE_QUERY: DUPLICATED_RANGE,
                        acc.CHAPTER_QUERY: GOOD_CHAPTER})
check("one chunk returned twice FAILS", dup[1], False)

sil = drive(vars(acc), {acc.RANGE_QUERY: GOOD_RANGE,
                        acc.CHAPTER_QUERY: SILENT_CHAPTER})
check("a chapter refusal that does not NAME itself FAILS", sil[1], False)

loud = drive(vars(acc), {acc.RANGE_QUERY: GOOD_RANGE,
                         acc.CHAPTER_QUERY: AS_MEASURED})
check("the chapter defect as measured (12 chunks + the stock sentence) "
      "FAILS", loud[1], False)

lim = drive(vars(acc), {acc.RANGE_QUERY: (429, "rate limited", ""),
                        acc.CHAPTER_QUERY: GOOD_CHAPTER})
check("a 429 is NOT OBSERVABLE, never a pass and never a FAIL", lim[1],
      None)

flt = drive(vars(acc), {acc.RANGE_QUERY: (0, "", "kubectl is not there"),
                        acc.CHAPTER_QUERY: GOOD_CHAPTER})
check("a probe fault is NOT OBSERVABLE", flt[1], None)

# --- the frame is named, or the run does not start ------------------------
import argparse  # noqa: E402


class _ReachedCluster(Exception):
    """main() got past the refusals and tried to run kubectl."""


def run_main(argv):
    """Call the real main() with argv and return (exit_code, stdout).

    acc.run is replaced so that no born-test can reach a cluster. Getting
    that far is not an error in itself -- a PINNED frame is SUPPOSED to
    proceed to the first kubectl -- so it is reported as the code "REACHED"
    and every case states which outcome it expects. Reaching a cluster
    SILENTLY stays impossible: no case accepts "REACHED" without saying so.
    """
    import contextlib
    buf = io.StringIO()
    saved = acc.run

    def _no(*a, **k):
        raise _ReachedCluster(repr(a))

    acc.run = _no
    try:
        with contextlib.redirect_stdout(buf):
            try:
                code = acc.main(list(argv))
            except SystemExit as exc:
                code = exc.code
            except _ReachedCluster:
                code = "REACHED"
    finally:
        acc.run = saved
    return code, buf.getvalue()


with open(os.devnull, "w") as _dn:
    import contextlib
    with contextlib.redirect_stderr(_dn):
        no_env = run_main(["--skip-witness", "--skip-range"])
check("a run with NO --env exits 2 and never reaches the cluster",
      no_env[0], 2)

unpinned = run_main(["--env", "test", "--skip-witness", "--skip-range"])
# TWO checks in EACH branch, deliberately, so that EXPECTED_CHECKS does not
# move when the pin lands. An asymmetric branch would have dropped the total
# by one on the pin commit and fired the count guard as a false alarm -- and
# a count cannot tell a lost check from the other branch running.
if acc.TEST_API_DIGEST:
    check("test frame IS pinned, so --env test resolves and PROCEEDS "
          "to the first kubectl instead of refusing",
          unpinned[0], "REACHED")
    check("...and the header it printed names the gya-test frame, not prod",
          "namespace=gya-test" in unpinned[1]
          and "instance=gya-frontend-test" in unpinned[1], True)
else:
    check("an unpinned frame REFUSES with exit 3 before touching the cluster",
          unpinned[0], 3)
    check("...and the refusal says WHY an empty digest is not a wildcard",
          "substring of every imageID" in unpinned[1], True)

skp = drive(vars(acc), {}, argv=("--env", "prod", "--skip-witness",
                                 "--skip-range"))
check("--skip-range records NOT OBSERVABLE and serves nothing", skp[1],
      None)

# The ordering assertion, proved by MUTATION rather than by reading it.
# With the order comparison neutralised in a copy of the source, the
# reversed-range case must PASS -- which is what makes its FAIL above
# evidence about the assertion and not about the fixture.
with open(os.path.join(HERE, "accept_0_3_3.py"), encoding="utf-8") as _fh:
    _src = _fh.read()
_FIND = "if refs != want_refs:"
check("the order comparison is uniquely locatable for the mutation",
      _src.count(_FIND), 1)
_ns = {"__name__": "accept_mutant_order"}
exec(compile(_src.replace(_FIND, "if sorted(refs) != sorted(want_refs):"),
             "<mutant:order>", "exec"), _ns)
_mut = drive(_ns, {_ns["RANGE_QUERY"]: REVERSED_RANGE,
                   _ns["CHAPTER_QUERY"]: GOOD_CHAPTER})
check("MUT-ORDER: with the order comparison neutralised, the reversed "
      "range passes", _mut[1], True)


failed = [c for c in checks if not c[1]]
for name, ok, got, want in checks:
    print("%-4s %-62s got=%r want=%r"
          % ("PASS" if ok else "FAIL", name, got, want))

if len(checks) != EXPECTED_CHECKS:
    print("FAIL  ran %d checks, expected %d -- a check was lost, which reads "
          "as silence" % (len(checks), EXPECTED_CHECKS))
    sys.exit(1)
print("\n%d/%d checks passed" % (len(checks) - len(failed), len(checks)))
sys.exit(1 if failed else 0)
