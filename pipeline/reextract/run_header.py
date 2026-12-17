"""Run provenance header: every run records WHICH MACHINE produced it (Chris's ruling, 2026-09-20).

    from run_header import build_header, require_endpoint
    from endpoint_guard import endpoint_for_id
    hdr = build_header(host=endpoint_for_id("C"), model="qwen3.6-16k:35b", extra={"seam": "baml"})
    # -> endpoint_id "C", endpoint_host "<C's address>:11434", model_digest16, config_sha16

WHY THIS EXISTS. The frozen vol1 run is a **signed artifact and is not regenerable**: Chris adjudicated its
strings on 2026-09-06, and those signatures are the truth this lane scores against. Its `config_header`
records `git_head`, `profile_sha16`, `extractor` and `started` — **and no host**. On 2026-09-20 endpoint C
reproduced it on **2 of 5** truthset pages; the three differences were confined to Hebrew letters and
apostrophe style, with note counts, markers and structure unchanged. Today's C is self-deterministic (three
reads of each diverging page gave one output each), so the disagreement is a device/stack change — and
because the header records no host, establishing even that much took a git worktree and an inference rather
than a lookup.

`gpu-servers.md` already states the rule this implements: *"output at temperature 0 is only stable on the
same GPU architecture and backend. Record the endpoint ID with any eval result, and do not compare runs
across endpoints as if they were identical."* The frozen run predates that discipline. Nothing here can fix
it retroactively — **no artifact is re-scored and no signature is touched** — but no run after this one is
allowed to have the same gap.

WHAT GOES IN THE HASH, AND WHY THAT MATTERS. `config_sha16` covers the code commit, the profile bytes, the
model name, **the model digest from `/api/tags`**, and **the endpoint host:port**. Two runs with the same
hash claim to be the same pipeline on the same weights on the same machine. Leaving the machine out of the
hash is what let the frozen run and a fresh C run look like the same configuration when they are not.

  - **The model digest, not just the tag.** `qwen3.6-16k:35b` is a mutable pointer. A re-pull under the same
    tag changes the weights and nothing in the old header would have noticed. `/api/tags` reports a content
    digest; that is the thing that was actually run.
  - **host:PORT, not the bare IP.** Endpoints C and D are one address on two ports: the 32 GB discrete
    GPU on `:11434` and the Strix Halo iGPU on `:11435`. Recording the IP alone would make two different
    GPUs indistinguishable in the record. That address was `192.168.1.169` through 2026-12-06 and is
    reserved as `192.168.1.213` after it; see the `.169` and `.213` paragraphs at `ENDPOINT_IDS`. The law
    is the port, not the address — which is why the pair moved and this paragraph did not.
  - **The endpoint ID is a convenience, not the record.** `ENDPOINT_IDS` is transcribed from
    `gpu-servers.md` and can go stale; an address that is not in it is recorded as `UNREGISTERED:<host:port>`
    rather than silently dropped. `endpoint_host` is the authoritative field.

NAME COLLISION, DELIBERATELY AVOIDED. Some existing headers in this tree use the key `endpoint` for the
Ollama API *path* (`/api/chat`, `/api/generate`). This module never writes that key: it writes
`endpoint_id` and `endpoint_host`, which are about the GPU server. Both meanings can coexist in one header.

SCOPE. This records what ran where. It does NOT make runs reproducible across endpoints, does not detect
that a model was evicted and reloaded mid-run, and does not know which GPU served a request when an address
could route to more than one (as C could before 2026-09-20). It records the address that was asked.

Born-test: `test_run_header.py`."""
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

DEFAULT_PORT = 11434
REF = "C:/Users/cnogr/git/gpu-servers.md"

