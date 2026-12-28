"""Born-tests for the per-attempt limits on the API's call to LiteLLM
(backend/gill_search.py, GillSearchEngine._get_embedding; ruling 20f).

    unshare -rn sh -c 'ip link set lo up && .venv/bin/python -I -B backend/test_litellm_call_timeouts.py'

Every server here is a socket on 127.0.0.1 started by the test. Run it with no
network (unshare -rn) so nothing can reach a model host even by mistake.

What it pins, through the real entry point (not a re-derivation):

  * a DEAD NODE (connect never completes) ends the search in seconds, bounded
    by the CONNECT limit, not the client default of 600 s;
  * a HUNG LiteLLM (connection accepted, no answer) is bounded by the READ limit;
  * the installed litellm SDK makes exactly 3 attempts per call, each on a NEW
    connection. The comments' "worst case about 3 x the limit" and item 5's
    "the next attempt can reach the other copy" both rest on this; an SDK
    upgrade that changes it fails here rather than silently;
  * the success path still returns the vector with the limits in place;
  * the chart sets both limits, and READ exceeds the proxy's per-server
    embedding timeout, so the proxy can fail over inside one API attempt.

It does NOT show that a Service sends the retry to a DIFFERENT copy: that is
kube-proxy's choice per connection, and only the test-site drill can show it.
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
CONNECT_S, READ_S = 1.0, 4.0
GUARD_S = 40.0  # a call that has not ended by now has no working limit

os.environ["LITELLM_EMBED_CONNECT_TIMEOUT_S"] = str(CONNECT_S)
os.environ["LITELLM_EMBED_READ_TIMEOUT_S"] = str(READ_S)
os.environ.setdefault("LITELLM_LOG", "ERROR")
for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
    os.environ.pop(k, None)
sys.path.insert(0, _ROOT)
gs = importlib.import_module("backend.gill_search")


class _Server:
    """A loopback listener in one of three modes: drop, hang, answer."""

    def __init__(self, mode):
        self.mode, self.count, self.held = mode, 0, []
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            self.count += 1
            if self.mode == "drop":
                c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                             b"\x01\x00\x00\x00\x00\x00\x00\x00")
                c.close()
            elif self.mode == "hang":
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
                          "data": [{"object": "embedding", "index": 0,
                                    "embedding": [0.25, -0.5, 0.75]}],
                          "usage": {"prompt_tokens": 1, "total_tokens": 1}}).encode()
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                  b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(out) + out)
        c.close()


def _dead_node_port():
    """A listener whose accept queue is full and never drained: new SYNs are
    dropped and connect() hangs, as for a pod on a node that has gone."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(0)
    port = srv.getsockname()[1]
    fillers = []
    for _ in range(8):
        c = socket.socket()
        c.setblocking(False)
        try:
            c.connect(("127.0.0.1", port))
        except BlockingIOError:
            pass
        fillers.append(c)
    time.sleep(0.5)
    probe = socket.socket()
    probe.settimeout(1.0)
    try:
        probe.connect(("127.0.0.1", port))
        hangs = False
    except socket.timeout:
        hangs = True
    finally:
        probe.close()
    # The precondition is asserted, not assumed: without it the test below
    # would pass on a fast refusal and say nothing about a dead node.
    assert hangs, "simulation failed: connect() to the full listener completed"
    return port, (srv, fillers)


def _call(port):
    os.environ["LITELLM_PROXY_URL"] = "http://127.0.0.1:%d" % port

    async def run():
        t0 = time.perf_counter()
        try:
            v = await asyncio.wait_for(gs.GillSearchEngine._get_embedding(None, "grace"), GUARD_S)
            return v, None, time.perf_counter() - t0
        except asyncio.TimeoutError:
            return None, "NO LIMIT: still waiting after %.0f s" % GUARD_S, time.perf_counter() - t0
        except Exception as e:  # the module's sentinel
            return None, str(e), time.perf_counter() - t0

    return asyncio.run(run())


def test_the_module_under_test_is_THIS_worktree_and_reads_the_limits_from_env():
    assert os.path.realpath(gs.__file__) == os.path.join(_HERE, "gill_search.py"), gs.__file__
    assert (gs.EMBED_CONNECT_TIMEOUT_S, gs.EMBED_READ_TIMEOUT_S) == (CONNECT_S, READ_S)


def test_a_DEAD_NODE_ends_the_search_within_the_CONNECT_limit():
    port, keep = _dead_node_port()
    v, err, wall = _call(port)
    assert v is None and err == "Theology Vector Engine is currently offline", (err, wall)
    # 3 attempts x 1 s connect + SDK backoff (~1.5 s); measured 4.5 s. If the
    # READ limit (4 s) governed connect instead, this would take ~13.5 s.
    assert wall < 3 * CONNECT_S + 4, wall
    del keep


