# -*- coding: utf-8 -*-
"""Born-test for pipeline/reextract/ollama_endpoint.py and its seven consumers.

Run: python -B pipeline/reextract/test_ollama_endpoint.py

Chris's ruling of 2026-12-06, item 2, names two checks: "unset address refuses; .169
refuses". Both are here (`t_an_unset_address_refuses`, `t_the_old_cd_host_refuses`), and so is
the thing neither of them can witness -- that an allowed address still passes
(`t_the_new_cd_host_passes_and_comes_back_bare`). A suite of refusals alone would also pass if
this module refused everything, which would be a worse defect than the one it fixes.

WHAT THIS SUITE SCANS RATHER THAN RUNS
--------------------------------------
The seven consumers are not imported. Several of them read files and build dictionaries at
module scope, so importing one does work on disk, and one of them imports another. Their
conformance is therefore read off their source with `ast` -- not with a line regex, because
comments and docstrings in this directory name addresses on purpose, and a line regex cannot
tell those from code. `t_the_code_scanner_can_see_an_address_in_code` proves the scanner fires
on a literal in code and stays silent on the same literal in a comment or a docstring, in one
check, before any file is scanned with it. A scan whose instrument is unproven answers nothing.

WHAT IT DOES NOT CLAIM
----------------------
No network call and no model call: nothing here shows that 192.168.1.213 answers, holds a
model, or is the machine anyone meant. It also does not cover the six scripts in this directory
that still default to endpoint E; that population is pinned by name and by count in
`t_the_known_remainder_is_exactly_the_six_e_defaults`, so it cannot change in either direction
without this suite going red.

NO CHECK MAY VANISH SILENTLY. As in the guard's own born-test: each check appends its result,
`main` asserts the recorded count equals the number registered, and prints UNRUN by name
otherwise. That assertion is this suite's own null.
"""

from __future__ import annotations

import ast
import contextlib
import io
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ollama_endpoint as OE  # noqa: E402

G = OE.guard
RESULTS = []
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")

# The seven Chris's ruling names. Spelled out rather than globbed: if one is renamed or
# deleted, this suite must go red and be re-derived, not quietly scan six.
SEVEN = (
    "build3_run.py",
    "model_bakeoff.py",
    "overnight_run.py",
    "per_note_run.py",
    "router_run.py",
    "script_calibrate.py",
    "two_model_flag.py",
)

# The remainder, from docs/audits/ENDPOINT_AUDIT_laneA_20260920.md class B1: six scripts in
# this directory that default to endpoint E (192.168.1.179, closed production). Not fixed by
# item 2 and not hidden by it.
SIX_E_DEFAULTS = (
    "build_truthset.py",
    "extract_apparatus.py",
    "nikud_audit_run.py",
    "run_vol1.py",
    "two_model_corpus.py",
    "vol7_run.py",
)

NEW_CD_HOST = "192.168.1.213"
OLD_CD_HOST = "192.168.1.169"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def env(host=None, base_url=None):
    """Run with exactly the endpoint environment given, and nothing inherited.

    Both names the guard knows are set or deleted explicitly. An inherited OLLAMA_HOST would
    turn the unset-address check green for the wrong reason, which is the one way this suite
    could lie in the dangerous direction.
    """
    names = ("OLLAMA_HOST", "OLLAMA_BASE_URL")
    saved = {n: os.environ.get(n) for n in names}
    for n, v in (("OLLAMA_HOST", host), ("OLLAMA_BASE_URL", base_url)):
        if v is None:
            os.environ.pop(n, None)
        else:
            os.environ[n] = v
    try:
        yield
    finally:
        for n in names:
            if saved[n] is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = saved[n]


def refusal(fn, *a, **kw):
    """Call `fn` and return the exception it raised, or fail if it returned a value.

    Returning the exception rather than asserting a type here keeps each check free to say
    which refusal it expects -- the difference between "refused" and "refused for the right
    reason" is most of what these checks are for.
    """
    try:
        value = fn(*a, **kw)
    except Exception as e:  # noqa: BLE001
        return e
    raise AssertionError("expected a refusal, got %r" % (value,))


