"""Lane B's spelling of the endpoint guard.  ONE table, in `pipeline/common/endpoint_guard.py`.

    from endpoint_guard import resolve_host
    host = resolve_host(args.host, who="build_truthset")        # bare IP, e.g. "192.168.1.169"

The five call sites in this tree keep importing this module by this name.  What changed on
2026-11-29 is what stands behind it: this file held its own `RESERVED = {...}` -- a second
implementation of the refusal, maintained beside the shared one, which is exactly the state where
a host added to one list is enforced on one axis and not the other.  The shared suite
(`pipeline/common/test_endpoint_guard.py`) names that condition DIVERGED and fails on it.  This
file now defines no table at all and re-exports the shared module's.

WHAT THIS WIDENS, SAID PLAINLY.  The table this file used to hold refused two addresses and let
everything else through -- the "UNREGISTERED passes on purpose" design point recorded in the
comment this rewrite removes.  The shared module is an ALLOW-LIST: it refuses the closed pair
(E .179 / F .188), refuses the production corpus whole-host (.52), refuses every other address in
192.168.1.0/24, and refuses a name it cannot resolve.  Lane B's five call sites inherit all of
that.  The question that design point left open is therefore closed by this import, not by a
ruling of mine, and that is the one thing a reader should check before trusting this file: the
basis is Chris's instruction of 2026-11-29 ("import the closed list from
pipeline/common/endpoint_guard.py, on apparatus-next too") plus the shared module having landed
on `main`, where its own suite asserts the allow-list.  RATIFIED by Chris 2026-11-29 after the
widening was reported to him in those terms: "the stricter shared allow-list at your five call
sites is intended".  So it is no longer an inference from an instruction about one table -- the
breadth itself is the decision, and a later narrowing is a change to it, not a repair.

WHAT IT DOES NOT CHANGE.  `resolve_host(explicit, env, who)` keeps this tree's signature, returns
the value as given, and still has no default and no override flag.  Lane B's born-test
(`test_endpoint_guard.py`) and the request-path test pass against it unchanged, including
`192.168.1.169:11435` -- the allow-list keys on the machine, so endpoint D's port is not refused
here (nothing in either module inspects a port; see the shared module's SCOPE note).

NAMED LIMIT.  The shared module can be imported under two names -- `endpoint_guard` (its own
suite inserts `pipeline/common` on the path) and `pipeline.common.endpoint_guard` (this file).
Those are two module objects with two `set_resolver` globals, so a test that injects a resolver
through one does not change the other.  No caller in this tree injects one; a future one that
does must inject through the object it actually calls.

Born-test: `test_endpoint_guard.py`; request-path test: `test_endpoint_in_request_path.py`."""
import os
import sys
import types

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# WHY THIS FILE TOUCHES sys.modules, in nine lines.
#
# `pipeline/__init__.py` is the Dagster definitions module: importing it imports dagster and
# dagster_slack, builds two ScheduleDefinitions and constructs a SlackResource from
# $SLACK_BOT_TOKEN.  dagster_slack is not installed in the interpreter these scripts run under,
# so reaching the shared guard through the package raised ModuleNotFoundError -- which is to say
# every call site in this tree lost its guard the moment this file started importing one.  Both
# born-tests caught it immediately, by failing.
#
# A guard that is expensive or unreliable to import is a guard that gets worked around, and the
# shared module itself imports nothing but the standard library.  So `pipeline` is bound here as
# a NAMESPACE package -- the directory on a __path__, with no __init__ executed -- purely to make
# the dotted import resolve.  Then it is UNBOUND again, because a Dagster process that imports
# this module before it imports its own definitions must not inherit a stub `pipeline` with no
# `defs` in it: that failure would be silent, which is worse than the one above.
_HAD_PIPELINE = "pipeline" in sys.modules
if not _HAD_PIPELINE:
    _stub = types.ModuleType("pipeline")
    _stub.__path__ = [os.path.join(_ROOT, "pipeline")]
    sys.modules["pipeline"] = _stub

try:
    from pipeline.common.endpoint_guard import (  # noqa: E402
        ALLOWED_ENDPOINTS,
        CLOSED_ENDPOINTS,
        ENDPOINTS_BY_ID,
        REFUSED_DESTINATIONS,
        ClosedEndpointError,
        EndpointError,
        EndpointMissing,
        EndpointRefused,
        MissingEndpointError,
        addresses_for,
        assert_endpoint_allowed,
        endpoint_for_id,
        host_ip,
        resolve_host,
        resolve_ollama_bare_host,
        resolve_ollama_base_url,
        resolve_ollama_host,
        set_resolver,
    )
finally:
    if not _HAD_PIPELINE:
        sys.modules.pop("pipeline", None)
        sys.modules.pop("pipeline.common", None)

# The register these refusals cite.  A path, not a table: it is here because this tree's messages
# and tests quote the citation, and because a reader of this file should be able to find it.
REF = "C:/Users/cnogr/git/gpu-servers.md"

# The closed pair, under this tree's name for it.  Bound to the shared object -- not a copy, so a
# change there cannot leave this spelling behind.  `SUGGESTED` is deliberately NOT re-created: the
# shared module composes the suggestion from its allow-list, and a second hand-written string
# saying which endpoints are endorsed is the defect this file just stopped having.
RESERVED = CLOSED_ENDPOINTS

__all__ = [
    "ALLOWED_ENDPOINTS",
    "CLOSED_ENDPOINTS",
    "ENDPOINTS_BY_ID",
    "REF",
    "REFUSED_DESTINATIONS",
    "RESERVED",
    "ClosedEndpointError",
    "EndpointError",
    "EndpointMissing",
    "EndpointRefused",
    "MissingEndpointError",
    "addresses_for",
    "assert_endpoint_allowed",
    "endpoint_for_id",
    "host_ip",
    "resolve_host",
    "resolve_ollama_bare_host",
    "resolve_ollama_base_url",
    "resolve_ollama_host",
    "set_resolver",
]
