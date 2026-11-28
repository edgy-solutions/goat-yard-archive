# -*- coding: utf-8 -*-
u"""Born-test: a refused host never receives a byte from rung1_canary or run_rung.

WHAT WAS WRONG. `_check_endpoint` existed and was correct, but it ran only
inside ChatClassifier's constructor (rubric_chat.py). In both scripts that
construction happens AFTER the first residency read:

    rung1_canary.main()   ps_snapshot(ENDPOINT)            then ChatClassifier(...)
    run_rung.main()       ps_snapshot, tags_snapshot        then ChatClassifier(...)

So on a refused endpoint the guard raised -- after one request in the canary
and two in the runner. A gate belongs at the earliest point its inputs exist.
The fix moves nothing into a new module: each script now reads its URL only
through `guarded_endpoint()`, which calls the SAME guard object, and the raw
constant is private so a bypass is a NameError rather than a silent byte.

WHERE THE SENSOR SITS. At `socket.socket.connect` -- the lowest layer either
script can reach, below urllib, below http.client, below `_get_json`. It is
there on purpose: rubric_chat.py:481 records a self-test whose patch of
`_get_json` MISSED a direct `urlopen` call in the same file. A patch one layer
up proves only that one layer. This one records the attempt and raises before
the syscall, so nothing leaves the machine even when a check deliberately
exercises the old order.

WHAT THIS TEST DOES NOT ESTABLISH.
  * The sensor is at connect(), so for a URL naming a HOSTNAME the resolver
    would run first and a DNS query is traffic this test would not see. Every
    address in FORBIDDEN_HOSTS and RETIRED_HOSTS is a literal IP, so no
    resolution occurs on any path checked here. A future hostname endpoint
    needs the sensor moved to getaddrinfo, and this paragraph is the notice.
  * It does not run either main() end to end. main() writes header files and
    refuses on a dirty tree; running it here would make the test's result
    depend on the working tree. Instead the call-site shape is asserted over
    the real source with ast -- that every network call in both scripts takes
    `guarded_endpoint()` and that nothing but `guarded_endpoint` reads the raw
    URL -- which is what makes the three live refusal checks generalise from
    the function to the program.
  * It says nothing about whether 192.168.1.198 is the right endpoint, only
    that the refused ones are refused.

Run: python -B test_endpoint_in_request_path.py   (-B, not -I: sys.path.insert)
"""
import ast
import io
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SCRIPTS = ("rung1_canary", "run_rung")

# Hosts that must never receive a byte. Read from the guard itself rather than
# retyped: a list copied here would be a second thing to forget to update, and
# the test would then pass while the guard and the test disagreed.
import systemone_client as SC

REFUSED = tuple(SC.FORBIDDEN_HOSTS) + tuple(SC.RETIRED_HOSTS.keys())
ALLOWED_URL = "http://192.168.1.198:11434"


# --------------------------------------------------------------------------
# the sensor
# --------------------------------------------------------------------------
_real_connect = socket.socket.connect
_attempts = []


class WouldHaveSentBytes(Exception):
    """Raised INSTEAD of connecting, so the attempt is recorded and not made."""


def _recording_connect(self, address):
    _attempts.append(address)
    raise WouldHaveSentBytes("connect to %r blocked by the sensor" % (address,))


def arm():
    del _attempts[:]
    socket.socket.connect = _recording_connect


def disarm():
    socket.socket.connect = _real_connect


def hosts_touched():
    out = []
    for a in _attempts:
        out.append(a[0] if isinstance(a, tuple) and a else repr(a))
    return out


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def source_of(mod_name):
    return io.open(os.path.join(HERE, mod_name + ".py"), encoding="utf-8").read()


def func_def(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


def body_without_docstring(fn):
    body = list(fn.body)
    if (body and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, (ast.Str, ast.Constant))):
        body = body[1:]
    return "\n".join(ast.dump(s) for s in body)


def enclosing_funcs(tree):
    """{id(node): function name} for every node inside a FunctionDef."""
    owner = {}
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        for sub in ast.walk(fn):
            owner.setdefault(id(sub), fn.name)
    return owner


def is_guard_call(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "guarded_endpoint")


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------
CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


