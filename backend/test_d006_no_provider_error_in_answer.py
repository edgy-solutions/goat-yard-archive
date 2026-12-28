"""D-006 born-test: no raw provider error text in the answer.

What this suite asserts, and why in this shape:

THE ASSERTION IS AN ALLOWLIST, NOT A DENYLIST. The tests do not check that an
answer lacks "litellm" or "AuthenticationError". They check that the sentence
shown to the user is EXACTLY one of the two sentences written in
backend/answer_failure.py. The defect entry names why: a signature list is a
denylist and the next provider's phrasing is not on it. Scored the denylist
way, this suite would pass on an answer that leaked a provider whose name
nobody thought to list.

IT GATES BOTH DIRECTIONS. A fix that deleted the diagnostic entirely would
satisfy "no provider text in the answer" while converting a loud failure into
a silent one -- a worse defect than the one being fixed. So every test that
asserts a secret-shaped sentinel is ABSENT from the user text also asserts it
is PRESENT in the operator diagnostic.

SOURCE ASSERTIONS RUN OVER COMMENT-STRIPPED CODE. backend/main.py is read as
text rather than imported (importing it pulls Weaviate and DSPy). A bare
substring probe over the raw file would be satisfied by this module's own
prose, or by a comment in main.py that merely discusses the string -- the
hazard evals/test_accept_0_3_3.py already strips comments to avoid. STRING
tokens are kept, because the log line being asserted IS a string literal.

Run: python -I -X utf8 -u backend/test_d006_no_provider_error_in_answer.py
"""
import io
import os
import re
import sys
import tokenize
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import answer_failure as af          # noqa: E402
import stage_health                  # noqa: E402

_MAIN = os.path.join(_HERE, "main.py")
MAIN_SRC = io.open(_MAIN, encoding="utf-8").read()


def _code_only(path):
    """Source with COMMENT tokens removed and STRING tokens kept."""
    with open(path, "rb") as fh:
        toks = list(tokenize.tokenize(fh.readline))
    return " ".join(t.string for t in toks if t.type != tokenize.COMMENT)


MAIN_CODE = _code_only(_MAIN)
_AF = os.path.join(_HERE, "answer_failure.py")
AF_CODE = _code_only(_AF)


def _assignment_string_tokens(path, name):
    """The STRING tokens belonging to a module-level `name = ...` statement.

    A regex over the joined source cannot do this job: the first thing after
    the `=` is `(`, so a check anchored at the start of the match never sees
    the string's prefix. Mutation proved that -- an f-string with no braces
    passed. Walking tokens makes the prefix directly readable.
    """
    with open(path, "rb") as fh:
        toks = list(tokenize.tokenize(fh.readline))
    out, started, depth = [], False, 0
    for k, tok in enumerate(toks):
        if not started:
            nxt = toks[k + 1] if k + 1 < len(toks) else None
            if (tok.type == tokenize.NAME and tok.string == name
                    and nxt is not None and nxt.string == "="):
                started = True
            continue
        if tok.type == tokenize.OP and tok.string in "([{":
            depth += 1
        elif tok.type == tokenize.OP and tok.string in ")]}":
            depth -= 1
        elif tok.type == tokenize.STRING:
            out.append(tok.string)
        elif tok.type == tokenize.NEWLINE and depth <= 0:
            break
    return out

_ACCEPT = os.path.normpath(os.path.join(_HERE, os.pardir, "evals",
                                        "accept_0_3_3.py"))

# Sentinels standing in for what an HTTP client's exception can carry. None of
# these is a real credential; they are shaped like the things the defect entry
# names (request URLs, model and account identifiers, key material).
SENTINELS = ("https://api.provider.example/v1/chat",
             "sk-liveKeyMaterialNotReal0123",
             "account_id=99887766",
             "gill-answer-model-v3")

PROVIDER_MESSAGE = ("AuthenticationError: User not found. request to "
                    + SENTINELS[0] + " with key " + SENTINELS[1]
                    + " for " + SENTINELS[3] + " (" + SENTINELS[2] + ")")


class AuthenticationError(Exception):
    """Named after litellm's class; the real one is not importable here."""


class BamlClientHttpError(Exception):
    pass


class BamlAssertFailure(Exception):
    """BAML's assertion errors do NOT subclass AssertionError.

    That is why answer_failure.classify checks the class NAME as well, and it
    is the reason the 0.3.3 block had two branches in the first place.
    """


class _StrRaises(Exception):
    def __str__(self):
        raise RuntimeError("this exception cannot be rendered")


def _battery():
    """Every exception shape this path is reached by, with real-looking text."""
    return [
        AuthenticationError(PROVIDER_MESSAGE),
        BamlClientHttpError("client_name=GillAnswerLM status=429 " + PROVIDER_MESSAGE),
        BamlAssertFailure("verbatim_quote: " + PROVIDER_MESSAGE),
        AssertionError(PROVIDER_MESSAGE),
        TimeoutError(PROVIDER_MESSAGE),
        ValueError(PROVIDER_MESSAGE),
        KeyError(PROVIDER_MESSAGE),
        Exception(PROVIDER_MESSAGE),
        _StrRaises(),
    ]


