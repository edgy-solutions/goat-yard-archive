"""Passive status for /api/health/search: the answer stage and the OpenRouter keys.

RULING_20261220x item 4. /api/health/search runs a real retrieval but never an
answer-model call, because a public check address must not spend one. This
module adds what can be known about the answer half WITHOUT spending one:

1. `AnswerStatus` -- the outcome of the most recent answer-stage call that a
   visitor's search made in this process: "ok", or one of the fixed kinds in
   backend/answer_failure.py, with its age. It is passive: it says nothing until
   a visitor has searched, and it is per API process.

2. `KeyUsage` -- for each OpenRouter key the API holds (signed-in and
   anonymous), OpenRouter's GET /api/v1/key, which reports that key's spending
   limit and what remains of it in the current window and calls no model. The
   body carries only a percentage used, the reset window name and a warning at
   WARN_PCT. Never the key, never a dollar figure, never OpenRouter's text.

What this does NOT cover: whether the answer model works right now (only the
daily real search in the Worker's check proves that); which key a given
answer used (with GILL_STRUCTURED_ANSWER on, every answer uses the signed-in
key); a key with no limit set (reported "no_limit": there is nothing to
warn against); the account's credit balance (a different call); and OpenRouter
"budgets", which the reply may carry beside the key limit and which are not read.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Awaitable, Callable, Dict, Optional, Tuple

WARN_PCT = 80.0

# (name in the reply, environment variable). The anonymous key falls back to the
# signed-in key in main.py when unset; that key is then reported "not_configured",
# and the body carries ANON_FALLBACK_WARNING and sets warn (RULING_20261220aa: keep
# the fallback so anonymous visitors still get answers, but never silently).
KEYS: Tuple[Tuple[str, str], ...] = (
    ("signed_in", "OPENROUTER_API_KEY"),
    ("anonymous", "OPENROUTER_API_KEY_ANON"),
)

# Fixed text, word for word from the ruling. The only entry the "warnings" list can hold.
ANON_FALLBACK_WARNING = "anonymous key not set, using the signed-in key"


def anonymous_falls_back(env: Callable[[str], Optional[str]] = os.getenv) -> bool:
    """True when anonymous answers are being made on the signed-in key: the
    anonymous key is unset or blank and the signed-in key is set. With both unset
    there is nothing to fall back to (and no answers), so this is False."""
    return bool((env("OPENROUTER_API_KEY") or "").strip()) and not (env("OPENROUTER_API_KEY_ANON") or "").strip()


KEY_INFO_URL_DEFAULT = "https://openrouter.ai/api/v1/key"

# Fixed per-key states besides a measured percentage.
KEY_STATES = ("ok", "not_configured", "no_limit", "refused", "unreachable", "bad_reply")


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


class AnswerStatus:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._last: Optional[Tuple[float, str]] = None
        self._last_ok: Optional[float] = None
        self._last_failed: Optional[float] = None

    def record(self, failure_kind: Optional[str]) -> None:
        """Called once per answer-stage attempt: None if it did not raise."""
        now = self._clock()
        outcome = "ok" if failure_kind is None else str(failure_kind)
        self._last = (now, outcome)
        if failure_kind is None:
            self._last_ok = now
        else:
            self._last_failed = now

    def body(self) -> dict:
        now = self._clock()
        age = lambda t: None if t is None else round(now - t, 1)
        if self._last is None:
            return {"last": "none", "age_s": None, "last_ok_age_s": None, "last_failed_age_s": None}
        return {
            "last": self._last[1],
            "age_s": age(self._last[0]),
            "last_ok_age_s": age(self._last_ok),
            "last_failed_age_s": age(self._last_failed),
        }


def key_body_from_reply(data: dict) -> dict:
    """OpenRouter's /api/v1/key `data` object -> the fixed per-key body."""
    limit = data.get("limit")
    remaining = data.get("limit_remaining")
    reset = data.get("limit_reset") or "never"
    if limit is None:
        return {"state": "no_limit", "used_pct": None, "reset": reset, "warn": False}
    try:
        limit = float(limit)
        remaining = float(remaining)
    except (TypeError, ValueError):
        return {"state": "bad_reply", "used_pct": None, "reset": None, "warn": False}
    if limit <= 0:
        # A zero limit admits no spend at all: fully used.
        pct = 100.0
    else:
        pct = max(0.0, min(100.0, (limit - remaining) / limit * 100.0))
    pct = round(pct, 1)
    if not isinstance(reset, str) or len(reset) > 16:
        reset = "unknown"
    return {"state": "ok", "used_pct": pct, "reset": reset, "warn": pct >= WARN_PCT}