def code_only(src):
    """The executable source of a module: comments and docstrings removed, by ast.

    `ast.unparse` drops comments for free and the docstring of every module, class and
    function is popped here, so what comes back is the code a run would obey and nothing a
    person wrote about it.
    """
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                if len(body) == 1:
                    node.body = [ast.Pass()]
                else:
                    body.pop(0)
    return ast.unparse(tree)


# The env-variable names that could carry an endpoint. Written down rather than left to
# "any getenv with a default", because that wider predicate fires on getenv("PROBE_MODEL",
# "gemma4:31b") -- a model name, which is not what the ruling is about. Naming the class is
# a choice about the population being scanned, so it belongs in the file that scans.
ENDPOINT_ENV_WORDS = ("OLLAMA", "HOST", "ADDR", "ENDPOINT", "SERVER", "BASE_URL", "URL", "IP")


def names_an_endpoint(key):
    k = (key or "").upper()
    return any(w in k for w in ENDPOINT_ENV_WORDS)


def getenv_defaults(code):
    """Every `os.getenv(key, default)` with a literal key, as (key, default) pairs.

    By ast rather than by regex: a regex for `getenv\(([^)]*)\)` stops at the first closing
    bracket, so a default that is itself a call is read as having no default at all.
    """
    pairs = []
    for node in ast.walk(ast.parse(code)):
        if not isinstance(node, ast.Call) or len(node.args) < 2:
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
        if name not in ("getenv", "environ"):
            continue
        key = node.args[0]
        if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
            key = None
        default = node.args[1]
        pairs.append((key.value if key is not None else "<computed>",
                      getattr(default, "value", "<expr>")))
    return pairs


def imported_modules(src):
    """The top-level module names a source file imports, as a set, by ast."""
    names = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module.split(".")[0])
    return names


def read(name):
    with io.open(os.path.join(HERE, name), "r", encoding="utf-8") as fh:
        return fh.read()


def addresses_in_code(name):
    return sorted(set(IPV4.findall(code_only(read(name)))))


# ---------------------------------------------------------------------------
# the two checks the ruling names
# ---------------------------------------------------------------------------

def t_an_unset_address_refuses():
    """Item 2's first clause: "Remove the default so an unset address fails loudly."

    This is the case the seven scripts were started in by default, and the one the old
    `os.getenv("OLLAMA_HOST", "192.168.1.169")` answered with a switch's address.
    """
    with env(host=None, base_url=None):
        e = refusal(OE.require_bare_host, "borntest")
    assert isinstance(e, G.MissingEndpointError), type(e).__name__
    msg = str(e)
    assert "$OLLAMA_HOST" in msg, msg
    assert "no default on purpose" in msg, msg
    assert "pipeline/reextract/borntest.py" in msg, msg
    # The refusal must not suggest an address that is itself refused.
    for a in IPV4.findall(msg):
        if a in G.ALLOWED_ENDPOINTS:
            continue
        assert a in G.CLOSED_ENDPOINTS or a in G.REFUSED_DESTINATIONS, a
        assert "closed" in msg or "refused" in msg, msg
    assert OLD_CD_HOST not in msg, "the refusal offered the retired address"
    return "unset -> MissingEndpointError naming the file and $OLLAMA_HOST"


def t_the_old_cd_host_refuses():
    """Item 2's second clause: ".169 refuses" -- by both routes this module accepts.

    The env route is the one that matters most in practice: a stale shell, a stale scheduled
    job, a stale note in a runbook. Asserted as RefusedDestinationError specifically and
    asserted NOT to be UnassignedEndpointError, because the allow-list's complement already
    refuses .169 with a different and much less useful message; getting that one back would
    mean the by-name entry had gone.
    """
    for spelling in (OLD_CD_HOST, " %s " % OLD_CD_HOST):
        with env(host=spelling):
            e = refusal(OE.require_bare_host, "borntest")
        assert isinstance(e, G.RefusedDestinationError), type(e).__name__
        assert isinstance(e, G.ClosedEndpointError), "refusals subclass ClosedEndpointError"
        assert not isinstance(e, G.UnassignedEndpointError), (
            "fell through to the allow-list complement; the by-name entry is gone")
        assert "2026-12-06" in str(e), str(e)
    with env(host=None):
        e = refusal(OE.require_bare_host, "borntest", OLD_CD_HOST)
    assert isinstance(e, G.RefusedDestinationError), type(e).__name__
    return "env and explicit -> RefusedDestinationError, not the weaker complement refusal"


