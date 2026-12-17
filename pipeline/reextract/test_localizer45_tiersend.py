# -*- coding: utf-8 -*-
u"""Born-test: the tier SEND path in localizer45_run.py, proved without a single model call.

    uv run --frozen --extra pipeline python -B -X utf8 test_localizer45_tiersend.py

NO TEST REACHES A REAL CONNECTION CALL (Chris, 2026-12-16: "no test may reach a real connection call;
stub it").  Two layers, in this order:
  1. THE CONNECTION STUB.  The sender posts with httpx, and every httpx request, sync or async, ends in
     its transport's handle_request.  Both transport methods are replaced, right after the subject is
     imported, by a stub that records the host and raises ConnectionStubbed.  The one host it passes
     through is 127.0.0.1: part e's stub run talks to the subject's own stub server, started in this
     process on loopback, and that server is the stand-in for the model, not a real service.  So a send that a gate
     fails to refuse stops at the stub, inside the case that missed, and that case fails.  A positive
     control posts to the hosted service's name once and asserts the stub caught it with no socket call.
     The close asserts nothing else ever reached the stub.
  2. THE SOCKET BLOCK, the last net under the stub, installed before the subject is imported:
     socket.socket.connect / connect_ex, socket.create_connection and socket.getaddrinfo refuse (and
     record) any destination other than 127.0.0.1.  It is not the test; reaching it is a failure.
A refused send is also asserted to have made NO socket call of any kind (SOCK_CALLS unchanged) and not
to have reached the stub.  The only key is a fake string in a temp file under ~/data/gya/lane_b/mut/.
The route-last case gives the guard a fake resolver; no other case reaches the route.

EVERY REFUSAL CASE SETS UP ITS OWN REFUSAL.  The P1 case registers a stand-in module under the pinned
guard's own module name, with a __file__ that is not the pinned file, and asserts the refusal names
THAT file; the real guard module is put back after.  It does not rely on what the process happens to
have loaded: until 2026-12-16 it did, and on a tree where the retired copy was no longer imported the
case drove a fixture send to the socket block.  (The retired-copy check itself was removed on
2026-12-17, by Chris's ruling: with the guard taken from main whole, nothing loads a retired copy.)

THE SUBJECT'S PATH comes from the environment variable TIERSEND_MODDIR when set (the mutation proof
points it at a mutant copy of the reextract directory); otherwise it is this file's own directory.

WHAT IS ASSERTED (a..e of the spec; f is the existing named tests, run by hand):
  a  a tierlock/2 lock is refused at T0; a tierlock/3 fixture is accepted by a dry run.
  b  T7: missing outputs, a `..` path, an absolute path, segments != arms, large_files_dir not @data/.
  c  the pre-call check COUNT is one number: dry == stub == a send at P5 == the printed pin.
  d  a send refuses, before any socket use and with nothing written, on each precondition P1..P5 and
     on the two pins; the route is reached LAST (after every precondition and the check pin).
  e  a stub run end to end over three segments (driven twice: one process, and --stub-segments with
     exit 4 and --resume), 117 journal lines, a record that re-hashes, scoreable false, sender
     start == end; and the sender-changed refusal.

A fixture git repo (git init, one commit) under ~/data/gya/lane_b/mut/ stands in for the private repo:
the lock, the approvals and the committed journal live there.

THE COUNT IS ASSERTED: a raise outside `check` aborts; the final count must equal EXPECTED.
"""
import contextlib
import copy
import hashlib
import io
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import types
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------- the socket block (first)
# Part e's stub server runs in this process on loopback; it IS the stub.  Computed, not written
# (RULING c414ef89, 2026-12-17: no address literal outside the guard and its tests).
LOOPBACK = str(ipaddress.IPv4Address(socket.INADDR_LOOPBACK))
SOCK_CALLS = [0]
ATTEMPTS = []


def _dest_host(addr):
    return addr[0] if isinstance(addr, (tuple, list)) else str(addr)