def _state_only(state: str) -> dict:
    return {"state": state, "used_pct": None, "reset": None, "warn": False}


async def fetch_key_info(url: str, key: str, timeout_s: float) -> dict:
    """One GET to OpenRouter's key-info address. Returns the fixed per-key body.
    Prints only fixed words and an exception's type name, never the key or reply."""
    import httpx

    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            r = await client.get(url, headers={"Authorization": "Bearer " + key})
    except Exception as e:
        print("[key-usage] unreachable (%s)" % type(e).__name__)
        return _state_only("unreachable")
    if r.status_code in (401, 403):
        print("[key-usage] refused (%d)" % r.status_code)
        return _state_only("refused")
    if r.status_code != 200:
        print("[key-usage] bad reply (%d)" % r.status_code)
        return _state_only("bad_reply")
    try:
        data = r.json().get("data")
        if not isinstance(data, dict):
            raise ValueError("no data object")
    except Exception as e:
        print("[key-usage] bad reply (%s)" % type(e).__name__)
        return _state_only("bad_reply")
    return key_body_from_reply(data)


class KeyUsage:
    def __init__(
        self,
        fetch: Callable[[str], Awaitable[dict]],
        env: Callable[[str], Optional[str]] = os.getenv,
        cache_s: float = 600.0,
        retry_s: float = 60.0,
        timeout_s: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._fetch = fetch
        self._env = env
        self.cache_s = cache_s
        self.retry_s = retry_s
        self.timeout_s = timeout_s
        self._clock = clock
        self._last: Optional[Tuple[float, Dict[str, dict], bool]] = None  # (at, keys, all_measured)
        self._inflight: Optional[asyncio.Task] = None
        self.fetches = 0  # GETs started; read by tests

    async def _one(self, env_name: str) -> dict:
        key = (self._env(env_name) or "").strip()
        if not key:
            return _state_only("not_configured")
        self.fetches += 1
        try:
            return await asyncio.wait_for(self._fetch(key), timeout=self.timeout_s)
        except asyncio.TimeoutError:
            return _state_only("unreachable")
        except Exception as e:
            print("[key-usage] failed (%s)" % type(e).__name__)
            return _state_only("unreachable")

    async def _run(self) -> Dict[str, dict]:
        bodies = await asyncio.gather(*(self._one(env) for _, env in KEYS))
        keys = {name: b for (name, _), b in zip(KEYS, bodies)}
        measured = all(b["state"] in ("ok", "no_limit", "not_configured") for b in keys.values())
        self._last = (self._clock(), keys, measured)
        return keys

    async def body(self) -> dict:
        now = self._clock()
        if self._last is not None:
            at, keys, measured = self._last
            if now - at < (self.cache_s if measured else self.retry_s):
                return self._wrap(keys, now - at)
        if self._inflight is None or self._inflight.done():
            self._inflight = asyncio.ensure_future(self._run())
        keys = await asyncio.shield(self._inflight)
        return self._wrap(keys, 0.0)

    def _wrap(self, keys: Dict[str, dict], age: float) -> dict:
        # Read from the environment on every call, not from the cached result, so the
        # warning cannot be hidden by a stored body.
        warnings = [ANON_FALLBACK_WARNING] if anonymous_falls_back(self._env) else []
        return {
            "keys": {k: dict(v) for k, v in keys.items()},
            "warn": any(v.get("warn") for v in keys.values()) or bool(warnings),
            "warnings": warnings,
            "age_s": round(age, 1),
        }


def key_usage_from_env() -> KeyUsage:
    url = os.getenv("OPENROUTER_KEY_INFO_URL", KEY_INFO_URL_DEFAULT)
    timeout_s = _float_env("KEY_USAGE_TIMEOUT_S", 5.0)

    async def fetch(key: str) -> dict:
        return await fetch_key_info(url, key, timeout_s)

    return KeyUsage(
        fetch,
        cache_s=_float_env("KEY_USAGE_CACHE_S", 600.0),
        retry_s=_float_env("KEY_USAGE_RETRY_S", 60.0),
        timeout_s=timeout_s,
    )
