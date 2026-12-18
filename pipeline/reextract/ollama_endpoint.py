"""The one way a `pipeline/reextract/` script may obtain an Ollama address.

Chris's ruling of 2026-12-06, item 2. Before it, seven scripts in this directory each read
`os.getenv("OLLAMA_HOST", "192.168.1.169")` and then POSTed to `http://{host}:11434/...`
with no guard import anywhere in the tree. After the power cut of 2026-12-06 that address
belongs to a network switch, so a run started with `OLLAMA_HOST` unset -- the normal way to
start one -- sent model traffic to a switch. The defaults are gone and this module is what
replaced them.

WHY A MODULE AND NOT SEVEN EDITS
--------------------------------
The edit each script needed is one line, and seven copies of one line is how the defaults
got here in the first place. A bug that recurs once per construct belongs to the idiom, not
to the call site, so the call sites now share a single function and the next script in this
directory gets the refusals by writing `host_for_endpoint_id(...)` rather than by remembering a
rule. There is deliberately no parameter here that can reintroduce a default.

AN ENDPOINT ID, NEVER AN ADDRESS (2026-12-17)
--------------------------------------------
Chris's ruling of 2026-12-17 (Lane B, recorded in dr-voluminous as RULING d9e5cff11242fd5b),
item C: "every entry point takes --endpoint <ID>; a bare host is refused."  Before it these
scripts took a bare host from `--host` or `$OLLAMA_HOST`.  Now:

  * the only way in is `--endpoint <ID>`, an id from the guard's ENDPOINTS_BY_ID, looked up
    by the guard's own `endpoint_for_id` -- so an address, a hosted id, a closed or retired
    endpoint, or an unknown id is refused by the guard, with the guard's message;
  * a bare host is refused wherever it can still arrive: `--host` on the command line, or an
    address in any environment variable the guard reads (DEFAULT_ENV_VARS).  The environment
    case refuses even when `--endpoint` is also given, because two answers to "where" is the
    ambiguity the ruling removes, and a library below these scripts may read the variable;
  * scripts without argparse get `host_from_endpoint_arg`, which takes `--endpoint ID`
    (or `--endpoint=ID`) out of sys.argv in place, so their positional arguments are unchanged.

WHY AN ID OFF PORT 11434 IS REFUSED, NOT REROUTED
------------------------------------------------
Every consumer in this directory builds its own URL as `http://{host}:11434/...`, so it can
use a host and nothing else.  D shares its host with C and differs only by port, so returning
D's host would send a run that asked for D to C, and its records would name a machine nobody
chose.  An id whose URL is not on PORT is therefore refused with that reason.  This is the
same limit as before the ruling -- these call sites reach C and B4, not D -- stated where it
bites.  A script that needs D must build its URL from the guard's URL for the id instead.

WHAT THIS MODULE IS NOT
-----------------------
It is not a second guard and holds no address of its own, allowed or refused. Every decision
is made by `pipeline/common/endpoint_guard.py`, which is the file Chris's ruling names and
which no lane edits. If this module and the guard ever disagree, this module is wrong.
"""
import importlib.util
import os
import sys
from urllib.parse import urlparse

__all__ = ["GUARD_PATH", "guard", "host_for_endpoint_id", "host_from_endpoint_arg",
           "take_endpoint_arg", "EndpointArgRefused", "endpoint_label", "PORT"]

# The only port these call sites can reach, stated once instead of in each consumer's f-string.
# It is also what makes `endpoint_label` unambiguous: .213 carries both C (:11434) and D
# (:11435), so an address alone does not name an endpoint -- an address and a port do.
PORT = 11434

# The guard lives in a sibling package and these scripts run with `pipeline/reextract` on
# sys.path (they import their neighbours flatly, as `import assembler`), so a package-relative
# import is not available here. The path is derived from this file's own location rather than
# from the working directory, because these scripts are run from several different cwds.
GUARD_PATH = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 os.pardir, "common", "endpoint_guard.py"))


