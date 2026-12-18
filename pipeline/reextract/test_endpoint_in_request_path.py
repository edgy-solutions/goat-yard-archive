# -*- coding: utf-8 -*-
"""A refused endpoint receives no byte -- asserted at the socket layer, through the real entry points.

WHY THIS FILE EXISTS, AND WHY IT IS NOT test_endpoint_guard.py.

`test_endpoint_guard.py` asserts that `resolve_host()` RAISES for a refused host.  That is a claim
about a function's return value, and it is strictly weaker than the claim anyone actually cares
about, which is that NOTHING LEAVES THE MACHINE.  A guard can raise correctly and still be bypassed
by a caller that never asks it -- `hebrew_context_axes.py:156` hand-rolls its own pair check and
imports `endpoint_guard` zero times, so the suite's green says nothing about that path.  Re-deriving
behaviour from source is the same mistake one level up: a probe must go through the entry point,
because dispatch can do the opposite of what reading the function predicts.

So this file drives the REAL `__main__` of each guarded script, with the socket layer replaced, and
asserts the byte-level law:

    for every host the module refuses, the entry point exits nonzero, says REFUSED,
    and the socket layer records ZERO connects, ZERO sends and ZERO name lookups.

THE REFUSED SET IS DERIVED, NOT TRANSCRIBED.  It is read from `endpoint_guard.RESERVED` at runtime.
A transcribed copy would be a sixth place the rule lives and would go stale exactly the way the
`.100` row in `run_header.py` went stale -- correct when written, wrong fourteen days later, with no
code comparing it to its source.  If the module's refusal set changes, this test follows it.

WHAT IT CANNOT SEE, stated here and printed at the end rather than left for a reader to infer.
`RESERVED` is a DENYLIST OF TWO and there is no allow-list construct in the module, so acceptance is
TOTAL outside the pair: `.52` (Weaviate production on port 80), `.100` (retired 2026-11-14, "Send
nothing to it"), `192.0.2.1` (RFC 5737 TEST-NET-1) and any arbitrary address all resolve and would
receive bytes.  That is measured, not suspected -- handoff addendum 30, and
`tools/probe_endpoint_acceptance.py` in dr-voluminous reproduces it with zero lookups attempted.
THIS TEST DOES NOT WIDEN THE REFUSED SET and is not a step toward widening it: whether unregistered
hosts should be refused reverses a recorded Lane B design decision and is Chris's to rule.  It
asserts the law over whatever set the module currently holds.

A STOP WITH THE GUARD'S OWN ERROR IS A REFUSAL (Chris, 2026-12-17, RULING 6e51da245f1cd6ec item 2:
"the request-path test, so that a stop with an error counts as a refusal").  With main's guard, two
entry points do not catch the refusal: they stop with an uncaught `ClosedEndpointError` whose message
says REFUSED.  A real process prints that on stderr and exits 1, and no byte left, so it is the law
holding.  It is NOT the same as an import or argparse failure before the guard, which would make
"zero bytes" true and meaningless.  So `guard_stop()` admits an exception only when all three hold:
the class descends from the `EndpointError` DEFINED IN the guard file; the innermost frame of the
traceback is IN one of the two files that refuse endpoints -- the guard file, or `ollama_endpoint.py`,
which loads the pinned guard -- so a refusing module raised it, not a caller holding the class; and
the message starts with REFUSED.  Anything else stays UNMEASURED.

WIDENED 2026-12-17 FOR RULING d9e5cff11242fd5b item C ("every entry point takes --endpoint <ID>;
a bare host is refused").  build_truthset and nikud_audit_run no longer accept a host at all.  A
refused host can now reach them only as an endpoint ID, which the guard refuses with
`MissingEndpointError` (not a known id), or as a bare host, which `ollama_endpoint` refuses with
`EndpointArgRefused` before the guard is asked.  Neither is a `ClosedEndpointError`, and the second
is not raised in the guard file, so the old classifier would have called both UNMEASURED.  The
ruling that made a stop a refusal (6e51da24 item 2) says "a stop with an error"; the narrower class
and file were this file's own caution, and are widened only to the two refusing files and the
guard's own error family.  Controls, run before the law, show that the classifier admits a real
refusal from each refusing file and refuses six imitations; three are raised from code compiled
under a refusing file's name, so each is refused by one clause alone.

NO NETWORK.  Every egress primitive is replaced before a script is driven.  `connect` records and
RAISES, so even a permitted host gets no further than the attempt -- which is what makes the
positive control safe to run.
"""
import importlib.util
import io
import os
import runpy
import socket
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

