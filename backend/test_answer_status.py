"""Born-tests for backend/answer_status.py and its wiring into main.py (RULING_20261220x item 4).

    python -B backend/test_answer_status.py

No network beyond 127.0.0.1: the OpenRouter key-info address is a stand-in
HTTP server in this process. main.py cannot be imported here (it pulls in
Weaviate and DSPy), so the wiring assertions read it as text, as
test_search_check.py does.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import answer_status as st  # noqa: E402

_MAIN = io.open(os.path.join(_HERE, "main.py"), encoding="utf-8").read()
EXPECTED_TEST_COUNT = 19

FAKE_KEY = "sk-or-v1-TESTONLY-0123456789abcdef"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def run(coro):
    return asyncio.run(coro)


def env_of(d):
    return lambda name: d.get(name)


def test_module_is_this_worktrees():
    assert os.path.dirname(os.path.abspath(st.__file__)) == _HERE, st.__file__


# ---- AnswerStatus -----------------------------------------------------------

def test_answer_status_none_before_any_answer():
    assert st.AnswerStatus().body() == {
        "last": "none", "age_s": None, "last_ok_age_s": None, "last_failed_age_s": None}


def test_answer_status_ok_then_failure_keeps_last_ok_age():
    c = Clock()
    a = st.AnswerStatus(clock=c)
    a.record(None)
    c.t += 30
    a.record("generation_error")
    c.t += 5
    b = a.body()
    assert b == {"last": "generation_error", "age_s": 5.0,
                 "last_ok_age_s": 35.0, "last_failed_age_s": 5.0}, b
    a.record(None)
    assert a.body()["last"] == "ok"


# ---- key_body_from_reply ------------------------------------------------------

def test_no_limit_is_its_own_state():
    b = st.key_body_from_reply({"limit": None, "limit_remaining": None, "usage": 12.5})
    assert b == {"state": "no_limit", "used_pct": None, "reset": "never", "warn": False}, b


def test_warn_boundary_is_80_percent_used():
    under = st.key_body_from_reply({"limit": 10, "limit_remaining": 2.01, "limit_reset": "monthly"})
    at = st.key_body_from_reply({"limit": 10, "limit_remaining": 2.0, "limit_reset": "monthly"})
    assert under["used_pct"] == 79.9 and under["warn"] is False, under
    assert at["used_pct"] == 80.0 and at["warn"] is True, at
    assert at["reset"] == "monthly" and at["state"] == "ok"


def test_exhausted_and_zero_limit_are_fully_used():
    assert st.key_body_from_reply({"limit": 5, "limit_remaining": 0})["used_pct"] == 100.0
    z = st.key_body_from_reply({"limit": 0, "limit_remaining": 0})
    assert z["used_pct"] == 100.0 and z["warn"] is True, z


def test_bad_numbers_and_long_reset_are_fixed_words():
    assert st.key_body_from_reply({"limit": "x", "limit_remaining": 1})["state"] == "bad_reply"
    assert st.key_body_from_reply({"limit": 10, "limit_remaining": None})["state"] == "bad_reply"
    b = st.key_body_from_reply({"limit": 10, "limit_remaining": 9, "limit_reset": "a" * 40})
    assert b["reset"] == "unknown", b


# ---- KeyUsage -------------------------------------------------------------------

def fetch_table(table, calls):
    async def fetch(key):
        calls.append(key)
        return table[key]
    return fetch


def test_unconfigured_key_is_not_fetched():
    calls = []
    ku = st.KeyUsage(fetch_table({"k1": st.key_body_from_reply({"limit": 10, "limit_remaining": 5})}, calls),
                     env=env_of({"OPENROUTER_API_KEY": "k1"}))
    b = run(ku.body())
    assert calls == ["k1"], calls
    assert b["keys"]["anonymous"]["state"] == "not_configured"
    assert b["keys"]["signed_in"]["used_pct"] == 50.0
    # anonymous answers are on the signed-in key here: never silent (RULING_20261220aa)
    assert b["warnings"] == ["anonymous key not set, using the signed-in key"], b
    assert b["warn"] is True


def test_any_key_over_80_sets_top_warn():
    calls = []
    table = {"k1": st.key_body_from_reply({"limit": 10, "limit_remaining": 9}),
             "k2": st.key_body_from_reply({"limit": 10, "limit_remaining": 1})}
    ku = st.KeyUsage(fetch_table(table, calls),
                     env=env_of({"OPENROUTER_API_KEY": "k1", "OPENROUTER_API_KEY_ANON": "k2"}))
    b = run(ku.body())
    assert b["warn"] is True and b["keys"]["anonymous"]["warn"] is True
    assert b["keys"]["signed_in"]["warn"] is False
    assert b["warnings"] == [], b


def test_both_keys_set_under_80_is_quiet():
    calls = []
    table = {"k1": st.key_body_from_reply({"limit": 10, "limit_remaining": 9}),
             "k2": st.key_body_from_reply({"limit": 10, "limit_remaining": 9})}
    ku = st.KeyUsage(fetch_table(table, calls),
                     env=env_of({"OPENROUTER_API_KEY": "k1", "OPENROUTER_API_KEY_ANON": "k2"}))
    b = run(ku.body())
    assert b["warn"] is False and b["warnings"] == [], b


def test_fallback_warning_rules():
    f = st.anonymous_falls_back
    assert f(env_of({"OPENROUTER_API_KEY": "k1"})) is True
    assert f(env_of({"OPENROUTER_API_KEY": "k1", "OPENROUTER_API_KEY_ANON": "  "})) is True  # blank is unset
    assert f(env_of({"OPENROUTER_API_KEY": "k1", "OPENROUTER_API_KEY_ANON": "k2"})) is False
    assert f(env_of({})) is False  # nothing to fall back to
    assert st.ANON_FALLBACK_WARNING == "anonymous key not set, using the signed-in key"  # the ruling's words
    # served on a cached body too: the warning is read each time, not stored
    env = {"OPENROUTER_API_KEY": "k1", "OPENROUTER_API_KEY_ANON": "k2"}
    clock = Clock()
    ku = st.KeyUsage(fetch_table({"k1": st.key_body_from_reply({"limit": 10, "limit_remaining": 9}),
                                  "k2": st.key_body_from_reply({"limit": 10, "limit_remaining": 9})}, []),
                     env=lambda n: env.get(n), clock=clock)
    assert run(ku.body())["warnings"] == []
    del env["OPENROUTER_API_KEY_ANON"]
    b = run(ku.body())
    assert ku.fetches == 2 and b["warnings"] == [st.ANON_FALLBACK_WARNING] and b["warn"] is True, b


def test_main_says_the_fallback_at_startup():
    line = '        key_anon_check = os.getenv("OPENROUTER_API_KEY_ANON") or key_main'
    i = _MAIN.index(line)
    nxt = _MAIN[i:i + 400]
    assert "if answer_status.anonymous_falls_back():" in nxt
    assert 'print("WARNING: " + answer_status.ANON_FALLBACK_WARNING)' in nxt


def test_cache_holds_for_cache_s_then_refetches():
    c = Clock()
    calls = []
    table = {"k1": st.key_body_from_reply({"limit": 10, "limit_remaining": 5})}
    ku = st.KeyUsage(fetch_table(table, calls), env=env_of({"OPENROUTER_API_KEY": "k1"}),
                     cache_s=600, retry_s=60, clock=c)

    async def go():
        await ku.body()
        c.t += 599
        b = await ku.body()
        assert b["age_s"] == 599.0, b
        assert len(calls) == 1, calls
        c.t += 2
        await ku.body()
        assert len(calls) == 2, calls
    run(go())


def test_failure_is_retried_after_retry_s_not_cache_s():
    c = Clock()
    calls = []

    async def fetch(key):
        calls.append(key)
        return {"state": "unreachable", "used_pct": None, "reset": None, "warn": False}
    ku = st.KeyUsage(fetch, env=env_of({"OPENROUTER_API_KEY": "k1"}), cache_s=600, retry_s=60, clock=c)

    async def go():
        await ku.body()
        c.t += 59
        await ku.body()
        assert len(calls) == 1, calls
        c.t += 2
        await ku.body()
        assert len(calls) == 2, calls
    run(go())


def test_slow_fetch_ends_unreachable_at_timeout():
    async def fetch(key):
        await asyncio.sleep(5)
    ku = st.KeyUsage(fetch, env=env_of({"OPENROUTER_API_KEY": "k1"}), timeout_s=0.05)
    b = run(ku.body())
    assert b["keys"]["signed_in"]["state"] == "unreachable", b


# ---- fetch_key_info against a stand-in server -------------------------------------

class _Handler(BaseHTTPRequestHandler):
    replies = {}
    seen_auth = []

    def do_GET(self):
        _Handler.seen_auth.append(self.headers.get("Authorization"))
        code, body = _Handler.replies[self.path]
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


@contextlib.contextmanager
def stand_in(replies):
    _Handler.replies = replies
    _Handler.seen_auth = []
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield "http://127.0.0.1:%d" % srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


def test_fetch_states_from_a_stand_in_server():
    ok_reply = json.dumps({"data": {"label": "x", "limit": 20, "limit_remaining": 3,
                                    "limit_reset": "monthly", "usage": 17}})
    with stand_in({"/ok": (200, ok_reply), "/no": (401, "{}"), "/err": (500, "boom"),
                   "/junk": (200, "not json"), "/nodata": (200, "{}")}) as base:
        ok = run(st.fetch_key_info(base + "/ok", FAKE_KEY, 2.0))
        assert ok == {"state": "ok", "used_pct": 85.0, "reset": "monthly", "warn": True}, ok
        assert _Handler.seen_auth[-1] == "Bearer " + FAKE_KEY
        assert run(st.fetch_key_info(base + "/no", FAKE_KEY, 2.0))["state"] == "refused"
        assert run(st.fetch_key_info(base + "/err", FAKE_KEY, 2.0))["state"] == "bad_reply"
        assert run(st.fetch_key_info(base + "/junk", FAKE_KEY, 2.0))["state"] == "bad_reply"
        assert run(st.fetch_key_info(base + "/nodata", FAKE_KEY, 2.0))["state"] == "bad_reply"


def test_unreachable_address_is_a_fixed_word():
    with stand_in({}) as base:
        dead = base
    b = run(st.fetch_key_info(dead + "/gone", FAKE_KEY, 1.0))
    assert b["state"] == "unreachable", b


def test_key_and_reply_never_reach_body_or_log():
    reply = json.dumps({"data": {"label": "SECRET-LABEL", "limit": 20, "limit_remaining": 3, "usage": 17}})
    out = io.StringIO()
    with stand_in({"/ok": (200, reply), "/no": (403, "SECRET-TEXT")}) as base:
        with contextlib.redirect_stdout(out):
            os.environ["OPENROUTER_KEY_INFO_URL"] = base + "/ok"
            os.environ["OPENROUTER_API_KEY"] = FAKE_KEY
            os.environ["OPENROUTER_API_KEY_ANON"] = FAKE_KEY + "-anon"
            try:
                b1 = run(st.key_usage_from_env().body())
                os.environ["OPENROUTER_KEY_INFO_URL"] = base + "/no"
                b2 = run(st.key_usage_from_env().body())
            finally:
                for n in ("OPENROUTER_KEY_INFO_URL", "OPENROUTER_API_KEY", "OPENROUTER_API_KEY_ANON"):
                    os.environ.pop(n, None)
    text = json.dumps([b1, b2]) + out.getvalue()
    assert b1["keys"]["signed_in"]["used_pct"] == 85.0, b1
    assert b2["keys"]["anonymous"]["state"] == "refused", b2
    # Values that must never appear in the body or the log. Words are not checked here:
    # the log's own prefix "[key-usage]" contains "usage" (a word list refused its own name).
    for forbidden in ("TESTONLY", "SECRET", "127.0.0.1", "$"):
        assert forbidden not in text, forbidden
    # The reply's own fields (label, limit, usage...) are kept out by an allow-list of keys.
    key_fields = {"state", "used_pct", "reset", "warn"}
    for b in (b1, b2):
        assert set(b) == {"keys", "warn", "warnings", "age_s"}, sorted(b)
        assert set(b["warnings"]) <= {st.ANON_FALLBACK_WARNING}, b["warnings"]
        assert set(b["keys"]) == {"signed_in", "anonymous"}, sorted(b["keys"])
        for name, k in b["keys"].items():
            assert set(k) <= key_fields, (name, sorted(k))


# ---- wiring in main.py -------------------------------------------------------------

def test_main_records_once_per_answer_attempt_and_serves_the_status():
    rec = "        _answer_status.record(_answer_failure_kind)\n"
    assert _MAIN.count("_answer_status.record(") == 1
    assert rec in _MAIN, "record call missing or not at the `if bot:` body's indent"
    i = _MAIN.index(rec)
    # after the except block that sets the kind, before the request's total timing
    assert _MAIN.rindex('stages_capture["answer_failure_kind"] = _answer_failure_kind', 0, i) < i
    assert _MAIN.index("tf = time.perf_counter()", i) > i
    j = _MAIN.rindex("    if bot:\n", 0, i)
    assert "\n    tf = " not in _MAIN[j:i] and "\n    return " not in _MAIN[j:i]
    # the route: status from the search only; both statuses in the body
    k = _MAIN.index('@app.get("/api/health/search")')
    route = _MAIN[k:k + 600]
    assert "await asyncio.gather(_search_check.result(), _key_usage.body())" in route
    assert "answer=_answer_status.body(), openrouter=usage" in route
    assert "status_code=200 if ok else 503" in route
    assert "from . import answer_status" in _MAIN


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
