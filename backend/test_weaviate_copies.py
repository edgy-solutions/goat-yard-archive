"""The API reads from an ordered list of Weaviate copies (ADR-0016 option 1, 0.4.0).

Run: python backend/test_weaviate_copies.py   (offline; no Weaviate, fake clients only)

Checked:
- WEAVIATE_COPIES parses in order. A malformed value raises; it never falls back.
  Unset, the one copy comes from WEAVIATE_URL etc. as before.
- Only "could not reach / did not answer" failures move to the next copy. The
  client's wrapped gRPC errors are recognised through the exception chain.
- The active copy, one retry on the next, the sticky switch and the log line.
  A hung copy is cut off by the per-copy deadline. A non-connectivity error
  moves nothing. A copy that failed at start is connected later.
- GillSearchEngine's collection handles route through the copies.
- Mutation arms: no deadline, switch on any error, no walk of the exception
  chain. Each must make a scenario fail.
The check count is asserted at the end.
"""
import ast
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402
from grpc import StatusCode  # noqa: E402
from grpc.aio import AioRpcError, Metadata  # noqa: E402
from weaviate import exceptions as wx  # noqa: E402

from backend import weaviate_copies as wc  # noqa: E402

EXPECTED_CHECKS = 27
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


# --- realistic exceptions ---------------------------------------------------------------------
def query_error_over(code):
    """What the client raises: WeaviateQueryError, the gRPC error only as its context."""
    try:
        raise AioRpcError(code, Metadata(), Metadata(), details="probe")
    except AioRpcError as e:
        try:
            raise wx.WeaviateQueryError(str(e.details()), "GRPC search")
        except wx.WeaviateQueryError as q:
            return q


def query_error_over_retry():
    """The measured case: HTTP up, gRPC refused; the client's retries end in this."""
    try:
        raise wx.WeaviateRetryError("probe", 5)
    except wx.WeaviateRetryError as e:
        try:
            raise wx.WeaviateQueryError(str(e), "GRPC search")
        except wx.WeaviateQueryError as q:
            return q


UNREACHABLE = lambda: query_error_over(StatusCode.UNAVAILABLE)  # noqa: E731
BAD_QUERY = lambda: query_error_over(StatusCode.INVALID_ARGUMENT)  # noqa: E731


# --- fake clients -----------------------------------------------------------------------------
class FakeClient:
    """script: list of outcomes, one per call: a value to return, an exception factory, or 'hang'."""

    def __init__(self, name, connect="ok", script=None):
        self.name, self.connect_mode, self.script = name, connect, list(script or [])
        self.calls = []

    async def connect(self):
        if self.connect_mode == "fail":
            raise wx.WeaviateStartUpError("probe")

    async def close(self):
        pass

    @property
    def collections(self):
        client = self

        class _Coll:
            def __init__(self, cname):
                self.cname = cname

            def __getattr__(self, ns):
                cname = self.cname

                class _NS:
                    def __getattr__(self, method):
                        async def call(*a, **k):
                            client.calls.append((cname, ns, method, a, k))
                            out = client.script.pop(0) if client.script else "%s-answer" % client.name
                            if out == "hang":
                                await asyncio.sleep(60)
                            if callable(out):
                                raise out()
                            return out
                        return call
                return _NS()

        class _Colls:
            def get(self, cname):
                return _Coll(cname)
        return _Colls()


def addr(name):
    return wc.CopyAddress(name, name + ".svc", 80, False, name + "-grpc.svc", 50051, False)


def copyset(clients, deadline=0.05, makes=None):
    """clients: {name: FakeClient or list of FakeClients (one per make)}."""
    log = []
    pools = {k: (v if isinstance(v, list) else [v]) for k, v in clients.items()}

    def make(a):
        if makes is not None:
            makes.append(a.name)
        pool = pools[a.name]
        return pool.pop(0) if len(pool) > 1 else pool[0]
    cs = wc.CopySet([addr(n) for n in clients], make, deadline_s=deadline, log=log.append)
    return cs, log


def run(coro, guard=2.0):
    async def guarded():
        return await asyncio.wait_for(coro, guard)
    return asyncio.run(guarded())


def op(client):
    return client.collections.get("CommentaryChunk").query.fetch_objects(limit=1)