# ---------------------------------------------------------------------------
# the pass, which no refusal can witness
# ---------------------------------------------------------------------------

def t_the_new_cd_host_passes_and_comes_back_bare():
    """A module that refused everything would satisfy both checks above.

    The return value is asserted to be the bare address -- no scheme, no port, no trailing
    slash -- because every consumer interpolates it into "http://{host}:11434/...", so a
    scheme or a port coming back here builds a malformed URL at the call site.
    """
    with env(host=NEW_CD_HOST):
        from_env = OE.require_bare_host("borntest")
    with env(host=None):
        explicit = OE.require_bare_host("borntest", NEW_CD_HOST)
    for got in (from_env, explicit):
        assert got == NEW_CD_HOST, got
        assert "://" not in got and ":" not in got and "/" not in got, got
    # the address it returns is the one the guard holds for C, derived rather than retyped
    assert G.ENDPOINTS_BY_ID["C"] == "http://%s:11434" % from_env, G.ENDPOINTS_BY_ID["C"]
    assert from_env in G.ALLOWED_ENDPOINTS and "C" in G.ALLOWED_ENDPOINTS[from_env]
    return "env and explicit -> %r, and it is the guard's own C host" % from_env


def t_closed_e_and_f_still_refuse_through_this_module():
    """The older standing ruling, re-asserted at the new door.

    These seven scripts are in the directory where Lane B found the endpoint-E defaults, so
    the new entry point must not be a way around that refusal.
    """
    closed = sorted(G.CLOSED_ENDPOINTS)
    assert len(closed) == 2, closed
    for a in closed:
        with env(host=a):
            e = refusal(OE.require_bare_host, "borntest")
        assert isinstance(e, G.ClosedEndpointError), (a, type(e).__name__)
        assert G.CLOSED_ENDPOINTS[a] in str(e), str(e)
    return "%s refused with their letters named" % ", ".join(closed)


# ---------------------------------------------------------------------------
# the two stated limits, pinned so they cannot drift into silence
# ---------------------------------------------------------------------------

def t_a_port_bearing_value_refuses_instead_of_being_stripped():
    """D is unreachable from these call sites, and that must be said, not silently done.

    Stripping ":11435" would send a run to C while the operator had asked for D, and the
    artifacts would record a host nobody chose. The refusal must also still refuse when the
    port-bearing value names a REFUSED host, rather than reporting the shape problem first and
    letting a stale .169:11434 look like a formatting mistake.
    """
    with env(host="%s:11435" % NEW_CD_HOST):
        e = refusal(OE.require_bare_host, "borntest")
    assert isinstance(e, G.EndpointError), type(e).__name__
    assert "11435" in str(e) and "endpoint D" in str(e), str(e)
    assert "bare host" in str(e), str(e)
    with env(host="%s:11434" % OLD_CD_HOST):
        e = refusal(OE.require_bare_host, "borntest")
    assert isinstance(e, G.RefusedDestinationError), (
        "a port-bearing retired address was reported as a shape problem: %s" % type(e).__name__)
    return "host:port refused with D named; a refused host:port still refuses as refused"


def t_an_endpoint_id_is_refused_here_rather_than_resolved():
    """`require_bare_host("x", "C")` refuses, and the message says why.

    The guard prefers ids to addresses, and these call sites cannot take one: an id resolves
    to a URL, which is exactly the shape a bare-host call site cannot use. Pinned because it
    is a real limit of this entry point rather than a bug -- an operator who passes `C` gets
    an explanation, not a connect-time failure.
    """
    with env(host=None):
        e = refusal(OE.require_bare_host, "borntest", "C")
    assert isinstance(e, G.EndpointError), type(e).__name__
    assert "bare host" in str(e), str(e)
    assert G.ENDPOINTS_BY_ID["C"] in str(e), str(e)
    return "an id refuses with the URL it resolved to quoted back"