@check
def t_guard_is_the_existing_object_not_a_copy():
    """Both scripts hold the SAME function object, not their own rules."""
    n = 0
    for name in SCRIPTS:
        mod = sys.modules[name]
        assert hasattr(mod, "_check_endpoint"), "%s: no _check_endpoint" % name
        assert mod._check_endpoint is SC._check_endpoint, \
            "%s holds a different guard object" % name
        n += 1
    assert n == 2
    return n


@check
def t_the_bypassable_name_is_gone():
    """`ENDPOINT` must not exist: a call site using it is an import-time error."""
    n = 0
    for name in SCRIPTS:
        mod = sys.modules[name]
        assert not hasattr(mod, "ENDPOINT"), \
            "%s still exposes ENDPOINT; a call site can bypass the guard" % name
        assert isinstance(getattr(mod, "_ENDPOINT_URL"), str)
        assert callable(getattr(mod, "guarded_endpoint"))
        n += 3
    return n


@check
def t_only_guarded_endpoint_reads_the_raw_url():
    """ast over the real source: no other function may touch _ENDPOINT_URL.

    This is what makes the live refusal checks below say something about the
    PROGRAM and not just about one function. If any other function read the
    raw constant, the guard could be true of guarded_endpoint() and false of
    the script.
    """
    n = 0
    for name in SCRIPTS:
        tree = ast.parse(source_of(name))
        owner = enclosing_funcs(tree)
        reads = [nd for nd in ast.walk(tree)
                 if isinstance(nd, ast.Name) and nd.id == "_ENDPOINT_URL"
                 and isinstance(nd.ctx, ast.Load)]
        assert reads, "%s: no read of _ENDPOINT_URL at all" % name
        for nd in reads:
            who = owner.get(id(nd))
            assert who == "guarded_endpoint", \
                "%s: _ENDPOINT_URL is read in %r, which is not the guard" % (name, who)
            n += 1
    return n


@check
def t_every_network_call_site_takes_the_guard():
    """ps_snapshot / tags_snapshot / ChatClassifier(endpoint=...) all guarded."""
    n = 0
    for name in SCRIPTS:
        tree = ast.parse(source_of(name))
        owner = enclosing_funcs(tree)
        seen = 0
        for nd in ast.walk(tree):
            if not isinstance(nd, ast.Call) or not isinstance(nd.func, ast.Name):
                continue
            fname = nd.func.id
            if fname in ("ps_snapshot", "tags_snapshot"):
                # a docstring mention is not a Call node, so every hit is code
                assert nd.args and is_guard_call(nd.args[0]), \
                    "%s: %s(...) in %r does not take guarded_endpoint()" % (
                        name, fname, owner.get(id(nd)))
                seen += 1
                n += 1
            elif fname == "ChatClassifier":
                kw = dict((k.arg, k.value) for k in nd.keywords if k.arg)
                assert "endpoint" in kw, "%s: ChatClassifier without endpoint=" % name
                assert is_guard_call(kw["endpoint"]), \
                    "%s: ChatClassifier endpoint= is not guarded_endpoint()" % name
                seen += 1
                n += 1
        assert seen >= 2, "%s: only %d network call sites found -- the check " \
            "may have stopped matching the source" % (name, seen)
    return n


@check
def t_the_two_copies_have_not_drifted():
    """The two guarded_endpoint bodies are the same two statements.

    There are two copies because the ruling says to fix the transport in both
    scripts and leave the collapse to A2. Until that lands, this asserts they
    cannot drift apart -- one copy updated and the other not is the whole
    reason a shared module is wanted.
    """
    bodies = {}
    for name in SCRIPTS:
        fn = func_def(ast.parse(source_of(name)), "guarded_endpoint")
        assert fn is not None, "%s has no guarded_endpoint" % name
        bodies[name] = body_without_docstring(fn)
    a, b = [bodies[s] for s in SCRIPTS]
    assert a == b, "the two guarded_endpoint bodies have drifted:\n%s\n----\n%s" % (a, b)
    assert a.count("Call") >= 1
    return 2


@check
def t_sensor_sees_a_connection_the_null_for_everything_below():
    """POSITIVE CONTROL. A probe that cannot fire proves nothing by passing.

    127.0.0.1:9 is the discard port on this machine and is not a guarded
    address. The sensor must record exactly one attempt to it, and no byte is
    sent because the sensor raises in place of connect().
    """
    arm()
    try:
        try:
            SC._get_json("http://127.0.0.1:9/api/ps", timeout=2)
        except Exception:
            pass
        assert len(_attempts) == 1, "sensor recorded %d attempts, expected 1" % len(_attempts)
        assert hosts_touched() == ["127.0.0.1"], hosts_touched()
    finally:
        disarm()
    return 2


