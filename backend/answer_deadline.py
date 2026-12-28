"""One deadline for every model call a search's answer stage makes (ruling 20261220r).

"A visitor's search must not leave a call running after the page has given up."

The page gives up 90 s after it sends the search (frontend/src/App.tsx, the
AbortController). Before this module, the answer stage ran in a worker thread
under asyncio.wait_for(90): at 90 s the handler stopped WAITING, but the thread
went on. Its OpenRouter call had no timeout of its own (litellm's default is
6000 s, with 3 attempts), so it could run, and be paid for, long after the
visitor had been told to try again.

How the deadline is enforced:
  * The search handler starts the deadline at the moment the request arrives:
    ANSWER_DEADLINE_S (default 80 s) from then, leaving the response time to
    travel back before the page's 90 s.
  * Each model call in the answer stage goes through run_bounded(). The call is
    an async call, run on one long-lived event loop, and asyncio.wait_for
    CANCELS it when the deadline comes. Cancelling an async HTTP call closes
    its connection, so nothing is left running at the provider. A thread cannot
    be stopped this way, and a timeout given to the client library is not
    enough: an httpx timeout limits each wait between bytes, not the whole call,
    and baml-py 0.211.1 was seen to ignore a client's http.request_timeout_ms
    (a probe call was still open after 10 s with a 2 s setting).
  * A call is not started at all when less than MIN_START_S remains.
  * AnswerDeadlineExceeded is a TimeoutError, so the handler's existing
    `except asyncio.TimeoutError` answers the visitor with its "try again"
    message, before the page gives up.

Called outside a search (scripts, evals calling the bot directly) there is no
request deadline, and each call gets ANSWER_DEADLINE_S on its own.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextvars
import os
import threading
import time
from typing import Any, Awaitable, Callable, Optional

# The page's own limit (frontend/src/App.tsx: setTimeout(... abort, 90_000)).
# Checked against the frontend source by the test, so the two cannot drift apart.
PAGE_GIVES_UP_S = 90.0
# The least time ANSWER_DEADLINE_S must leave before the page gives up: the
# request's trip in, the work after the last model call, and the trip back.
MIN_MARGIN_S = 5.0
DEFAULT_DEADLINE_S = 80.0
# Do not start a call with less than this left; it could not finish.
MIN_START_S = 1.0
# The handler waits this much past the deadline for the answer stage to return
# its own AnswerDeadlineExceeded, which it then reports like any timeout.
SERVER_GRACE_S = 2.0

ENV_VAR = "ANSWER_DEADLINE_S"


class AnswerDeadlineExceeded(TimeoutError):
    """A model call was cancelled at the search's deadline, or not started."""


_deadline: contextvars.ContextVar[Optional[float]] = contextvars.ContextVar(
    "answer_deadline", default=None)


def budget_s() -> float:
    """Seconds from a request's arrival to its answer-stage deadline."""
    raw = os.getenv(ENV_VAR, "").strip()
    if not raw:
        return DEFAULT_DEADLINE_S
    value = float(raw)  # ValueError on garbage: loud, not a silent default
    if not (MIN_START_S < value <= PAGE_GIVES_UP_S - MIN_MARGIN_S):
        raise ValueError(
            f"{ENV_VAR}={raw!r}: must be over {MIN_START_S} s and at most "
            f"{PAGE_GIVES_UP_S - MIN_MARGIN_S} s (the page gives up at "
            f"{PAGE_GIVES_UP_S} s)")
    return value


def start(started_at: float) -> contextvars.Token:
    """Set the deadline for this request: budget_s() after `started_at`
    (a time.monotonic() reading taken when the request arrived). Returns the
    token for clear(). Set it BEFORE asyncio.to_thread, which copies the
    context into the worker thread."""
    return _deadline.set(started_at + budget_s())


def clear(token: contextvars.Token) -> None:
    _deadline.reset(token)


def remaining() -> Optional[float]:
    """Seconds left before the deadline, or None outside a search."""
    d = _deadline.get()
    return None if d is None else d - time.monotonic()


def server_wait_s(started_at: float) -> float:
    """How long the handler waits for the answer stage: to the deadline plus a
    short grace, so the stage's own cancellation is what normally ends it."""
    return max(0.1, started_at + budget_s() - time.monotonic() + SERVER_GRACE_S)


# One event loop, on its own thread, for every bounded call. A fresh loop per
# call would leave HTTP clients cached by the libraries bound to closed loops.
_loop: Optional[asyncio.AbstractEventLoop] = None
_loop_lock = threading.Lock()


def _get_loop() -> asyncio.AbstractEventLoop:
    global _loop
    with _loop_lock:
        if _loop is None or _loop.is_closed():
            loop = asyncio.new_event_loop()
            threading.Thread(target=loop.run_forever, name="answer-deadline-loop",
                             daemon=True).start()
            _loop = loop
        return _loop


def run_bounded(make_call: Callable[[], Awaitable[Any]], what: str) -> Any:
    """Run one async model call from synchronous code and return its result,
    cancelling it at the deadline.

    `make_call` returns the awaitable (for example
    `lambda: module.acall(...)`). It runs in a copy of the caller's context, so
    dspy.context(lm=...) and the deadline itself carry over."""
    left = remaining()
    timeout = budget_s() if left is None else left
    if timeout < MIN_START_S:
        raise AnswerDeadlineExceeded(
            f"{what}: not started, {max(timeout, 0.0):.1f} s left before the deadline")

    ctx = contextvars.copy_context()
    done: concurrent.futures.Future = concurrent.futures.Future()

    async def bounded():
        return await asyncio.wait_for(make_call(), timeout)

    def begin():
        task = _get_loop().create_task(bounded(), context=ctx)

        def finish(t: asyncio.Task) -> None:
            if t.cancelled():
                done.set_exception(AnswerDeadlineExceeded(f"{what}: cancelled"))
            elif t.exception() is not None:
                done.set_exception(t.exception())
            else:
                done.set_result(t.result())

        task.add_done_callback(finish)

    _get_loop().call_soon_threadsafe(begin)
    try:
        # wait_for inside ends the call by `timeout`; the extra seconds only
        # cover a wedged loop, which would otherwise hang this thread.
        return done.result(timeout=timeout + 10.0)
    except (asyncio.TimeoutError, concurrent.futures.TimeoutError) as e:
        if isinstance(e, AnswerDeadlineExceeded):
            raise
        raise AnswerDeadlineExceeded(
            f"{what}: cancelled at the deadline after {timeout:.1f} s") from e