def t_ollama_base_url_alone_does_not_satisfy_these_call_sites():
    """The guard reads two env names; this entry point deliberately reads one.

    OLLAMA_BASE_URL carries a URL, which a bare-host call site cannot use, so accepting it
    would only move the refusal later and make the message worse. The refusal names the
    variable the operator should have set instead.
    """
    with env(host=None, base_url="http://%s:11434" % NEW_CD_HOST):
        e = refusal(OE.require_bare_host, "borntest")
    assert isinstance(e, G.MissingEndpointError), type(e).__name__
    assert "$OLLAMA_HOST" in str(e), str(e)
    assert "OLLAMA_BASE_URL" in G.DEFAULT_ENV_VARS, (
        "the guard no longer reads OLLAMA_BASE_URL, so this check is about nothing")
    return "a URL in $OLLAMA_BASE_URL refuses, naming $OLLAMA_HOST"


# ---------------------------------------------------------------------------
# the module itself
# ---------------------------------------------------------------------------

def t_a_missing_guard_refuses_to_run_rather_than_running_unrefused():
    """Proved by mutation, with the real path as the null arm.

    The failure this guards against is not a crash, it is a degradation: a consumer that
    cannot find the guard must stop, never continue with no refusals in force.
    """
    saved_path = OE.GUARD_PATH
    saved_mod = sys.modules.pop("_reextract_endpoint_guard", None)
    try:
        OE.GUARD_PATH = os.path.join(HERE, "no_such_endpoint_guard.py")
        assert not os.path.isfile(OE.GUARD_PATH)
        e = refusal(OE._load_guard)
        assert isinstance(e, RuntimeError), type(e).__name__
        assert "will not run" in str(e), str(e)
        # The message interpolates the path with %r, which on Windows doubles every
        # separator, so the raw path is not a substring of it. Compare the repr.
        assert repr(OE.GUARD_PATH) in str(e), str(e)
        assert "no_such_endpoint_guard.py" in str(e), str(e)
    finally:
        OE.GUARD_PATH = saved_path
        sys.modules.pop("_reextract_endpoint_guard", None)
    # null arm: the same call, the real path, must load -- otherwise the red above proves
    # nothing about the path check in particular.
    mod = OE._load_guard()
    sys.modules["_reextract_endpoint_guard"] = mod
    assert hasattr(mod, "resolve_ollama_bare_host"), dir(mod)
    assert saved_mod is None or os.path.samefile(mod.__file__, saved_mod.__file__)
    return "missing -> RuntimeError naming the path; real path -> loads (null arm)"


def t_this_module_is_not_a_second_guard():
    """It holds no address of its own, allowed or refused, and makes no decision.

    Every refusal in this suite came out of pipeline/common/endpoint_guard.py. If an address
    were to appear in this module's code, there would be two tables to keep in step and the
    whole point of routing through the guard would be gone.
    """
    assert addresses_in_code("ollama_endpoint.py") == [], addresses_in_code("ollama_endpoint.py")
    assert os.path.normpath(OE.GUARD_PATH) == os.path.normpath(
        os.path.join(HERE, os.pardir, "common", "endpoint_guard.py")), OE.GUARD_PATH
    assert os.path.samefile(G.__file__, OE.GUARD_PATH), (G.__file__, OE.GUARD_PATH)
    return "no address in its code; resolves to %s" % os.path.relpath(OE.GUARD_PATH, HERE)


# ---------------------------------------------------------------------------
# the consumers
# ---------------------------------------------------------------------------