def _screen(addr, how):
    SOCK_CALLS[0] += 1
    host = _dest_host(addr)
    if host != LOOPBACK:
        ATTEMPTS.append((how, host))
        raise OSError("socket block: %s to %r refused" % (how, host))


_o_connect, _o_connect_ex = socket.socket.connect, socket.socket.connect_ex
_o_create, _o_gai = socket.create_connection, socket.getaddrinfo


def _connect(self, addr):
    _screen(addr, "connect")
    return _o_connect(self, addr)


def _connect_ex(self, addr):
    _screen(addr, "connect_ex")
    return _o_connect_ex(self, addr)


def _create(address, *a, **k):
    _screen(address, "create_connection")
    return _o_create(address, *a, **k)


def _gai(host, *a, **k):
    SOCK_CALLS[0] += 1
    if host not in (None, LOOPBACK):
        ATTEMPTS.append(("getaddrinfo", host))
        raise OSError("socket block: getaddrinfo for %r refused" % (host,))
    return _o_gai(host, *a, **k)


socket.socket.connect, socket.socket.connect_ex = _connect, _connect_ex
socket.create_connection, socket.getaddrinfo = _create, _gai

HERE = Path(__file__).resolve().parent
MODDIR = os.environ.get("TIERSEND_MODDIR")
sys.path.insert(0, str(Path(MODDIR).resolve() if MODDIR else HERE))
import localizer45_run as L  # noqa: E402
import httpx  # noqa: E402

# ---------------------------------------------------------------- the connection stub (see docstring)
STUB_REACHED = []


class ConnectionStubbed(Exception):
    pass


LOOPBACK_PASSED = [0]


def _stub_handle(self, request):
    host = str(request.url.host)
    if host == LOOPBACK:
        LOOPBACK_PASSED[0] += 1
        return _o_handle(self, request)
    STUB_REACHED.append(host)
    raise ConnectionStubbed("connection stub: a request to %r reached the transport" % (host,))


async def _stub_ahandle(self, request):
    host = str(request.url.host)
    if host == LOOPBACK:
        LOOPBACK_PASSED[0] += 1
        return await _o_ahandle(self, request)
    STUB_REACHED.append(host)
    raise ConnectionStubbed("connection stub: a request to %r reached the transport" % (host,))


_o_handle, _o_ahandle = httpx.HTTPTransport.handle_request, httpx.AsyncHTTPTransport.handle_async_request
httpx.HTTPTransport.handle_request, httpx.AsyncHTTPTransport.handle_async_request = _stub_handle, _stub_ahandle

EXPECTED = 40
N = 0
FAILS = []

OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"
ARMS = [OPUS, SONNET, HAIKU]
ARMS_TEXT = ",".join(ARMS)
ORIG_MSGS, ORIG_PRICES = L.MESSAGES_ARMS, copy.deepcopy(L.ARM_PRICES)
ORIG_STDOUT, ORIG_ARGV = sys.stdout, list(sys.argv)
ENV = L.ANTHROPIC_KEY_FILE_ENV
ORIG_ENV = os.environ.get(ENV)