# --------------------------------------------------------------------------
# the closed set itself
# --------------------------------------------------------------------------

def test_user_texts_is_a_closed_set_of_three():
    assert isinstance(af.USER_TEXTS, frozenset), type(af.USER_TEXTS)
    assert len(af.USER_TEXTS) == 3, af.USER_TEXTS
    assert af.TEXT_ASSERTION in af.USER_TEXTS
    assert af.TEXT_GENERATION in af.USER_TEXTS
    assert af.TEXT_TIMEOUT in af.USER_TEXTS


def test_user_texts_have_no_interpolation_site():
    for t in af.USER_TEXTS:
        for bad in ("{", "}", "%s", "%r", "%d", "%("):
            assert bad not in t, (bad, t)


def test_user_text_assignments_are_not_fstrings():
    """The import-time guard cannot catch this: an f-string is already

    evaluated by the time the module body runs, so a leak written as
    TEXT_GENERATION = f"... {e}" would pass it. This reads the source.

    The first version of this test was blind -- see the token helper above.
    """
    for name in ("TEXT_ASSERTION", "TEXT_GENERATION"):
        strings = _assignment_string_tokens(_AF, name)
        assert strings, "no string literals found for %s" % name
        for s in strings:
            q = min((s.index(c) for c in "\"'" if c in s), default=None)
            assert q is not None, s
            assert "f" not in s[:q].lower(), (name, s[:40])


def test_assertion_sentence_is_byte_identical_to_the_0_3_3_wording():
    """Pinned on purpose, with a stated basis.

    This is the sentence 0.3.3 emitted ahead of its "\\nError: {e}" tail, and
    the one evals/accept_0_3_3.py's D006_SIGNATURES already watches for. If it
    changes, that watcher stops matching deployments mid-upgrade.
    """
    assert af.TEXT_ASSERTION == (
        "Generated answer could not be verified against sources."), af.TEXT_ASSERTION


# --------------------------------------------------------------------------
# classify / user_text
# --------------------------------------------------------------------------

def test_classify_plain_assertion_error():
    assert af.classify(AssertionError("x")) == af.KIND_ASSERTION


def test_classify_baml_assert_by_class_name():
    e = BamlAssertFailure("x")
    assert not isinstance(e, AssertionError)
    assert af.classify(e) == af.KIND_ASSERTION


def test_classify_provider_exception_is_generation():
    for e in (AuthenticationError("x"), BamlClientHttpError("x"),
              TimeoutError("x"), ValueError("x"), Exception("x")):
        assert af.classify(e) == af.KIND_GENERATION, type(e).__name__


def test_every_exception_yields_a_sentence_from_the_closed_set():
    """The core assertion. Equality against a closed set, not a denylist."""
    for e in _battery():
        text = af.user_text(af.classify(e))
        assert text in af.USER_TEXTS, (type(e).__name__, text)


def test_user_text_carries_no_fragment_of_the_exception():
    """Both directions: absent from the answer, PRESENT in the diagnostic."""
    for e in _battery():
        if isinstance(e, _StrRaises):
            continue
        text = af.user_text(af.classify(e))
        detail = af.operator_detail(e)
        for s in SENTINELS:
            assert s not in text, (type(e).__name__, s)
            assert s in detail, (
                "the diagnostic lost %r -- removing the leak must not make "
                "the failure silent" % s)
        assert type(e).__name__ not in text, type(e).__name__


def test_unknown_kind_falls_back_to_generation():
    """This function runs ON the failure path; it must not raise."""
    for kind in (None, "", "not_a_kind", 0, object()):
        assert af.user_text(kind) == af.TEXT_GENERATION, kind


# --------------------------------------------------------------------------
# the operator channel
# --------------------------------------------------------------------------

def test_operator_detail_carries_class_and_message():
    e = AuthenticationError(PROVIDER_MESSAGE)
    d = af.operator_detail(e)
    assert "AuthenticationError" in d, d
    assert "User not found." in d, d


def test_operator_detail_truncates_long_diagnostics():
    d = af.operator_detail(ValueError("x" * (af.OPERATOR_DETAIL_MAX * 3)))
    assert len(d) <= af.OPERATOR_DETAIL_MAX + 32, len(d)
    assert d.endswith("[truncated]"), d[-40:]


def test_operator_detail_survives_unprintable_exception():
    d = af.operator_detail(_StrRaises())
    assert "_StrRaises" in d, d


