# -*- coding: utf-8 -*-
"""Born-test for pipeline/reextract/ollama_endpoint.py and its thirteen consumers.

Run: python -B pipeline/reextract/test_ollama_endpoint.py

Chris's ruling of 2026-12-06, item 2, names two checks: "unset address refuses; .169
refuses". Both are here (`t_an_unset_address_refuses`, `t_the_old_cd_host_refuses`), and so is
the thing neither of them can witness -- that an allowed address still passes
(`t_the_new_cd_host_passes_and_comes_back_bare`). A suite of refusals alone would also pass if
this module refused everything, which would be a worse defect than the one it fixes.

WHAT THIS SUITE SCANS, AND WHAT IT RUNS
---------------------------------------
The structural checks do not import the consumers. Several of them read files and build dictionaries at
module scope, so importing one does work on disk, and one of them imports another. Their
conformance is therefore read off their source with `ast` -- not with a line regex, because
comments and docstrings in this directory name addresses on purpose, and a line regex cannot
tell those from code. `t_the_code_scanner_can_see_an_address_in_code` proves the scanner fires
on a literal in code and stays silent on the same literal in a comment or a docstring, in one
check, before any file is scanned with it. A scan whose instrument is unproven answers nothing.

WHAT IT DOES NOT CLAIM
----------------------
No network call and no model call: nothing here shows that 192.168.1.213 answers, holds a
model, or is the machine anyone meant. The six scripts that used to default to endpoint E are now in
scope with the original seven, and the remainder is pinned at EMPTY by
`t_the_remainder_is_empty_and_the_directory_census_is_pinned`, so neither a new address
nor a new unlisted script can appear without this suite going red.

Two checks DO call main(). They are the only ones that could have caught what broke
twice while the six were being fixed: a file that imports the entry point, calls it,
compiles, and raises NameError on the first real run. For their duration the single send
layer -- httpx in extract_apparatus -- is replaced by an object that raises on any
attribute access, so a refusal that stopped working turns into a red check here instead
of model traffic to a closed production endpoint.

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

# Class B1 of docs/audits/ENDPOINT_AUDIT_laneA_20260920.md: six scripts that defaulted to
# endpoint E (192.168.1.179, closed production) -- a worse destination than item 2's .169.
# Fixed under Chris's standing endpoint-safety ruling, after item 2 and in the same shape.
# Still spelled out separately from SEVEN because the two sets have different histories and
# a reader tracing either ruling needs to see which files it covered.
SIX_FORMER_E_DEFAULTS = (
    "build_truthset.py",
    "extract_apparatus.py",
    "nikud_audit_run.py",
    "run_vol1.py",
    "two_model_corpus.py",
    "vol7_run.py",
)

# Every consumer in this directory. The scanners iterate this; the two sets above record
# which ruling reached which file.
THIRTEEN = SEVEN + SIX_FORMER_E_DEFAULTS


# Anything that can put bytes on a network to a model. Deliberately NOT the same set as the
# `forbidden` local in t_no_network_call_and_no_model_call_in_this_file: that one includes
# subprocess, because this suite must not shell out, while a pipeline script that calls
# subprocess for `git rev-parse` is not a sender. Two questions, two populations.
CLIENT_LIBRARIES = {"httpx", "requests", "urllib", "urllib3", "aiohttp", "socket",
                    "openai", "ollama", "baml_client"}

# The files in this directory that reach a client library but are NOT entry points in
# THIRTEEN. Derived by ast over every .py here, not by hand: an import of httpx, requests,
# urllib, socket, aiohttp, openai, ollama or baml_client.
#
# The first four take `host` as a function parameter and build `http://{host}:11434/...` from
# it. Their caller is in THIRTEEN and has already been through the guard, so the property that
# keeps them honest is negative: no address of their own and no environment read. The moment
# one of them grows an `os.getenv("OLLAMA_HOST", ...)` it has become an entry point without
# the refusals, and t_a_send_layer_obtains_no_address_of_its_own goes red.
#
# endpoint_canary.py and run_header.py joined on 2026-12-17 (Lane B, RULING c414ef89ec667300:
# "Code gets its endpoint from the guard by endpoint ID.  No address literal outside the guard
# and its tests."): both take the hostport from their caller -- the canary reads through it, the
# header reads /api/tags from it -- and since that ruling neither holds an address (run_header's
# letter table is derived from the guard).
SEND_LAYERS = (
    "column_probe.py",
    "hebrew_recrop.py",
    "per_note_extract.py",
    "script_probe.py",
    "endpoint_canary.py",
    "run_header.py",
)

# The classes below were added by Lane B on 2026-12-17 under RULING c414ef89ec667300, item 1
# (recorded word for word in dr-voluminous reextract_vol1/audits/
# RULING_laneB_ten_files_one_rule_20261217_c414ef89ec667300.json): "Code gets its endpoint from the
# guard by endpoint ID.  No address literal outside the guard and its tests.  A file that is dead or
# laptop-only is marked so it refuses loudly."  Each class has a positive property, asserted in
# t_every_declared_class_has_its_property, so a file cannot be parked in one to get out of a check.
#
# GUARD_SIDE: the guard's own pin and the guard's tests.  The ruling allows these literals: the pin
# states the ruling's addresses INDEPENDENTLY of the guard (deriving them from the guard would make
# it check itself), and the tests name the addresses they assert refusals over.  Skipped by the
# holders scan; must name endpoint_guard and import no client library.
GUARD_SIDE = ("guard_pin.py", "test_endpoint_guard.py")
# ENTRY_BY_ID: entry points that take an endpoint ID and ask the guard (endpoint_for_id).  Unlike
# THIRTEEN they accept no address at all, so they are not driven through ollama_endpoint.
ENTRY_BY_ID = ("hebrew_context_axes.py", "hebrew_local_arms.py")
# HOSTED_ROUTED: hosted calls that go through the guard's sanctioned hosted_route.
HOSTED_ROUTED = ("localizer45_run.py",)
# SOCKET_BLOCKING_TESTS: tests that import socket only to REPLACE its egress primitives, so that a
# send is recorded and refused.  Asserted by the assignment to socket.socket.connect.
SOCKET_BLOCKING_TESTS = ("test_endpoint_in_request_path.py", "test_localizer45_tiersend.py")

# escalation_tier.py also imports httpx, and is listed apart from the four above because it is
# a different case, not a send layer with a host parameter: it POSTs to
# https://openrouter.ai/api/v1/chat/completions directly. That is a hosted endpoint, and the
# guard has a sanctioned hosted route for exactly this (refused by default; allowed only when
# the caller names an approval record and a key-file path outside every repo; key read at call
# time, never logged). This file does not go through it.
#
# Pinned, not fixed. Rerouting a hosted call is governed by Chris's ruling of 2026-11-30 and
# is a change to make deliberately, with the approval record named, rather than as a line in a
# commit about removing .179 defaults. It is here so the fact is recorded in executable form
# and so a reader of this suite is not told the census is clean when it is not.
HOSTED_UNROUTED = ("escalation_tier.py",)
# Four more, recorded 2026-12-17 by Lane B (RULING c414ef89): hosted callers that hold no address
# and do not go through hosted_route either.  Same reason as above: routing them is a deliberate
# change under the 2026-11-30 ruling, put to Chris, not a line in this commit.
HOSTED_UNROUTED += ("cost_recompute.py", "hebrew_aperture_frontier.py", "hebrew_frontier_or.py",
                    "score45_run.py")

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


def t_all_thirteen_consumers_route_through_this_module():
    """Each of the thirteen imports the entry point and calls it, by source, not by import.

    Counted per file so a file that imports it and never calls it -- the shape a half-applied
    patch leaves -- goes red rather than passing on the import alone.
    """
    missing = [f for f in THIRTEEN if not os.path.isfile(os.path.join(HERE, f))]
    assert not missing, "named consumers absent: %s" % missing
    for f in THIRTEEN:
        code = code_only(read(f))
        assert "from ollama_endpoint import require_bare_host" in code, f
        calls = len(re.findall(r"require_bare_host\(", code))
        assert calls >= 1, "%s imports the entry point and never calls it" % f
    return "%d/%d consumers import and call require_bare_host" % (len(THIRTEEN),
                                                                  len(THIRTEEN))


def t_no_consumer_holds_an_address_or_a_getenv_default():
    """The defect itself: an address in the code, or a default behind os.getenv.

    Both halves are needed. An address with no getenv is the model_bakeoff shape (an argparse
    default); a getenv with no address would be a default supplied some other way.
    """
    for f in THIRTEEN:
        code = code_only(read(f))
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
        assert "OLLAMA_HOST" not in code, (
            "%s reads the endpoint environment directly; it must go through the guard" % f)
        for key, default in getenv_defaults(code):
            assert not names_an_endpoint(key), (
                "%s: an endpoint default remains: getenv(%r, %r)" % (f, key, default))
    return "no address, no $OLLAMA_HOST read, no endpoint getenv default in any of the %d" % (
        len(THIRTEEN),)


def t_the_remainder_is_empty_and_the_directory_census_is_pinned():
    """No script in this directory holds an address, and the consumer list is complete.

    This check used to pin the remainder at exactly six by name, and it went red the moment
    they were fixed -- which is what a gate in both directions is for, and the reason the
    fix could not land unrecorded. It now pins the remainder at EMPTY.

    The second half matters more than the first now. With the remainder empty, "no addresses
    found" is also what a scan over nothing returns, so the check would pass if the
    directory were emptied or if the scanner stopped finding files. So the census is pinned
    too: every .py file here is either a consumer in THIRTEEN, this suite, the entry point,
    or on a named list of files that do not send. A new script appears as a red check, and
    somebody has to say which it is.
    """
    holders = {}
    for f in sorted(os.listdir(HERE)):
        if not f.endswith(".py") or f == os.path.basename(__file__):
            continue
        if f in GUARD_SIDE:     # RULING c414ef89: "outside the guard and its tests"
            continue
        found = addresses_in_code(f)
        if found:
            holders[f] = found
    assert holders == {}, "an address is back in code: %s" % holders
    assert "192.168.1.179" in G.CLOSED_ENDPOINTS, "E is no longer closed; re-derive this"
    assert "192.168.1.169" in G.REFUSED_DESTINATIONS, "the .169 refusal is gone"
    # An empty remainder is also what a scan over nothing returns, so the population is
    # pinned as well -- by who can SEND, derived here rather than hand-listed. A new file that
    # imports a client library turns this red and somebody has to say which class it is in.
    present = sorted(f for f in os.listdir(HERE) if f.endswith(".py"))
    assert len(present) > 20, "only %d .py found -- the scan is not looking at the directory"
    senders = {f for f in present if imported_modules(read(f)) & CLIENT_LIBRARIES}
    classes = (set(THIRTEEN) | set(SEND_LAYERS) | set(HOSTED_UNROUTED) | set(ENTRY_BY_ID)
               | set(HOSTED_ROUTED) | set(SOCKET_BLOCKING_TESTS))
    declared = classes | {"ollama_endpoint.py", os.path.basename(__file__)}
    undeclared = sorted(senders - declared)
    assert not undeclared, (
        "these reach a client library and are in no class: %s -- put each in THIRTEEN if it "
        "obtains an address, SEND_LAYERS if its caller supplies one, ENTRY_BY_ID if it takes an "
        "endpoint ID, HOSTED_ROUTED or HOSTED_UNROUTED, or SOCKET_BLOCKING_TESTS, and say which "
        "in the commit" % undeclared)
    gone = sorted((classes | set(GUARD_SIDE)) - set(present))
    assert not gone, "listed but absent: %s" % gone
    return ("no address in %d .py files outside %d guard-side; %d senders declared (%d entry "
            "points, %d by id, %d send layers, %d hosted-routed, %d hosted-unrouted, %d "
            "socket-blocking tests)" % (len(present), len(GUARD_SIDE), len(senders), len(THIRTEEN),
                                        len(ENTRY_BY_ID), len(SEND_LAYERS), len(HOSTED_ROUTED),
                                        len(HOSTED_UNROUTED), len(SOCKET_BLOCKING_TESTS)))


def _assigns_to(src, dotted):
    """True if any assignment target (tuple targets unpacked) unparses to `dotted`."""
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                for e in (t.elts if isinstance(t, ast.Tuple) else [t]):
                    if ast.unparse(e) == dotted:
                        return True
    return False


def t_every_declared_class_has_its_property():
    """A class is a claim about the file, so each one is checked for the property that earns it.

    Added 2026-12-17 under RULING c414ef89ec667300.  Without this, a list is a way out of the
    holders scan or the sender census: a file parked in GUARD_SIDE or SOCKET_BLOCKING_TESTS would
    pass for no reason.  Each property is positive, so a mutant that removes it turns this red.
    """
    for f in GUARD_SIDE:
        code = code_only(read(f))
        assert "endpoint_guard" in code, "%s is GUARD_SIDE but names no endpoint_guard" % f
        assert not (imported_modules(read(f)) & CLIENT_LIBRARIES), (
            "%s is GUARD_SIDE but imports a client library" % f)
    for f in ENTRY_BY_ID:
        code = code_only(read(f))
        assert "endpoint_for_id(" in code, "%s is ENTRY_BY_ID but never calls endpoint_for_id" % f
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
        assert "OLLAMA_HOST" not in code, "%s reads the environment" % f
        assert '"--host"' not in code, "%s still accepts --host" % f
    for f in HOSTED_ROUTED:
        code = code_only(read(f))
        assert "hosted_route(" in code, "%s is HOSTED_ROUTED but never calls hosted_route" % f
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
    for f in SOCKET_BLOCKING_TESTS:
        assert f.startswith("test_"), "%s is not a test" % f
        assert _assigns_to(read(f), "socket.socket.connect"), (
            "%s is SOCKET_BLOCKING_TESTS but never replaces socket.socket.connect" % f)
    for f in HOSTED_UNROUTED:
        code = code_only(read(f))
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
        assert "OLLAMA_HOST" not in code, "%s reads the environment" % f
    return ("%d guard-side, %d by id, %d hosted-routed, %d socket-blocking, %d hosted-unrouted: "
            "each has its property" % (len(GUARD_SIDE), len(ENTRY_BY_ID), len(HOSTED_ROUTED),
                                       len(SOCKET_BLOCKING_TESTS), len(HOSTED_UNROUTED)))


def t_a_send_layer_obtains_no_address_of_its_own():
    """The send layers take `host` from their caller: no literal, no environment read.

    This is the property that keeps the entry-point boundary real. These files are where the
    POST actually happens, so if one of them ever resolves its own address the guard stops
    being on the path and every check above it is measuring a route nothing takes. A negative
    assertion is the right shape here: there is nothing for them to do correctly, only
    something they must not start doing.
    """
    for f in SEND_LAYERS:
        code = code_only(read(f))
        assert IPV4.findall(code) == [], (f, sorted(set(IPV4.findall(code))))
        assert "OLLAMA_HOST" not in code, "%s reads the environment; it is an entry point now" % f
        # Only ENDPOINT defaults. getenv_defaults returns every default in the file, and
        # hebrew_recrop.py legitimately defaults TESSERACT_CMD to a local binary path -- a
        # local tool path is not an address, and the filter the consumer check next door
        # already uses is names_an_endpoint.
        for key, default in getenv_defaults(code):
            assert not names_an_endpoint(key), (
                "%s defaults the endpoint variable %s to %r" % (f, key, default))
        # and it must still be reached with a host, i.e. it has not grown a default parameter
        tree = ast.parse(read(f))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = [a.arg for a in node.args.args]
                if "host" not in args:
                    continue
                i = args.index("host") - (len(args) - len(node.args.defaults))
                if i >= 0:
                    d = node.args.defaults[i]
                    assert isinstance(d, ast.Constant) and d.value is None, (
                        "%s:%s has a default host" % (f, node.name))
    return "%d send layers hold no address, read no env, default no host" % len(SEND_LAYERS)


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



# ---------------------------------------------------------------------------
# The behavioural checks: through main(), with the send layer replaced.
# ---------------------------------------------------------------------------

# Everything in this directory that sends does it through one call -- httpx.post in
# extract_apparatus.transcribe. two_model_flag imports `transcribe` by name, so its globals
# are extract_apparatus's module dict and replacing the attribute there covers it too.
#
# (argv, env-overrides) per consumer. argv is what argparse must see for parse_args to reach
# the resolve line; the paths in it never exist, because a refusal must happen before anything
# looks at them. A consumer whose refusal came AFTER a file read would fail on the missing
# file instead, with a different exception, and that is also a finding.
ENTRY_POINTS = (
    ("build_truthset", ["build_truthset.py"], {}),
    ("extract_apparatus", ["extract_apparatus.py", "no_such_page.png"], {}),
    ("two_model_corpus", ["two_model_corpus.py", "--census", "no_such.jsonl",
                          "--out", "no_such_out.jsonl"], {}),
    ("vol7_run", ["vol7_run.py"], {}),
    ("nikud_audit_run", ["nikud_audit_run.py"], {"AUDIT_DIR": None}),   # None -> the temp dir
    ("run_vol1", ["run_vol1.py"], {"VOL1_OUT": None}),                  # None -> temp/out.jsonl
)


class SendAttempted(AssertionError):
    """Raised instead of sending. A test that could reach the network is the damage."""


class _NoSend(object):
    """Stands in for httpx. Any attribute access that could send raises.

    Not a mock that records the call: there is no legitimate send in this suite, so the only
    useful behaviour is to fail loudly. If a refusal ever stops working, this turns a run that
    would have addressed a closed production endpoint into a red check.
    """

    def __getattr__(self, name):
        raise SendAttempted(
            "a send was attempted through httpx.%s -- a refusal did not hold" % name)


def _run_entry_point(mod_name, argv, overrides, tmp, host):
    """Import the consumer, stub its send layer, call main() under `host`, return the raised.

    The import is inside the call and not at the top of this file so that a consumer which
    cannot be imported fails as one check rather than as a collection error, and so that the
    import happens under the temporary environment rather than the operator's.
    """
    import importlib

    ea = importlib.import_module("extract_apparatus")
    saved_httpx = getattr(ea, "httpx", None)
    saved_argv = list(sys.argv)
    saved_stdout = sys.stdout
    saved_env = {k: os.environ.get(k) for k in overrides}
    ea.httpx = _NoSend()
    # A throwaway stdout for the duration. build_truthset.py:49 and extract_apparatus.py:122
    # do `sys.stdout = io.TextIOWrapper(sys.stdout.buffer, ...)`, which is harmless once per
    # process and is what they do in real use. Called twice in one process it stacks a
    # wrapper over the previous wrapper's buffer, and the collected intermediate closes that
    # buffer -- so the suite's next print raised ValueError instead of showing a FAIL line.
    # Pointing the consumers at a BytesIO keeps the real stdout out of their reach entirely.
    sys.stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    try:
        for k, v in overrides.items():
            os.environ[k] = tmp if v is None and k == "AUDIT_DIR" else (
                os.path.join(tmp, "out.jsonl") if v is None else v)
        if "AUDIT_DIR" in overrides:
            with io.open(os.path.join(tmp, "recrop_pages.json"), "w", encoding="utf-8") as fh:
                fh.write(u"[]")
        sys.argv = list(argv)
        mod = importlib.import_module(mod_name)
        with env(host=host):
            return refusal(mod.main)
    finally:
        sys.argv = saved_argv
        sys.stdout = saved_stdout
        if saved_httpx is not None:
            ea.httpx = saved_httpx
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def t_every_entry_point_refuses_an_unset_address_when_actually_called():
    """main() with no address raises the guard's MissingEndpointError -- not NameError.

    This is the check the source scanners cannot make. Twice while removing these defaults I
    produced a file that imported the entry point, called it, compiled, satisfied every anchor
    assertion in the patch, and raised NameError on the first real run: once from a value used
    in its own definition, once from a use site left reading a constant that had been deleted.
    A scanner that asks "does this file call require_bare_host" answers yes in both cases.

    So the exception TYPE is the assertion, and NameError/AttributeError/TypeError are called
    out by name: those are what a half-applied patch raises, and reading one of them as
    "it refused" is how this would have shipped.
    """
    import tempfile

    seen = []
    for mod_name, argv, overrides in ENTRY_POINTS:
        tmp = tempfile.mkdtemp(prefix="oe_entry_")
        e = _run_entry_point(mod_name, argv, overrides, tmp, host=None)
        assert not isinstance(e, (NameError, AttributeError, TypeError)), (
            "%s: main() raised %s, not a refusal -- this is the shape a half-applied patch "
            "leaves (a name used in its own definition, or a use site still reading a deleted "
            "constant): %s" % (mod_name, type(e).__name__, e))
        assert isinstance(e, G.MissingEndpointError), (
            "%s: expected MissingEndpointError, got %s: %s" % (mod_name, type(e).__name__, e))
        assert "OLLAMA_HOST" in str(e), (mod_name, str(e)[:200])
        left = [f for f in os.listdir(tmp) if f != "recrop_pages.json"]
        assert left == [], (
            "%s: a refusal left files behind in %s: %s -- the resolve is not early enough"
            % (mod_name, tmp, left))
        seen.append(mod_name)
    return "%d entry points refuse an unset address, nothing written" % len(seen)


def t_every_entry_point_refuses_closed_endpoint_e_when_actually_called():
    """main() with OLLAMA_HOST=192.168.1.179 raises ClosedEndpointError, citing the register.

    .179 is endpoint E, closed. It is what all six of these scripts defaulted to before this
    change, so this is the arm that says the removed default is now refused rather than merely
    absent. The send layer is replaced for the duration: if a refusal did not hold, this check
    goes red instead of a closed production endpoint receiving model traffic.
    """
    import tempfile

    # The stub, proved before it is relied on. No mutation available here drives traffic
    # through it: extract_apparatus reads its image before it posts, so a run with the guard
    # removed dies on the missing file rather than reaching httpx. Making a mutation that DID
    # reach the send would mean letting a real page through to a real address, which is the
    # damage. So the instrument is checked directly.
    try:
        _NoSend().post("http://192.168.1.179:11434/api/generate")
        raise AssertionError("the send stub did not raise -- a broken refusal could SEND and "
                             "these checks would not notice")
    except SendAttempted:
        pass

    for mod_name, argv, overrides in ENTRY_POINTS:
        tmp = tempfile.mkdtemp(prefix="oe_entry_e_")
        e = _run_entry_point(mod_name, argv, overrides, tmp, host="192.168.1.179")
        assert not isinstance(e, SendAttempted), "%s SENT: %s" % (mod_name, e)
        assert isinstance(e, G.ClosedEndpointError), (
            "%s: expected ClosedEndpointError for E, got %s: %s"
            % (mod_name, type(e).__name__, e))
        assert "gpu-servers.md" in str(e), (
            "%s: the refusal does not cite the register" % mod_name)
    return ("%d entry points refuse .179 (E, closed) citing gpu-servers.md; send stub bites"
            % len(ENTRY_POINTS))


def resolves_at_import(src):
    """Line numbers where importing `src` would call require_bare_host. Possibly empty.

    The predicate is "executes on import", not "is a top-level statement". Those differ in
    one place that matters here: `if __name__ == "__main__":` is a top-level statement whose
    body does not run on import, and two of the thirteen resolve there. Reading the nesting
    instead of the import-time behaviour reported both as defects.

    Both exclusions are narrow on purpose. A function or class body is skipped because it is
    not called here; a __main__ guard is skipped only when its test is literally that
    comparison, so `if __name__ == "__main__" or DEBUG:` is NOT excluded -- a wider test
    could be true on import and the exclusion must not cover it.
    """
    out = []
    for node in ast.parse(src).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, ast.If) and _is_main_guard(node.test):
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Call)
                    and getattr(sub.func, "id", getattr(sub.func, "attr", None))
                    == "require_bare_host"):
                out.append(sub.lineno)
    return out


def _is_main_guard(test):
    """True only for exactly `__name__ == "__main__"`, in either operand order."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq) and len(test.comparators) == 1):
        return False
    sides = (test.left, test.comparators[0])
    names = {s.id for s in sides if isinstance(s, ast.Name)}
    consts = {s.value for s in sides if isinstance(s, ast.Constant)}
    return names == {"__name__"} and consts == {"__main__"}