@check
def t_the_old_order_did_send_bytes():
    """THE NULL FOR THE FIX. ps_snapshot on a refused host, as main() used to
    call it, reaches connect(). This is the defect, reproduced and measured --
    without it, "zero bytes" below could be zero because nothing ran.
    """
    n = 0
    for host in REFUSED:
        arm()
        try:
            try:
                from rung_header import ps_snapshot
                ps_snapshot("http://%s:11434" % host, timeout=2)
            except Exception:
                pass
            assert hosts_touched() == [host], \
                "unguarded ps_snapshot to %s touched %r" % (host, hosts_touched())
            n += 1
        finally:
            disarm()
    assert n == len(REFUSED) and n >= 4
    return n


@check
def t_a_refused_host_never_receives_a_byte():
    """THE RULING'S CHECK, for every refused host and both scripts."""
    n = 0
    for name in SCRIPTS:
        mod = sys.modules[name]
        keep = mod._ENDPOINT_URL
        try:
            for host in REFUSED:
                mod._ENDPOINT_URL = "http://%s:11434" % host
                arm()
                try:
                    try:
                        mod.guarded_endpoint()
                        raise AssertionError(
                            "%s: guarded_endpoint() returned for %s" % (name, host))
                    except SC.EndpointRefused as e:
                        assert host in str(e), \
                            "%s: refusal for %s does not name it: %s" % (name, host, e)
                    assert _attempts == [], \
                        "%s: %s received %r" % (name, host, hosts_touched())
                    n += 2
                finally:
                    disarm()
        finally:
            mod._ENDPOINT_URL = keep
        assert mod._ENDPOINT_URL == keep
    return n


@check
def t_the_real_call_site_expression_sends_nothing():
    """The composed form the scripts actually contain: ps_snapshot(guarded_endpoint()).

    Python evaluates the argument first, so the guard raises before
    ps_snapshot has a URL to open. Checking the composition rather than the
    guard alone is the difference between "the guard refuses" and "the call
    site cannot fire".
    """
    from rung_header import ps_snapshot
    n = 0
    for name in SCRIPTS:
        mod = sys.modules[name]
        keep = mod._ENDPOINT_URL
        try:
            for host in REFUSED:
                mod._ENDPOINT_URL = "http://%s:11434" % host
                arm()
                try:
                    try:
                        ps_snapshot(mod.guarded_endpoint(), timeout=2)
                        raise AssertionError("no refusal for %s" % host)
                    except SC.EndpointRefused:
                        pass
                    assert _attempts == [], "%s: %r" % (name, hosts_touched())
                    n += 1
                finally:
                    disarm()
        finally:
            mod._ENDPOINT_URL = keep
    return n


@check
def t_a_url_with_no_scheme_is_refused_before_any_byte():
    """The guard's third branch: not a full http(s) URL. No default exists."""
    n = 0
    for name in SCRIPTS:
        mod = sys.modules[name]
        keep = mod._ENDPOINT_URL
        try:
            for bad in ("192.168.1.52:11434", "", None):
                mod._ENDPOINT_URL = bad
                arm()
                try:
                    try:
                        mod.guarded_endpoint()
                        raise AssertionError("%s: %r was accepted" % (name, bad))
                    except SC.EndpointRefused:
                        pass
                    assert _attempts == [], hosts_touched()
                    n += 1
                finally:
                    disarm()
        finally:
            mod._ENDPOINT_URL = keep
    return n


@check
def t_the_refusal_comes_from_the_guard_and_nothing_else():
    """MUTATION. Replace each script's guard with a no-op: the forbidden URL is
    then returned. Proves the refusals above are the guard's doing and not an
    accident of the environment -- a guard proved by green is not proved.
    """
    n = 0
    for name in SCRIPTS:
        mod = sys.modules[name]
        keep_url, keep_guard = mod._ENDPOINT_URL, mod._check_endpoint
        try:
            mod._ENDPOINT_URL = "http://%s:11434" % REFUSED[0]
            mod._check_endpoint = lambda url: url
            got = mod.guarded_endpoint()
            assert got == mod._ENDPOINT_URL, got
            n += 1
        finally:
            mod._ENDPOINT_URL, mod._check_endpoint = keep_url, keep_guard
        assert mod._check_endpoint is SC._check_endpoint, "%s not restored" % name
        n += 1
    return n


