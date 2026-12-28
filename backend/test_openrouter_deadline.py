"""Born-tests for ruling 20261220r item 2: "Write the per-call timeout on the
OpenRouter call, with a test ... A visitor's search must not leave a call
running after the page has given up."

    unshare -rn sh -c 'ip link set lo up && .venv/bin/python -I -B backend/test_openrouter_deadline.py'

Run without a network on purpose: every model client here is pointed at a
loopback listener that stands in for OpenRouter (or the LiteLLM router), so a
mistake cannot reach a real server.

What "left running" means here, and how the tests see it: the stand-in server
holds each request open and records when the CLIENT closes the connection.
A call that is still running keeps its connection open. So the property
asserted is "the connection the answer stage opened is closed by the
deadline", seen from the server's side, not "the function returned".

The tests go through the real entry points: GroundedGillBot.forward (the DSPy
path, flag off, which is what prod runs), structured_answer.generate (the BAML
path, flag on), and bot._try_repair_quote_llm (RepairQuote on LocalRouter).
The deadline is made small (3 s) through ANSWER_DEADLINE_S.
"""
from __future__ import annotations

import ast
import importlib
import io
import json
import os
import re
import socket
import sys
import threading
import time
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
BUDGET_S = 3.0
SLACK_S = 1.5   # cancellation and socket teardown after the deadline
CLOSE_WAIT_S = 3.0

os.environ["ANSWER_DEADLINE_S"] = str(BUDGET_S)
os.environ["OPENROUTER_API_KEY"] = "test-not-a-key"
os.environ.setdefault("LITELLM_LOG", "ERROR")
os.environ.pop("GILL_STRUCTURED_ANSWER", None)
for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST"):
    os.environ.pop(k, None)
sys.path.insert(0, _ROOT)

import dspy  # noqa: E402

ad = importlib.import_module("backend.answer_deadline")
bot = importlib.import_module("backend.bot")
sa = importlib.import_module("backend.structured_answer")

DSPY_REPLY = ("[[ ## reasoning ## ]]\nstub reasoning\n\n"
              "[[ ## answer ## ]]\nstub answer\n\n"
              "[[ ## citations ## ]]\n[]\n\n"
              "[[ ## completed ## ]]")
CHUNKS = [{"citation": "[Vol 1, p. 1]", "verse_ref": "", "content": "In the beginning."}]