def t_no_consumer_resolves_an_address_at_module_scope():
    """The address is resolved inside a function, never at import, in all thirteen.

    Two of the six did resolve at module scope (`HOST = os.getenv(...)` at column zero). That
    form is worse than it looks: a guard call added to such a file still passes a test that
    patches the environment and then calls a helper, while a real run builds its URL at import
    from the unpatched value. It also makes importing the module -- which summarize_vol1.py
    does -- fail or send rather than refuse at the point of work.

    By ast and not by indentation: a line's leading whitespace is not the question, the tree
    is. A call anywhere in a module-level statement counts, including inside a comprehension
    or a default argument, which is the shape that would otherwise slip through.
    """
    offenders = []
    for f in THIRTEEN:
        offenders += ["%s:%d" % (f, n) for n in resolves_at_import(read(f))]
    assert not offenders, "resolved at import: %s" % offenders
    # The instrument, both directions, because the __main__ exclusion is invisible: if it
    # over-reached, this check would pass by looking at nothing.
    caught = resolves_at_import("H = require_bare_host('x')")
    assert caught == [1], "a bare module-scope resolve is no longer caught: %s" % caught
    guarded = resolves_at_import(
        "if __name__ == '__main__':\n    h = require_bare_host('x')\n")
    assert guarded == [], "the __main__ exclusion does not apply: %s" % guarded
    inside = resolves_at_import("def main():\n    h = require_bare_host('x')\n")
    assert inside == [], "a call inside a function is being read as import-time"
    return "nothing in the %d resolves at import; exclusion proved both ways" % len(THIRTEEN)