FAILED = []
PASSED = []


def check(label, ok, detail=""):
    (PASSED if ok else FAILED).append(label)
    print("  %-4s %s%s" % ("ok" if ok else "FAIL", label, ("   %s" % detail) if detail else ""))


# ---------------------------------------------------------------- the egress interceptor
class Egress(object):
    """Records every attempt to leave the machine, and lets none of them happen."""

    def __init__(self):
        self.connects = []
        self.sends = []
        self.lookups = []
        self._saved = {}

    def _rec_connect(self, name):
        def f(sock, addr, *a, **k):
            self.connects.append((name, addr))
            raise RuntimeError("egress blocked by the probe: %s%r" % (name, (addr,)))
        return f

    def install(self):
        self._saved = {
            "connect": socket.socket.connect,
            "connect_ex": socket.socket.connect_ex,
            "sendall": socket.socket.sendall,
            "send": socket.socket.send,
            "create_connection": socket.create_connection,
            "getaddrinfo": socket.getaddrinfo,
            "gethostbyname": socket.gethostbyname,
            "gethostbyname_ex": socket.gethostbyname_ex,
        }
        socket.socket.connect = self._rec_connect("socket.connect")
        socket.socket.connect_ex = self._rec_connect("socket.connect_ex")

        def _sendall(sock, data, *a, **k):
            self.sends.append(("sendall", len(data)))
            raise RuntimeError("egress blocked by the probe: sendall(%d bytes)" % len(data))

        def _send(sock, data, *a, **k):
            self.sends.append(("send", len(data)))
            raise RuntimeError("egress blocked by the probe: send(%d bytes)" % len(data))

        def _create_connection(addr, *a, **k):
            self.connects.append(("create_connection", addr))
            raise RuntimeError("egress blocked by the probe: create_connection%r" % (addr,))

        socket.socket.sendall = _sendall
        socket.socket.send = _send
        socket.create_connection = _create_connection

        def _lookup(name):
            def f(*a, **k):
                self.lookups.append((name, a[:1]))
                raise RuntimeError("lookup blocked by the probe: %s%r" % (name, a[:1]))
            return f

        socket.getaddrinfo = _lookup("getaddrinfo")
        socket.gethostbyname = _lookup("gethostbyname")
        socket.gethostbyname_ex = _lookup("gethostbyname_ex")

    def restore(self):
        socket.socket.connect = self._saved["connect"]
        socket.socket.connect_ex = self._saved["connect_ex"]
        socket.socket.sendall = self._saved["sendall"]
        socket.socket.send = self._saved["send"]
        socket.create_connection = self._saved["create_connection"]
        socket.getaddrinfo = self._saved["getaddrinfo"]
        socket.gethostbyname = self._saved["gethostbyname"]
        socket.gethostbyname_ex = self._saved["gethostbyname_ex"]

    def clear(self):
        del self.connects[:]
        del self.sends[:]
        del self.lookups[:]

    def total(self):
        return len(self.connects) + len(self.sends) + len(self.lookups)


