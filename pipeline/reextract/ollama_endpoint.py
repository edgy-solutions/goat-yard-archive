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
directory gets the refusals by writing `require_bare_host(...)` rather than by remembering a
rule. There is deliberately no parameter here that can reintroduce a default.

WHY `resolve_ollama_bare_host` AND NOT `resolve_host`
----------------------------------------------------
Every consumer in this directory builds its own URL as `http://{host}:11434/...`. Handed a
host:port pair such as `192.168.1.213:11435` those call sites would build
`http://192.168.1.213:11435:11434`, which fails at connect time with an error about the
address rather than about the mistake. The guard's `resolve_ollama_bare_host` refuses a
port-bearing value with an explanation instead of silently stripping it, which is the
behaviour this directory needs.

The consequence, stated because it is a real limit and not an oversight: these call sites
can only reach port 11434, so they can reach endpoint **C** and not **D**. Widening them
means changing the URL construction in each consumer, which is a separate change and is not
done here. A script that needs D must be edited to build its URL from
`resolve_ollama_base_url` instead.

WHAT THIS MODULE IS NOT
-----------------------
It is not a second guard and holds no address of its own, allowed or refused. Every decision
is made by `pipeline/common/endpoint_guard.py`, which is the file Chris's ruling names and
which no lane edits. If this module and the guard ever disagree, this module is wrong.
"""
import importlib.util
import os
import sys

__all__ = ["GUARD_PATH", "guard", "require_bare_host", "endpoint_label", "PORT"]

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


def require_bare_host(who, explicit=None, env="OLLAMA_HOST"):
    """A bare, guard-approved address for `http://{host}:11434/...`, or an exception.

    There is no default and no fallback. With nothing supplied this raises
    `MissingEndpointError`; with a refused address it raises the guard's own refusal, which
    carries the reason and the date. Both are loud, and neither returns a string.

    `who` is the caller's module name, e.g. "build3_run". It becomes the repo-relative path in
    the guard's error message, so an operator reading a refusal is told which file to go and
    fix rather than only that something refused. The path form is used because the guard
    interpolates `purpose` into two different sentences -- "No endpoint supplied for %s" and
    "%s builds its own URL as ..." -- and a path reads correctly in both.
    """
    return guard.resolve_ollama_bare_host(
        explicit, env_vars=(env,), purpose="pipeline/reextract/%s.py" % who)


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