# A CONVENIENCE INDEX, NOT THE RECORD.  `endpoint_id()` below falls back to
# `UNREGISTERED:<host:port>` for anything absent here, and that fallback is the correct
# behaviour, not a degraded one: the authoritative field is `endpoint_host`, which is always
# the literal hostport.  RULED 2026-12-06: "every run record stores the real address it
# sent to, as well as the endpoint letter.  Never rebuild a past run's address from the
# letter."  That is this table's direction of travel made a rule -- it maps address ->
# letter and has NO INVERSE anywhere in this module, deliberately, so a reader cannot
# reconstruct an address from a stored letter even by accident.  An id is a name for a
# machine AT A TIME; this address moved twice in 2026 (gpu-servers.md:384, :401).  A machine is therefore ABSENT from this table whenever its letter
# cannot be asserted from its address alone.  Two are, on purpose:
#
#   .100  was listed as "B" from this file's creation until 2026-11-28.  Wrong twice over: the
#         host is B2, not B (B was the RX 7900 XTX in a Thunderbolt enclosure on ai1, retired
#         2026-11-13 -- a different dead machine), and B2 was retired 2026-11-14 with the
#         register's words "Send nothing to it".  Being LISTED is what made it a defect: it
#         bypassed the UNREGISTERED fallback that was built for exactly this staleness.
#         Realized exposure was zero -- no record in dr-voluminous carries endpoint_id "B".
#
#   .198  is ABSENT DELIBERATELY; do not add it.  B3 and B4 are the SAME LXC 116 on landinator
#         at the SAME 192.168.1.198:11434 (gpu-servers.md:28-29), separated only by whether the
#         card was bound to vfio-pci on the host.  B3 served eight days on llvmpipe at 1.21
#         tok/s while /api/ps reported size_vram == size and "100%% on GPU"; :409 WITHDRAWS
#         that check for precisely that reason, and :16 requires "device witness required
#         before any run".  So this address does not determine its machine, and a row mapping
#         it to "B4" would assert what only a witness can.  `UNREGISTERED:192.168.1.198:11434`
#         is the honest stamp until a witness is recorded alongside it.
#
#   .169  carried "C" (:11434) and "D" (:11435) from this file's creation until 2026-12-06 and
#         is now REFUSED PERMANENTLY.  Not stale and no longer in dispute: Chris ruled directly
#         on 2026-12-06 that the address "now belongs to a network switch and another device"
#         and that "nothing is ever to be sent to .169 again; this replaces any earlier rule of
#         mine that named .169".  Recorded word for word in
#         dr-voluminous/reextract_vol1/audits/RULING_endpoint_20261206_919b41cea2b62bbb.json.
#         It gets NO LETTER here.  The rule at the top of this table already required that for
#         a weaker reason -- the letter was unassertable -- and the ruling supplies a stronger
#         one: a letter stamped on a switch is an authoritative WRONG answer, which is the worst
#         thing this table can produce.  Enforcement is not here but in the pinned guard
#         (guard_pin.py), which refuses the whole host, every port, as RefusedDestinationError;
#         measured by calling it, not by reading it.
#         The three ENDPOINTMOVE records in dr-voluminous hold how this lane got here between
#         the removal and the ruling.  That history is closed and is not re-opened in source.
#
#   .213  is "C" (:11434) and "D" (:11435), by that same ruling: after a power cut the shared
#         Ollama server was reserved there in OPNsense and confirmed answering as Ollama
#         0.40.21.  Three independent channels now agree -- the ruling, gpu-servers.md lines
#         17-18 (mtime 2026-12-06 19:07, where .169 survives only as a refusal at line 27), and
#         a817c76 on main, whose bytes this lane loads under a sha256 pin rather than merging.
#         THE ROWS RETURNED BY THE RULE THAT REMOVED THEM, not by an exception to it: the
#         removal's stated basis was that the letter could not be asserted from the address
#         alone, and the ruling makes it assertable.  A removal written to be self-reversing
#         reversed itself, which is the whole argument for having written it that way.
#         Same machine, same ids, same ports as before the power cut.
#
# There is deliberately NO transcription date here.  The comment it replaced read "last updated
# 2026-09-20", a date literal that told a reader the copy had been checked without telling them
# when it stopped being true -- and the retirements above postdate it.  C and D differ ONLY by
# port, on whichever address carries them, and 192.168.1.213 is now that address and
# carries both.  It is the only address in this table that maps to two letters, which
# is why `normalize_hostport` keeping the port is load-bearing and not tidiness.
#
# DERIVED FROM THE GUARD SINCE 2026-12-17 (RULING c414ef89ec667300, item 1, word for word in
# dr-voluminous/reextract_vol1/audits/RULING_laneB_ten_files_one_rule_20261217_c414ef89ec667300.json):
# "Code gets its endpoint from the guard by endpoint ID.  No address literal outside the guard
# and its tests."  The table is built below `normalize_hostport` from the guard's
# ENDPOINTS_BY_ID (C, D) and CLOSED_ENDPOINTS (E, F), so this module holds no address of its
# own.  Two consequences, both deliberate and both reported:
#   - A (ai1) is no longer here: the guard does not know it, so a header for it is stamped
#     UNREGISTERED:<host:port>, which this table's own rule calls the honest answer.
#   - B4 is in the guard's ENDPOINTS_BY_ID but is skipped (_UNWITNESSED), for the .198 reason
#     above: its address does not determine its machine without a device witness.
_UNWITNESSED = ("B4",)


