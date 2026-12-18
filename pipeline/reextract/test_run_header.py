"""Born-test: a run whose header does not name the machine FAILS (Chris's ruling, 2026-09-20).

    python test_run_header.py

THE GAP THIS EXISTS FOR. The frozen vol1 run of 2026-09-06 is a **signed, non-regenerable artifact** — Chris
adjudicated its strings, and those signatures are what this lane scores against. Its `config_header` records
`git_head`, `profile_sha16`, `extractor`, `started` — **and no host**. On 2026-09-20 endpoint C reproduced it
byte-identically on only **2 of 5** truthset pages, with every difference confined to Hebrew letters and
apostrophe style and nothing structural moved; today's C is self-deterministic (3 reads → 1 output), so the
disagreement is a device/stack change. Establishing that took a git worktree and an inference, because the
artifact cannot say what produced it. **Nothing here re-scores that run.** The rule is forward-only.

WHAT IS ASSERTED, AT THREE LAYERS — passing one is not passing another:

  (1) `require_endpoint` rejects a header with no machine: missing, blank, or a placeholder like "unknown".
      `UNREGISTERED:<host:port>` PASSES on purpose — an address absent from `gpu-servers.md` is still a
      recorded machine, and refusing it would push people back to recording nothing.
  (2) `build_header` cannot produce a header that fails (1), and `config_sha16` **changes** when the
      endpoint, the port, or the model digest changes. A hash that ignores the machine is what let a frozen
      run and a fresh C run look like the same configuration when they are not.
  (3) Every header-writing script Lane B owns actually calls `build_header`. A guard nothing imports is the
      `note_line_region` situation: a correct module wired to no caller.

No network call and no page load — `digest_fn` is injected. Pure CPU, runs in about a second.

SCOPE. This asserts that the machine is RECORDED, not that it was the right machine, not that the endpoint
was reachable, and not that the weights did not change mid-run. `run_vol1.py` is shared substrate and is
listed below as UNWIRED so the gap is documented rather than silent."""
import io
import ipaddress
import os
import hashlib
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_header as _rh
from run_header import (ENDPOINT_IDS, build_header, require_endpoint, config_sha16, endpoint_id,
                        normalize_hostport, model_digests, HeaderMissingEndpoint)
from endpoint_guard import ENDPOINTS_BY_ID, REFUSED_DESTINATIONS

# Every address in this file comes from the guard (RULING c414ef89ec667300, 2026-12-17: "Code gets
# its endpoint from the guard by endpoint ID.  No address literal outside the guard and its tests.").
# C_IP is the address that carries two letters; ALT_PORT is the one port that is not the default;
# UNWITNESSED_HP is an address the guard routes but run_header deliberately cannot name (B4, .198:
# a device witness is required), so it is the standing fixture for "recorded, but UNREGISTERED";
# LOOPBACK is computed, never written.
C_HP = normalize_hostport(ENDPOINTS_BY_ID["C"])
D_HP = normalize_hostport(ENDPOINTS_BY_ID["D"])
C_IP = C_HP.rsplit(":", 1)[0]
ALT_PORT = _rh.DEFAULT_PORT + 1
UNWITNESSED_HP = normalize_hostport(ENDPOINTS_BY_ID["B4"])
# INADDR_LOOPBACK's value, taken as an integer so this test imports no client library (socket is one to the
# endpoint census); the standard library must agree it is loopback.
LOOPBACK = str(ipaddress.IPv4Address(0x7F000001))
assert ipaddress.IPv4Address(LOOPBACK).is_loopback, LOOPBACK

OWNED = ["born_test.py", "collapse_run.py", "gemma_witness.py", "hebrew_frontier_or.py"]
# Scripts that USED to write a header and now write none, because their outbound path was removed.
# They are asserted in the OPPOSITE direction below: a header-writing import reappearing here means
# the send path came back. The list is not a way out of section (4) -- an entry only belongs here
# once the module makes no call at all, which is what the second check measures.
RETIRED = [("hebrew_aperture_diag.py", "run() retired 2026-10-25, Chris ruling 2")]
SUBSTRATE = ["run_vol1.py"]

FAKE = lambda hostport, model, timeout=None: "deadbeefcafe0001"

