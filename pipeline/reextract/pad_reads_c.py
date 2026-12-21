# -*- coding: utf-8 -*-
u"""pad_reads_c.py -- Lane B's pad 12 versus pad 24 reads on server C (Chris, ruling 44ca2379e84f1690:
"Your pad reads take server C fourth").  ALL PAGE NUMBERS ARE FILE PAGES (printed = file - 88).

    python -B -X utf8 pad_reads_c.py --lock <dv lock json> --dry-run
    flock -n -E 75 ~/.test-lock/server-c.lock python -B -X utf8 pad_reads_c.py --lock <dv lock json> --send

WHAT ONE RUN IS.  Every item the lock lists (span x pad x replicate) is read once, on endpoint C, by the
lock's model, through native /api/chat with think false, temperature 0, stream false, and the localizer
prompt byte-identical to lock 07f354144286024d (its sha16 is re-derived from localizer45_run.PROMPT here).
Two replicates in two different orders: the comparison (pad 24 against pad 12) is replicated, not one arm.

WHERE IT SENDS.  Only to the address the PINNED guard resolves for "C" (guard_pin.load_pinned_guard), and
every URL is passed through the guard's assert_endpoint_allowed before the request.  It accepts no
address at all.  The offline test drives run() with a fake endpoint object; nothing here opens a socket
except Endpoint, and Endpoint takes only the lock.

RUN-LEVEL FAULTS, NEVER ITEM ERRORS.  A reply that is done:false, not stopped, empty, or an echo of the
prompt; a done_reason other than stop on a canary (an item that stops at the token cap is recorded and
scored as an abstention, since at temperature 0 a rerun repeats it); a text canary that does not come back exact; a server version or model digest that differs from
the lock at start or at end; the image canary's last read differing from its first: each makes the RUN
invalid.  The run stops, writes its fault record, and exits 4 (or 5 for a version/digest hold before any
read).  A faulted run is rerun from the top under a new run id; nothing from it is scored.

WHAT IT DOES NOT DO.  It scores nothing (scoring is offline, afterwards).  It takes no lock itself: it
refuses unless the server C lock file is already held by its caller (flock), and it never deletes it.
"""
import argparse
import base64
import fcntl
import hashlib
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edge_gate as EG  # noqa: E402

EXIT_OK, EXIT_REFUSED, EXIT_NOT_LOCKED, EXIT_FAULT, EXIT_HOLD = 0, 2, 3, 4, 5
TEXT_CANARY_PROMPT = "Reply with exactly this and nothing else: CANARY-PAD-7Q"
TEXT_CANARY_EXPECT = "CANARY-PAD-7Q"
CANARY_EVERY = 20
SERVER_C_LOCKFILE = os.path.expanduser("~/.test-lock/server-c.lock")


class RunFault(Exception):
    pass


class Hold(Exception):
    pass


def canon(o):
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def s16(o):
    return hashlib.sha256(canon(o).encode("utf-8")).hexdigest()[:16]


def data_path(p):
    assert p.startswith("@data/"), p
    return Path(os.environ["GYA_DATA_ROOT"]) / p[len("@data/"):]