class HeaderMissingEndpoint(RuntimeError):
    """A run artifact whose header cannot say which machine produced it. Not scoreable against another run."""


def normalize_hostport(host, port=None):
    """`192.0.2.7` -> `192.0.2.7:11434`; an explicit port in the string wins over `port`."""
    from endpoint_guard import host_ip
    raw = str(host).strip()
    ip = host_ip(raw)
    stripped = raw.split("//", 1)[-1].split("/", 1)[0]
    if stripped.count(":") == 1 and stripped.rsplit(":", 1)[1].isdigit():
        return f"{ip}:{stripped.rsplit(':', 1)[1]}"
    return f"{ip}:{port or DEFAULT_PORT}"


def _derive_endpoint_ids():
    """address:port -> letter, from the guard.  The import is local so that no letter -> address
    map is ever bound in this module (the no-inverse rule at ENDPOINT_IDS)."""
    from endpoint_guard import CLOSED_ENDPOINTS, ENDPOINTS_BY_ID
    table = {}
    for letter, url in ENDPOINTS_BY_ID.items():
        if letter in _UNWITNESSED:
            continue
        table[normalize_hostport(url)] = letter
    for ip, letter in CLOSED_ENDPOINTS.items():
        table["%s:%d" % (ip, DEFAULT_PORT)] = letter
    return table


ENDPOINT_IDS = _derive_endpoint_ids()


def endpoint_id(hostport):
    """The `gpu-servers.md` letter, or `UNREGISTERED:<host:port>` — never silently blank."""
    return ENDPOINT_IDS.get(hostport, f"UNREGISTERED:{hostport}")


def model_digest(hostport, model, timeout=15):
    """Content digest of the loaded weights from `/api/tags`, 16 hex chars.

    A metadata call, not inference. Returns `unavailable:<reason>` rather than raising: a header that says
    the digest could not be read is honest and still records the endpoint, whereas a run that dies because
    a metadata endpoint was slow has lost real work. The digest's absence is visible in the artifact."""
    try:
        import httpx
        r = httpx.get(f"http://{hostport}/api/tags", timeout=timeout)
        r.raise_for_status()
        for m in r.json().get("models", []):
            if m.get("name") == model or m.get("model") == model:
                d = str(m.get("digest", "")).replace("sha256:", "")
                return d[:16] if d else "unavailable:no-digest-field"
        return "unavailable:model-not-listed"
    except Exception as e:
        return f"unavailable:{type(e).__name__}"