def t_endpoint_label_derives_the_letter_from_the_address_and_only_that_way():
    """address -> letter is permitted and derived; letter -> address is not offered.

    Chris's ruling of 2026-12-06: "every run record stores the real address it sent to, as well
    as the endpoint letter. Never rebuild a past run's address from the letter." So this
    function exists in one direction only, and the letter it returns is read out of the guard's
    own ENDPOINTS_BY_ID rather than from a copy here.

    The B4 case is what proves it reads the table: a hardcoded "C" would pass every .213 case
    and fail this one.
    """
    assert OE.endpoint_label("192.168.1.213") == "C", OE.endpoint_label("192.168.1.213")
    assert OE.endpoint_label("192.168.1.198") == "B4", OE.endpoint_label("192.168.1.198")
    # D is :11435 and these call sites can only reach :11434, so D is not reachable from here
    # and must not be claimed. The address alone does not name an endpoint; address+port does.
    assert OE.PORT == 11434, OE.PORT
    assert G.ENDPOINTS_BY_ID["D"].endswith(":11435"), G.ENDPOINTS_BY_ID["D"]
    # An address with no entry returns None rather than a guess. .169 is the case that matters:
    # it was C until 2026-12-06, so a function willing to guess would label it C.
    assert OE.endpoint_label("192.168.1.169") is None
    assert OE.endpoint_label("192.168.1.179") is None
    assert OE.endpoint_label("not-an-address") is None
    # No reverse direction is exported, which is the ruling's actual prohibition.
    assert not any("label" in n and n != "endpoint_label" for n in OE.__all__), OE.__all__
    assert not hasattr(OE, "address_for_label"), "a letter-to-address route exists"
    return "C and B4 derived from the guard's table, unknown -> None, no reverse route"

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
    t_all_thirteen_consumers_route_through_this_module,
    t_no_consumer_holds_an_address_or_a_getenv_default,
    t_no_consumer_resolves_an_address_at_module_scope,
    t_the_remainder_is_empty_and_the_directory_census_is_pinned,
    t_a_send_layer_obtains_no_address_of_its_own,
    t_every_declared_class_has_its_property,
    t_endpoint_label_derives_the_letter_from_the_address_and_only_that_way,
    t_every_entry_point_refuses_an_unset_address_when_actually_called,
    t_every_entry_point_refuses_closed_endpoint_e_when_actually_called,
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
