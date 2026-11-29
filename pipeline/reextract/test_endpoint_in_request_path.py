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

# ---------------------------------------------------------------- the entry points
# How each script RECEIVES its host is a property of that script, so it is named here rather than
# guessed.  Call sites on this ref: build_truthset.py:56, hebrew_local_arms.py:416,
# nikud_audit_run.py:34 -- and a citation is (ref, path, line), so: apparatus-next @ 1756c39.
# `hebrew_local_arms` is driven ONLY with cmd="run".  Its "crops" branch reads A1_notebox, which is
# unreachable by standing rule, and driving it here would be a way to reach it by accident.
ENTRIES = (
    ("build_truthset",   "build_truthset.py",   lambda h: (["build_truthset.py", "--host", h], {})),
    ("hebrew_local_arms", "hebrew_local_arms.py", lambda h: (["hebrew_local_arms.py", "run", "--host", h], {})),
    ("nikud_audit_run",  "nikud_audit_run.py",  lambda h: (["nikud_audit_run.py"], {"OLLAMA_HOST": h})),
)


def drive(script, argv, env):
    """Run one script's real __main__ with egress blocked. Returns (code, out, err, exc)."""
    old_argv, old_env = sys.argv[:], {}
    for k, v in env.items():
        old_env[k] = os.environ.get(k)
        os.environ[k] = v
    old_out, old_err = sys.stdout, sys.stderr
    cap_out, cap_err = io.StringIO(), io.StringIO()
    code, exc = None, None
    try:
        sys.argv = argv
        sys.stdout, sys.stderr = cap_out, cap_err
        runpy.run_path(str(HERE / script), run_name="__main__")
        code = 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except BaseException:
        exc = traceback.format_exc()
    finally:
        sys.stdout, sys.stderr = old_out, old_err
        sys.argv = old_argv
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return code, cap_out.getvalue(), cap_err.getvalue(), exc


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
            s.connect(("192.168.1.169", 11434))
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

    # --- THE LAW, per refused host, per real entry point ------------------------------------
    for host in REFUSED:
        print("refused host %s (endpoint %s):" % (host, GUARD.RESERVED[host]))
        for label, script, build in ENTRIES:
            argv, env = build(host)
            eg.install()
            try:
                eg.clear()
                code, out, err, exc = drive(script, argv, env)
                n_conn, n_send, n_look = len(eg.connects), len(eg.sends), len(eg.lookups)
                detail = eg.connects[:2] + eg.sends[:2] + eg.lookups[:2]
            finally:
                eg.restore()

            if exc is not None:
                # An import or argparse failure BEFORE the guard would make "zero bytes" true and
                # meaningless. Report it as a failure to measure, never as a pass.
                check("%s @ %s -- reached the guard" % (label, host), False,
                      "unexpected exception, law UNMEASURED: %s" % exc.strip().splitlines()[-1])
                continue

            check("%s @ %s -- refused (nonzero exit)" % (label, host), code != 0, "exit=%r" % code)
            check("%s @ %s -- said REFUSED on stderr" % (label, host), "REFUSED" in err,
                  "" if "REFUSED" in err else "stderr head: %r" % err[:120])
            check("%s @ %s -- ZERO bytes: no connect, no send, no lookup" % (label, host),
                  (n_conn, n_send, n_look) == (0, 0, 0),
                  "connects=%d sends=%d lookups=%d %r" % (n_conn, n_send, n_look, detail))
        print("")

    # --- the remainder, printed rather than left to be inferred ----------------------------
    print("NOT ASSERTED BY THIS FILE, and measured to be FALSE if anyone assumed it:")
    print("    RESERVED is a DENYLIST OF %d and the module has no allow-list construct, so" % len(REFUSED))
    print("    acceptance is TOTAL outside it. These all resolve and WOULD receive bytes:")
    print("      192.168.1.52    Weaviate PRODUCTION on port 80 -- guarded in another lane's client,")
    print("                      and nowhere in this one")
    print("      192.168.1.100   B2, RETIRED 2026-11-14, register's words \"Send nothing to it\"")
    print("      192.0.2.1       RFC 5737 TEST-NET-1")
    print("      10.0.0.1        arbitrary, unassigned")
    print("    Measured in handoff addendum 30; reproduce with dr-voluminous")
    print("    reextract_vol1/tools/probe_endpoint_acceptance.py (0 lookups attempted).")
    print("    This file asserts the law over the set the module HOLDS. Widening that set reverses a")
    print("    recorded Lane B decision (unregistered hosts pass on purpose) and is Chris's to rule.")
    print("")
    print("    Also unasserted: hebrew_context_axes.py:156 hand-rolls the pair check and imports")
    print("    endpoint_guard zero times, so it is not an entry point this file can reach; and IPv6")
    print("    is outside the module entirely (the real resolver is gethostbyname_ex, IPv4).")
    print("")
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