def model_digests(hostport, models, timeout=15, digest_fn=None):
    """Digest per model for a run that calls more than one (the aperture harness calls qwen AND gemma).

    A multi-model run has no single set of weights, so `model` alone cannot identify it. The per-model map
    goes into the hash; collapsing it to one model would make two runs with a swapped witness hash alike."""
    fn = digest_fn or model_digest
    return {m: fn(hostport, m, timeout) if digest_fn is None else fn(hostport, m) for m in models}


def _git_head(where=None):
    try:
        return subprocess.check_output(
            ["git", "-C", str(where or Path(__file__).parent), "rev-parse", "HEAD"]).decode().strip()
    except Exception:
        return "unknown"


def _git_dirty(where=None):
    """Files modified or untracked relative to `git_head`, or `unknown`. Goes IN the hash.

    `git_head` alone is a lie whenever the tree is dirty: it names a commit, and the code that ran was
    something else. The n=19 local-arms run of 2026-09-20 is the worked example. Its header recorded
    `git_head 29f58c1` (committed 21:38:49); the run started at 22:01:26; the sealed carve-out that
    produced its n=19 truth set was not committed until 07:16:47 the next morning. Every SEALED_TRUTH
    read in that artifact executed code that was in no commit, and a reader doing `git checkout 29f58c1`
    to reproduce it gets the n=10 module and a different answer, silently.

    Returns the count and the paths (capped), not a boolean: "3 files dirty" is a footnote, "47 files
    dirty" means the commit hash in the header is decoration. `unknown` when git cannot be reached --
    distinguishable from `clean`, because not knowing is not the same as knowing it was clean."""
    root = str(where or Path(__file__).parent)
    try:
        out = subprocess.check_output(["git", "-C", root, "status", "--porcelain"]).decode()
    except Exception:
        return {"state": "unknown"}
    paths = [ln[3:].strip() for ln in out.splitlines() if ln.strip()]
    if not paths:
        return {"state": "clean"}
    return {"state": "dirty", "n": len(paths), "paths": sorted(paths)[:20]}


def config_sha16(fields):
    """Hash over the identity fields, machine included. Canonical JSON so key order cannot change it."""
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def build_header(host, model, profile_path=None, extra=None, identity_extra=None, port=None,
                 digest_fn=model_digest, kind="config_header"):
    """Build a run header that names the machine. `digest_fn` is injectable so the born-test needs no network.

    `identity_extra` goes INTO the hash; `extra` sits beside it and does not. The split is the point:
    born_test.py already hashed the BAML source because the prompt and output schema are part of the
    seam, and that discipline must survive this change rather than be flattened into it. Anything that
    would make two runs non-comparable belongs in `identity_extra`; run bookkeeping (page lists, counts)
    belongs in `extra`."""
    hostport = normalize_hostport(host, port)
    eid = endpoint_id(hostport)
    digest = digest_fn(hostport, model)
    prof = "absent"
    if profile_path:
        p = Path(profile_path)
        prof = hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else "missing"

    identity = {"git_head": _git_head(), "git_dirty": _git_dirty(), "profile_sha16": prof,
                "model": model, "model_digest16": digest, "endpoint_host": hostport, "endpoint_id": eid}
    if identity_extra:
        identity.update(identity_extra)
    hdr = dict(identity)
    hdr.update({"kind": kind, "config_sha16": config_sha16(identity),
                "endpoint_ref": REF, "started": time.strftime("%Y-%m-%dT%H:%M:%S")})
    if extra:
        for k, v in extra.items():
            if k in identity:
                raise ValueError(f"extra[{k!r}] would overwrite an identity field the hash is computed over")
            hdr[k] = v
    return hdr