fails = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(f"{name}: {detail}")


def rejects(hdr, label):
    try:
        require_endpoint(hdr, where=label)
        check(f"reject {label}", False, "ACCEPTED a header that does not name the machine")
    except HeaderMissingEndpoint as e:
        check(f"reject {label}", "gpu-servers.md" in str(e) or "endpoint" in str(e).lower())
    except Exception as e:
        check(f"reject {label}", False, f"raised {type(e).__name__}")


print("(1) require_endpoint")

GOOD = {"kind": "config_header", "endpoint_id": "C", "endpoint_host": C_HP}
check("accept a header naming the machine", require_endpoint(GOOD) is True)
check("accept UNREGISTERED (a recorded machine is still recorded)",
      require_endpoint({"kind": "config_header", "endpoint_id": "UNREGISTERED:" + UNWITNESSED_HP,
                        "endpoint_host": UNWITNESSED_HP}) is True)

# The frozen run's actual header shape: git_head + profile_sha16 + extractor + started, no host.
rejects({"kind": "config_header", "git_head": "fb6ed2c7", "profile_sha16": "abc123",
         "extractor": "extract_apparatus.extract_page", "started": "2026-09-06T01:00:00"},
        "the frozen run's header shape (no host at all)")
rejects({"kind": "config_header", "endpoint_host": C_HP}, "host but no endpoint_id")
rejects({"kind": "config_header", "endpoint_id": "C"}, "endpoint_id but no host")
for placeholder in ("", "   ", "unknown", "none", "?"):
    rejects({"kind": "config_header", "endpoint_id": placeholder, "endpoint_host": placeholder},
            f"placeholder {placeholder!r}")
rejects({"page": 100, "notes": []}, "a page record where a header should be")
rejects(None, "no header at all")

print("\n(2) build_header cannot produce a failing header, and the hash covers the machine")

h = build_header(host=C_IP, model="qwen3.6-16k:35b", digest_fn=FAKE)
check("build_header passes require_endpoint", require_endpoint(h) is True)
check("endpoint_id resolved to C", h["endpoint_id"] == "C", h.get("endpoint_id"))
check("bare IP got the default port", h["endpoint_host"] == C_HP, h.get("endpoint_host"))
check("model digest recorded", h["model_digest16"] == "deadbeefcafe0001", h.get("model_digest16"))
check("header cites gpu-servers.md", "gpu-servers.md" in str(h.get("endpoint_ref", "")))
check("api path is NOT written as 'endpoint'", "endpoint" not in h,
      "key collision with the API-path meaning of 'endpoint'")

# Two ports on one address are two different GPUs.  If the port fell out of the hash they would
# be indistinguishable.  Until 2026-12-06 this law was carried by host="192.168.1.169", C and D
# -- the same instance-testing fault the hUnreg comment below records for .100: when .169 was
# removed from ENDPOINT_IDS the assertion `hD["endpoint_id"] == "D"` was what broke, though the
# law under test had not changed at all.  TEST-NET-1 carried it from then until 2026-12-17; since
# RULING c414ef89 it is C's address from the guard, on the default port and on ALT_PORT -- the law
# is the port, so whichever address the guard names for C carries it.
hC = build_header(host=C_IP, model="m", digest_fn=FAKE)
hD = build_header(host="%s:%d" % (C_IP, ALT_PORT), model="m", digest_fn=FAKE)
check("two ports on one address hash DIFFERENTLY (port is in the hash)",
      hC["config_sha16"] != hD["config_sha16"], "same hash for two different GPUs")
check("the port reaches the authoritative field",
      (hC["endpoint_host"], hD["endpoint_host"]) == (C_HP, "%s:%d" % (C_IP, ALT_PORT)),
      (hC.get("endpoint_host"), hD.get("endpoint_host")))