def t_the_code_scanner_can_see_an_address_in_code():
    """The instrument, proved in both directions before anything is scanned with it.

    A scan that cannot see the thing it looks for passes on every file. This bait holds the
    same address three times -- in a docstring, in a comment, and in code -- and the scanner
    must report exactly the one in code.
    """
    bait = (
        '"""A docstring naming 192.168.1.169."""\n'
        '# A comment naming 192.168.1.188.\n'
        'HOST = "192.168.1.179"\n'
        'def f():\n'
        '    """Only a docstring, naming 192.168.1.198."""\n'
    )
    found = sorted(set(IPV4.findall(code_only(bait))))
    assert found == ["192.168.1.179"], found
    assert IPV4.findall(bait).count("192.168.1.169") == 1, "the bait no longer baits"
    return "code literal seen; docstring and comment literals ignored"


def t_the_getenv_scanner_can_see_an_endpoint_default():
    """The second instrument, proved on bait before the seven are scanned with it.

    Three ways the defect could be written, and one way it could not: a model name is not an
    endpoint, and a scanner that flags it would have to be ignored, which is how a scanner
    stops being read at all.
    """
    bait = (
        'import os\n'
        'A = os.getenv("OLLAMA_HOST", "192.168.1.169")\n'
        'B = os.getenv("VISION_SERVER", "x")\n'
        'C = os.getenv("PROBE_MODEL", "gemma4:31b")\n'
        'D = os.getenv("OLLAMA_HOST")\n'
        'E = os.getenv("API_BASE_URL", os.getenv("FALLBACK", "y"))\n'
    )
    pairs = getenv_defaults(bait)
    flagged = sorted(k for k, _ in pairs if names_an_endpoint(k))
    assert flagged == ["API_BASE_URL", "OLLAMA_HOST", "VISION_SERVER"], flagged
    # FALLBACK is seen but not flagged, which is the pair of facts this bait is for: the ast
    # scan reaches a getenv nested inside another call's argument list -- where a regex ending
    # at the first bracket does not -- and the name class then correctly leaves it alone.
    assert "FALLBACK" in [k for k, _ in pairs], "a nested getenv was not seen"
    assert not names_an_endpoint("FALLBACK"), "the name class widened"
    assert "PROBE_MODEL" in [k for k, _ in pairs], "the scanner missed a getenv entirely"
    assert not names_an_endpoint("PROBE_MODEL"), "a model name counted as an endpoint"
    assert "OLLAMA_HOST" not in [k for k, d in pairs if d == "<expr>"]
    return "endpoint defaults flagged, a model default not, a nested default seen"


def t_all_seven_consumers_route_through_this_module():
    """Each of the seven imports the entry point and calls it, by source, not by import.

    Counted per file so a file that imports it and never calls it -- the shape a half-applied
    patch leaves -- goes red rather than passing on the import alone.
    """
    missing = [f for f in SEVEN if not os.path.isfile(os.path.join(HERE, f))]
    assert not missing, "named consumers absent: %s" % missing
    for f in SEVEN:
        code = code_only(read(f))
        assert "from ollama_endpoint import require_bare_host" in code, f
        calls = len(re.findall(r"require_bare_host\(", code))
        assert calls >= 1, "%s imports the entry point and never calls it" % f
    return "%d/%d consumers import and call require_bare_host" % (len(SEVEN), len(SEVEN))


def t_no_consumer_holds_an_address_or_a_getenv_default():
    """The defect itself: an address in the code, or a default behind os.getenv.

    Both halves are needed. An address with no getenv is the model_bakeoff shape (an argparse
    default); a getenv with no address would be a default supplied some other way.
    """
    for f in SEVEN:
        code = code_only(read(f))
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
        assert "OLLAMA_HOST" not in code, (
            "%s reads the endpoint environment directly; it must go through the guard" % f)
        for key, default in getenv_defaults(code):
            assert not names_an_endpoint(key), (
                "%s: an endpoint default remains: getenv(%r, %r)" % (f, key, default))
    return "no address, no $OLLAMA_HOST read, no endpoint getenv default in any of the %d" % (
        len(SEVEN),)