def test_kinds_are_members_of_stage_health_allowlist():
    """Drift guard. stage_health._allow() silently rewrites an unrecognised

    reason to "other", so a rename on either side would not raise -- it would
    quietly stop distinguishing the two causes an operator needs.
    """
    for kind in (af.KIND_ASSERTION, af.KIND_GENERATION):
        assert kind in stage_health.ANSWER_DEGRADED_REASONS, kind


# --------------------------------------------------------------------------
# backend/main.py, read as text
# --------------------------------------------------------------------------

def test_main_no_longer_interpolates_the_exception_into_answer():
    for leak in ('f"Error generating answer: {e}"',
                 "Error generating answer",
                 "could not be verified against sources.\\nError"):
        assert leak not in MAIN_CODE, leak


def test_main_except_block_uses_answer_failure():
    for call in ("answer_failure . classify", "answer_failure . user_text",
                 "answer_failure . operator_detail"):
        assert call in MAIN_CODE, call


def test_main_logs_the_diagnostic_for_the_operator():
    assert "ANSWER STAGE FAILED" in MAIN_CODE


def test_main_sends_the_diagnostic_to_stages_capture():
    assert '"answer_error"' in MAIN_CODE
    assert '"answer_failure_kind"' in MAIN_CODE


def test_main_declares_the_answer_unavailable_field():
    assert "answer_unavailable : bool = False" in MAIN_CODE, (
        "the declared structural field is gone; a consumer is back to "
        "matching on the answer text")
    assert "answer_unavailable = _answer_failure_kind is not None" in MAIN_CODE


def test_main_passes_the_failure_kind_to_stage_health():
    assert "answer_degraded = ( _answer_failure_kind" in MAIN_CODE, (
        "the answer stage is reported UNOBSERVABLE even when we know it "
        "raised and know which reason applies")


def test_operator_detail_does_not_reach_the_response():
    """The diagnostic must appear only in the except block.

    Three uses: the assignment, the log line, and stages_capture. Nothing
    after the response is constructed may touch it.
    """
    assert MAIN_CODE.count("_answer_failure_detail") == 3, (
        MAIN_CODE.count("_answer_failure_detail"))
    i = MAIN_CODE.rindex("return SearchResponse")
    assert "_answer_failure_detail" not in MAIN_CODE[i:]


# --------------------------------------------------------------------------
# the eval harness's denylist still covers what the product now emits
# --------------------------------------------------------------------------

def test_eval_harness_signatures_still_catch_both_sentences():
    """evals/accept_0_3_3.py aborts a run that scored non-answers.

    It keeps a deliberate DENYLIST, because it must also catch the strings
    emitted by deployments that predate this fix. This test is what makes
    changing a sentence here fail loudly instead of silently disarming that
    guard. Per that script's own convention the constants are COPIED, not
    imported -- it runs from an operator's shell against a cluster and must
    not need the backend importable -- so a drift test is the price.
    """
    src = io.open(_ACCEPT, encoding="utf-8").read()
    m = re.search(r"D006_SIGNATURES\s*=\s*\((.*?)\)", src, re.S)
    assert m, "D006_SIGNATURES not found in evals/accept_0_3_3.py"
    sigs = re.findall(r'"([^"]+)"', m.group(1))
    assert sigs, m.group(1)
    # TEXT_TIMEOUT (F5, read-through 18) is left out: it is not a D-006 sentence,
    # no deployment before this fix emitted it as an answer-failure string that
    # the denylist must catch, and the harness reads answer_unavailable first
    # (test_eval_harness_prefers_the_declared_field), which a timeout now sets.
    for t in af.USER_TEXTS - {af.TEXT_TIMEOUT}:
        assert any(s in t for s in sigs), (
            "no signature in evals/accept_0_3_3.py matches %r -- the harness "
            "would score this sentence as an answer" % t)


def test_eval_harness_prefers_the_declared_field():
    """Asserted over comment-stripped code, as the exact guard expression.

    The first version asked whether the substring "answer_unavailable"
    appeared anywhere in the file. Mutation showed that passes when the field
    is renamed to answer_unavailable_removed -- and the comment block above
    the guard contains the word too, so prose alone satisfied it with no
    guard in the file. Both are the furniture hazard: ask what else satisfies
    the probe.
    """
    code = _code_only(_ACCEPT)
    guard = 'if doc . get ( "answer_unavailable" )'
    assert guard in code, (
        "the harness has no structural check and is back to reading the "
        "answer TEXT; the declared field is the deterministic signal")
    assert code.index(guard) < code.index("for sig in D006_SIGNATURES"), (
        "the structural check must come BEFORE the lexical denylist, or the "
        "denylist is still what decides")


# --------------------------------------------------------------------------

EXPECTED_TEST_COUNT = 23

if __name__ == "__main__":
    tests = sorted((n, f) for n, f in list(globals().items())
                   if n.startswith("test_") and callable(f))
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  collected %d tests, expected %d -- a test was renamed or "
              "silently lost, which reads as success"
              % (len(tests), EXPECTED_TEST_COUNT))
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
