# -*- coding: utf-8 -*-
u"""Offline checks for pad_reads_c.py.  No socket, no address: run() is driven with a fake endpoint
object, and the one real Endpoint built here comes from the pinned guard and is never asked to send.

    cd pipeline/reextract && unshare -rn env LANEB_GUARD_CHECKOUT=... ../../.venv/bin/python -B -X utf8 test_pad_reads_c.py

The check COUNT is asserted at the end: a raise part way through is an abort, never a pass.
"""
import base64
import fcntl
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pad_reads_c as R  # noqa: E402
import localizer45_run as L  # noqa: E402

EXPECTED = 52
N, FAILS = 0, []
ORIG_LOCKFILE, ORIG_ENV = R.SERVER_C_LOCKFILE, os.environ.get("GYA_DATA_ROOT")
ORIG_STDOUT = sys.stdout


def check(name, ok, detail=""):
    global N
    N += 1
    print("%s  %s%s" % ("ok  " if ok else "FAIL", name, "" if ok else "  -- " + str(detail)[:300]))
    if not ok:
        FAILS.append(name)


TMP = Path(tempfile.mkdtemp(prefix="padreads_test_"))
DATA = TMP / "data"
DV = TMP / "dv"
os.environ["GYA_DATA_ROOT"] = str(DATA)
(DATA / "crops").mkdir(parents=True)
DV.mkdir()
GIT = ["git", "-C", str(DV), "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
subprocess.run(GIT + ["init", "-q"], check=True)

VERSION, DIGEST = "9.9.9", "abcdef0123456789"
MODEL = "test-model:1b"


def crop(shift, size=(60, 40), at_edge=False):
    a = np.full((size[1], size[0]), 255, np.uint8)
    x0 = 20 + shift
    a[15:25, x0:x0 + 12] = 0
    if at_edge:
        a[15:25, 0:4] = 0
        a[15:25, 4:x0] = 0  # own ink running out to the crop's edge
    b = io.BytesIO()
    Image.fromarray(a, "L").save(b, format="PNG")
    return b.getvalue(), [size[0], size[1]], [x0 - 4, 11, x0 + 16, 29]


def make_lock(spans=("s1", "s2", "s3"), mutate=None):
    items = []
    for k, sid in enumerate(spans):
        for pad in (12, 24):
            b, wh, box = crop((k % 8) + (0 if pad == 12 else 1))
            name = "%s_p%d.png" % (sid, pad)
            (DATA / "crops" / name).write_bytes(b)
            for rep in (1, 2):
                items.append({"key": "%s|p%d|r%d" % (sid, pad, rep), "span_id": sid, "pad": pad, "replicate": rep,
                              "file": "@data/crops/" + name, "sha256_bytes": hashlib.sha256(b).hexdigest(),
                              "wh": wh, "box": box})
    b, wh, box = crop(5)
    (DATA / "crops" / "canary.png").write_bytes(b)
    items.append({"key": "canary|p12|r0", "span_id": "canary", "pad": 12, "replicate": 0, "file": "@data/crops/canary.png",
                  "sha256_bytes": hashlib.sha256(b).hexdigest(), "wh": wh, "box": box})
    lock = {"kind": "run_lock", "record": "PADREADS_C", "items": items, "image_canary": {"key": "canary|p12|r0"},
            "order_salt": "test-salt", "outputs": {"run_dir": "@data/runs"},
            "endpoint": {"id": "C", "url": "fake://C"},
            "server": {"version": VERSION, "model_digest_prefix": DIGEST[:12]},
            "read": {"model": MODEL, "prompt_sha16": hashlib.sha256(L.PROMPT.encode("utf-8")).hexdigest()[:16],
                     "keep_alive": "30m", "options": {"temperature": 0, "num_predict": 1150}}}
    lock["code"] = {"runner_sha256": hashlib.sha256((HERE / "pad_reads_c.py").read_bytes()).hexdigest(),
                    "edge_gate_sha256": hashlib.sha256((HERE / "edge_gate.py").read_bytes()).hexdigest()}
    if mutate:
        mutate(lock)
    lock["self_sha16"] = R.s16(lock)
    p = DV / "LOCK.json"
    p.write_text(json.dumps(lock, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    subprocess.run(GIT + ["add", "LOCK.json"], check=True)
    subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "lock"], check=True)
    return p


class Fake(object):
    """Stands in for Endpoint.  `faults` maps an event to a reply override."""
    stub = True
    base = "fake://C"
    pin = {"fake": True}

    def __init__(self, faults=None):
        self.faults = faults or {}
        self.calls, self.bodies, self.sent_sha = [], [], []
        self.n_image = 0

    def get(self, path):
        self.calls.append(("GET", path))
        n_ver = sum(1 for c in self.calls if c == ("GET", "/api/version"))
        if path == "/api/version":
            v = self.faults.get("version_at_%d" % n_ver, VERSION)
            return {"version": v}
        if path == "/api/tags":
            n_tag = sum(1 for c in self.calls if c == ("GET", "/api/tags"))
            return {"models": [{"name": MODEL, "digest": self.faults.get("digest_at_%d" % n_tag, DIGEST)}]}
        if path == "/api/ps":
            return {"models": []}
        raise AssertionError(path)

    def chat(self, body, timeout=600):
        self.calls.append(("CHAT", len(body.get("messages") or [])))
        self.bodies.append(body)
        if not body.get("messages"):
            return {"done": True, "done_reason": "unload"}
        m = body["messages"][0]
        if m["content"] == R.TEXT_CANARY_PROMPT:
            return {"done": True, "done_reason": "stop", "message": {"content": self.faults.get("text_canary", R.TEXT_CANARY_EXPECT)}}
        self.n_image += 1
        raw = base64.b64decode(m["images"][0])
        self.sent_sha.append(hashlib.sha256(raw).hexdigest())
        rep = {"done": True, "done_reason": "stop", "eval_count": 9, "eval_duration": 1,
               "message": {"content": '{"hebrew_present": "yes", "consonants": "%s", "reason": "r"}' % hashlib.sha256(raw).hexdigest()[:6]}}
        over = self.faults.get("image_%d" % self.n_image)
        if over:
            rep = dict(rep, **over)
        return rep


def journal(out):
    js = sorted(out.glob("JOURNAL_*.jsonl"))
    return [json.loads(x) for x in js[0].read_text(encoding="utf-8").splitlines()] if js else None


def record(out):
    rs = sorted(out.glob("RUN_*.json"))
    return json.loads(rs[0].read_text(encoding="utf-8")) if rs else None


RUNS = [0]


def go(lockp, fake):
    RUNS[0] += 1
    out = TMP / ("out%d" % RUNS[0])
    lock = R.load_lock(str(lockp))
    sys.stdout = io.StringIO()
    try:
        rc = R.run(lock, fake, out, "t%d" % RUNS[0])
    finally:
        sys.stdout = ORIG_STDOUT
    return rc, journal(out), record(out), out


def refused(fn):
    try:
        sys.stdout = io.StringIO()
        fn()
    except SystemExit as e:
        return e.code
    finally:
        sys.stdout = ORIG_STDOUT
    return None


lockp = make_lock()
NITEMS = 12  # 3 spans x 2 pads x 2 replicates

# ------------------------------------------------------------ a clean run
f = Fake()
rc, J, rec, out = go(lockp, f)
reads = [e for e in J if e["event"] == "read"]
check("clean: exit 0 and the record says clean", rc == 0 and rec["result"] == "clean", (rc, rec and rec["result"]))
check("clean: every item read once, 12 reads", len(reads) == NITEMS and len(set(e["key"] for e in reads)) == NITEMS, len(reads))
r1 = [e["key"].rsplit("|", 1)[0] for e in reads if e["replicate"] == 1]
r2 = [e["key"].rsplit("|", 1)[0] for e in reads if e["replicate"] == 2]
check("clean: the two replicates cover the same span x pad pairs", sorted(r1) == sorted(r2) and len(r1) == 6)
check("clean: the two replicates are read in different orders", r1 != r2, (r1, r2))
check("clean: the first server contact is /api/version (state before any read)", f.calls[0] == ("GET", "/api/version"))
check("clean: the first chat is an unload (no messages, keep_alive 0)",
      f.bodies[0].get("messages") == [] and f.bodies[0].get("keep_alive") == 0, f.bodies[0])
check("clean: the second chat is the text canary", f.bodies[1]["messages"][0]["content"] == R.TEXT_CANARY_PROMPT)
check("clean: the last chat is an unload", f.bodies[-1].get("messages") == [] and f.bodies[-1].get("keep_alive") == 0)
reqs = [b for b in f.bodies if b.get("messages")]
check("clean: every read is think false, stream false, temperature 0, num_predict 1150, no num_ctx",
      all(b["think"] is False and b["stream"] is False and b["options"].get("temperature") == 0
          and b["options"].get("num_predict") == 1150 and "num_ctx" not in b["options"] for b in reqs))
check("clean: every request but the unloads carries the lock's keep_alive",
      all(b.get("keep_alive") == "30m" for b in reqs), [b.get("keep_alive") for b in reqs][:3])
check("clean: every read uses the lock's prompt, byte for byte",
      all(b["messages"][0]["content"] == L.PROMPT for b in reqs if b["messages"][0].get("images")))
check("clean: the sha the journal records is the sha of the bytes actually sent",
      [e["sha256_sent"] for e in reads] == f.sent_sha[1:-1], (len(reads), len(f.sent_sha)))
ic = [e for e in J if e["event"] == "image_canary"]
check("clean: image canary read first and last, same content", [e["when"] for e in ic] == ["first", "last"]
      and ic[0]["content"] == ic[1]["content"])
tc = [e["when"] for e in J if e["event"] == "text_canary"]
check("clean: text canaries at open and close (12 reads < 20)", tc == ["open", "close"], tc)
check("clean: record carries start and end state, both unloads, the journal's sha256",
      rec["start_state"]["version"] == VERSION and rec["end_state"]["version"] == VERSION
      and rec["unloaded_before_run"] and rec["unloaded_after_run"]
      and rec["journal_sha256"] == hashlib.sha256((out / rec["journal"]).read_bytes()).hexdigest())
check("clean: record's self_sha16 is its own hash",
      rec["self_sha16"] == R.s16(dict((k, v) for k, v in rec.items() if k != "self_sha16")))

# ------------------------------------------------------------ run-level faults
for name, faults in (("done false on an item", {"image_3": {"done": False}}),
                     ("empty reply on an item", {"image_3": {"message": {"content": "  "}}}),
                     ("an item echoes the prompt", {"image_3": {"message": {"content": L.PROMPT}}}),
                     ("done_reason other than stop/length", {"image_3": {"done_reason": "load"}}),
                     ("the image canary's last read differs", {"image_%d" % (NITEMS + 2): {"message": {"content": "{}"}}}),
                     ("the image canary hits the token cap", {"image_1": {"done_reason": "length"}}),
                     ("the text canary comes back wrong", {"text_canary": "CANARY"})):
    f = Fake(faults)
    rc, J, rec, out = go(lockp, f)
    check("fault (%s): exit 4, 'run fault', unloaded after" % name,
          rc == R.EXIT_FAULT and rec["result"].startswith("run fault") and rec["unloaded_after_run"], (rc, rec and rec["result"]))

# an item at the token cap is an item outcome, not a run fault
f = Fake({"image_4": {"done_reason": "length"}})
rc, J, rec, out = go(lockp, f)
check("an item at the token cap is recorded (done_reason length) and the run stays clean",
      rc == 0 and sum(1 for e in J if e["event"] == "read" and e["done_reason"] == "length") == 1, (rc, rec["result"]))

# ------------------------------------------------------------ holds
f = Fake({"version_at_1": "0.0.1"})
rc, J, rec, out = go(lockp, f)
check("hold at start (version): exit 5, no chat at all, not unloaded",
      rc == R.EXIT_HOLD and not any(c[0] == "CHAT" for c in f.calls) and rec["unloaded_after_run"] is False
      and rec["n_read"] == 0, (rc, f.calls))
f = Fake({"digest_at_1": "ffff"})
rc, J, rec, out = go(lockp, f)
check("hold at start (digest): exit 5, no chat", rc == R.EXIT_HOLD and not any(c[0] == "CHAT" for c in f.calls))
f = Fake({"digest_at_2": "ffff"})
rc, J, rec, out = go(lockp, f)
check("hold at end (digest changed in flight): exit 5 after all reads, unloaded",
      rc == R.EXIT_HOLD and rec["n_read"] == NITEMS and rec["unloaded_after_run"], (rc, rec["result"]))

# a text canary every 20 reads: 30 spans -> 120 reads -> canaries after 20, 40, ... 120
big = make_lock(spans=tuple("b%02d" % i for i in range(30)))
f = Fake()
rc, J, rec, out = go(big, f)
tc = [e["when"] for e in J if e["event"] == "text_canary"]
check("120 reads: text canaries at open, after every 20, and close",
      rc == 0 and tc == ["open"] + ["after %d" % n for n in range(20, 121, 20)] + ["close"], tc)
lockp = make_lock()  # back to the 3-span lock, re-committed

# ------------------------------------------------------------ refusals before anything is sent
check("a lock whose self_sha16 is wrong is refused", isinstance(refused(lambda: R.load_lock(str(make_lock(
    mutate=lambda l: l.update(self_sha16="0" * 16))))), str))
lockp = make_lock()
lk = json.loads(lockp.read_text(encoding="utf-8"))
lk["order_salt"] = "other-salt"
lk.pop("self_sha16")
lk["self_sha16"] = R.s16(lk)  # a self-consistent lock, never committed
lockp.write_text(json.dumps(lk, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
code = refused(lambda: R.load_lock(str(lockp)))
check("a lock that is not the committed bytes is refused", isinstance(code, str) and "committed" in code, code)
lockp = make_lock()
for key, name in (("runner_sha256", "pad_reads_c.py"), ("edge_gate_sha256", "edge_gate.py")):
    code = refused(lambda: R.load_lock(str(make_lock(mutate=lambda l: l["code"].update({key: "0" * 64})))))
    check("a lock pinning other bytes for %s is refused" % name, isinstance(code, str) and name in code, code)
lockp = make_lock()
code = refused(lambda: R.prompt_bytes(R.load_lock(str(make_lock(mutate=lambda l: l["read"].update(prompt_sha16="0" * 16))))))
check("a prompt sha16 the module's PROMPT does not have is refused", isinstance(code, str) and "PROMPT" in code, code)
lockp = make_lock()
(DATA / "crops" / "s2_p24.png").write_bytes(crop(9)[0])
f = Fake()
code = refused(lambda: go(lockp, f))
check("a crop that is not the bytes the lock names is refused, and nothing reached the server",
      isinstance(code, str) and "not the bytes" in code and f.calls == [], (code, f.calls))
check("... and no journal was opened", not (TMP / ("out%d" % RUNS[0])).exists())
eb, ewh, ebox = crop(0, at_edge=True)


def edge_item(l):
    (DATA / "crops" / "edge.png").write_bytes(eb)
    l["items"][0].update(file="@data/crops/edge.png", sha256_bytes=hashlib.sha256(eb).hexdigest(), wh=ewh, box=ebox)


code = refused(lambda: R.prepare(R.load_lock(str(make_lock(mutate=edge_item)))))
check("a crop with its own ink at the edge is refused by the edge gate", isinstance(code, str) and "edge gate" in code, code)
lockp = make_lock()

# ------------------------------------------------------------ the server C lock
lf = TMP / "server-c.lock"
lf.write_text("")
check("not held: refused with exit 3", refused(lambda: R.assert_under_lock(str(lf))) == R.EXIT_NOT_LOCKED)
check("missing lock file: refused with exit 3", refused(lambda: R.assert_under_lock(str(TMP / "nope.lock"))) == R.EXIT_NOT_LOCKED)
fd = os.open(str(lf), os.O_RDONLY)
fcntl.flock(fd, fcntl.LOCK_EX)
check("held by the caller: accepted", refused(lambda: R.assert_under_lock(str(lf))) is None)
fcntl.flock(fd, fcntl.LOCK_UN)
os.close(fd)
# Held by ANOTHER process (here a child, so not an ancestor): what another lane's run looks like.
other = subprocess.Popen(["flock", "-n", "-o", str(lf), "sleep", "60"])  # -o: the sleep does not inherit the lock
for _ in range(200):
    if R.lock_holders(str(lf)):
        break
    __import__("time").sleep(0.05)
code = refused(lambda: R.assert_under_lock(str(lf)))
other.kill()
other.wait()
check("held by another process (not this one or an ancestor): refused with exit 3", code == R.EXIT_NOT_LOCKED, code)
# The real wrapper: flock -n <lock> python ... is this process's parent, so it is in the lineage.
w = subprocess.run(["flock", "-n", "-E", "75", str(lf), sys.executable, "-B", "-c",
                    "import sys; sys.path.insert(0, %r); import pad_reads_c as R; R.assert_under_lock(%r); print('ACCEPTED')"
                    % (str(HERE), str(lf))], capture_output=True, text=True, timeout=120)
check("under flock -n -E 75 <lock> python ...: accepted", w.returncode == 0 and "ACCEPTED" in w.stdout, (w.returncode, w.stdout[-200:], w.stderr[-200:]))
check("the lock file is never deleted", lf.exists())
R.SERVER_C_LOCKFILE = str(lf)
code = refused(lambda: sys.exit(R.main(["--lock", str(lockp), "--send"])))
check("main --send without the server C lock: exit 3, before any endpoint is built", code == R.EXIT_NOT_LOCKED, code)
R.SERVER_C_LOCKFILE = ORIG_LOCKFILE
check("main with neither flag: exit 2", refused(lambda: sys.exit(R.main(["--lock", str(lockp)]))) == R.EXIT_REFUSED)
check("main with both flags: exit 2",
      refused(lambda: sys.exit(R.main(["--lock", str(lockp), "--dry-run", "--send"]))) == R.EXIT_REFUSED)
check("main --dry-run: exit 0", refused(lambda: sys.exit(R.main(["--lock", str(lockp), "--dry-run"]))) == 0)

# ------------------------------------------------------------ the real Endpoint: guard only, never sends
import guard_pin  # noqa: E402
G = guard_pin.load_pinned_guard()
c_url = G.endpoint_for_id("C").rstrip("/")
real = R.load_lock(str(make_lock(mutate=lambda l: l["endpoint"].update(url=c_url))))
ep = R.Endpoint(real)
check("Endpoint: its base is the pinned guard's C, and it records the guard pin",
      ep.base == c_url and isinstance(ep.pin, dict) and ep.pin, (ep.base, ep.pin))
check("Endpoint: a URL on its base passes the guard", ep.url("/api/chat") == c_url + "/api/chat")
bad = sorted(G.REFUSED_DESTINATIONS)[0]
ep.base = "http://%s:11434" % bad
try:
    ep.url("/api/chat")
    ok = False
except Exception as e:  # the guard's own refusal type
    ok = type(e).__name__ != "AssertionError"
check("Endpoint: a refused destination on its base is refused by the guard before any request", ok)
wrong = R.load_lock(str(make_lock(mutate=lambda l: l["endpoint"].update(url=c_url + "0"))))
code = refused(lambda: R.Endpoint(wrong))
check("Endpoint: a lock whose url is not the guard's C is refused", isinstance(code, str) and "different address" in code, code)
check("the runner source holds no address", not __import__("re").search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b",
      (HERE / "pad_reads_c.py").read_text(encoding="utf-8")))

# ------------------------------------------------------------ close
check("globals restored", R.SERVER_C_LOCKFILE == ORIG_LOCKFILE and sys.stdout is ORIG_STDOUT)
shutil.rmtree(TMP, ignore_errors=True)
if ORIG_ENV is None:
    os.environ.pop("GYA_DATA_ROOT", None)
else:
    os.environ["GYA_DATA_ROOT"] = ORIG_ENV
print("")
if N != EXPECTED:
    print("CHECK COUNT %d != %d" % (N, EXPECTED))
    sys.exit(1)
if FAILS:
    print("FAIL: %d of %d" % (len(FAILS), N))
    sys.exit(1)
print("%d checks, all ok" % N)
