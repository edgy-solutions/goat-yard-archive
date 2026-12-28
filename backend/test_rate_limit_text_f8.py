"""Born-tests for F8: the 429 sentence names the right limit.

    python -B backend/test_rate_limit_text_f8.py

A visitor who is signed in and reaches the signed-in daily limit used to be
told the anonymous sentence ("ten inquiries per day ... join our number by
signing in"): the number was not theirs and they were already signed in.
custom_rate_limit_handler now chooses by request.state.user_id.

main.py cannot be imported here (it pulls in Weaviate and DSPy), so the two
sentence constants and the handler are lifted out of main.py's own source with
ast and executed in a small namespace holding a stand-in JSONResponse. It is the
real handler text that runs, not a copy of it.
"""
from __future__ import annotations

import ast
import asyncio
import io
import json
import os
import re
import sys
import traceback
from types import SimpleNamespace

_HERE = os.path.dirname(os.path.abspath(__file__))
_MAIN = io.open(os.path.join(_HERE, "main.py"), encoding="utf-8").read()
EXPECTED_TEST_COUNT = 10


class FakeJSONResponse:
    def __init__(self, status_code=200, content=None):
        self.status_code = status_code
        self.content = content


class FakeRateLimitExceeded(Exception):
    """slowapi's RateLimitExceeded needs a Limit object; the handler does not read exc."""


def _load():
    tree = ast.parse(_MAIN)
    wanted = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if any(n.startswith("RATE_LIMIT_SENTENCE_") for n in names):
                wanted.append(node)
        elif isinstance(node, ast.AsyncFunctionDef) and node.name == "custom_rate_limit_handler":
            wanted.append(node)
    ns = {"JSONResponse": FakeJSONResponse}
    exec(compile(ast.Module(body=wanted, type_ignores=[]), "main.py(handler)", "exec"), ns)
    return ns


NS = _load()


def _call(**state):
    request = SimpleNamespace(state=SimpleNamespace(**state))
    return asyncio.run(NS["custom_rate_limit_handler"](request, FakeRateLimitExceeded()))


def test_both_sentence_constants_exist():
    assert isinstance(NS["RATE_LIMIT_SENTENCE_ANONYMOUS"], str)
    assert isinstance(NS["RATE_LIMIT_SENTENCE_SIGNED_IN"], str)
    assert NS["RATE_LIMIT_SENTENCE_ANONYMOUS"] != NS["RATE_LIMIT_SENTENCE_SIGNED_IN"]


def test_status_is_429_for_both():
    assert _call().status_code == 429
    assert _call(user_id="user_abc").status_code == 429


def test_anonymous_gets_the_anonymous_sentence_and_word():
    r = _call()
    assert r.content == {"detail": NS["RATE_LIMIT_SENTENCE_ANONYMOUS"], "limit": "anonymous"}, r.content


def test_signed_in_gets_the_signed_in_sentence_and_word():
    r = _call(user_id="user_abc")
    assert r.content == {"detail": NS["RATE_LIMIT_SENTENCE_SIGNED_IN"], "limit": "signed_in"}, r.content


def test_empty_user_id_counts_as_anonymous():
    for empty in ("", None):
        r = _call(user_id=empty)
        assert r.content["limit"] == "anonymous", (empty, r.content)
        assert r.content["detail"] == NS["RATE_LIMIT_SENTENCE_ANONYMOUS"]


def test_signed_in_sentence_has_no_number_and_no_sign_in_ask():
    s = NS["RATE_LIMIT_SENTENCE_SIGNED_IN"]
    assert not re.search(r"\d", s), s
    assert "ten" not in s.lower().split(), s
    assert "ten" not in s.lower(), s
    assert "sign" not in s.lower(), s


def test_signed_in_sentence_is_the_decided_wording():
    assert NS["RATE_LIMIT_SENTENCE_SIGNED_IN"] == (
        "My dear friend, you have reached today's allowance of inquiries. "
        "I pray you would return tomorrow, that we may continue our study of the Scriptures together."
    )


def test_anonymous_sentence_is_unchanged():
    assert NS["RATE_LIMIT_SENTENCE_ANONYMOUS"] == (
        "My dear friend, it appears you have exhausted your daily allowance of ten inquiries per day. "
        "To continue our study of the Scriptures together, I pray you would join our number by signing in, "
        "that we may search the deep things of God without constraint."
    )


def test_main_registers_this_handler_for_rate_limit_exceeded():
    """The handler lifted above is the one the app uses: a top-level
    app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler), exactly once."""
    found = []
    for node in ast.parse(_MAIN).body:
        call = node.value if isinstance(node, ast.Expr) else None
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "add_exception_handler"
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "app"
            and len(call.args) == 2
            and isinstance(call.args[0], ast.Name)
            and call.args[0].id == "RateLimitExceeded"
        ):
            found.append(call.args[1])
    assert len(found) == 1, "expected one registration for RateLimitExceeded, found %d" % len(found)
    assert isinstance(found[0], ast.Name) and found[0].id == "custom_rate_limit_handler", ast.dump(found[0])


def test_body_is_json_serialisable_with_only_detail_and_limit():
    for r in (_call(), _call(user_id="u1")):
        body = json.loads(json.dumps(r.content))
        assert sorted(body) == ["detail", "limit"], body


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("expected %d tests, found %d" % (EXPECTED_TEST_COUNT, len(tests)))
        sys.exit(1)
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("  ok    %s" % name)
        except KeyboardInterrupt:
            raise
        except BaseException:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    print("")
    print("%d/%d passed" % (len(tests) - failed, len(tests)))
    sys.exit(1 if failed else 0)