# This fixture was host="192.168.1.100" and the variable was named `hB`, from this file's
# creation until 2026-11-28.  Three faults in two lines, all the same one: it tested the
# INSTANCE.  The host was retired 2026-11-14 with the register's words "Send nothing to it";
# the name `hB` asserted in a variable the very label that was wrong in ENDPOINT_IDS (.100 is
# B2, and B2 is retired); and the check only compared hashes, so it would have passed whatever
# the id resolved to.  192.0.2.1 (RFC 5737 TEST-NET-1) replaced it until 2026-12-17; since RULING
# c414ef89 the fixture is UNWITNESSED_HP, an address the guard routes and run_header refuses to name
# (B4 needs a device witness), so it is unregistered by this module's own rule, not by luck.
#
# What is asserted now is the LAW this file needs: an address absent from ENDPOINT_IDS gets
# `UNREGISTERED:<host:port>` and is still a recorded machine, never a silent blank and never a
# borrowed letter.  Proving the law needs no particular host, which is why naming a retired
# one was never necessary.
hUnreg = build_header(host=UNWITNESSED_HP, model="m", digest_fn=FAKE)
check("an unlisted address is recorded as UNREGISTERED, not blank and not borrowed",
      hUnreg["endpoint_id"] == "UNREGISTERED:" + UNWITNESSED_HP, hUnreg.get("endpoint_id"))
check("the authoritative field is the literal hostport",
      hUnreg["endpoint_host"] == UNWITNESSED_HP, hUnreg.get("endpoint_host"))
check("different endpoint -> different hash", hC["config_sha16"] != hUnreg["config_sha16"])

hRepull = build_header(host=C_IP, model="m",
                       digest_fn=lambda hp, mo, t=None: "0000000000000002")
check("re-pulled weights under the same tag -> different hash",
      hC["config_sha16"] != hRepull["config_sha16"], "a weight change would have been invisible")

hSame = build_header(host=C_IP, model="m", digest_fn=FAKE)
check("same configuration -> same hash", hC["config_sha16"] == hSame["config_sha16"])

check("identity_extra changes the hash",
      build_header(host=C_IP, model="m", identity_extra={"seam": "baml"},
                   digest_fn=FAKE)["config_sha16"] != hC["config_sha16"])
check("extra does NOT change the hash",
      build_header(host=C_IP, model="m", extra={"pages": [1, 2]},
                   digest_fn=FAKE)["config_sha16"] == hC["config_sha16"])
try:
    build_header(host=C_IP, model="m", extra={"endpoint_id": "E"}, digest_fn=FAKE)
    check("extra cannot overwrite a hashed identity field", False, "silently overwrote endpoint_id")
except ValueError:
    check("extra cannot overwrite a hashed identity field", True)

check("multi-model digests map", model_digests("h:1", ["a", "b"], digest_fn=FAKE) ==
      {"a": "deadbeefcafe0001", "b": "deadbeefcafe0001"})
check("normalize_hostport strips scheme and path",
      normalize_hostport("http://%s:%d/v1" % (C_IP, ALT_PORT)) == "%s:%d" % (C_IP, ALT_PORT))
check("endpoint_id never returns blank",
      endpoint_id("%s:%d" % (LOOPBACK, _rh.DEFAULT_PORT)).startswith("UNREGISTERED:"))

# ------------------------------------------------- the .169 retirement and the ruling, 2026-12-06
# THE BORN ASSERTION of this change.  Chris ruled directly on 2026-12-06, in session 50612c81:
# after a power cut the shared Ollama server is at 192.168.1.213 (reserved in OPNsense, answering
# as Ollama 0.40.21); 192.168.1.169 "now belongs to a network switch and another device"; "nothing
# is ever to be sent to .169 again; this replaces any earlier rule of mine that named .169".
# Recorded word for word in dr-voluminous/reextract_vol1/audits/
# RULING_endpoint_20261206_919b41cea2b62bbb.json.  That record, not this comment, is the ruling.
#
# What this block pins, and why each direction matters -- only SOME of these are the unsafe one:
#
#   (a) .169 gets NO LETTER.  Unsafe if it fails, and now for a stronger reason than when the
#       rows were first removed: then the letter was merely unassertable, now the address is a
#       SWITCH.  A wrong letter is authoritative; a missing one is honest.
#   (b) .213 DOES get C and D.  This check is the inversion of the one it replaces.  The removal
#       was written to be self-reversing -- its stated basis was that the letter could not be
#       asserted from the address alone, and the ruling makes it assertable -- so the rows return
#       by the rule that removed them, not by an exception to it.  Failing here means a Lane B run
#       stamps UNREGISTERED onto the machine the ruling names, which is a lost record, not a leak.
#   (c) C and D differ ONLY by port on one address.  .213 is the first address in this table to
#       carry two letters, which is what makes normalize_hostport keeping the port load-bearing.
#   (d) a run on the retired address is still RECORDED, not aborted (this file's design, at the
#       table).  Refusing to SEND is the guard's job; refusing to WRITE DOWN would destroy the
#       only evidence that it happened.
# Since RULING c414ef89 (2026-12-17) the addresses come from the guard: the refused destinations
# are REFUSED_DESTINATIONS (the switch among them) and C/D are ENDPOINTS_BY_ID.  The table itself is
# derived from the guard, so these checks pin the DERIVATION's rules, not a transcription.
check("the guard names at least one refused destination (the watch is not over nothing)",
      len(REFUSED_DESTINATIONS) > 0, REFUSED_DESTINATIONS)