def require_endpoint(header, where=""):
    """Raise unless the header names the machine. Call this before scoring one run against another.

    `UNREGISTERED:<host:port>` PASSES: an address absent from `gpu-servers.md` is still a recorded machine,
    and refusing it would push people back to recording nothing. A blank, missing, or placeholder value
    fails."""
    tag = f" ({where})" if where else ""
    if not isinstance(header, dict) or header.get("kind") != "config_header":
        raise HeaderMissingEndpoint(
            f"No config_header{tag}: a run artifact must open with one, and it must name the"
            f" machine that produced it.\n"
            f"  Every run records endpoint ID, host:port and model digest (Chris's ruling, 2026-09-20).\n"
            f"  See {REF}: record the endpoint ID with any eval result.")
    eid, host = header.get("endpoint_id"), header.get("endpoint_host")
    bad = {"", "unknown", "none", "null", "n/a", "?"}
    if not eid or str(eid).strip().lower() in bad or not host or str(host).strip().lower() in bad:
        raise HeaderMissingEndpoint(
            f"config_header{tag} does not name the machine: endpoint_id={eid!r} endpoint_host={host!r}.\n"
            f"  Every run records endpoint ID, host:port and model digest (Chris's ruling, 2026-09-20).\n"
            f"  The frozen 2026-09-06 run has this gap and is the reason for the rule: it is a SIGNED,\n"
            f"  non-regenerable artifact that endpoint C reproduces on only 2 of 5 pages, and its header\n"
            f"  cannot say what produced it. See {REF}: record the endpoint ID with any eval result.")
    return True


class HeaderlessWrite(RuntimeError):
    """A run tried to record something before it recorded what produced it."""


class RunWriter(object):
    """A run artifact's only writer: the header goes down before anything else, or the run refuses.

    Chris's ruling, 2026-09-28, after the 2026-09-27 23:17 send appended 104 reads under the 12:25
    run's header: the header is written before the first outbound call, or the run refuses.

    The bug that produced that was `write_header = not OUT.exists()`, which made the header a property
    of the FILE rather than of the run. It is already fixed; this is what stops it coming back, and it
    is a GUARD rather than a source-level assertion because the next version of the mistake will not
    look like `not OUT.exists()`. Here it cannot look like anything: the object that writes rows will
    not write one until it has written a header, and `require_endpoint` runs on that header first, so
    a header that cannot name its machine blocks the run instead of labelling it.

    Deliberately NOT a check on the file. An artifact holding several runs is a log of runs and each
    needs its own bracket; the guard is per RunWriter, which is per run. Equally deliberately, the
    underlying handle is not exposed -- every path that skipped the header was a path someone took to
    avoid a small inconvenience.

    What it does NOT do: it cannot tell whether the header is TRUE. A run that writes a header naming
    the wrong crop hashes passes here. It enforces order and endpoint-nameability, nothing else.
    """

    def __init__(self, path, mode="a", require_endpoint_=True):
        self._f = open(path, mode, encoding="utf-8")
        self._header_written = False
        self._require = require_endpoint_
        self.path = path
        self.n_rows = 0

    def header(self, hdr, where=""):
        if self._header_written:
            raise HeaderlessWrite(
                "two headers for one run (%s): a run is one bracket. Open a second RunWriter for a"
                " second run." % (where or self.path))
        if self._require:
            require_endpoint(hdr, where or str(self.path))
        self._f.write(json.dumps(hdr, ensure_ascii=False) + "\n")
        self._f.flush()
        self._header_written = True
        return hdr

    def row(self, obj):
        if not self._header_written:
            raise HeaderlessWrite(
                "%r would be written before this run's config_header (%s).\n  A run records what"
                " produced it BEFORE it records what it produced, so that a row which reached the"
                " wire can never be unattributable.\n  Chris's ruling, 2026-09-28."
                " Call .header(build_header(...)) first."
                % (obj.get("kind", "row") if isinstance(obj, dict) else type(obj).__name__, self.path))
        self._f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self._f.flush()
        self.n_rows += 1
        return obj

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._f.close()
        return False


def read_header(path):
    """First record of a JSONL run artifact, or None. Reads one line — never the whole file."""
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    return json.loads(line)
                except Exception:
                    return None
    return None