def load_lock(path):
    """The lock must be its own self-hash and the bytes committed at the dv HEAD it lives in."""
    p = Path(path).resolve()
    raw = p.read_bytes()
    lock = json.loads(raw.decode("utf-8"))
    body = dict((k, v) for k, v in lock.items() if k != "self_sha16")
    if s16(body) != lock.get("self_sha16"):
        raise SystemExit("REFUSED: the lock's self_sha16 does not match its content")
    top = subprocess.run(["git", "-C", str(p.parent), "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    rel = os.path.relpath(str(p), top)
    blob = subprocess.run(["git", "-C", top, "show", "HEAD:" + rel], capture_output=True).stdout
    if blob != raw:
        raise SystemExit("REFUSED: the lock is not the bytes committed at HEAD of %s" % top)
    if lock.get("kind") != "run_lock" or lock.get("record") != "PADREADS_C":
        raise SystemExit("REFUSED: not a PADREADS_C run lock")
    here = Path(__file__).resolve().parent
    for key, name in (("runner_sha256", "pad_reads_c.py"), ("edge_gate_sha256", "edge_gate.py")):
        if hashlib.sha256((here / name).read_bytes()).hexdigest() != lock["code"][key]:
            raise SystemExit("REFUSED: %s is not the bytes the lock pins (hold and report)" % name)
    return lock


def prompt_bytes(lock):
    import localizer45_run as L  # the prompt is taken from its module, never transcribed
    pb = L.PROMPT.encode("utf-8")
    if hashlib.sha256(pb).hexdigest()[:16] != lock["read"]["prompt_sha16"]:
        raise SystemExit("REFUSED: localizer45_run.PROMPT is not the prompt the lock names")
    return L.PROMPT


def prepare(lock):
    """Every picture is checked against the lock and guarded before anything is sent."""
    items = []
    for it in lock["items"]:
        b = data_path(it["file"]).read_bytes()
        if hashlib.sha256(b).hexdigest() != it["sha256_bytes"]:
            raise SystemExit("REFUSED: %s is not the bytes the lock names" % it["key"])
        arr = np.asarray(Image.open(io.BytesIO(b)).convert("L"))
        if [int(arr.shape[1]), int(arr.shape[0])] != it["wh"]:
            raise SystemExit("REFUSED: %s has the wrong size" % it["key"])
        if EG.gate(arr, tuple(it["box"]))["verdict"] != EG.PASS:
            raise SystemExit("REFUSED: %s does not pass the edge gate" % it["key"])
        items.append(dict(it, b64=base64.b64encode(b).decode("ascii")))
    return items


def order(items, salt, rep):
    rows = [x for x in items if x["replicate"] == rep]
    return sorted(rows, key=lambda x: hashlib.sha256(("order|%s|%d|%s" % (salt, rep, x["key"])).encode()).hexdigest())


class Endpoint(object):
    """The one place a request is made: the pinned guard's address for the lock's endpoint ID."""

    stub = False

    def __init__(self, lock):
        import guard_pin
        import httpx
        self.httpx = httpx
        self.guard = guard_pin.load_pinned_guard()
        self.base = self.guard.endpoint_for_id(lock["endpoint"]["id"]).rstrip("/")
        if self.base != lock["endpoint"]["url"]:
            raise SystemExit("REFUSED: the guard resolves %s to a different address than the lock" % lock["endpoint"]["id"])
        self.pin = guard_pin.pin_record()

    def url(self, path):
        u = self.base + path
        self.guard.assert_endpoint_allowed(u)
        return u

    def get(self, path):
        r = self.httpx.get(self.url(path), timeout=120)
        r.raise_for_status()
        return r.json()

    def chat(self, body, timeout=600):
        r = self.httpx.post(self.url("/api/chat"), json=body, timeout=timeout)
        r.raise_for_status()
        return r.json()


def server_state(ep, model):
    v = ep.get("/api/version").get("version")
    tags = ep.get("/api/tags").get("models", [])
    dig = [m.get("digest", "") for m in tags if m.get("name") == model or m.get("model") == model]
    ps = [{"name": m.get("name"), "size_vram": m.get("size_vram")} for m in ep.get("/api/ps").get("models", [])]
    return {"version": v, "model_digest": dig[0] if len(dig) == 1 else None, "residents": ps}


def check_state(st, lock, when):
    want = lock["server"]
    if st["version"] != want["version"] or not (st["model_digest"] or "").startswith(want["model_digest_prefix"]):
        raise Hold("%s: server version %r / digest %r differ from the lock's %r / %r"
                   % (when, st["version"], (st["model_digest"] or "")[:12], want["version"], want["model_digest_prefix"]))


def chat_body(lock, content, images=None):
    msg = {"role": "user", "content": content}
    if images:
        msg["images"] = images
    return {"model": lock["read"]["model"], "messages": [msg], "think": False, "stream": False,
            "keep_alive": lock["read"]["keep_alive"],
            "options": dict(lock["read"]["options"])}


def unload(ep, lock):
    """keep_alive 0 with no messages: the one reset known to work (gpu-servers.md)."""
    return ep.chat({"model": lock["read"]["model"], "messages": [], "keep_alive": 0, "stream": False})


def check_reply(d, prompt, what):
    msg = d.get("message") or {}
    c = (msg.get("content") or "")
    if d.get("done") is not True or d.get("done_reason") not in ("stop", "length"):
        raise RunFault("%s: done=%r done_reason=%r" % (what, d.get("done"), d.get("done_reason")))
    if not c.strip():
        raise RunFault("%s: empty reply" % what)
    if d.get("done_reason") == "length" and not what.startswith("item "):
        raise RunFault("%s: hit the token cap" % what)
    first = prompt.strip().splitlines()[0]
    if first and first in c:
        raise RunFault("%s: the reply echoes the prompt" % what)
    return c


def text_canary(ep, lock, journal, when):
    d = ep.chat(chat_body(lock, TEXT_CANARY_PROMPT))
    c = check_reply(d, TEXT_CANARY_PROMPT, "text canary " + when)
    ok = c.strip() == TEXT_CANARY_EXPECT
    journal.write({"event": "text_canary", "when": when, "ok": ok, "content": c[:80]})
    if not ok:
        raise RunFault("text canary %s: %r" % (when, c[:80]))


class Journal(object):
    def __init__(self, path):
        self.path = path
        self.fh = open(path, "x", encoding="utf-8", newline="\n")

    def write(self, obj):
        obj = dict(obj, t=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        self.fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")
        self.fh.flush()
        os.fsync(self.fh.fileno())

    def close(self):
        self.fh.close()


def lock_holders(lockfile):
    """PIDs holding a flock on this file, from /proc/locks (waiters, the '->' lines, are not holders)."""
    st = os.stat(lockfile)
    want = (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
    pids = []
    with open("/proc/locks", encoding="ascii") as fh:
        for line in fh:
            f = line.split()
            if len(f) < 6 or f[1] != "FLOCK":
                continue
            maj, mn, ino = f[5].split(":")
            if (int(maj, 16), int(mn, 16), int(ino)) == want:
                pids.append(int(f[4]))
    return pids


def lineage():
    """This process and its ancestors, by /proc/<pid>/stat."""
    out, p = [], os.getpid()
    while p > 1 and p not in out:
        out.append(p)
        with open("/proc/%d/stat" % p, encoding="ascii", errors="replace") as fh:
            p = int(fh.read().rsplit(")", 1)[1].split()[1])
    return out


def assert_under_lock(lockfile):
    """The server C lock is held by THIS process or an ancestor (flock -n -E 75 <lock> python ...).

    "Someone holds it" is not enough: while another lane's run holds it, this process cannot take it
    either, and a probe that only tries to take it would read their lock as ours (found 2026-12-21, an
    unlocked --send under unshare -rn went past this check while Lane A1 held the lock)."""
    if not os.path.exists(lockfile):
        print("REFUSED: no server C lock file at %s" % lockfile)
        raise SystemExit(EXIT_NOT_LOCKED)
    holders = lock_holders(lockfile)
    mine = sorted(set(holders) & set(lineage()))
    if not mine:
        print("REFUSED: the server C lock is %s; run under flock -n -E 75 %s"
              % ("held by another process (pid %s)" % holders if holders else "not held", lockfile))
        raise SystemExit(EXIT_NOT_LOCKED)
    fd = os.open(lockfile, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return mine
    else:  # /proc/locks named a holder that does not exclude us: do not trust either reading
        fcntl.flock(fd, fcntl.LOCK_UN)
        print("REFUSED: /proc/locks and flock disagree about %s" % lockfile)
        raise SystemExit(EXIT_NOT_LOCKED)
    finally:
        os.close(fd)


def run(lock, ep, out_dir, run_id):
    prompt = prompt_bytes(lock)
    items = prepare(lock)
    out_dir.mkdir(parents=True, exist_ok=True)
    j = Journal(out_dir / ("JOURNAL_%s.jsonl" % run_id))
    rec = {"kind": "run_record", "record": "PADREADS_C_RUN", "lane": "Lane B", "run_id": run_id,
           "lock_sha16": lock["self_sha16"], "mode": "test" if ep.stub else "send", "endpoint": ep.base,
           "endpoint_id": lock["endpoint"]["id"], "guard": ep.pin,
           "page_convention": "FILE pages (printed = file - 88).", "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    code, n_read = EXIT_OK, 0
    try:
        st0 = server_state(ep, lock["read"]["model"])
        rec["start_state"] = st0
        j.write({"event": "start_state", "state": st0})
        check_state(st0, lock, "start")
        unload(ep, lock)
        rec["unloaded_before_run"] = True
        j.write({"event": "unload", "keep_alive": 0, "when": "before"})
        text_canary(ep, lock, j, "open")
        can = [x for x in items if x["key"] == lock["image_canary"]["key"]]
        if len(can) != 1 or can[0]["replicate"] != 0:
            raise RunFault("the image canary is not exactly one replicate-0 item")
        d = ep.chat(chat_body(lock, prompt, [can[0]["b64"]]))
        canary_first = check_reply(d, prompt, "image canary first")
        j.write({"event": "image_canary", "when": "first", "key": can[0]["key"], "content": canary_first,
                 "sha256_sent": can[0]["sha256_bytes"], "wh": can[0]["wh"], "done_reason": d.get("done_reason")})
        for rep in (1, 2):
            for it in order(items, lock["order_salt"], rep):
                d = ep.chat(chat_body(lock, prompt, [it["b64"]]))
                c = check_reply(d, prompt, "item " + it["key"])
                n_read += 1
                j.write({"event": "read", "key": it["key"], "span_id": it["span_id"], "pad": it["pad"],
                         "replicate": rep, "sha256_sent": it["sha256_bytes"], "wh": it["wh"], "content": c,
                         "done": d.get("done"), "done_reason": d.get("done_reason"),
                         "eval_count": d.get("eval_count"), "eval_duration": d.get("eval_duration"),
                         "prompt_eval_count": d.get("prompt_eval_count"), "total_duration": d.get("total_duration")})
                if n_read % CANARY_EVERY == 0:
                    text_canary(ep, lock, j, "after %d" % n_read)
        d = ep.chat(chat_body(lock, prompt, [can[0]["b64"]]))
        canary_last = check_reply(d, prompt, "image canary last")
        j.write({"event": "image_canary", "when": "last", "key": can[0]["key"], "content": canary_last})
        if canary_last != canary_first:
            raise RunFault("image canary: the last read differs from the first")
        text_canary(ep, lock, j, "close")
        st1 = server_state(ep, lock["read"]["model"])
        rec["end_state"] = st1
        j.write({"event": "end_state", "state": st1})
        check_state(st1, lock, "end")
        rec["result"] = "clean"
    except Hold as e:
        rec["result"], code = "hold: " + str(e), EXIT_HOLD
    except RunFault as e:
        rec["result"], code = "run fault: " + str(e), EXIT_FAULT
    except Exception as e:  # a transport error is a run fault too: the run is not scored
        rec["result"], code = "run fault: %s: %s" % (type(e).__name__, str(e)[:200]), EXIT_FAULT
    finally:
        rec["unloaded_after_run"] = False
        if rec.get("unloaded_before_run"):  # a hold at start touches the server no further
            try:
                unload(ep, lock)
                rec["unloaded_after_run"] = True
            except Exception:
                pass
        rec["n_read"] = n_read
        rec["n_items"] = sum(1 for x in items if x["replicate"] in (1, 2))
        rec["ended"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        rec["journal"] = j.path.name
        rec["journal_sha256"] = None
        j.close()
        rec["journal_sha256"] = hashlib.sha256(j.path.read_bytes()).hexdigest()
        rec["self_sha16"] = s16(rec)
        with open(out_dir / ("RUN_%s.json" % run_id), "x", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
        print("run %s: %s, %d of %d read" % (run_id, rec["result"], n_read, len(items)))
    return code


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--lock", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--send", action="store_true")
    a = ap.parse_args(argv)
    if a.dry_run == a.send:
        print("REFUSED: exactly one of --dry-run, --send")
        return EXIT_REFUSED
    lock = load_lock(a.lock)
    if a.dry_run:
        prompt_bytes(lock)
        items = prepare(lock)
        dig = hashlib.sha256("".join(x["sha256_bytes"] for x in sorted(items, key=lambda x: x["key"])).encode()).hexdigest()[:16]
        print("dry run: %d items, %d spans, payload digest %s, nothing sent"
              % (len(items), len(set(x["span_id"] for x in items)), dig))
        return EXIT_OK
    assert_under_lock(SERVER_C_LOCKFILE)
    ep = Endpoint(lock)
    run_id = "%s_%s" % (lock["self_sha16"][:8], time.strftime("%Y%m%dT%H%M%S"))
    return run(lock, ep, data_path(lock["outputs"]["run_dir"]), run_id)


if __name__ == "__main__":
    sys.exit(main())
