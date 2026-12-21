"""A check address that runs a real search, for an outside monitor (20d item 11).

GET /api/health/search runs one real retrieval: the query embedding through
LiteLLM, then the Weaviate hybrid search, via the same `search_gill` the site
uses. It answers 200 only when that returned at least one passage. Otherwise it
answers 503 with a fixed stage name.

Why /api/: worker.js forwards only /api/* and /scans/* to the cluster, so a
path outside /api/ cannot be reached from outside. /health and /health/stages
are in-cluster only.

What it covers: the stages that failed on 2026-12-19 (LiteLLM unreachable, so no
query embedding) and the vector store. What it does NOT cover: query expansion
and answer generation. Both call language models, and a check that an outside
monitor can trigger must not spend model calls. It also does not cover the
Cloudflare Worker and the tunnel as visitors use them, unless the monitor
calls it through the public hostname.

Load and abuse: the address is public. At most one real search runs per
`cache_s` seconds in each API process; every other request in that window gets
the stored result and its age. Concurrent requests during a run share that
run. The default is 240 s (RULING_20261220y item 3): prod runs one API process,
so the address can start at most 360 real searches a day whoever calls it, and
a monitor calling every 300 s always finds the stored result older than 240 s
unless someone else called in between, so it gets a fresh run or one at most
240 s old (`age_s` in the body says which). gya-test sets 1 s in its values. The run is bounded by `timeout_s`, so a hung dependency answers 503
"timeout" rather than holding the monitor's connection open.

The response never carries exception text, the probe query's results or any
address: only the fixed strings below and numbers.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Awaitable, Callable, List, Optional, Tuple

# A fixed, plain query that the corpus answers. It is a probe, not a user query.
PROBE_QUERY = "justification by faith"

# The sentinel _get_embedding raises when the embedding call fails
# (backend/gill_search.py). get_relevant_entities keys on the same string.
EMBEDDING_SENTINEL = "Theology Vector Engine is currently offline"

STAGES = ("ok", "embedding", "vector_search", "empty", "timeout", "not_initialized")


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


class SearchCheck:
    def __init__(
        self,
        probe: Callable[[], Awaitable[List]],
        cache_s: float = 240.0,
        timeout_s: float = 20.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._probe = probe
        self.cache_s = cache_s
        self.timeout_s = timeout_s
        self._clock = clock
        self._last: Optional[Tuple[float, dict, bool]] = None  # (finished_at, body, ok)
        self._inflight: Optional[asyncio.Task] = None
        self.runs = 0  # real searches started; read by tests

    async def _run_once(self) -> Tuple[dict, bool]:
        self.runs += 1
        t0 = self._clock()
        stage = "ok"
        n = 0
        try:
            results = await asyncio.wait_for(self._probe(), timeout=self.timeout_s)
            n = len(results or [])
            if n == 0:
                stage = "empty"
        except asyncio.TimeoutError:
            stage = "timeout"
        except _NotInitialized:
            stage = "not_initialized"
        except Exception as e:  # classified to a fixed name; the text is dropped
            stage = "embedding" if EMBEDDING_SENTINEL in str(e) else "vector_search"
            print("[search-check] failed at %s (%s)" % (stage, type(e).__name__))
        took_ms = int((self._clock() - t0) * 1000)
        ok = stage == "ok"
        body = {"status": "ok" if ok else "failed", "stage": stage, "results": n, "took_ms": took_ms}
        self._last = (self._clock(), body, ok)
        return body, ok

    async def result(self) -> Tuple[dict, bool]:
        now = self._clock()
        if self._last is not None and now - self._last[0] < self.cache_s:
            finished, body, ok = self._last
            return dict(body, age_s=round(now - finished, 1)), ok
        if self._inflight is None or self._inflight.done():
            self._inflight = asyncio.ensure_future(self._run_once())
        # shield: one caller giving up must not cancel the shared run
        body, ok = await asyncio.shield(self._inflight)
        return dict(body, age_s=0.0), ok


class _NotInitialized(Exception):
    pass


def from_env(get_engine: Callable[[], object]) -> SearchCheck:
    """Build the check main.py serves. `get_engine` returns the live search engine
    or None (read at call time, because main.py creates it at start-up)."""

    async def probe():
        engine = get_engine()
        if engine is None:
            raise _NotInitialized()
        return await engine.search_gill(query=PROBE_QUERY, limit=3, original_query=PROBE_QUERY)

    return SearchCheck(
        probe,
        cache_s=_float_env("SEARCH_CHECK_CACHE_S", 240.0),
        timeout_s=_float_env("SEARCH_CHECK_TIMEOUT_S", 20.0),
    )