def check(name, cond, detail=""):
    global N
    N += 1
    print("%s  %s%s" % ("ok  " if cond else "FAIL", name, ("  -- " + detail) if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def restore():
    L.MESSAGES_ARMS, L.ARM_PRICES = ORIG_MSGS, copy.deepcopy(ORIG_PRICES)


def sha16(b):
    return hashlib.sha256(b).hexdigest()[:16]


UTC = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
MUT = Path.home() / "data" / "gya" / "lane_b" / "mut" / ("tiersend_fix_%s_%d" % (UTC, os.getpid()))
MUT.mkdir(parents=True)
REPO = MUT / "repo"
AUD = REPO / "reextract_vol1" / "audits"
AUD.mkdir(parents=True)
KEYF = MUT / "fakekey.txt"
KEYF.write_text("FAKE-NOT-A-KEY\n", encoding="utf-8")
RDIR_REL = "reextract_vol1/audits/TIER39_fixture"
STUB_DIRS = []


def git(*args):
    r = subprocess.run(["git", "-C", str(REPO), "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid"]
                       + list(args), capture_output=True, text=True)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout


git("init", "-q")


def run_main(argv, reset=True):
    u"""(rc, stdout): rc is the exit code or 'ExcName: message'.  CHECKS restarts at 0 (a fresh process)."""
    if reset:
        L.CHECKS = 0
    sys.argv = ["localizer45_run.py"] + argv
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            try:
                rc = L.main()
            except Exception as e:
                rc = "%s: %s" % (type(e).__name__, e)
    finally:
        sys.argv = list(ORIG_ARGV)
        restore()
    return rc, buf.getvalue()


def printed_count(out):
    for ln in out.splitlines():
        if ln.strip().startswith("pre-call checks"):
            return int(ln.split()[-1])
    return None


def pin_count(out):
    for ln in out.splitlines():
        if "--send --expect-checks" in ln:
            return int(ln.split()[-1])
    return None


def mk_lock_file(name_dir, mutate=None, tag="good"):
    u"""A tierlock/3 fixture built from the real signed lock's numbers: schema bumped, an outputs block
    added, re-hashed and named by its new sha16."""
    real = Path(os.environ["GYA_DV_WORKTREE"]) / "reextract_vol1" / "audits" / "TIERLOCK_keyless39_1752362b0a694ef5.json"
    rec = json.loads(real.read_text(encoding="utf-8"))
    rec.pop("self_sha16", None)
    rec["sender_schema"] = L.TIER_SCHEMA
    rec["outputs"] = {"replies_dir_in_dv": RDIR_REL, "large_files_dir": "@data/tier39_fixture",
                      "segments": list(ARMS),
                      "commit_rule": "commit the journal to the private repo by path after each segment"}
    if mutate:
        mutate(rec)
    rec["self_sha16"] = L.sha16(rec)
    p = Path(name_dir) / ("TIERLOCK_keyless39_%s.json" % rec["self_sha16"])
    p.write_text(json.dumps(rec, ensure_ascii=False, sort_keys=True, indent=1), encoding="utf-8")
    return p, rec["self_sha16"]


def refused_with(needle, fn, *a):
    try:
        fn(*a)
    except AssertionError as e:
        return needle in str(e)
    except Exception:
        return False
    return False


# ---- the private-repo stand-in: lock + approvals committed there
LOCK, LSHA = mk_lock_file(AUD)
LOCK_REL = LOCK.relative_to(REPO).as_posix()


def mk_approval(variant, **over):
    rec = {"kind": L.TIER_APPROVAL_KIND, "lock_sha16": LSHA, "approves": list(L.TIER_APPROVES),
           "words": "Chris, verbatim: go, lock %s, and the hosted service for this run." % LSHA}
    rec.update(over)
    drop = rec.pop("_drop", None)
    if drop:
        rec["approves"] = [x for x in rec["approves"] if x != drop]
    claim = rec.pop("_claim", None)
    body = dict(rec)
    rec["self_sha16"] = claim if claim else L.sha16(body)
    p = AUD / ("TIERRUNAPPROVAL_%s_%s.json" % (LSHA, variant))
    p.write_text(json.dumps(rec, ensure_ascii=False, sort_keys=True, indent=1), encoding="utf-8")
    return p.relative_to(REPO).as_posix()


AP_GOOD = mk_approval("good")
AP_OTHER = mk_approval("otherlock", lock_sha16="0" * 16)
AP_ONE = mk_approval("onlyone", _drop="hosted_service_for_this_run")
AP_NOWORDS = mk_approval("nowords", words="go ahead, no digest named here")
AP_BADHASH = mk_approval("badhash", _claim="f" * 16)
git("add", "--", LOCK_REL, AP_GOOD, AP_OTHER, AP_ONE, AP_NOWORDS, AP_BADHASH)
git("commit", "-q", "-m", "fixture: lock and approvals")
AP_UNCOMMITTED = mk_approval("uncommitted")          # on disk, never added

# the subject now reads the stand-in as the private checkout
REAL_REPO, REAL_ALLOWED = L._prm.REPO, L.WS.ALLOWED
L._prm.REPO = str(REPO)
L.WS.ALLOWED = tuple(REAL_ALLOWED) + (AUD,)
REPLIES = REPO / RDIR_REL
os.environ[ENV] = str(KEYF)
def ns(**k):
    d = dict(approval=None, expect_payload_digest=None, expect_checks=None, resume=False,
             out_dir=None, keep=False, stub_segments=False, lock=str(LOCK), arms=ARMS_TEXT)
    d.update(k)
    return types.SimpleNamespace(**d)


def listing(d):
    return sorted(p.name for p in Path(d).iterdir()) if Path(d).exists() else None


# ============================================================ the stub's positive control
# A stub that is never reached proves nothing about whether it would catch: post once, on purpose,
# to the hosted service's name, and require the stub (not the socket block) to have stopped it.
_c_calls, _c_att = SOCK_CALLS[0], len(ATTEMPTS)
try:
    httpx.post("https://%s/v1/messages" % L.ANTHROPIC_HOST, json={}, timeout=5)
    _c_rc = "returned"
except ConnectionStubbed:
    _c_rc = "ConnectionStubbed"
except Exception as e:  # noqa: BLE001
    _c_rc = "%s: %s" % (type(e).__name__, e)
check("stub control: a post to the hosted service's name stops at the connection stub, before any socket call",
      _c_rc == "ConnectionStubbed" and STUB_REACHED == [L.ANTHROPIC_HOST]
      and SOCK_CALLS[0] == _c_calls and len(ATTEMPTS) == _c_att,
      repr((_c_rc, STUB_REACHED, SOCK_CALLS[0] - _c_calls, ATTEMPTS))[:240])
del STUB_REACHED[:]

# ============================================================ a. T0 and a dry run
_rc2, _ = None, None
lk2, _ = mk_lock_file(AUD, lambda r: r.__setitem__("sender_schema", "tierlock/2"), "two")
check("a: a tierlock/2 lock is refused at T0", refused_with("this sender reads", L.load_tier_lock, lk2))
rc, out = run_main(["--dry-run", "--lock", str(LOCK), "--arms", ARMS_TEXT])
DRY = printed_count(out)
check("a: a tierlock/3 fixture is accepted by a dry run (rc 0, nothing written)",
      rc == 0 and DRY is not None and listing(REPLIES) is None, repr((rc, out[-200:])))
check("a: the dry run prints the pin it will hold a send to", pin_count(out) == DRY, repr(DRY))
PID = [ln.split()[-1] for ln in out.splitlines() if "payload identity to compare" in ln][0]
check("a: the dry run's states: P1..P5 are all reported", all(("  P%d " % i) in out for i in range(1, 6)))
check("a: SEND_ONLY_CHECKS is still zero", L.SEND_ONLY_CHECKS == 0)

# ============================================================ b. T7
def t7(mut_fn, needle, label):
    p, _ = mk_lock_file(AUD, mut_fn)
    rc, out = run_main(["--dry-run", "--lock", str(p), "--arms", ARMS_TEXT])
    ok = isinstance(rc, str) and "GATE T7" in rc and needle in rc
    check("b: T7 refuses %s" % label, ok, repr(rc)[:200])


t7(lambda r: r.pop("outputs"), "no `outputs`", "a lock with no outputs")
t7(lambda r: r["outputs"].__setitem__("replies_dir_in_dv", "reextract_vol1/../../x"), "without `..`", "a `..` path")
t7(lambda r: r["outputs"].__setitem__("replies_dir_in_dv", "/etc/x"), "without `..`", "an absolute path")
t7(lambda r: r["outputs"].__setitem__("segments", [SONNET, OPUS, HAIKU]), "outputs.segments", "segments != arms")
t7(lambda r: r["outputs"].__setitem__("large_files_dir", "/data/x"), "large_files_dir", "a large_files_dir not under @data/")

# ============================================================ c. one count in every mode
rc_s, out_s = run_main(["--stub-run", "--lock", str(LOCK), "--arms", ARMS_TEXT,
                        "--out-dir", str(Path(L.WS.LANE_B) / "pipeline" / "reextract" / ("_tiersend_c_%d" % os.getpid()))])
STUB_DIRS.append(Path(L.WS.LANE_B) / "pipeline" / "reextract" / ("_tiersend_c_%d" % os.getpid()))
STUBC = printed_count(out_s)
L.CHECKS = 0
good_a = ns(approval=AP_GOOD, expect_payload_digest=PID)
res = L.tier_precall(str(LOCK), ARMS_TEXT, "send", good_a)
SENDC = res[5]["checks_precall"]
restore()
check("c: dry == stub == send-at-P5 == the printed pin",
      rc_s == 0 and DRY == STUBC == SENDC == pin_count(out), repr((DRY, STUBC, SENDC, rc_s)))
check("c: the stub run left nothing behind (no --keep)",
      not STUB_DIRS[0].exists(), repr(listing(STUB_DIRS[0])))

# ============================================================ d. the send refuses
def send_argv(approval=AP_GOOD, digest=PID, checks=SENDC, extra=()):
    a = ["--send", "--lock", str(LOCK), "--arms", ARMS_TEXT]
    if approval is not None:
        a += ["--approval", approval]
    if digest is not None:
        a += ["--expect-payload-digest", digest]
    if checks is not None:
        a += ["--expect-checks", str(checks)]
    return a + list(extra)


def refuses(label, needles, argv):
    u"""A send must refuse with every needle in its message, make no socket call, reach no stub, write
    nothing.  The case sets up its own refusal: this helper checks, it never supplies the cause."""
    needles = (needles,) if isinstance(needles, str) else tuple(needles)
    before_calls, before_files, before_stub = SOCK_CALLS[0], listing(REPLIES), len(STUB_REACHED)
    rc, out = run_main(argv)
    ok = (isinstance(rc, str) and rc.startswith("AssertionError") and all(n in rc for n in needles)
          and SOCK_CALLS[0] == before_calls and listing(REPLIES) == before_files and not ATTEMPTS
          and len(STUB_REACHED) == before_stub)
    check("d: send refuses on %s, with no socket call, no stub reached and nothing written" % label, ok,
          repr(rc)[:240])


# P1: the case plants its own refusal.  A stand-in module registered under the pinned guard's module
# name, whose __file__ is a file that is not the pinned one (and does not exist); the provenance check
# re-run by load_pinned_guard() must refuse it and name THAT file.  The real module is put back after.
PLANT = "tiersend_planted_guard_not_the_pin"
_plant = types.ModuleType(L.guard_pin.MODULE_NAME)
_plant.__file__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), PLANT + ".py")
_real_guard_mod = sys.modules.get(L.guard_pin.MODULE_NAME)
sys.modules[L.guard_pin.MODULE_NAME] = _plant
try:
    refuses("P1: the module under the pinned guard's name is not the pinned file (planted by this case as %s)"
            % PLANT, ("P1 (guard)", PLANT), send_argv())