@check
def t_the_allowed_endpoint_still_passes_and_makes_no_request():
    """The guard must not become a wall. B4 passes, and reading the URL is not
    itself a request -- zero attempts, so no model was touched by this test.
    """
    n = 0
    for name in SCRIPTS:
        mod = sys.modules[name]
        keep = mod._ENDPOINT_URL
        try:
            mod._ENDPOINT_URL = ALLOWED_URL
            arm()
            try:
                assert mod.guarded_endpoint() == ALLOWED_URL
                assert _attempts == [], hosts_touched()
                n += 2
            finally:
                disarm()
        finally:
            mod._ENDPOINT_URL = keep
    return n


@check
def t_no_model_call_in_this_test():
    """This test sends nothing anywhere. The ruling says no model call is needed.

    MY FIRST VERSION OF THIS CHECK WAS WRONG ABOUT ITS POPULATION, and it is
    recorded rather than quietly corrected, because a check's expectation is a
    claim too. It grepped its own source for "/api/chat" and friends -- so it
    fired on its own forbidden list, which is a literal in this file. A check
    that cannot pass as written says nothing about the artefact; the obvious
    "fix" is to delete it.

    What a model call actually is here is a REQUEST, so the check is now over
    what this file can address and call: every http literal in it must be the
    loopback control, the allowed endpoint, or the refused-host template, and
    no model-calling name may be invoked at all.
    """
    tree = ast.parse(source_of("test_endpoint_in_request_path"))
    allowed_literals = set([
        "http://127.0.0.1:9/api/ps",   # the positive control, blocked at connect
        "http://%s:11434",             # built per refused host, sensor armed
        ALLOWED_URL,                   # read only, never opened
    ])
    # The bare scheme is this check's own predicate and addresses nothing, so
    # a literal must carry something after "http://" to count as an endpoint.
    # (That was the second time this one check scanned itself and refused; the
    # first is in the docstring above. A self-scanning probe needs its
    # population stated, not its assertion loosened.)
    urls = set(nd.value for nd in ast.walk(tree)
               if isinstance(nd, ast.Constant) and isinstance(nd.value, str)
               and nd.value.startswith("http://") and len(nd.value) > len("http://"))
    assert urls, "the check found no http literal at all -- it has stopped looking"
    assert urls <= allowed_literals, \
        "this test names an endpoint it should not: %r" % sorted(urls - allowed_literals)
    called = set(nd.func.id for nd in ast.walk(tree)
                 if isinstance(nd, ast.Call) and isinstance(nd.func, ast.Name))
    for bad in ("ChatClassifier", "classify", "canary_thinking_off", "main_rung"):
        assert bad not in called, "this test calls %s" % bad
    return len(urls) + 4


# --------------------------------------------------------------------------
def main():
    # The sensor is armed BEFORE the scripts are imported, so an import-time
    # request would be recorded and refused rather than sent.
    arm()
    try:
        import rung1_canary  # noqa: F401
        import run_rung      # noqa: F401
        assert _attempts == [], "importing the scripts touched %r" % hosts_touched()
    finally:
        disarm()
    print("imports made no request")

    results, assertions = [], 0
    for fn in CHECKS:
        try:
            k = fn()
            results.append(True)
            assertions += int(k or 0)
            print("  ok    %-52s (%d)" % (fn.__name__, k or 0))
        except Exception as e:
            results.append(False)
            print("  FAIL  %-52s %s: %s" % (fn.__name__, e.__class__.__name__, e))
    # A raise in a test file aborts rather than fails, so the denominator is
    # asserted: a short one means a check never ran.
    if len(results) != len(CHECKS):
        print("UNRUN: %d of %d checks produced no result" % (
            len(CHECKS) - len(results), len(CHECKS)))
        return 1
    print("\n%d checks, %d assertions, %d not passing"
          % (len(results), assertions, results.count(False)))
    print("sensor restored: %s" % (socket.socket.connect is _real_connect))
    return 1 if False in results else 0


if __name__ == "__main__":
    sys.exit(main())