def test_a_HUNG_proxy_ends_the_search_within_the_READ_limit():
    srv = _Server("hang")
    v, err, wall = _call(srv.port)
    assert v is None and err == "Theology Vector Engine is currently offline", (err, wall)
    assert 3 * READ_S <= wall < 3 * READ_S + 6, wall


def test_the_SDK_makes_exactly_THREE_attempts_each_on_a_NEW_connection():
    srv = _Server("drop")
    v, err, wall = _call(srv.port)
    assert v is None and err == "Theology Vector Engine is currently offline", err
    assert srv.count == 3, srv.count


def test_the_SUCCESS_path_still_returns_the_vector():
    srv = _Server("answer")
    v, err, wall = _call(srv.port)
    assert err is None, err
    assert v == [0.25, -0.5, 0.75], v
    assert srv.count == 1, srv.count


def _page_timeout_ms(root):
    """The page's search timeout in ms, read from the page's source: the second
    argument of the one `controller.abort(), X)` in App.tsx whose block sends the
    search with `sendSearch(`. A block runs from its abort to the first
    `clearTimeout(` after it, or to the next abort if that comes first; an abort with
    neither after it has no block. Other aborts, such as the feedback form's, are not
    the search's. X is a literal, or a name imported into
    App.tsx and defined once as `export const X = N` there."""
    import re as _re
    src = os.path.join(root, "frontend", "src")
    with open(os.path.join(src, "App.tsx")) as f:
        app = f.read()
    aborts = list(_re.finditer(r"controller\.abort\(\),\s*([A-Za-z_][A-Za-z0-9_]*|[0-9_]+)\)", app))
    assert aborts, "no controller.abort() timeout in App.tsx"
    def _block(i, m):
        ends = [e for e in (app.find("clearTimeout(", m.end()),
                            aborts[i + 1].start() if i + 1 < len(aborts) else -1) if e >= 0]
        return app[m.end():min(ends)] if ends else ""
    args = [m.group(1) for i, m in enumerate(aborts) if "sendSearch(" in _block(i, m)]
    assert len(args) == 1, ([m.group(1) for m in aborts], args)
    arg = args[0]
    if arg[0].isdigit():
        return int(arg.replace("_", ""))
    imp = _re.findall(r"import\s*\{[^}]*\b%s\b[^}]*\}\s*from\s*'\./([A-Za-z0-9_]+)(?:\.tsx?)?'" % arg, app)
    assert len(imp) == 1, (arg, imp)
    with open(os.path.join(src, imp[0] + ".ts")) as f:
        mod = f.read()
    vals = _re.findall(r"export\s+const\s+%s\s*=\s*([0-9_]+)\s*;" % arg, mod)
    assert len(vals) == 1, (arg, imp[0], vals)
    return int(vals[0].replace("_", ""))


def test_the_CHART_sets_both_limits_and_READ_exceeds_the_proxy_embed_timeout():
    import yaml
    chart = os.path.join(_ROOT, "charts", "goat-yard-archive")
    with open(os.path.join(chart, "values.yaml")) as f:
        values = yaml.safe_load(f)
    env = values["api"]["env"]
    connect = float(env["LITELLM_EMBED_CONNECT_TIMEOUT_S"])
    read = float(env["LITELLM_EMBED_READ_TIMEOUT_S"])
    router = values["litellm"]["router"]
    assert 0 < connect <= 5, connect
    assert read > float(router["embedTimeoutS"]), (read, router["embedTimeoutS"])
    assert router["numRetries"] == 0, router
    # Ruling 20261220h item 3: cool on the first failure, for 9 x the router
    # timeout (a hung first server then holds at most ~1 request in 10).
    assert router["allowedFails"] == 0, router
    assert router["cooldownTimeS"] == 9 * router["routerTimeoutS"], router
    # Ruling 20261220i: a hung router must fail over inside the page's own
    # wait. The wait is read from the page's source, not copied here.
    page_wait_s = _page_timeout_ms(_ROOT) / 1000
    assert page_wait_s > 0, page_wait_s
    assert float(router["routerTimeoutS"]) < page_wait_s, (router, page_wait_s)
    with open(os.path.join(chart, "templates", "configmap.yaml")) as f:
        cm = f.read()
    for key in ("LITELLM_EMBED_CONNECT_TIMEOUT_S", "LITELLM_EMBED_READ_TIMEOUT_S"):
        assert ".Values.api.env.%s" % key in cm, key


if __name__ == "__main__":
    EXPECTED_TEST_COUNT = 6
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