finally:
    if _real_guard_mod is None:
        sys.modules.pop(L.guard_pin.MODULE_NAME, None)
    else:
        sys.modules[L.guard_pin.MODULE_NAME] = _real_guard_mod
refuses("P2: no --approval", "P2 (named)", send_argv(approval=None))
refuses("P2: an uncommitted approval", "P2 (committed)", send_argv(approval=AP_UNCOMMITTED))
refuses("P2: an approval naming another lock", "P2 (lock)", send_argv(approval=AP_OTHER))
refuses("P2: an approval missing one of the two approves", "P2 (approves)", send_argv(approval=AP_ONE))
refuses("P2: words lacking the sha16", "P2 (words)", send_argv(approval=AP_NOWORDS))
refuses("P2: an approval whose self_sha16 does not recompute", "P2 (sha16)", send_argv(approval=AP_BADHASH))
refuses("P3: a wrong --expect-payload-digest", "P3 (payload pin)", send_argv(digest="0" * 16))
refuses("P3: no --expect-payload-digest", "P3 (payload pin)", send_argv(digest=None))
JNAME = L.tier_journal_name(PID)
REPLIES.mkdir(parents=True, exist_ok=True)
(REPLIES / JNAME).write_text('{"record": {"uncommitted": true}}\n', encoding="utf-8")
before = listing(REPLIES)
refuses("P4: a journal holding uncommitted answers", "P4 (segment rule)", send_argv())
check("d: P4 left the journal untouched", listing(REPLIES) == before)
(REPLIES / JNAME).unlink()
REPLIES.rmdir()
del os.environ[ENV]
refuses("P5: the key variable unset", "P5 (key variable)", send_argv())
os.environ[ENV] = str(KEYF)
refuses("--expect-checks missing", "needs --expect-checks", send_argv(checks=None))
refuses("--expect-checks wrong", "the pin says", send_argv(checks=SENDC + 1))

