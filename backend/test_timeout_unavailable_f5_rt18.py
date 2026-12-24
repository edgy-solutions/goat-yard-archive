"""F5 (read-through 18): a timeout is an unavailable answer.

Before: main.py's `except asyncio.TimeoutError:` set the fixed "quill moves
slowly" sentence and verified=False but left _answer_failure_kind None, so the
response had answer_unavailable=False and the page drew the "Unverified" pill
over an apology. Now the branch sets answer_failure.KIND_TIMEOUT and takes its
text from answer_failure.user_text(KIND_TIMEOUT).

The checks read the REALISED code: the TimeoutError handler is cut out of
main.py with ast and executed on its own, and the `answer_unavailable=` and
`verified=` arguments of search()'s SearchResponse are evaluated from the
source. main.py is never imported (it pulls Weaviate and DSPy).

Run: python -B -I backend/test_timeout_unavailable_f5_rt18.py [DIR]
DIR (optional) holds the main.py and answer_failure.py to judge; the mutant
runs point it at a copy. Default: this file's own folder.
"""
import ast
import importlib.util
import os
import sys
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
_DIR = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else _HERE

_spec = importlib.util.spec_from_file_location(
    "answer_failure_under_test", os.path.join(_DIR, "answer_failure.py"))
af = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(af)

with open(os.path.join(_DIR, "main.py"), encoding="utf-8") as fh:
    _MAIN_TREE = ast.parse(fh.read())
with open(os.path.join(_DIR, "answer_failure.py"), encoding="utf-8") as fh:
    _AF_TREE = ast.parse(fh.read())

# The sentence the branch held inline before this change, spelled out here so a
# one-character edit to TEXT_TIMEOUT cannot move the expectation with it.
OLD_QUILL = ("The learned Doctor's quill moves slowly, and the ink has dried "
             "before a response could be penned. Please try again.")
OLD_ASSERTION = "Generated answer could not be verified against sources."
OLD_GENERATION = ("The answer could not be generated for this question. "
                  "Nothing from the commentary is shown, rather than an "
                  "answer that could not be checked.")


def _search_fn():
    fns = [n for n in ast.walk(_MAIN_TREE)
           if isinstance(n, ast.AsyncFunctionDef) and n.name == "search"]
    assert len(fns) == 1, "expected exactly one async def search, got %d" % len(fns)
    return fns[0]


def _timeout_handlers():
    out = []
    for n in ast.walk(_search_fn()):
        if (isinstance(n, ast.ExceptHandler) and isinstance(n.type, ast.Attribute)
                and n.type.attr == "TimeoutError"
                and isinstance(n.type.value, ast.Name)
                and n.type.value.id == "asyncio"):
            out.append(n)
    assert len(out) == 1, "expected one `except asyncio.TimeoutError`, got %d" % len(out)
    return out[0]


def _run_timeout_branch(generation=None):
    """Execute the realised handler body; return its namespace."""
    mod = ast.Module(body=_timeout_handlers().body, type_ignores=[])
    ast.fix_missing_locations(mod)
    ns = {"answer_failure": af, "generation": generation,
          "_answer_failure_kind": None, "answer": None, "verified": None}
    exec(compile(mod, "main.py:TimeoutError-branch", "exec"), ns)
    return ns


def _response_kwargs():
    rets = [n for n in ast.walk(_search_fn())
            if isinstance(n, ast.Return) and isinstance(n.value, ast.Call)
            and getattr(n.value.func, "id", None) == "SearchResponse"]
    # the early returns (no answer stage ran) do not read the failure kind;
    # the one after the answer block does, and it is the last return
    final = [r for r in rets
             if any(k.arg == "answer_unavailable"
                    and any(isinstance(x, ast.Name) and x.id == "_answer_failure_kind"
                            for x in ast.walk(k.value))
                    for k in r.value.keywords)]
    assert len(final) == 1, "expected one SearchResponse reading _answer_failure_kind, got %d" % len(final)
    assert final[0] is max(rets, key=lambda r: r.lineno), "it is not the last return"
    return {k.arg: k.value for k in final[0].value.keywords}


class _Gen:
    def update(self, **kw):
        self.kw = kw


def test_timeout_kind_reaches_both_health_records():
    # /api/health/search: _answer_status.record(_answer_failure_kind), after the handler.
    handler = _timeout_handlers()
    recs = [n for n in ast.walk(_search_fn()) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == "record"
            and isinstance(n.func.value, ast.Name) and n.func.value.id == "_answer_status"]
    assert len(recs) == 1, "expected one _answer_status.record call, got %d" % len(recs)
    rec = recs[0]
    assert len(rec.args) == 1 and isinstance(rec.args[0], ast.Name) \
        and rec.args[0].id == "_answer_failure_kind", ast.dump(rec)
    assert rec.lineno > handler.end_lineno, "record() comes before the timeout handler"
    # /health/stages: stage_health.record_request(answer_degraded=...) gives the kind.
    reqs = [n for n in ast.walk(_search_fn()) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == "record_request"
            and isinstance(n.func.value, ast.Name) and n.func.value.id == "stage_health"]
    # the early exits (no answer stage ran) pass answer_degraded=None; the one
    # after the answer block reads the kind, and it is the last of them
    reading = [r for r in reqs if any(
        k.arg == "answer_degraded" and any(isinstance(x, ast.Name) and x.id == "_answer_failure_kind"
                                           for x in ast.walk(k.value)) for k in r.keywords)]
    assert len(reading) == 1, "expected one record_request reading the kind, got %d" % len(reading)
    assert reading[0] is max(reqs, key=lambda r: r.lineno), "it is not the last record_request"
    assert reading[0].lineno > handler.end_lineno
    expr = {k.arg: k.value for k in reading[0].keywords}["answer_degraded"]
    sentinel = object()

    class _SH:
        UNOBSERVABLE = sentinel
    code = compile(ast.Expression(expr), "main.py:answer_degraded", "eval")
    ns = _run_timeout_branch()
    assert eval(code, {"_answer_failure_kind": ns["_answer_failure_kind"],
                       "stage_health": _SH}) == af.KIND_TIMEOUT
    assert eval(code, {"_answer_failure_kind": None, "stage_health": _SH}) is sentinel