# --- scenarios (re-run by the mutation arms) --------------------------------------------------
def scenario_failover():
    a, b = FakeClient("a", script=[UNREACHABLE]), FakeClient("b")
    cs, log = copyset({"a": a, "b": b})

    async def go():
        await cs.connect()
        return await cs.run(op)
    try:
        got = run(go())
    except Exception as e:
        return False, "raised %s" % type(e).__name__
    ok = (got == "b-answer" and cs.active == 1 and len(a.calls) == 1 and len(b.calls) == 1
          and any("copy a unreachable (WeaviateQueryError); retrying on copy b" in line for line in log))
    return ok, (got, cs.active, log)


def scenario_bad_query_moves_nothing():
    a, b = FakeClient("a", script=[BAD_QUERY]), FakeClient("b")
    cs, log = copyset({"a": a, "b": b})

    async def go():
        await cs.connect()
        return await cs.run(op)
    try:
        run(go())
        return False, "did not raise"
    except wx.WeaviateQueryError:
        pass
    except Exception as e:
        return False, "raised %s" % type(e).__name__
    ok = cs.active == 0 and not b.calls and not any("unreachable" in line for line in log)
    return ok, (cs.active, len(b.calls), log)


def scenario_hang_is_cut_off():
    a, b = FakeClient("a", script=["hang"]), FakeClient("b")
    cs, log = copyset({"a": a, "b": b}, deadline=0.05)

    async def go():
        await cs.connect()
        return await cs.run(op)
    try:
        got = run(go(), guard=1.0)
    except Exception as e:
        return False, "raised %s" % type(e).__name__
    return got == "b-answer" and cs.active == 1, (got, log)


# --- 1. configuration -------------------------------------------------------------------------
prod_like = {"WEAVIATE_URL": "http://weaviate.gya-backend.svc.cluster.local",
             "WEAVIATE_GRPC_HOST": "weaviate-grpc.gya-backend.svc.cluster.local",
             "WEAVIATE_PORT": "80", "WEAVIATE_GRPC_PORT": "50051"}
got = wc.copies_from_env(prod_like)
check("unset WEAVIATE_COPIES: one copy from today's prod settings, as before",
      got == [wc.CopyAddress("default", "weaviate.gya-backend.svc.cluster.local", 80, False,
                             "weaviate-grpc.gya-backend.svc.cluster.local", 50051, False)], got)
got = wc.copies_from_env({"WEAVIATE_URL": "weaviate.x:8080"})
check("unset: host:port with no scheme, gRPC host defaults to the HTTP host",
      [(c.http_host, c.http_port, c.grpc_host, c.grpc_port) for c in got] == [("weaviate.x", 8080, "weaviate.x", 50051)], got)
got = wc.copies_from_env({})
check("unset and no WEAVIATE_URL: the local copy", len(got) == 1 and got[0].local, got)
got = wc.copies_from_env({"WEAVIATE_URL": "https://w.example:8443"})
check("unset: https makes both channels secure", got[0].http_secure and got[0].grpc_secure and got[0].http_port == 8443, got)

two = ('[{"name": "b", "url": "http://weaviate.gya-backend.svc.cluster.local:80",'
       ' "grpc": "weaviate-grpc.gya-backend.svc.cluster.local:50051"},'
       ' {"name": "a", "url": "http://weaviate.gya-weaviate-a.svc.cluster.local",'
       ' "grpc": "weaviate-grpc.gya-weaviate-a.svc.cluster.local:50051"}]')
got = wc.copies_from_env({"WEAVIATE_COPIES": two, "WEAVIATE_URL": "http://ignored"})
check("WEAVIATE_COPIES: two copies in the given order; WEAVIATE_URL ignored",
      [(c.name, c.http_host, c.http_port, c.grpc_host, c.grpc_port) for c in got]
      == [("b", "weaviate.gya-backend.svc.cluster.local", 80, "weaviate-grpc.gya-backend.svc.cluster.local", 50051),
          ("a", "weaviate.gya-weaviate-a.svc.cluster.local", 80, "weaviate-grpc.gya-weaviate-a.svc.cluster.local", 50051)], got)

bad = {
    "not JSON": "[{",
    "empty list": "[]",
    "an object, not a list": '{"name": "a"}',
    "unknown key (typo)": '[{"name": "a", "url": "http://a", "grcp": "a:1"}]',
    "missing name": '[{"url": "http://a", "grpc": "a:1"}]',
    "grpc without port": '[{"name": "a", "url": "http://a", "grpc": "a"}]',
    "url without scheme": '[{"name": "a", "url": "a:80", "grpc": "a:1"}]',
    "duplicate names": '[{"name": "a", "url": "http://a", "grpc": "a:1"}, {"name": "a", "url": "http://b", "grpc": "b:1"}]',
}
missed = []
for label, raw in bad.items():
    try:
        wc.copies_from_env({"WEAVIATE_COPIES": raw, "WEAVIATE_URL": "http://fallback"})
        missed.append(label + ": accepted")
    except ValueError as e:
        if "WEAVIATE_COPIES" not in str(e):
            missed.append(label + ": message does not name the setting")