# the route is reached LAST: after every precondition and the pin, and nothing is sent after it
G = L.guard_pin.load_pinned_guard()
ORDER = []
_real_route = G.hosted_route
prev_resolver = G.set_resolver(lambda host: ["93.184.216.34"])


class Sentinel(Exception):
    pass


def spy_route(*a, **k):
    ORDER.append(("route", L.CHECKS))
    r = _real_route(*a, **k)
    ORDER.append(("route_granted", r.host))
    return r


def spy_send_all(*a, **k):
    ORDER.append(("send_all", L.CHECKS))
    raise Sentinel("stop before any call")


G.hosted_route, _real_send = spy_route, L.send_all
L.send_all = spy_send_all
before_calls = SOCK_CALLS[0]
rc, out = run_main(send_argv())
G.hosted_route, L.send_all = _real_route, _real_send
G.set_resolver(prev_resolver)
kinds = [k for k, _ in ORDER]
check("d: the route is reached LAST: after P1..P5 and the pin, granted, then the sender stops before any call",
      kinds == ["route", "route_granted", "send_all"] and ORDER[0][1] >= SENDC
      and isinstance(rc, str) and rc.startswith("Sentinel"), repr((ORDER, rc))[:240])
check("d: and no socket call was made, no stub reached, nothing was written to the outputs dir",
      SOCK_CALLS[0] == before_calls and not ATTEMPTS and not STUB_REACHED
      and not [n for n in (listing(REPLIES) or []) if n.startswith("TIERRUN_")],
      repr((SOCK_CALLS[0] - before_calls, STUB_REACHED, listing(REPLIES))))