for _ip in sorted(REFUSED_DESTINATIONS):
    for _port in (_rh.DEFAULT_PORT, ALT_PORT):
        _stale = "%s:%d" % (_ip, _port)
        check("the refused %s gets no letter" % _stale,
              endpoint_id(_stale) == "UNREGISTERED:" + _stale, endpoint_id(_stale))
    check("no row anywhere in the table maps the refused %s" % _ip,
          not [k for k in ENDPOINT_IDS if k.startswith(_ip + ":")],
          [k for k in ENDPOINT_IDS if k.startswith(_ip + ":")])
    check("a run on the refused %s is still RECORDED, not aborted" % _ip,
          require_endpoint(build_header(host=_ip, model="m", digest_fn=FAKE)) is True)

check("the ruling's C is the guard's C", endpoint_id(C_HP) == "C", endpoint_id(C_HP))
check("the ruling's D is the guard's D", endpoint_id(D_HP) == "D", endpoint_id(D_HP))
check("C and D differ only by port, on one address",
      C_HP.rsplit(":", 1)[0] == D_HP.rsplit(":", 1)[0] and ENDPOINT_IDS[C_HP] != ENDPOINT_IDS[D_HP])
check("C's address is the only address in the table carrying two letters",
      len([k for k in ENDPOINT_IDS if k.startswith(C_IP + ":")]) == 2
      and len(set(ENDPOINT_IDS.values())) == len(ENDPOINT_IDS))
check("the derived table names exactly C, D, E, F: no A (the guard does not know it), no B4 (unwitnessed)",
      set(ENDPOINT_IDS.values()) == {"C", "D", "E", "F"}, sorted(ENDPOINT_IDS.values()))
check("the table still has no inverse: no letter -> address map in the module",
      not [n for n in dir(_rh) if "id_to" in n or "for_id" in n],
      [n for n in dir(_rh) if "id_to" in n or "for_id" in n])

print("\n(2a2) the pinned guard: bytes, provenance and BEHAVIOUR, each proven by mutation")
# WHY MUTATION.  A born-test that only exercises the happy path passes identically against a
# guard_pin that checks nothing -- the digest, the provenance check and the behaviour check all
# "succeed" when they are no-ops.  So each of the three is BROKEN ON PURPOSE here and the refusal
# is what gets asserted.  A guard is proven by what it rejects.
import guard_pin as _gp

check("the pin names a830-era tree, path and size as constants, not computed",
      _gp.GUARD_TREE.startswith("a817c76") and _gp.GUARD_REL == "pipeline/common/endpoint_guard.py"
      and isinstance(_gp.GUARD_BYTES, int) and len(_gp.GUARD_SHA256) == 64)