check("a malformed WEAVIATE_COPIES raises, naming the setting (%d cases), never falls back" % len(bad), not missed, missed)

# --- 2. which failures move to the next copy --------------------------------------------------
yes = {"query error over UNAVAILABLE": UNREACHABLE(),
       "query error over DEADLINE_EXCEEDED": query_error_over(StatusCode.DEADLINE_EXCEEDED),
       "query error over the client's retries (the measured case)": query_error_over_retry(),
       "asyncio timeout": asyncio.TimeoutError(),
       "start-up error": wx.WeaviateStartUpError("x"),
       "closed client": wx.WeaviateClosedClientError(),
       "httpx connect error": httpx.ConnectError("x")}
check("unreachable: %d kinds" % len(yes), all(wc.is_unreachable(e) for e in yes.values()),
      [k for k, e in yes.items() if not wc.is_unreachable(e)])
no = {"query error over INVALID_ARGUMENT": BAD_QUERY(),
      "bare query error": wx.WeaviateQueryError("x", "GRPC search"),
      "ValueError": ValueError("x"), "KeyError": KeyError("x")}
check("not unreachable: %d kinds" % len(no), not any(wc.is_unreachable(e) for e in no.values()),
      [k for k, e in no.items() if wc.is_unreachable(e)])

# --- 3. the copy set --------------------------------------------------------------------------
cs, log = copyset({"a": FakeClient("a"), "b": FakeClient("b")})
run(cs.connect())
check("connect, both up: serve from the first; the log names it",
      cs.active == 0 and any("serving from copy a; copies in order: a, b" in line for line in log), log)

cs, log = copyset({"a": FakeClient("a", connect="fail"), "b": FakeClient("b")})
run(cs.connect())
check("connect, first down: serve from the second; the log says the first was not reachable",
      cs.active == 1 and any("copy a not reachable at start" in line for line in log), log)

cs, log = copyset({"a": FakeClient("a", connect="fail"), "b": FakeClient("b", connect="fail")})
try:
    run(cs.connect())
    check("connect, all down: raises", False, "did not raise")
except wx.WeaviateStartUpError:
    check("connect, all down: raises", True)

a, b = FakeClient("a"), FakeClient("b")
cs, log = copyset({"a": a, "b": b})


async def healthy():
    await cs.connect()
    return await cs.run(op)


got = run(healthy())
check("healthy: the first copy answers; the second is not asked", got == "a-answer" and not b.calls, (got, b.calls))

ok, detail = scenario_failover()
check("first copy unreachable: one retry on the next; switch logged; active moves", ok, detail)

a, b = FakeClient("a", script=[UNREACHABLE]), FakeClient("b", script=["b1", "b2", UNREACHABLE])
cs, log = copyset({"a": a, "b": b})


async def sticky():
    await cs.connect()
    r1 = await cs.run(op)  # a fails -> b1
    r2 = await cs.run(op)  # straight to b -> b2
    calls_a = len(a.calls)
    r3 = await cs.run(op)  # b fails -> back to a
    return r1, r2, calls_a, r3


got = run(sticky())
check("the switch is sticky: the next call goes straight to the new copy", got[:3] == ("b1", "b2", 1), got)
check("when the new copy fails in turn, the call goes back to the first", got[3] == "a-answer" and cs.active == 0, (got, cs.active))

ok, detail = scenario_bad_query_moves_nothing()
check("a non-connectivity error is raised as it is and moves nothing", ok, detail)

a, b = FakeClient("a", script=[UNREACHABLE]), FakeClient("b", script=[UNREACHABLE])
cs, log = copyset({"a": a, "b": b})


async def both_down():
    await cs.connect()
    return await cs.run(op)


try:
    run(both_down())
    check("both unreachable: raises after one attempt on each", False, "did not raise")
except wx.WeaviateQueryError:
    check("both unreachable: raises after one attempt on each", len(a.calls) == 1 and len(b.calls) == 1,
          (len(a.calls), len(b.calls)))

ok, detail = scenario_hang_is_cut_off()
check("a hung copy is cut off by the per-copy deadline; the next answers", ok, detail)