def _load_guard():
    """Load the shared guard by path, once, and fail loudly if it is not there.

    A missing guard must not degrade to "no checking". That is the failure mode the ruling is
    about: a script that cannot find its refusals should refuse to run, not run unrefused.
    """
    cached = sys.modules.get("_reextract_endpoint_guard")
    if cached is not None:
        return cached
    if not os.path.isfile(GUARD_PATH):
        raise RuntimeError(
            "The shared endpoint guard is missing. Expected it at %r, derived from this "
            "file's location. Without it this script has no refusals, so it will not run. "
            "Check out pipeline/common/endpoint_guard.py from goat-yard-archive main."
            % GUARD_PATH)
    spec = importlib.util.spec_from_file_location("_reextract_endpoint_guard", GUARD_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_reextract_endpoint_guard"] = mod
    spec.loader.exec_module(mod)
    return mod


guard = _load_guard()


class EndpointArgRefused(guard.EndpointError):
    """A refusal made here, before the guard is asked: a bare host where an endpoint ID belongs,
    a malformed `--endpoint`, or an id whose URL is not on PORT.  It decides nothing about any
    address -- which machines may be used is the guard's alone."""


def _ids_on_port():
    return sorted(i for i, u in guard.ENDPOINTS_BY_ID.items() if urlparse(u).port == PORT)


def take_endpoint_arg(argv):
    """Take `--endpoint ID` / `--endpoint=ID` out of `argv` IN PLACE and return ID, or None.

    argv[0] is the script and is never read.  Refused: `--endpoint` with no value, `--endpoint`
    twice, and `--host` in any spelling -- a bare host on the command line is what the ruling
    removes, so it is refused by name rather than left for a positional parser to swallow.
    On a refusal argv is left as it was.
    """
    found, keep, i = [], list(argv[:1]), 1
    while i < len(argv):
        a = argv[i]
        if a == "--host" or a.startswith("--host="):
            raise EndpointArgRefused(
                "REFUSED: --host was given.  A bare host is refused (RULING d9e5cff11242fd5b, "
                "item C: every entry point takes --endpoint <ID>).  Pass --endpoint with one of: "
                "%s." % ", ".join(_ids_on_port()))
        if a == "--endpoint":
            if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                raise EndpointArgRefused("REFUSED: --endpoint was given with no endpoint ID after it.")
            found.append(argv[i + 1])
            i += 2
            continue
        if a.startswith("--endpoint="):
            found.append(a.split("=", 1)[1])
            i += 1
            continue
        keep.append(a)
        i += 1
    if len(found) > 1:
        raise EndpointArgRefused("REFUSED: --endpoint was given %d times (%s); give it once."
                                 % (len(found), ", ".join(repr(x) for x in found)))
    argv[:] = keep
    return found[0] if found else None


def host_for_endpoint_id(who, endpoint_id, host=None):
    """The bare host of endpoint `endpoint_id`, for `http://{host}:PORT/...`, or an exception.

    `who` is the caller's module name, e.g. "build3_run"; it becomes the repo-relative path in
    every refusal, so an operator is told which file refused.  `host` is an argparse `--host`
    value, accepted only so that it can be refused with a reason.  Order: a bare host anywhere
    (argument, then environment) is refused first; then a missing id; then the guard decides
    the id; then an id off PORT is refused.  No default, no fallback, and nothing here names an
    address.
    """
    purpose = "pipeline/reextract/%s.py" % who
    if host is not None:
        raise EndpointArgRefused(
            "REFUSED: %s was given --host.  A bare host is refused (RULING d9e5cff11242fd5b, "
            "item C: every entry point takes --endpoint <ID>).  Pass --endpoint with one of: %s."
            % (purpose, ", ".join(_ids_on_port())))
    set_vars = [n for n in guard.DEFAULT_ENV_VARS if (os.environ.get(n) or "").strip()]
    if set_vars:
        raise EndpointArgRefused(
            "REFUSED: %s: $%s is set.  These scripts take their endpoint only from --endpoint "
            "<ID> (RULING d9e5cff11242fd5b, item C), and an address in the environment is refused "
            "rather than ignored -- a library below this script may still read it.  Unset it and "
            "pass --endpoint." % (purpose, ", $".join(set_vars)))
    wanted = (endpoint_id or "").strip()
    if not wanted:
        raise guard.MissingEndpointError(
            "REFUSED: no --endpoint for %s, and there is no default.  Pass --endpoint with one of: "
            "%s." % (purpose, ", ".join(_ids_on_port())))
    url = guard.endpoint_for_id(wanted)   # an address, a hosted id or an unknown id raises here
    parsed = urlparse(url)
    if parsed.port != PORT:
        raise EndpointArgRefused(
            "REFUSED: endpoint %s is %s, and %s builds its URLs as http://<host>:%d/..., so "
            "naming %s here would send to whatever answers on that host's port %d.  Ids this "
            "script can reach: %s." % (wanted.upper(), url, purpose, PORT, wanted.upper(), PORT,
                                       ", ".join(_ids_on_port())))
    return parsed.hostname


def host_from_endpoint_arg(who, argv=None):
    """`host_for_endpoint_id` for a script without argparse: `--endpoint` is taken out of `argv`
    (sys.argv by default) in place, so the script's own positional reads are unchanged."""
    argv = sys.argv if argv is None else argv
    return host_for_endpoint_id(who, take_endpoint_arg(argv))


def endpoint_label(host):
    """The endpoint letter for an address this directory will send to, or None.

    Chris's ruling of 2026-12-06: "every run record stores the real address it sent to, as
    well as the endpoint letter. Never rebuild a past run's address from the letter." This is
    the permitted direction -- address to letter -- and it exists so a record can carry both
    without a caller typing a letter by hand next to an address it does not match.

    Derived, never asserted: the URL this directory builds is `http://{host}:PORT`, and the
    letter is whichever id in the guard's own `ENDPOINTS_BY_ID` has exactly that URL. One
    table, one direction, no second copy of the mapping here.

    Returns None rather than a guess when nothing matches -- which happens for a DNS name
    that resolves to an allowed address, since the table is keyed by address. A record then
    carries the address with `endpoint_id: null`, which is honest: the address is the fact
    that was used, and the letter is a label that this function could not establish. The
    reverse -- storing a letter the sender did not resolve -- is what the ruling forbids.
    """
    want = "http://%s:%d" % (host, PORT)
    for endpoint_id, url in guard.ENDPOINTS_BY_ID.items():
        if url == want:
            return endpoint_id
    return None
