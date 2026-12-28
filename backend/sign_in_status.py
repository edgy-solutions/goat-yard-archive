"""Count of sign-in tokens that were not honoured, per reason, since this process started (F9).

backend/main.py auth_middleware serves a visitor whose token fails verification as anonymous. That is kept,
but never silently: each such request is counted here, and the counts appear under "sign_in" in
/api/health/search. The WARNING line on "gya.sign_in" (reason word and exception class name only; no token,
user id, address or exception text) is throttled: at most one per reason word per 60 seconds, and when it
is let through it says how many were not logged since the last one. The count is never throttled.

Reasons: "expired", "invalid" (any other bad token), "key_fetch" (the sign-in key set could not be fetched or
held no matching key), "other". An unknown word is counted as "other".

What this does NOT cover: it is per API process, so it resets on a restart and is not summed across replicas;
it counts requests, not visitors; a visitor with no token or a non-Bearer header is not counted. A named limit:
with CLERK_ISSUER unset, the verification block is skipped and Bearer requests are served anonymous with no
log and no count.
"""
from __future__ import annotations

import datetime
import threading
import time

WORDS = ("expired", "invalid", "key_fetch", "other")
LOG_EVERY_S = 60.0


class SignInStatus:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._counts = {w: 0 for w in WORDS}
        self._last_logged = {}  # word -> clock value at its last WARNING
        self._suppressed = {w: 0 for w in WORDS}  # not logged since the last WARNING for that word
        self._since = datetime.datetime.now(datetime.timezone.utc).isoformat()

    def record(self, word):
        """Count one failure. Returns (log, suppressed): whether a WARNING may be written now for this
        word, and, if so, how many were not logged since the previous one."""
        if word not in self._counts:
            word = "other"
        with self._lock:
            self._counts[word] += 1
            now = self._clock()
            last = self._last_logged.get(word)
            if last is None or now - last >= LOG_EVERY_S:
                n = self._suppressed[word]
                self._suppressed[word] = 0
                self._last_logged[word] = now
                return True, n
            self._suppressed[word] += 1
            return False, 0

    def body(self):
        with self._lock:
            return {"not_honoured": dict(self._counts), "since": self._since}


status = SignInStatus()