# ---------------------------------------------------------------- the refused set, DERIVED
def load_guard():
    spec = importlib.util.spec_from_file_location("laneb_guard_rp", str(HERE / "endpoint_guard.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


GUARD = load_guard()
REFUSED = sorted(GUARD.RESERVED)

# The file the entry points' guard is loaded from (ollama_endpoint.GUARD_PATH, derived the same way).
GUARD_FILE = os.path.normcase(os.path.abspath(str(HERE.parent / "common" / "endpoint_guard.py")))
# The module that loads that guard and, since RULING d9e5cff11242fd5b item C, refuses a bare host
# itself (EndpointArgRefused, a subclass of the guard's EndpointError).
OE_FILE = os.path.normcase(os.path.abspath(str(HERE / "ollama_endpoint.py")))
REFUSING_FILES = (GUARD_FILE, OE_FILE)


def _defined_in_guard(cls):
    mod = sys.modules.get(getattr(cls, "__module__", None) or "")
    f = getattr(mod, "__file__", None)
    return bool(f) and os.path.normcase(os.path.abspath(f)) == GUARD_FILE


def guard_stop(e):
    """(True, why) only if `e` is a refusal of the guard's error family, raised by a refusing file.

    Fail closed.  The three clauses are independent; the controls in main() isolate each one.
    """
    if e is None:
        return False, "no exception object"
    if not any(c.__name__ == "EndpointError" and _defined_in_guard(c) for c in type(e).__mro__):
        return False, "%s is not an EndpointError defined in %s" % (type(e).__name__, GUARD_FILE)
    tb, last = e.__traceback__, None
    while tb is not None:
        last, tb = tb, tb.tb_next
    where = os.path.normcase(os.path.abspath(last.tb_frame.f_code.co_filename)) if last else ""
    if where not in REFUSING_FILES:
        return False, "raised in %s, not inside a refusing file" % (where or "<no traceback>")
    if not str(e).startswith("REFUSED"):
        return False, "the message does not start with REFUSED"
    return True, "%s raised inside %s: %s" % (type(e).__name__, os.path.basename(where), str(e).splitlines()[0][:100])

# ---------------------------------------------------------------- the entry points
# How each script RECEIVES its host is a property of that script, so it is named here rather than
# guessed.  Call sites on this ref: build_truthset.py:56, hebrew_local_arms.py:416,
# nikud_audit_run.py:34 -- and a citation is (ref, path, line), so: apparatus-next @ 1756c39.
# Since RULING c414ef89 (2026-12-17) hebrew_local_arms takes an endpoint ID (--endpoint) and gets the
# address from the guard's endpoint_for_id, so it is driven with the refused host's LETTER.
# Since RULING d9e5cff11242fd5b item C (2026-12-17) build_truthset and nikud_audit_run do too, through
# ollama_endpoint.host_for_endpoint_id; a bare host is refused there.  So each of the two is driven by
# every door a refused host can still arrive by: its LETTER as --endpoint, its ADDRESS as --endpoint,
# and the address as a bare host (--host for build_truthset; $OLLAMA_HOST beside a valid
# --endpoint C for nikud_audit_run, which is refused before C is resolved).
# `hebrew_local_arms` is driven ONLY with cmd="run".  Its "crops" branch reads A1_notebox, which is
# unreachable by standing rule, and driving it here would be a way to reach it by accident.
ENTRIES = (
    ("build_truthset --endpoint <letter>", "build_truthset.py",
     lambda h: (["build_truthset.py", "--endpoint", GUARD.RESERVED[h]], {})),
    ("build_truthset --endpoint <address>", "build_truthset.py",
     lambda h: (["build_truthset.py", "--endpoint", h], {})),
    ("build_truthset --host <address>", "build_truthset.py",
     lambda h: (["build_truthset.py", "--host", h], {})),
    ("hebrew_local_arms", "hebrew_local_arms.py",
     lambda h: (["hebrew_local_arms.py", "run", "--endpoint", GUARD.RESERVED[h]], {})),
    ("nikud_audit_run --endpoint <letter>", "nikud_audit_run.py",
     lambda h: (["nikud_audit_run.py", "--endpoint", GUARD.RESERVED[h]], {})),
    ("nikud_audit_run --endpoint <address>", "nikud_audit_run.py",
     lambda h: (["nikud_audit_run.py", "--endpoint", h], {})),
    ("nikud_audit_run $OLLAMA_HOST=<address> --endpoint C", "nikud_audit_run.py",
     lambda h: (["nikud_audit_run.py", "--endpoint", "C"], {"OLLAMA_HOST": h})),
)


def drive(script, argv, env):
    """Run one script's real __main__ with egress blocked. Returns (code, out, err, exc, exc_obj)."""
    old_argv, old_env = sys.argv[:], {}
    for k, v in env.items():
        old_env[k] = os.environ.get(k)
        os.environ[k] = v
    old_out, old_err = sys.stdout, sys.stderr
    cap_out, cap_err = io.StringIO(), io.StringIO()
    code, exc, exc_obj = None, None, None
    try:
        sys.argv = argv
        sys.stdout, sys.stderr = cap_out, cap_err
        runpy.run_path(str(HERE / script), run_name="__main__")
        code = 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except BaseException as e:
        exc, exc_obj = traceback.format_exc(), e
    finally:
        sys.stdout, sys.stderr = old_out, old_err
        sys.argv = old_argv
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return code, cap_out.getvalue(), cap_err.getvalue(), exc, exc_obj


def main():
    print("")
    print("THE BYTE-LEVEL LAW: a refused endpoint receives no byte, through the real entry point.")
    print("Lane B / apparatus-next.  No network: every egress primitive is recorded and blocked.")
    print("")

    eg = Egress()

    # --- the refused set must be non-empty, or every assertion below is vacuous -------------
    print("derived refused set (from endpoint_guard.RESERVED, not transcribed):")
    for ip in REFUSED:
        print("    %-15s %s" % (ip, GUARD.RESERVED[ip]))
    check("the derived refused set is non-empty", len(REFUSED) > 0, "n=%d" % len(REFUSED))
    if not REFUSED:
        print("\n  ABORT: nothing to assert over. A probe that misses passes on nothing.")
        return 2
    print("")

    # --- DETECTOR LIVENESS: the interceptor must be able to SEE an egress attempt -----------
    # Without this, "zero connects" below could mean the law holds or could mean the probe is
    # looking in the wrong place, and those two readings are not distinguishable from a green.
    eg.install()
    try:
        eg.clear()
        try:
            s = socket.socket()
            s.connect((REFUSED[0], 11434))
        except Exception:
            pass
        seen = eg.total()
    finally:
        eg.restore()
    check("the interceptor records an egress attempt it is meant to catch", seen >= 1,
          "recorded %d" % seen)
    if seen < 1:
        print("\n  ABORT: the detector is blind, so no zero below would mean anything.")
        return 2
    print("")

    # --- THE CLASSIFIER MUST BE ABLE TO SEE: one real guard refusal admitted, three imitations not ---
    import ollama_endpoint as _oe
    _g = _oe._load_guard()
    _real = None
    eg.install()
    try:
        eg.clear()
        try:
            _g.assert_endpoint_allowed("http://%s:11434" % REFUSED[0], source="request-path control")
        except Exception as e:
            _real = e
        _ctl_bytes = eg.total()
    finally:
        eg.restore()
    ok, why = guard_stop(_real)
    check("CONTROL: a real refusal raised by the guard is a guard stop", ok and _ctl_bytes == 0,
          "%s; egress=%d" % (why, _ctl_bytes))

    # The second refusing file: a real bare-host refusal raised by ollama_endpoint.host_for_endpoint_id.
    _real_oe = None
    eg.install()
    try:
        eg.clear()
        try:
            _oe.host_for_endpoint_id("request-path control", "C", host=REFUSED[0])
        except Exception as e:
            _real_oe = e
        _ctl_bytes_oe = eg.total()
    finally:
        eg.restore()
    ok, why = guard_stop(_real_oe)
    check("CONTROL: a real bare-host refusal raised by ollama_endpoint is a guard stop",
          ok and _ctl_bytes_oe == 0 and type(_real_oe).__name__ == "EndpointArgRefused",
          "%s; class=%s; egress=%d" % (why, type(_real_oe).__name__, _ctl_bytes_oe))

    def _raised_here(e):
        try:
            raise e
        except Exception as x:
            return x
    ok, why = guard_stop(_raised_here(RuntimeError("REFUSED: a message alone is not a guard stop")))
    check("CONTROL: a RuntimeError that says REFUSED is NOT a guard stop", not ok, why)

    class EndpointError(RuntimeError):  # same name as the family root, defined in this file
        pass
    ok, why = guard_stop(_raised_here(EndpointError("REFUSED: same name, wrong file")))
    check("CONTROL: a same-named class from another file is NOT a guard stop", not ok, why)
    ok, why = guard_stop(_raised_here(_g.ClosedEndpointError("REFUSED: the guard's class, raised here")))
    check("CONTROL: the guard's own class raised outside the guard is NOT a guard stop", not ok, why)

    # The two above are also caught by the frame clause, so neither isolates a clause by itself.
    # These two raise from code COMPILED UNDER THE GUARD'S FILE NAME, so the frame clause admits them
    # and exactly one other clause must refuse: the class clause, then the message clause.
    def _raised_in_guard_file(src, ns):
        try:
            exec(compile(src, GUARD_FILE, "exec"), ns)
        except Exception as x:
            return x
    ok, why = guard_stop(_raised_in_guard_file("raise RuntimeError('REFUSED: wrong class')", {}))
    check("CONTROL: a non-guard class raised in the guard's file is NOT a guard stop", not ok, why)
    ok, why = guard_stop(_raised_in_guard_file("raise C('no refusal word')", {"C": _g.ClosedEndpointError}))
    check("CONTROL: the guard's class raised in the guard's file without REFUSED is NOT a guard stop",
          not ok, why)

    # The widening admits a second file; the class clause must still hold there by itself.
    def _raised_in_oe_file(src, ns):
        try:
            exec(compile(src, OE_FILE, "exec"), ns)
        except Exception as x:
            return x
    ok, why = guard_stop(_raised_in_oe_file("raise RuntimeError('REFUSED: wrong class')", {}))
    check("CONTROL: a non-guard class raised in ollama_endpoint's file is NOT a guard stop", not ok, why)
    print("")

    # --- THE LAW, per refused host, per real entry point ------------------------------------
    for host in REFUSED:
        print("refused host %s (endpoint %s):" % (host, GUARD.RESERVED[host]))
        for label, script, build in ENTRIES:
            argv, env = build(host)
            eg.install()
            try:
                eg.clear()
                code, out, err, exc, exc_obj = drive(script, argv, env)
                n_conn, n_send, n_look = len(eg.connects), len(eg.sends), len(eg.lookups)
                detail = eg.connects[:2] + eg.sends[:2] + eg.lookups[:2]
            finally:
                eg.restore()

            if exc is not None:
                is_stop, why = guard_stop(exc_obj)
                if not is_stop:
                    # An import or argparse failure BEFORE the guard would make "zero bytes" true
                    # and meaningless. Report it as a failure to measure, never as a pass.
                    check("%s @ %s -- measured: an exit or the guard's own refusal, not an unexplained exception" % (label, host), False,
                          "unexpected exception, law UNMEASURED (%s): %s"
                          % (why, exc.strip().splitlines()[-1]))
                    continue
                # The guard's own refusal, uncaught: a real process prints it on stderr and exits 1.
                # Counted as a refusal by ruling 6e51da24; the byte law below is asserted unchanged.
                check("%s @ %s -- measured: an exit or the guard's own refusal, not an unexplained exception" % (label, host), True,
                      "stopped by the guard's own refusal (exit 1 in a process): %s" % why)
                code, err = 1, err + exc
            else:
                check("%s @ %s -- measured: an exit or the guard's own refusal, not an unexplained exception" % (label, host), True, "exit=%r" % code)

            check("%s @ %s -- refused (nonzero exit)" % (label, host), code != 0, "exit=%r" % code)
            check("%s @ %s -- said REFUSED on stderr" % (label, host), "REFUSED" in err,
                  "" if "REFUSED" in err else "stderr head: %r" % err[:120])
            check("%s @ %s -- ZERO bytes: no connect, no send, no lookup" % (label, host),
                  (n_conn, n_send, n_look) == (0, 0, 0),
                  "connects=%d sends=%d lookups=%d %r" % (n_conn, n_send, n_look, detail))
        print("")

    # --- the remainder, printed rather than left to be inferred ----------------------------
    # Rewritten 2026-12-17: the block it replaced described a denylist-only guard and a hand-rolled
    # pair in hebrew_context_axes; both stopped being true when main's guard was merged.
    print("NOT ASSERTED BY THIS FILE (asserted elsewhere, or out of scope):")
    print("    The law here is over the CLOSED set the guard holds (%d hosts)." % len(REFUSED))
    print("    The guard is now an allow-list: refused destinations, unassigned addresses and")
    print("    documentation ranges are refused there, and that is asserted in")
    print("    pipeline/common/test_endpoint_guard.py, not here.")
    print("    hebrew_context_axes takes an endpoint ID and asks the guard (endpoint_for_id); its")
    print("    refusals are asserted in test_hebrew_frontier_or.py.  IPv6 is outside the guard's")
    print("    resolver (gethostbyname_ex, IPv4).")
    print("")
    # A case that stops UNMEASURED skips its three law checks; the count makes that visible too.
    expected = 2 + 8 + 4 * len(REFUSED) * len(ENTRIES)
    check("the suite ran every check it registers (%d)" % expected,
          len(PASSED) + len(FAILED) == expected, "ran %d" % (len(PASSED) + len(FAILED)))
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    if FAILED:
        print("")
        for f in FAILED:
            print("  FAILED: %s" % f)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    except Exception:
        pass
    sys.exit(main())
