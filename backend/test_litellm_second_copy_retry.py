"""Born-tests for 20d item 5: "the API retrying a failed connection so the
second attempt reaches the other copy".

    unshare -rn sh -c 'ip link set lo up && .venv/bin/python -I -B backend/test_litellm_second_copy_retry.py'

The API adds no retry loop of its own. The litellm SDK in uv.lock (1.82.0)
already makes 3 attempts per call, each on a NEW connection, and a Kubernetes
Service balances each new connection on its own. A loop in gill_search.py
on top would multiply the attempts (3 x 3) and the worst-case wait with them.

These tests stand in for the Service with one loopback listener whose FIRST
connection behaves like a copy on a dead node and whose later connections
answer, like the surviving copy. They go through the real entry point,
GillSearchEngine._get_embedding, with the limits the chart sets made small.

They show: the search SUCCEEDS when the first connection fails, and how long
the failed attempt costs. They do NOT show that kube-proxy picks the other
copy on the retry: with two copies it picks at random per connection, so a
retry lands on the dead copy again with probability 1/2 until the dead pod
leaves the Service's endpoints. Only the test-site drill can measure that.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import socket
import sys
import threading
import time
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
CONNECT_S, READ_S = 1.0, 3.0
GUARD_S = 40.0

os.environ["LITELLM_EMBED_CONNECT_TIMEOUT_S"] = str(CONNECT_S)
os.environ["LITELLM_EMBED_READ_TIMEOUT_S"] = str(READ_S)
os.environ.setdefault("LITELLM_LOG", "ERROR")
for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
    os.environ.pop(k, None)
sys.path.insert(0, _ROOT)
gs = importlib.import_module("backend.gill_search")
VECTOR = [0.125, -0.25, 0.5]


class _TwoCopies:
    """Connection 1 is the dead copy (mode 'refuse' = reset at once, 'hang' =
    accepted and never answered); every later connection is the live copy."""

    def __init__(self, first):
        self.first, self.count, self.held = first, 0, []
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            c, _ = self.sock.accept()
            self.count += 1
            if self.count == 1 and self.first == "refuse":
                c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                             b"\x01\x00\x00\x00\x00\x00\x00\x00")
                c.close()
            elif self.count == 1 and self.first == "hang":
                self.held.append(c)
            else:
                threading.Thread(target=self._answer, args=(c,), daemon=True).start()

    @staticmethod
    def _answer(c):
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += c.recv(65536)
        head, _, body = buf.partition(b"\r\n\r\n")
        length = 0
        for line in head.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        while len(body) < length:
            body += c.recv(65536)
        out = json.dumps({"object": "list", "model": "qwen3-embedding",
                          "data": [{"object": "embedding", "index": 0, "embedding": VECTOR}],
                          "usage": {"prompt_tokens": 1, "total_tokens": 1}}).encode()
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                  b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(out) + out)
        c.close()


def _call(port):
    os.environ["LITELLM_PROXY_URL"] = "http://127.0.0.1:%d" % port

    async def run():
        t0 = time.perf_counter()
        try:
            v = await asyncio.wait_for(gs.GillSearchEngine._get_embedding(None, "grace"), GUARD_S)
            return v, None, time.perf_counter() - t0
        except asyncio.TimeoutError:
            return None, "NO LIMIT", time.perf_counter() - t0
        except Exception as e:
            return None, str(e), time.perf_counter() - t0

    return asyncio.run(run())


def test_the_module_under_test_is_THIS_worktree():
    assert os.path.realpath(gs.__file__) == os.path.join(_HERE, "gill_search.py"), gs.__file__
    assert (gs.EMBED_CONNECT_TIMEOUT_S, gs.EMBED_READ_TIMEOUT_S) == (CONNECT_S, READ_S)


def test_a_REFUSED_first_connection_is_retried_on_a_new_one_and_the_search_SUCCEEDS():
    srv = _TwoCopies("refuse")
    v, err, wall = _call(srv.port)
    assert err is None and v == VECTOR, (err, v)
    assert srv.count == 2, srv.count
    assert wall < 5, wall  # SDK backoff only; measured ~0.5-1 s


def test_a_HUNG_first_copy_costs_one_READ_limit_then_the_search_SUCCEEDS():
    # The case of a kept-alive connection to a pod whose node has gone: the
    # request is written into the void and only the read limit ends it.
    srv = _TwoCopies("hang")
    v, err, wall = _call(srv.port)
    assert err is None and v == VECTOR, (err, v)
    assert srv.count == 2, srv.count
    assert READ_S <= wall < READ_S + 5, wall


if __name__ == "__main__":
    EXPECTED_TEST_COUNT = 3
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  expected %d tests, collected %d -- a test silently disappeared"
              % (EXPECTED_TEST_COUNT, len(tests)))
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