def t_the_known_remainder_is_exactly_the_six_e_defaults():
    """What item 2 does not fix, pinned by name and by count so it cannot drift silently.

    These six default to 192.168.1.179 -- endpoint E, closed production -- which is a worse
    destination than the one item 2 removed. They are class B1 of
    docs/audits/ENDPOINT_AUDIT_laneA_20260920.md and are not in item 2's scope. Gated in both
    directions: if one is fixed, or a new one appears, this goes red and the set must be
    re-derived rather than a fix landing unrecorded.
    """
    holders = {}
    for f in sorted(os.listdir(HERE)):
        if not f.endswith(".py") or f == os.path.basename(__file__):
            continue
        found = addresses_in_code(f)
        if found:
            holders[f] = found
    assert sorted(holders) == sorted(SIX_E_DEFAULTS), (
        "the remainder changed: %s" % sorted(holders))
    for f, found in holders.items():
        assert found == ["192.168.1.179"], (f, found)
    assert "192.168.1.179" in G.CLOSED_ENDPOINTS, "E is no longer closed; re-derive this check"
    return "%d scripts still default to E (%s) -- out of item 2's scope, not hidden by it" % (
        len(holders), G.CLOSED_ENDPOINTS["192.168.1.179"])


def t_no_network_call_and_no_model_call_in_this_file():
    """The same claim the guard's born-test makes, for this suite.

    Nothing here connects to anything. Any green in this file is a statement about code, never
    about a machine.
    """
    forbidden = {"httpx", "requests", "urllib", "urllib3", "socket", "http", "subprocess"}
    # By ast, not by substring: this file names those libraries in the line above, so a
    # substring scan would match its own forbidden list and could only ever go red. What is
    # being asked is which modules the file imports, and that is a question about the tree.
    imported = imported_modules(read(os.path.basename(__file__)))
    assert not (imported & forbidden), sorted(imported & forbidden)
    # the instrument, proved: the same scan over bait that does import one
    bait = imported_modules("import os\nimport httpx as h\nfrom socket import socket\n")
    assert bait & forbidden == {"httpx", "socket"}, sorted(bait)
    return "imports %d modules, none of %d client libraries" % (len(imported), len(forbidden))


CHECKS = (
    t_an_unset_address_refuses,
    t_the_old_cd_host_refuses,
    t_the_new_cd_host_passes_and_comes_back_bare,
    t_closed_e_and_f_still_refuse_through_this_module,
    t_a_port_bearing_value_refuses_instead_of_being_stripped,
    t_an_endpoint_id_is_refused_here_rather_than_resolved,
    t_ollama_base_url_alone_does_not_satisfy_these_call_sites,
    t_a_missing_guard_refuses_to_run_rather_than_running_unrefused,
    t_this_module_is_not_a_second_guard,
    t_the_code_scanner_can_see_an_address_in_code,
    t_the_getenv_scanner_can_see_an_endpoint_default,
    t_all_seven_consumers_route_through_this_module,
    t_no_consumer_holds_an_address_or_a_getenv_default,
    t_the_known_remainder_is_exactly_the_six_e_defaults,
    t_no_network_call_and_no_model_call_in_this_file,
)


def main():
    print("born-test: pipeline/reextract/ollama_endpoint.py")
    print("  module: %s" % os.path.abspath(OE.__file__))
    print("  guard:  %s" % os.path.abspath(G.__file__))
    print()
    failed = []
    for fn in CHECKS:
        try:
            note = fn()
            RESULTS.append((fn.__name__, "ok", note))
            print("  ok    %-58s %s" % (fn.__name__, note))
        except AssertionError as e:
            RESULTS.append((fn.__name__, "FAIL", str(e)))
            failed.append(fn.__name__)
            print("  FAIL  %-58s %s" % (fn.__name__, e))
        except Exception:  # noqa: BLE001
            RESULTS.append((fn.__name__, "ERROR", "unexpected"))
            failed.append(fn.__name__)
            print("  ERROR %s" % fn.__name__)
            traceback.print_exc()

    ran = {name for name, _, _ in RESULTS}
    unrun = [fn.__name__ for fn in CHECKS if fn.__name__ not in ran]
    print()
    print("  %d checks registered, %d recorded, %d failing"
          % (len(CHECKS), len(RESULTS), len(failed)))
    if unrun:
        print("  UNRUN: %s" % ", ".join(unrun))
    assert len(RESULTS) == len(CHECKS), "checks vanished: %s" % unrun
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