a = FakeClient("a", script=[UNREACHABLE])
cs, log = copyset({"a": a})
try:
    run(cs.connect())
    run(cs.run(op))
    check("one copy, unreachable: raises; no retry line", False, "did not raise")
except wx.WeaviateQueryError:
    check("one copy, unreachable: raises; no retry line", not any("retrying" in line for line in log), log)

makes = []
a_dead, a_back = FakeClient("a", connect="fail"), FakeClient("a")
b = FakeClient("b", script=[UNREACHABLE])
cs, log = copyset({"a": [a_dead, a_back], "b": b}, makes=makes)


async def late_connect():
    await cs.connect()          # a fails at start; b serves
    return await cs.run(op)     # b unreachable -> a, connected now with a new client


got = run(late_connect())
check("a copy that failed at start is connected later, with a new client",
      got == "a-answer" and makes.count("a") == 2 and len(a_back.calls) == 1, (got, makes))

# --- 4. the engine ----------------------------------------------------------------------------
from backend import gill_search  # noqa: E402

fakes = {}
real_make = wc.make_async_client
wc.make_async_client = lambda a, headers: fakes.setdefault(a.name, FakeClient(a.name))
saved = {k: os.environ.get(k) for k in ("WEAVIATE_COPIES",)}
try:
    os.environ["WEAVIATE_COPIES"] = two
    eng = gill_search.GillSearchEngine()

    async def engine_calls():
        await eng.connect()
        r1 = await eng.chunks.query.hybrid(query="q", limit=3)
        r2 = await eng.entities.query.bm25(query="q")
        r3 = await eng.chunks.aggregate.over_all(group_by="book")
        await eng.close()
        return r1, r2, r3

    try:
        got = run(engine_calls())
    except Exception as e:  # recorded as a failed check, not an abort
        got = "raised %s" % type(e).__name__
    seen = [(c[0], c[1], c[2], c[4]) for c in fakes.get("b", FakeClient("b")).calls]
    check("engine: collection handles route through the first copy, arguments intact",
          got == ("b-answer",) * 3 and seen == [
              ("CommentaryChunk", "query", "hybrid", {"query": "q", "limit": 3}),
              ("TheologicalEntity", "query", "bm25", {"query": "q"}),
              ("CommentaryChunk", "aggregate", "over_all", {"group_by": "book"})] and not fakes.get("a", FakeClient("a")).calls,
          (got, seen))
    os.environ["WEAVIATE_COPIES"] = "[]"
    try:
        gill_search.GillSearchEngine()
        check("engine: a malformed WEAVIATE_COPIES stops construction", False, "constructed")
    except ValueError:
        check("engine: a malformed WEAVIATE_COPIES stops construction", True)
finally:
    wc.make_async_client = real_make
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gill_search.py")).read()
names = {n.attr for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Attribute)}
check("gill_search makes no Weaviate client itself (every client comes through the copies)",
      not ({"use_async_with_custom", "use_async_with_local", "connect_to_custom"} & names)
      and "make_async_client" in names, sorted(names & {"use_async_with_custom", "use_async_with_local", "make_async_client"}))

# --- 5. mutation arms -------------------------------------------------------------------------
real_wait_for, real_is_unreachable = wc.asyncio.wait_for, wc.is_unreachable


async def no_deadline(aw, timeout):
    return await aw


class _NoDeadlineAsyncio:
    def __getattr__(self, k):
        return no_deadline if k == "wait_for" else getattr(asyncio, k)


real_asyncio = wc.asyncio
wc.asyncio = _NoDeadlineAsyncio()
try:
    try:
        ok, _ = scenario_hang_is_cut_off()
    except Exception:
        ok = False
    check("MUT-NO-DEADLINE: without the per-copy deadline the hang scenario fails", not ok)
finally:
    wc.asyncio = real_asyncio

wc.is_unreachable = lambda e: True
try:
    ok, _ = scenario_bad_query_moves_nothing()
    check("MUT-SWITCH-ON-ANY: switching on every error fails the bad-query scenario", not ok)
finally:
    wc.is_unreachable = real_is_unreachable

wc.is_unreachable = lambda e: isinstance(e, wc._unreachable_types())
try:
    ok, _ = scenario_failover()
    check("MUT-NO-WALK: without walking the exception chain the failover scenario fails", not ok)
finally:
    wc.is_unreachable = real_is_unreachable

check("mutation arms restored the module", wc.asyncio is asyncio and wc.is_unreachable is real_is_unreachable
      and wc.make_async_client is real_make)

print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