shutil.rmtree(REPLIES, ignore_errors=True)

# ============================================================ e. a stub run end to end
SDIR = Path(L.WS.LANE_B) / "pipeline" / "reextract" / ("_tiersend_e_%d" % os.getpid())
STUB_DIRS.append(SDIR)


def stub_argv(extra=()):
    return ["--stub-run", "--lock", str(LOCK), "--arms", ARMS_TEXT, "--out-dir", str(SDIR)] + list(extra)


rc, out = run_main(stub_argv(["--keep"]))
recs = sorted(SDIR.glob("TIERRUN_keyless39_*.json")) if SDIR.exists() else []
jrn = sorted(SDIR.glob("JOURNAL_tier39_*.jsonl")) if SDIR.exists() else []
rec = json.loads(recs[0].read_text(encoding="utf-8")) if recs else {}
lines = [ln for ln in jrn[0].read_text(encoding="utf-8").splitlines() if ln.strip()] if jrn else []
back = dict((k, v) for k, v in rec.items() if k != "self_sha16")
check("e: one process, three segments: rc 0, one record, one journal of 117 lines",
      rc == 0 and len(recs) == 1 and len(jrn) == 1 and len(lines) == 117, repr((rc, len(recs), len(lines))))
check("e: the record re-hashes, is named by its sha16, scoreable false, mode stub",
      bool(rec) and L.sha16(back) == rec["self_sha16"] and rec["self_sha16"] in recs[0].name
      and rec["scoreable"] is False and rec["mode"] == "stub" and rec["kind"] == "localizer_tier_run")