# --------------------------------------------------------------------------

def test_timeout_branch_sets_the_timeout_kind():
    ns = _run_timeout_branch()
    assert ns["_answer_failure_kind"] == af.KIND_TIMEOUT, ns["_answer_failure_kind"]
    assert af.KIND_TIMEOUT == "llm_timeout"


def test_every_kind_is_a_known_degraded_reason_in_stage_health():
    # main.py passes _answer_failure_kind as answer_degraded; a kind missing from
    # ANSWER_DEGRADED_REASONS would show on /health/stages as an unclassified
    # signal ("a bug in the build"). Read by ast; stage_health is not imported.
    with open(os.path.join(_DIR, "stage_health.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    found = [n.value for n in tree.body if isinstance(n, ast.Assign)
             and any(getattr(t, "id", None) == "ANSWER_DEGRADED_REASONS" for t in n.targets)]
    assert len(found) == 1, "ANSWER_DEGRADED_REASONS not found once in stage_health.py"
    reasons = {e.value for e in ast.walk(found[0]) if isinstance(e, ast.Constant)
               and isinstance(e.value, str)}
    assert "llm_timeout" in reasons, reasons
    for kind in (af.KIND_TIMEOUT, af.KIND_ASSERTION, af.KIND_GENERATION):
        assert kind in reasons, (kind, reasons)


def test_timeout_response_is_unavailable_and_unverified():
    ns = _run_timeout_branch()
    expr = _response_kwargs()["answer_unavailable"]
    unavailable = eval(compile(ast.Expression(expr), "main.py:answer_unavailable", "eval"),
                       {"_answer_failure_kind": ns["_answer_failure_kind"]})
    assert unavailable is True, unavailable
    assert ns["verified"] is False, ns["verified"]
    # the response sends the branch's own `answer` and `verified` names
    kw = _response_kwargs()
    assert isinstance(kw["answer"], ast.Name) and kw["answer"].id == "answer"
    assert isinstance(kw["verified"], ast.Name) and kw["verified"].id == "verified"
    # the generation trace is still updated
    g = _Gen()
    _run_timeout_branch(generation=g)
    assert g.kw.get("level") == "ERROR", getattr(g, "kw", None)


def test_visitor_text_is_byte_identical_to_the_old_sentence():
    ns = _run_timeout_branch()
    assert ns["answer"].encode("utf-8") == OLD_QUILL.encode("utf-8"), ns["answer"]
    assert af.TEXT_TIMEOUT.encode("utf-8") == OLD_QUILL.encode("utf-8")
    assert af.user_text(af.KIND_TIMEOUT) == OLD_QUILL


def test_timeout_text_is_in_the_closed_set_without_interpolation():
    assert af.TEXT_TIMEOUT in af.USER_TEXTS
    assert len(af.USER_TEXTS) == 3, af.USER_TEXTS
    for bad in ("{", "}", "%s", "%r", "%d", "%("):
        assert bad not in af.TEXT_TIMEOUT, bad
    values = [n.value for n in _AF_TREE.body if isinstance(n, ast.Assign)
              and any(getattr(t, "id", None) == "TEXT_TIMEOUT" for t in n.targets)]
    assert len(values) == 1 and isinstance(values[0], ast.Constant) \
        and isinstance(values[0].value, str), "TEXT_TIMEOUT must be one plain string literal"
    # the branch takes its text from answer_failure, not from a literal of its own
    strs = [n.value for n in ast.walk(ast.Module(body=_timeout_handlers().body, type_ignores=[]))
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert not any("quill" in s for s in strs), strs


def test_other_kinds_and_texts_are_unchanged():
    assert af.KIND_ASSERTION == "assertion_failed"
    assert af.KIND_GENERATION == "generation_error"
    assert af.TEXT_ASSERTION == OLD_ASSERTION
    assert af.TEXT_GENERATION == OLD_GENERATION
    assert af.user_text(af.KIND_ASSERTION) == OLD_ASSERTION
    assert af.user_text(af.KIND_GENERATION) == OLD_GENERATION
    assert af.user_text(None) == OLD_GENERATION
    assert af.user_text("no_such_kind") == OLD_GENERATION
    assert af.classify(AssertionError("x")) == af.KIND_ASSERTION
    assert af.classify(ValueError("x")) == af.KIND_GENERATION
    # classify never yields the timeout kind: only main.py's branch does
    assert af.classify(TimeoutError("x")) == af.KIND_GENERATION
    assert af.USER_TEXTS == frozenset({OLD_ASSERTION, OLD_GENERATION, OLD_QUILL})


# --------------------------------------------------------------------------

EXPECTED_TEST_COUNT = 7

if __name__ == "__main__":
    tests = sorted((n, f) for n, f in list(globals().items())
                   if n.startswith("test_") and callable(f))
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  collected %d tests, expected %d" % (len(tests), EXPECTED_TEST_COUNT))
        sys.exit(1)
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS  %s" % name)
        except Exception:
            failed += 1
            print("FAIL  %s" % name)
            traceback.print_exc()
    print("\n%d/%d passed" % (len(tests) - failed, len(tests)))
    sys.exit(1 if failed else 0)