class _StandIn:
    """A loopback model server. mode 'hang': read the request, never answer,
    and record when the client closes. mode 'answer': reply with a chat
    completion. mode '503': refuse every request at once."""

    def __init__(self, mode):
        self.mode, self.count, self.closed_at, self.lock = mode, 0, [], threading.Lock()
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def open_connections(self):
        with self.lock:
            return self.count - len(self.closed_at)

    def _serve(self):
        while True:
            c, _ = self.sock.accept()
            with self.lock:
                self.count += 1
            threading.Thread(target=self._handle, args=(c,), daemon=True).start()

    @staticmethod
    def _read_request(c):
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = c.recv(65536)
            if not chunk:
                return None
            buf += chunk
        head, _, body = buf.partition(b"\r\n\r\n")
        length = 0
        for line in head.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        while len(body) < length:
            chunk = c.recv(65536)
            if not chunk:
                break
            body += chunk
        return body

    def _handle(self, c):
        try:
            self._read_request(c)
            if self.mode == "hang":
                while c.recv(65536):
                    pass
            elif self.mode == "503":
                out = b'{"error":{"message":"overloaded"}}'
                c.sendall(b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\n"
                          b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(out) + out)
            else:
                out = json.dumps({
                    "id": "x", "object": "chat.completion", "created": 0, "model": "m",
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": DSPY_REPLY}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                }).encode()
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                          b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(out) + out)
        except OSError:
            pass
        finally:
            with self.lock:
                self.closed_at.append(time.monotonic())
            try:
                c.close()
            except OSError:
                pass

    def wait_all_closed(self, limit_s=CLOSE_WAIT_S):
        end = time.monotonic() + limit_s
        while time.monotonic() < end:
            if self.count and self.open_connections() == 0:
                return True
            time.sleep(0.05)
        return self.count > 0 and self.open_connections() == 0


def _lm(port, retries=0):
    return dspy.LM("openai/stand-in", api_base="http://127.0.0.1:%d/v1" % port,
                   api_key="test-not-a-key", cache=False, num_retries=retries)


def _under_deadline(fn):
    """Run fn() with the deadline started now, as main.search does; return
    (result, exception, wall seconds)."""
    t0 = time.monotonic()
    token = ad.start(t0)
    try:
        return fn(), None, time.monotonic() - t0
    except Exception as e:  # noqa: BLE001
        return None, e, time.monotonic() - t0
    finally:
        ad.clear(token)


def _forward(port, retries=0):
    gb = bot.GroundedGillBot()
    with dspy.context(lm=_lm(port, retries)):
        return gb(question="What is grace?", context_chunks=CHUNKS, available_books="Genesis")


def _registry(port):
    from baml_py import ClientRegistry
    cr = ClientRegistry()
    cr.add_llm_client(name="StandIn", provider="openai",
                      options={"base_url": "http://127.0.0.1:%d/v1" % port,
                               "api_key": "test-not-a-key", "model": "stand-in"})
    cr.set_primary("StandIn")
    return cr


def _strip_comments(src):
    out = io.StringIO()
    for line in src.splitlines():
        out.write(re.sub(r"#.*$", "", line) + "\n")
    return out.getvalue()


def _read(rel):
    with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
        return f.read()


# --------------------------------------------------------------------------

def test_the_modules_under_test_are_THIS_worktree():
    for m, name in ((ad, "answer_deadline.py"), (bot, "bot.py"), (sa, "structured_answer.py")):
        assert os.path.realpath(m.__file__) == os.path.join(_HERE, name), m.__file__
    assert ad.budget_s() == BUDGET_S


def test_DSPY_answer_on_a_hung_server_ends_at_the_deadline_and_the_connection_is_CLOSED():
    srv = _StandIn("hang")
    _, err, wall = _under_deadline(lambda: _forward(srv.port))
    assert isinstance(err, ad.AnswerDeadlineExceeded), repr(err)
    assert srv.count >= 1, "the call never reached the stand-in: the test proves nothing"
    assert BUDGET_S - 0.3 <= wall < BUDGET_S + SLACK_S, wall
    assert srv.wait_all_closed(), "a connection is still open: the call was left running"


def test_after_a_cancelled_call_the_next_search_is_ANSWERED_through_its_own_dspy_context():
    hung = _StandIn("hang")
    _, err, _ = _under_deadline(lambda: _forward(hung.port))
    assert isinstance(err, ad.AnswerDeadlineExceeded), repr(err)
    good = _StandIn("answer")
    pred, err, wall = _under_deadline(lambda: _forward(good.port))
    # The request reached the answering server, not the hung one: the
    # dspy.context set in this thread was carried into the call's task.
    assert good.count >= 1, (good.count, repr(err))
    assert hung.wait_all_closed()
    assert err is None, repr(err)
    assert pred is not None and wall < BUDGET_S, wall


def test_DSPY_with_retries_on_a_failing_server_still_ends_by_the_deadline():
    srv = _StandIn("503")
    _, err, wall = _under_deadline(lambda: _forward(srv.port, retries=8))
    assert err is not None
    assert srv.count >= 1
    assert wall < BUDGET_S + SLACK_S, wall
    assert srv.wait_all_closed()


def test_with_under_a_second_left_the_call_is_NOT_STARTED():
    srv = _StandIn("answer")
    t0 = time.monotonic()
    token = ad.start(t0 - (BUDGET_S - 0.5))   # 0.5 s remain
    try:
        try:
            _forward(srv.port)
            raise AssertionError("the call ran with 0.5 s left")
        except ad.AnswerDeadlineExceeded:
            pass
    finally:
        ad.clear(token)
    time.sleep(0.3)
    assert srv.count == 0, srv.count


def test_STRUCTURED_answer_on_a_hung_server_ends_at_the_deadline_and_the_connection_is_CLOSED():
    srv = _StandIn("hang")
    _, err, wall = _under_deadline(lambda: sa.generate(
        context="ctx", question="What is grace?", available_books="Genesis",
        signed_in=False, baml_options={"client_registry": _registry(srv.port)}))
    assert isinstance(err, ad.AnswerDeadlineExceeded), repr(err)
    assert srv.count >= 1, "the call never reached the stand-in"
    assert BUDGET_S - 0.3 <= wall < BUDGET_S + SLACK_S, wall
    assert srv.wait_all_closed(), "a connection is still open: the call was left running"


def test_REPAIRQUOTE_on_a_hung_router_gives_up_at_the_deadline_and_closes():
    srv = _StandIn("hang")
    old = os.environ.get("LITELLM_PROXY_URL")
    os.environ["LITELLM_PROXY_URL"] = "http://127.0.0.1:%d" % srv.port
    try:
        out, err, wall = _under_deadline(
            lambda: bot._try_repair_quote_llm("a quote", "the source text"))
    finally:
        if old is None:
            os.environ.pop("LITELLM_PROXY_URL", None)
        else:
            os.environ["LITELLM_PROXY_URL"] = old
    assert err is None and out is None, (repr(err), out)   # swallowed, as any failure is
    assert srv.count >= 1, "RepairQuote never reached the stand-in"
    assert wall < BUDGET_S + SLACK_S, wall
    assert srv.wait_all_closed(), "RepairQuote's connection was left open"


def test_SOURCE_every_answer_stage_model_call_goes_through_run_bounded():
    b_src = _strip_comments(_read("backend/bot.py"))
    assert "answer_deadline.run_bounded(" in b_src
    assert re.search(r"self\.generate_answer\.acall\(", b_src)
    assert not re.search(r"self\.generate_answer\(", b_src), "a direct (unbounded) DSPy call"
    assert "baml_client.sync_client" not in b_src, "a sync BAML call cannot be cancelled"
    s_src = _strip_comments(_read("backend/structured_answer.py"))
    assert "baml_client.sync_client" not in s_src
    assert "answer_deadline.run_bounded(" in s_src
    m_src = _read("backend/main.py")
    tree = ast.parse(m_src)
    waits = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "attr", "") == "wait_for"
             and any(getattr(a.func, "attr", "") == "to_thread"
                     for a in n.args if isinstance(a, ast.Call))]
    assert len(waits) == 1, len(waits)
    kw = {k.arg: k.value for k in waits[0].keywords}
    assert "timeout" in kw and not isinstance(kw["timeout"], ast.Constant), \
        "the bot's wait is a literal again, not the deadline"
    code = _strip_comments(m_src)
    i_start = code.find("answer_deadline.start(")
    i_thread = code.find("asyncio.to_thread(bot")
    assert 0 <= i_start < i_thread, "the deadline must be set before to_thread copies the context"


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


def test_the_deadline_leaves_a_margin_under_the_PAGE_timeout():
    page_s = _page_timeout_ms(_ROOT) / 1000.0
    assert page_s == ad.PAGE_GIVES_UP_S, (page_s, ad.PAGE_GIVES_UP_S)
    assert ad.DEFAULT_DEADLINE_S + ad.MIN_MARGIN_S <= page_s
    saved = os.environ.pop("ANSWER_DEADLINE_S")
    try:
        assert ad.budget_s() == ad.DEFAULT_DEADLINE_S
        os.environ["ANSWER_DEADLINE_S"] = "89"
        try:
            ad.budget_s()
            raise AssertionError("a deadline past page-minus-margin was accepted")
        except ValueError:
            pass
    finally:
        os.environ["ANSWER_DEADLINE_S"] = saved


def test_the_deadline_error_is_a_TimeoutError_so_mains_handler_catches_it():
    import asyncio
    assert issubclass(ad.AnswerDeadlineExceeded, asyncio.TimeoutError)
    assert "except asyncio.TimeoutError:" in _read("backend/main.py")


if __name__ == "__main__":
    EXPECTED_TEST_COUNT = 10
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
