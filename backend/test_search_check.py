"""Born-tests for backend/search_check.py and the route main.py serves it on.

    python -B backend/test_search_check.py

Standard library only: the probe is a stand-in coroutine, so no Weaviate, no
LiteLLM, no network. main.py cannot be imported here (it pulls in Weaviate and
DSPy), so the route assertions read it as text, as test_debug_gate.py does.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import time
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import search_check as sc  # noqa: E402

_MAIN = io.open(os.path.join(_HERE, "main.py"), encoding="utf-8").read()
_WORKER = io.open(os.path.join(os.path.dirname(_HERE), "worker.js"), encoding="utf-8").read()
EXPECTED_TEST_COUNT = 12


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def run(coro):
    return asyncio.run(coro)


def probe_returning(value, delay=0.0):
    async def probe():
        if delay:
            await asyncio.sleep(delay)
        return value
    return probe


def probe_raising(exc):
    async def probe():
        raise exc
    return probe


def test_module_is_this_worktrees():
    assert os.path.dirname(os.path.abspath(sc.__file__)) == _HERE, sc.__file__


def test_ok_when_results():
    body, ok = run(sc.SearchCheck(probe_returning([1, 2, 3])).result())
    assert ok and body["status"] == "ok" and body["stage"] == "ok" and body["results"] == 3, body


def test_empty_is_a_failure():
    body, ok = run(sc.SearchCheck(probe_returning([])).result())
    assert not ok and body["stage"] == "empty" and body["results"] == 0, body


def test_embedding_failure_named_and_text_dropped():
    body, ok = run(sc.SearchCheck(probe_raising(Exception(sc.EMBEDDING_SENTINEL + " MARKER-123"))).result())
    assert not ok and body["stage"] == "embedding", body
    assert "MARKER-123" not in json.dumps(body) and "offline" not in json.dumps(body), body


def test_other_failure_is_vector_search_and_text_dropped():
    body, ok = run(sc.SearchCheck(probe_raising(RuntimeError("http://probe-host.invalid:8080 secret-ish MARKER-456"))).result())
    assert not ok and body["stage"] == "vector_search", body
    assert "MARKER-456" not in json.dumps(body) and "probe-host.invalid" not in json.dumps(body), body
    assert set(body) == {"status", "stage", "results", "took_ms", "age_s"}, sorted(body)


def test_timeout_bounds_a_hang():
    t0 = time.perf_counter()
    body, ok = run(sc.SearchCheck(probe_returning([1], delay=5.0), timeout_s=0.2).result())
    wall = time.perf_counter() - t0
    assert not ok and body["stage"] == "timeout", body
    assert wall < 1.5, wall


def test_not_initialized():
    check = sc.from_env(lambda: None)
    body, ok = run(check.result())
    assert not ok and body["stage"] == "not_initialized", body


def test_cache_limits_real_searches():
    clock = Clock()
    check = sc.SearchCheck(probe_returning([1]), cache_s=30.0, clock=clock)

    async def go():
        a = await check.result()
        clock.t += 10.0
        b = await check.result()
        clock.t += 25.0  # 35 s after the run: stale
        c = await check.result()
        return a, b, c

    a, b, c = run(go())
    assert check.runs == 2, check.runs
    assert a[0]["age_s"] == 0.0 and b[0]["age_s"] == 10.0 and c[0]["age_s"] == 0.0, (a, b, c)


def test_concurrent_requests_share_one_run():
    check = sc.SearchCheck(probe_returning([1], delay=0.1))

    async def go():
        return await asyncio.gather(*[check.result() for _ in range(10)])

    outs = run(go())
    assert check.runs == 1, check.runs
    assert all(ok for _, ok in outs), outs


def test_a_caller_giving_up_does_not_cancel_the_run():
    check = sc.SearchCheck(probe_returning([1], delay=0.2))

    async def go():
        first = asyncio.ensure_future(check.result())
        await asyncio.sleep(0.05)
        first.cancel()
        second = await check.result()
        return second

    body, ok = run(go())
    assert check.runs == 1 and ok and body["stage"] == "ok", (check.runs, body)


def test_from_env_reads_settings():
    old = {k: os.environ.get(k) for k in ("SEARCH_CHECK_CACHE_S", "SEARCH_CHECK_TIMEOUT_S")}
    try:
        os.environ["SEARCH_CHECK_CACHE_S"] = "7"
        os.environ["SEARCH_CHECK_TIMEOUT_S"] = "3.5"
        check = sc.from_env(lambda: None)
        assert check.cache_s == 7.0 and check.timeout_s == 3.5, (check.cache_s, check.timeout_s)
        os.environ["SEARCH_CHECK_CACHE_S"] = "not-a-number"
        assert sc.from_env(lambda: None).cache_s == 240.0  # prod default, RULING_20261220y item 3
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_route_is_reachable_and_wired():
    # The path choice rests on worker.js forwarding /api/* -- assert that precondition.
    assert 'url.pathname.startsWith("/api/")' in _WORKER
    assert '@app.get("/api/health/search")' in _MAIN
    assert "_search_check = search_check.from_env(lambda: search_engine)" in _MAIN
    assert "status_code=200 if ok else 503" in _MAIN
    assert '"Cache-Control": "no-store"' in _MAIN
    # not under the per-user search limiter (the cache is the bound instead)
    i = _MAIN.index('@app.get("/api/health/search")')
    assert "@limiter" not in _MAIN[i - 200:i]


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