check("e: sender sha16 start == end (file and import closure), and the closure is non-empty",
      bool(rec) and rec["sender"]["start"] == rec["sender"]["end"] and rec["sender"]["start"]["closure_sha16"]
      and rec["sender"]["start"]["file_sha16"])
check("e: the record names no key file, carries what_this_does_NOT_do, and answers 39 per arm",
      bool(rec) and "key_file" not in json.dumps(rec) and rec["what_this_does_NOT_do"]
      and rec["answered_per_arm"] == dict((x, 39) for x in ARMS))
shutil.rmtree(SDIR, ignore_errors=True)

# --stub-segments: stop at each boundary like a send, resume with --resume
rcs = []
for i, extra in enumerate((["--stub-segments", "--keep"], ["--stub-segments", "--keep", "--resume"],
                           ["--stub-segments", "--keep", "--resume"])):
    rc, out = run_main(stub_argv(extra))
    rcs.append(rc)
    if i < 2:
        check("e: segment %d stops with the commit message and exit 4" % (i + 1),
              rc == 4 and ("SEGMENT %d of 3 complete (%s): commit " % (i + 1, ARMS[i])) in out
              and "then rerun with the same pins plus --resume" in out, repr((rc, out[-200:])))
recs = sorted(SDIR.glob("TIERRUN_keyless39_*.json"))
jrn = sorted(SDIR.glob("JOURNAL_tier39_*.jsonl"))
nl = len([ln for ln in jrn[0].read_text(encoding="utf-8").splitlines() if ln.strip()]) if jrn else 0
check("e: --stub-segments drove 4, 4, 0 and ended with the same 117 lines and one record",
      rcs == [4, 4, 0] and len(recs) == 1 and nl == 117, repr((rcs, len(recs), nl)))
shutil.rmtree(SDIR, ignore_errors=True)

# the sender changes while the run is in flight: the closure at the end differs from the start
_fake = types.ModuleType("tiersend_fake_late_import")
_fake.__file__ = str(Path(L.__file__).resolve().parent / "test_localizer45_tierlock.py")
_real_send2 = L.send_all


def late_import_send_all(*a, **k):
    sys.modules["tiersend_fake_late_import"] = _fake
    return _real_send2(*a, **k)


L.send_all = late_import_send_all
rc, out = run_main(stub_argv(["--keep"]))
L.send_all = _real_send2
sys.modules.pop("tiersend_fake_late_import", None)
check("e: a sender that changed in flight is refused (sender sha16 start == end)",
      isinstance(rc, str) and "the sender changed while the run was in flight" in rc, repr(rc)[:200])
shutil.rmtree(SDIR, ignore_errors=True)

# ============================================================ close
check("the connection stub: nothing but its own control ever reached it", not STUB_REACHED, repr(STUB_REACHED))
check("the socket block: no destination but loopback was ever attempted", not ATTEMPTS, repr(ATTEMPTS))
check("sys.stdout and sys.argv are restored, route tables untouched",
      sys.stdout is ORIG_STDOUT and sys.argv == ORIG_ARGV and L.MESSAGES_ARMS == ORIG_MSGS)
for d in STUB_DIRS:
    shutil.rmtree(d, ignore_errors=True)
L._prm.REPO, L.WS.ALLOWED = REAL_REPO, REAL_ALLOWED
httpx.HTTPTransport.handle_request, httpx.AsyncHTTPTransport.handle_async_request = _o_handle, _o_ahandle
if ORIG_ENV is None:
    os.environ.pop(ENV, None)
else:
    os.environ[ENV] = ORIG_ENV
print("")
if N != EXPECTED:
    print("CHECK COUNT %d != %d" % (N, EXPECTED))
    sys.exit(1)
if FAILS:
    print("FAIL: %d of %d" % (len(FAILS), N))
    sys.exit(1)
print("%d checks, all ok" % N)