# (1) bytes.  Point the loader at a checkout whose guard file is the pinned file with ONE byte changed
# (same size, so only the digest can see it).  Until 2026-12-17 this pointed at this worktree; since
# the merge of main this worktree's guard IS the pinned bytes, so that mutation was no mutation and
# was ACCEPTED.  The mutant is now made here, from the pinned bytes, and cannot drift.
import tempfile as _tf
_saved = os.environ.get(_gp.CHECKOUT_ENV)
_pinned_raw = _gp.read_pinned_bytes()
with _tf.TemporaryDirectory(prefix="laneB_guard_mutant_") as _mt:
    _mp = os.path.join(_mt, *_gp.GUARD_REL.split("/"))
    os.makedirs(os.path.dirname(_mp))
    _mut = bytearray(_pinned_raw)
    _mut[len(_mut) // 2] ^= 0x01
    with io.open(_mp, "wb") as _f:
        _f.write(bytes(_mut))
    check("the bytes mutant is the pinned size and differs from the pin in exactly one byte",
          len(_mut) == _gp.GUARD_BYTES and sum(a != b for a, b in zip(_mut, _pinned_raw)) == 1)
    try:
        os.environ[_gp.CHECKOUT_ENV] = _mt
        check("the loader reads the mutant's checkout", _gp.guard_path() == _mp, _gp.guard_path())
        try:
            _gp.read_pinned_bytes()
            check("MUTATION bytes: a one-byte-changed guard is refused", False, "it was ACCEPTED")
        except _gp.GuardPinError as exc:
            check("MUTATION bytes: a one-byte-changed guard is refused",
                  "pinned guard" in str(exc).lower(), type(exc).__name__)
    finally:
        if _saved is None:
            os.environ.pop(_gp.CHECKOUT_ENV, None)
        else:
            os.environ[_gp.CHECKOUT_ENV] = _saved

_guard = _gp.load_pinned_guard()
check("the pinned guard loads and answers from the pinned file",
      os.path.abspath(_guard.__file__) == os.path.abspath(_gp.guard_path()), _guard.__file__)
check("sha256 of the loaded file equals the pin",
      hashlib.sha256(io.open(_gp.guard_path(), "rb").read()).hexdigest() == _gp.GUARD_SHA256)

# (2) provenance.  A module that hashes nothing and is loaded from nowhere must be rejected.
class _Imposter(object):
    __file__ = str(HERE / "laneB_imposter_guard_not_the_pin.py")
try:
    _gp._assert_provenance(_Imposter())
    check("MUTATION provenance: a module from a path that is not the pin is refused", False, "ACCEPTED")
except _gp.GuardPinError as exc:
    check("MUTATION provenance: a module from a path that is not the pin is refused",
          "pinned" in str(exc).lower(), type(exc).__name__)

# (3) behaviour.  A stand-in that allows everything hashes nothing and must still be caught --
# this is the one a digest cannot see, which is the whole reason the behaviour check exists.
_REFUSE_IP = _guard.host_ip(_gp.MUST_REFUSE[0])     # guard_pin's independent statement, not a literal


class _AllowAll(object):
    __file__ = _gp.guard_path()
    @staticmethod
    def assert_endpoint_allowed(url, source=None):
        return True
    @staticmethod
    def endpoint_for_id(letter):
        return _gp.MUST_RESOLVE[letter]
try:
    _gp._assert_behaviour(_AllowAll())
    check("MUTATION behaviour: a guard that allows .169 is refused", False, "ACCEPTED")
except _gp.GuardPinError as exc:
    check("MUTATION behaviour: a guard that allows .169 is refused",
          _REFUSE_IP in str(exc), str(exc)[:60])

class _WrongLetter(object):
    __file__ = _gp.guard_path()
    @staticmethod
    def assert_endpoint_allowed(url, source=None):
        if _REFUSE_IP in url:
            raise RuntimeError("refused")
        return True
    @staticmethod
    def endpoint_for_id(letter):
        return _gp.MUST_REFUSE[0]
try:
    _gp._assert_behaviour(_WrongLetter())
    check("MUTATION behaviour: a guard resolving C to the switch is refused", False, "ACCEPTED")
except _gp.GuardPinError as exc:
    check("MUTATION behaviour: a guard resolving C to the switch is refused",
          "resolves" in str(exc), str(exc)[:60])

# and the real one, called, not read -- the ruling is about where bytes go
for _u in _gp.MUST_REFUSE:
    try:
        _guard.assert_endpoint_allowed(_u, source="born-test")
        check("the pinned guard refuses %s" % _u, False, "ALLOWED")
    except _gp.GuardPinError:
        raise
    except Exception as exc:
        check("the pinned guard refuses %s" % _u, True, type(exc).__name__)
for _u in _gp.MUST_ALLOW:
    _guard.assert_endpoint_allowed(_u, source="born-test")
    check("the pinned guard allows %s" % _u, True)
# THE RETIRED-COPY CHECK IS REMOVED (2026-12-17, RULING 7a8b5d28, "that path is removed, not moved").
# With main merged, pipeline/common/endpoint_guard.py -- which the shim at
# pipeline/reextract/endpoint_guard.py re-exports, and which run_header imports host_ip from -- is
# main's guard, whose bytes ARE the pin.  The check it replaced watched for a copy no tree holds.
# What stays is the check the sender relies on: load_pinned_guard() re-checks provenance on a
# CACHED module, so a module registered under the pinned name from any other file is refused.
# Positive control, the detector must be able to see: plant one, assert the refusal names it,
# restore the real module.
check("the shim's source is the pinned bytes, so header runs import the pinned table",
      hashlib.sha256(io.open(str(Path(__file__).resolve().parents[1] / "common" / "endpoint_guard.py"),
                             "rb").read()).hexdigest() == _gp.GUARD_SHA256)
_plant = type(sys)(_gp.MODULE_NAME)
_plant.__file__ = str(HERE / "laneB_planted_guard_not_the_pin.py")
_real_mod = sys.modules.get(_gp.MODULE_NAME)
sys.modules[_gp.MODULE_NAME] = _plant
try:
    try:
        _gp.load_pinned_guard()
        check("LIVENESS: a cached module under the pinned name, from another file, is refused",
              False, "not refused")
    except _gp.GuardPinError as exc:
        check("LIVENESS: a cached module under the pinned name, from another file, is refused",
              "laneB_planted_guard_not_the_pin" in str(exc), str(exc)[:200])
finally:
    if _real_mod is None:
        sys.modules.pop(_gp.MODULE_NAME, None)
    else:
        sys.modules[_gp.MODULE_NAME] = _real_mod
check("after the plant is removed, the real pinned guard loads again",
      os.path.abspath(_gp.load_pinned_guard().__file__) == os.path.abspath(_gp.guard_path()))
check("the two tables agree: ENDPOINT_IDS letter -> the guard's address for that letter",
      all(_guard.endpoint_for_id(v).endswith(k) for k, v in ENDPOINT_IDS.items()
          if k.startswith(C_IP + ":")))
check("pin_record carries the tree, the sha and the ruling, for a run header",
      {"guard_tree", "guard_sha256", "guard_bytes", "ruling_record"} <= set(_gp.pin_record()))

print("\n(2b) the header says whether the tree was DIRTY, and that is inside the hash")
# WHY. `git_head` alone is a lie whenever the tree is dirty: it names a commit, and what ran was
# something else. Worked example, from this lane: the n=19 local-arms run recorded git_head 29f58c1
# (committed 2026-09-20T21:38:49), started at 22:01:26, and the sealed carve-out that built its n=19
# truth set was not committed until 07:16:47 the next morning. A reader reproducing that run from
# 29f58c1 gets the n=10 module and a different answer, with nothing in the artifact to warn them.
#
# The dirty check is `git status --porcelain` on purpose. Byte- or grep-level CR hunting is
# environment-dependent here -- on this machine the same file reports 349 CRs to one shell's grep and
# 0 to another's, while `tr -d \r` strips 349 bytes either way. git already knows about autocrlf, so
# git is the honest primitive and the only one whose answer does not depend on whose shell ran it.
IDENTITY_KEYS = ["git_head", "git_dirty", "profile_sha16", "model", "model_digest16",
                 "endpoint_host", "endpoint_id"]
hd = build_header(host=C_IP, model="m", digest_fn=FAKE)
check("header records git_dirty", "git_dirty" in hd)
check("git_dirty has a state of clean/dirty/unknown",
      isinstance(hd.get("git_dirty"), dict) and
      hd["git_dirty"].get("state") in ("clean", "dirty", "unknown"), str(hd.get("git_dirty")))
check("'unknown' is distinguishable from 'clean' (not knowing is not knowing it was clean)",
      hd["git_dirty"].get("state") != "unknown" or "n" not in hd["git_dirty"])

# The decisive one: recompute the hash from the identity fields and confirm it matches. If git_dirty
# were recorded BESIDE the hash instead of inside it, two runs from the same commit -- one clean, one
# with an uncommitted rewrite of the truth set -- would carry the same config_sha16.
base = {k: hd[k] for k in IDENTITY_KEYS}
check("config_sha16 is computed over git_dirty (recomputation matches)",
      config_sha16(base) == hd["config_sha16"], "git_dirty sits outside the hash")
check("a clean tree and a dirty tree hash differently",
      config_sha16({**base, "git_dirty": {"state": "clean"}}) !=
      config_sha16({**base, "git_dirty": {"state": "dirty", "n": 1, "paths": ["x.py"]}}))
check("WHICH files were dirty is in the hash, not just how many",
      config_sha16({**base, "git_dirty": {"state": "dirty", "n": 1, "paths": ["a.py"]}}) !=
      config_sha16({**base, "git_dirty": {"state": "dirty", "n": 1, "paths": ["b.py"]}}))

print("\n(3) a written run artifact is checkable end-to-end")
with tempfile.TemporaryDirectory() as td:
    from run_header import read_header
    good = Path(td) / "good.jsonl"
    with io.open(good, "w", encoding="utf-8") as f:
        f.write(json.dumps(build_header(host=C_IP, model="m", digest_fn=FAKE)) + "\n")
        f.write(json.dumps({"page": 100, "notes": []}) + "\n")
    check("a run written by build_header passes", require_endpoint(read_header(good), "good.jsonl") is True)

    bad = Path(td) / "legacy.jsonl"
    with io.open(bad, "w", encoding="utf-8") as f:
        f.write(json.dumps({"kind": "config_header", "git_head": "fb6ed2c7",
                            "profile_sha16": "abc", "started": "2026-09-06T01:00:00"}) + "\n")
        f.write(json.dumps({"page": 100, "notes": []}) + "\n")
    rejects(read_header(bad), "a legacy run file on disk")

print("\n(4) the owned header-writing scripts actually call build_header")
for script in OWNED:
    txt = (HERE / script).read_text(encoding="utf-8", errors="replace") if (HERE / script).exists() else ""
    check(f"{script} imports run_header", "from run_header import" in txt)
    check(f"{script} calls build_header", "build_header(" in txt)
    check(f"{script} writes no hand-rolled config_header",
          'json.dumps({"kind": "config_header"' not in txt.replace(" ", "").replace(
              'json.dumps({"kind":"config_header"', 'json.dumps({"kind": "config_header"'),
          "a literal config_header dict survives")

print("\n(4b) the RETIRED scripts write no header, because they make no call")
# An absence check needs a companion that the pattern is findable at all, or it passes on nothing.
# Section (4) above is that companion: it just asserted "from run_header import" IS present in four
# live modules in this same run.
for script, why in RETIRED:
    txt = (HERE / script).read_text(encoding="utf-8", errors="replace") if (HERE / script).exists() else None
    check(f"{script} exists (an absent file would pass every check below)", txt is not None)
    txt = txt or ""
    check(f"{script} imports no header writer   [{why}]", "from run_header import" not in txt)
    check(f"{script} calls build_header nowhere   [{why}]", "build_header(" not in txt)
    check(f"{script} posts nowhere   [{why}]",
          "httpx.post" not in txt and "requests.post" not in txt and "api/generate" not in txt)
    check(f"{script} records the retirement in the source", "RETIRED" in txt)


print("\n(5) shared substrate — NOT wired here, documented so the gap is not silent")
for script in SUBSTRATE:
    txt = (HERE / script).read_text(encoding="utf-8", errors="replace") if (HERE / script).exists() else ""
    wired = "from run_header import" in txt
    print(f"  {'WIRED' if wired else 'UNWIRED'}  {script}"
          + ("" if wired else "   header still records no endpoint — Lane A's change to make"))


print("\n(6) BORN-TEST -- the header is written before the first outbound call, or the run refuses")
# Chris's ruling, 2026-09-28. The 2026-09-27 23:17 send appended 104 reads under the 12:25 run's
# header because `write_header = not OUT.exists()` made the header a property of the FILE. Those 104
# calls reached the wire under a bracket that named a different git state, a different approval and a
# different set of crop hashes. The defect is not that the header was late -- it is that rows became
# unattributable, and no amount of later repair can attach them to a run that never declared itself.
import os, tempfile, json as _json                                            # noqa: E402
from run_header import RunWriter, HeaderlessWrite                          # noqa: E402

_GOOD = {"kind": "config_header", "endpoint_id": "C", "endpoint_host": "%s:1" % LOOPBACK}
_tmp = tempfile.mkdtemp()

def _w(name, **kw):
    return RunWriter(os.path.join(_tmp, name), **kw)

_r = _w("a.jsonl")
try:
    _r.row({"kind": "read", "hebrew": "x"})
    _bad = "wrote a read with no header"
except HeaderlessWrite as e:
    _bad = None
    _msg = str(e)
check("a row written before the header raises HeaderlessWrite", _bad is None, _bad or "")
check("and the refusal names the rule, not just the state",
      "before" in _msg and "config_header" in _msg, _msg[:90])
_r.header(_GOOD)
_r.row({"kind": "read", "hebrew": "x"})
_r.__exit__()
_lines = [_json.loads(l) for l in io.open(os.path.join(_tmp, "a.jsonl"), encoding="utf-8") if l.strip()]
check("after the header, rows are accepted and the header is FIRST in the file",
      [l["kind"] for l in _lines] == ["config_header", "read"], str([l["kind"] for l in _lines]))

# The guard is not just ordering: a header that cannot name its machine must block the run, because a
# run bracketed by an unattributable header is no better off than one with no header at all.
_r2 = _w("b.jsonl")
try:
    _r2.header({"kind": "config_header", "endpoint_id": "", "endpoint_host": ""})
    _bad2 = "accepted a header that names no machine"
except HeaderMissingEndpoint:
    _bad2 = None
check("a header that names no machine is refused BEFORE it is written", _bad2 is None, _bad2 or "")
try:
    _r2.row({"kind": "read"})
    _bad3 = "wrote a read after its header was refused"
except HeaderlessWrite:
    _bad3 = None
check("and the run stays closed to rows -- a refused header is not a written one", _bad3 is None,
      _bad3 or "")
check("the refused header left NO bytes behind",
      os.path.getsize(os.path.join(_tmp, "b.jsonl")) == 0)
_r2.__exit__()

# One bracket per run. An artifact holding several runs is a log of runs, so the guard is per
# RunWriter, not per file -- and a second header on ONE writer is the `not OUT.exists()` mistake
# wearing the other face.
_r3 = _w("c.jsonl")
_r3.header(_GOOD)
try:
    _r3.header(_GOOD)
    _bad4 = "accepted two headers for one run"
except HeaderlessWrite:
    _bad4 = None
check("two headers on one RunWriter are refused", _bad4 is None, _bad4 or "")
_r3.__exit__()
_r4 = _w("c.jsonl")            # same FILE, second run -- this must be allowed
_r4.header(_GOOD)
_r4.row({"kind": "read"})
_r4.__exit__()
check("but a SECOND run appending to the same file writes its own header",
      sum(1 for l in io.open(os.path.join(_tmp, "c.jsonl"), encoding="utf-8")
          if l.strip() and _json.loads(l)["kind"] == "config_header") == 2)

# And the sending script must actually be behind the guard, or the guard is decoration.
_fr = (HERE / "hebrew_frontier_or.py").read_text(encoding="utf-8", errors="replace")
check("hebrew_frontier_or opens its run through RunWriter", "with RunWriter(OUT) as f:" in _fr)
check("hebrew_frontier_or writes its header through the guard", 'f.header(hdr, "frontier run")' in _fr)
check("no raw f.write(json.dumps(...)) survives in the run body -- every row goes through .row()",
      "f.write(json.dumps(" not in _fr, "a hand-rolled row write bypasses the header check")
check("the conditional that caused the defect is gone", "not OUT.exists()" not in _fr
      or "write_header = not OUT.exists()" not in _fr)

print()
if fails:
    print(f"FAIL: {len(fails)} assertion(s)")
    for f in fails:
        print(f"  - {f}")
    sys.exit(1)
print("PASS: a run that cannot name its machine fails, and the machine is inside the config hash.")
sys.exit(0)
