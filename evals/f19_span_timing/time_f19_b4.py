"""F19 fix: time the narrow-vocabulary step before and after the fix, on endpoint B4, with real embeddings.

Ruling 20261223a (Lane A1, item 3): "draft the fix, prove the search results are unchanged, and measure the
time saved on B4, not on E or F."

What it does, in order:
 1. Refuses unless the run lock is committed (its bytes equal HEAD's blob), --old is backend/query_expansion.py
    at the lock's base commit, --new is that file at HEAD, and a device witness is given that holds the lock's
    strings. The witness is pasted by Chris and only checked for those strings (self-attested).
 2. Gets B4's address through the repository's endpoint guard (by id, never by address). The address is not
    written to the record; the id is. Everything written or printed, including strings the server sends back
    (model names, details), passes through redact(), which replaces the base URL, host:port and the bare host.
 3. Records the server version, the model digest and details, and the loaded models (start).
 4. A canary embed (a fixed text with a nonce) must reach the lock's rate floor, or the run aborts.
 5. Embeds the five thesaurus keys once; both versions use the same key vectors.
 6. For each replicate and question, runs expand_query four times in ABBA order (old, new, new, old; BAAB on
    odd replicates), timing each and keeping every return value. After each replicate, a canary again: it
    must reach the floor and at least the lock's fraction of the first canary's rate.
 7. Server version, digest and loaded models again. A version or digest change voids the run.
 8. Writes every measured term to OUT/run.json, and OUT/summary.json (also printed).

What it measures: B4 serving the embeddings directly. Production goes through the LiteLLM proxy to other
servers, whose parallelism may differ; the saving measured here is what B4's own parallelism gives.

Usage (uv venv only):
  .venv/bin/python -B -I evals/f19_span_timing/time_f19_b4.py \\
      --lock evals/f19_span_timing/RUN_LOCK_F19_B4.json --old OLD.py --new backend/query_expansion.py \\
      --guard /path/to/pipeline/common/endpoint_guard.py --witness "<vulkaninfo line>" --out OUTDIR
Exit: 0 ran; no run degraded; old and new returned the same in every pair.
      1 ran, but some run was degraded or some old/new pair differed: read the record before the times.
      2 refused, aborted or void: nothing is judged.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.parse
import uuid

import httpx


def sha256_file(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def refuse(msg: str) -> None:
    print("REFUSED: " + msg, file=sys.stderr)
    sys.exit(2)


def git(root: str, *args: str) -> str | None:
    r = subprocess.run(["git", *args], capture_output=True, text=True, cwd=root)
    return r.stdout.strip() if r.returncode == 0 else None


def repo_root(path: str) -> str:
    root = git(os.path.dirname(os.path.abspath(path)), "rev-parse", "--show-toplevel")
    if root is None:
        refuse("%s is not inside a git working tree" % path)
    return root


def lock_is_committed(lock_path: str) -> str:
    """Return the lock's blob id; refuse unless the file's bytes are HEAD's blob for that path."""
    root = repo_root(lock_path)
    rel = os.path.relpath(os.path.abspath(lock_path), root)
    head = git(root, "rev-parse", "HEAD:" + rel)
    disk = git(root, "hash-object", "--", rel)
    if head is None or disk is None or head != disk:
        refuse("the run lock is not committed as it stands on disk: commit it first")
    return head


def check_code(root: str, base: str, old_path: str, new_path: str) -> dict:
    """--old must be query_expansion.py at the base commit, --new must be it at HEAD (committed, as on disk)."""
    target = "backend/query_expansion.py"
    base_blob = git(root, "rev-parse", base + ":" + target)
    head_blob = git(root, "rev-parse", "HEAD:" + target)
    old_blob = git(root, "hash-object", "--", os.path.abspath(old_path))
    new_blob = git(root, "hash-object", "--", os.path.abspath(new_path))
    if base_blob is None or old_blob != base_blob:
        refuse("--old is not %s at the lock's base commit %s" % (target, base))
    if head_blob is None or new_blob != head_blob:
        refuse("--new is not %s as committed at HEAD" % target)
    status = git(root, "status", "--porcelain", "--untracked-files=no")
    if status is None:
        # CF-B3: a failed status is not a clean tree.
        refuse("git status failed; the tree's state is unknown")
    if status.strip():
        # CD-4: a run over changed tracked files would not be the committed code (git_head over a dirty tree).
        refuse("tracked files are changed; commit or restore them first (if git diff shows no change, run "
               "git update-index --refresh): %d path(s)" % len(status.splitlines()))
    return {"base_commit": base, "head": git(root, "rev-parse", "HEAD"), "old_blob": old_blob,
            "new_blob": new_blob, "git_dirty": status.splitlines()}


class EmbedFailed(Exception):
    """CD-1, CD-2: an embed call failed. Its text is the error's type name and HTTP status only. httpx puts the full
    URL in str(e), and expand_query prints str(e), so the original text would carry B4's address to stdout."""


_REDACT: list[tuple[str, str]] = []


def redact(text: str) -> str:
    """Replace B4's base URL, host:port and bare host by its id in any text this script writes or prints (CF-B2:
    the records and the printed summary too, since they hold strings the server sends back). A bare port is left:
    it would also hit any count or time equal to it, and it does not name the host."""
    for secret, label in _REDACT:
        if secret:
            text = text.replace(secret, label)
    return text


def safe_error(e: BaseException) -> str:
    name = type(e).__name__
    resp = getattr(e, "response", None)
    if isinstance(e, httpx.HTTPStatusError) and resp is not None:
        return "%s status %d" % (name, resp.status_code)
    return name


class CapReached(Exception):
    """Raised by the embedder past the call cap. expand_query swallows Exceptions as 'degraded', so the
    embedder also sets a flag, and main() aborts on the flag after each expand_query."""


class B4:
    def __init__(self, base: str, lock: dict):
        self.base = base.rstrip("/")
        self.model = lock["model"]
        self.num_ctx = int(lock["num_ctx"])
        self.timeout = float(lock["timeout_s"])
        self.max_calls = int(lock["max_embed_calls"])
        self.calls = 0
        self.capped = False
        self.errors: dict[str, int] = {}
        self.client = httpx.AsyncClient(timeout=self.timeout)

    async def get(self, path: str) -> dict:
        r = await self.client.get(self.base + path)
        r.raise_for_status()
        return r.json()

    async def embed_raw(self, text: str) -> dict:
        self.calls += 1
        if self.calls > self.max_calls:
            self.capped = True
            raise CapReached("over the lock's max_embed_calls (%d)" % self.max_calls)
        try:
            r = await self.client.post(self.base + "/api/embed", json={
                "model": self.model, "input": [text], "options": {"num_ctx": self.num_ctx}})
            r.raise_for_status()
            return r.json()
        except Exception as e:
            # expand_query prints only str(e), which is empty for some transport errors: count the types here.
            name = type(e).__name__
            self.errors[name] = self.errors.get(name, 0) + 1
            raise EmbedFailed(safe_error(e)) from None

    async def embed(self, text: str) -> list[float]:
        d = await self.embed_raw(text)
        return d["embeddings"][0]


async def server_state(b4: B4) -> dict:
    version = (await b4.get("/api/version")).get("version")
    tags = await b4.get("/api/tags")
    digest = details = None
    for m in tags.get("models", []):
        if m.get("name") == b4.model or m.get("model") == b4.model:
            digest, details = m.get("digest"), m.get("details")
    ps = await b4.get("/api/ps")
    loaded = sorted(([m.get("name"), m.get("digest")] for m in ps.get("models", [])), key=str)
    return {"version": version, "digest": digest, "details": details, "loaded": loaded,
            "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def abort(rec: dict, msg: str) -> None:
    msg = redact(msg)
    rec["aborted"] = msg
    print("ABORT: " + msg, file=sys.stderr)
    sys.exit(2)


async def canary(b4: B4, lock: dict, rec: dict, label: str) -> None:
    text = lock["canary_text"] + " nonce " + uuid.uuid4().hex
    d = await b4.embed_raw(text)
    total = d.get("total_duration") or 0
    load = d.get("load_duration") or 0
    n = d.get("prompt_eval_count") or 0
    rate = n / (max(total - load, 1) / 1e9)
    ps = await b4.get("/api/ps")
    out = {"label": label, "prompt_eval_count": n, "total_ns": total, "load_ns": load, "tok_per_s": round(rate, 1),
           "loaded": sorted(([m.get("name"), m.get("digest")] for m in ps.get("models", [])), key=str)}
    rec["canaries"].append(out)
    if rate < float(lock["rate_floor_tok_s"]):
        abort(rec, "canary %s at %.1f tok/s is under the lock's floor %s" % (label, rate, lock["rate_floor_tok_s"]))
    first = rec["canaries"][0]["tok_per_s"]
    frac = float(lock["canary_rate_min_fraction_of_start"])
    if rate < first * frac:
        abort(rec, "canary %s at %.1f tok/s is under %.2f of the first canary (%.1f)" % (label, rate, frac, first))


def comparable(res) -> list:
    expanded, matches, near, degraded = res
    return [expanded, matches, near, bool(degraded)]


def med(v):
    v = sorted(v)
    return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2


def summarize(rec: dict, lock: dict, void: list) -> dict:
    by = {}
    for run in rec["runs"]:
        by.setdefault((run["replicate"], run["question"]), []).append(run)
    same_on = diff_on = aa_old_diff = aa_new_diff = 0
    degraded = {"old": 0, "new": 0}
    per_q = {}
    for (r, qi), runs in sorted(by.items()):
        o = [x for x in runs if x["arm"] == "old"]
        n = [x for x in runs if x["arm"] == "new"]
        aa_old_diff += o[0]["result"] != o[1]["result"]
        aa_new_diff += n[0]["result"] != n[1]["result"]
        for x in o:
            for y in n:
                if x["result"] == y["result"]:
                    same_on += 1
                else:
                    diff_on += 1
        for x in runs:
            degraded[x["arm"]] += bool(x["result"][3])
        p = per_q.setdefault(qi, {"old": [], "new": [], "spans": rec["spans_per_question"][qi], "deg": 0})
        p["deg"] += sum(bool(x["result"][3]) for x in runs)
        p["old"] += [x["seconds"] for x in o]
        p["new"] += [x["seconds"] for x in n]
    table = []
    for qi, p in sorted(per_q.items()):
        mo, mn = med(p["old"]), med(p["new"])
        table.append({"question": qi, "spans": p["spans"], "degraded_runs": p["deg"], "old_median_s": round(mo, 4),
                      "new_median_s": round(mn, 4), "old_over_new": round(mo / mn, 2) if mn > 0 else None,
                      "old_min_max_s": [round(min(p["old"]), 4), round(max(p["old"]), 4)],
                      "new_min_max_s": [round(min(p["new"]), 4), round(max(p["new"]), 4)]})
    all_old = sum(sum(p["old"]) for p in per_q.values())
    all_new = sum(sum(p["new"]) for p in per_q.values())
    out = {
        "void": void, "question_slots": len(by),
        "old_vs_new_same": same_on, "old_vs_new_differ": diff_on,
        "old_vs_old_differ": aa_old_diff, "new_vs_new_differ": aa_new_diff,
        "degraded_runs": degraded,
        "old_seconds_total": round(all_old, 3), "new_seconds_total": round(all_new, 3),
        "per_question": table,
        "embed_calls": rec["total_embed_calls"], "embed_errors": rec["embed_errors"], "canaries": rec["canaries"],
        "start": rec["start"], "end": rec["end"],
        "loaded_changed": rec["start"]["loaded"] != rec["end"]["loaded"],
        "witness_kind": "pasted by Chris for this session; checked only for the lock's strings (self-attested)",
        "scope": "B4 directly, not the LiteLLM proxy or E/F; the saving is what B4's own parallelism gives",
    }
    if degraded["old"] or degraded["new"]:
        # CF-B6: only when it applies.
        out["times_note"] = ("times include the degraded runs; this run exits 1 and its times are not a measured "
                             "saving")
    return out


async def main() -> int:
    ap = argparse.ArgumentParser()
    for a in ("--lock", "--old", "--new", "--guard", "--witness", "--out"):
        ap.add_argument(a, required=True)
    args = ap.parse_args()

    lock_blob = lock_is_committed(args.lock)
    with open(args.lock, encoding="utf-8") as f:
        lock = json.load(f)
    code = check_code(repo_root(args.lock), lock["base_commit"], args.old, args.new)
    w = args.witness.strip()
    for need in lock["witness_must_contain"]:
        if need not in w:
            refuse("the device witness does not show %r; paste the vulkaninfo line for this session" % need)

    guard = load_module(args.guard, "endpoint_guard_for_f19")
    base = guard.endpoint_for_id(lock["endpoint_id"])
    label = "<%s>" % lock["endpoint_id"]
    host = base.split("://", 1)[-1].rstrip("/")
    hostname = urllib.parse.urlsplit(base).hostname or ""
    if not host or not hostname:
        # CF-B4: an empty address would make redact() useless.
        refuse("the guard gave no usable address for %s" % lock["endpoint_id"])
    _REDACT.extend([(base.rstrip("/"), label), (host, label), (hostname, label)])

    old = load_module(args.old, "qe_old")
    new = load_module(args.new, "qe_new")
    if list(old.THEOLOGICAL_THESAURUS) != list(new.THEOLOGICAL_THESAURUS):
        refuse("old and new have different thesaurus keys")

    os.makedirs(args.out, exist_ok=False)
    rec = {"lock_path": args.lock, "lock_blob": lock_blob, "lock": lock, "code": code, "witness": w,
           "endpoint_id": lock["endpoint_id"], "guard_sha256": sha256_file(args.guard),
           "old_sha256": sha256_file(args.old), "new_sha256": sha256_file(args.new),
           "spans_per_question": [len(old._extract_spans(q)) for q in lock["questions"]],
           "script_sha256": sha256_file(os.path.abspath(__file__)),  # CX: the timing script itself is recorded
           "runs": [], "canaries": []}
    b4 = B4(base, lock)
    try:
        rec["start"] = await server_state(b4)
        if rec["start"]["digest"] is None:
            abort(rec, "model %r is not on %s; this run never pulls a model" % (lock["model"], lock["endpoint_id"]))
        await canary(b4, lock, rec, "start")

        # The same key vectors for both versions.
        await old.init_vector_thesaurus(b4.embed)
        if b4.capped:
            # CF-B5: init_vector_thesaurus swallows CapReached; say so rather than "did not all load".
            abort(rec, "over the lock's max_embed_calls (%d)" % b4.max_calls)
        keys = {t: list(v) for t, v in old._KEY_EMBEDDINGS.items()}
        if set(keys) != set(old.THEOLOGICAL_THESAURUS):
            abort(rec, "the key embeddings did not all load (%d of %d)" % (len(keys), len(old.THEOLOGICAL_THESAURUS)))
        new._KEY_EMBEDDINGS.clear()
        new._KEY_EMBEDDINGS.update({t: list(v) for t, v in keys.items()})

        arms = {"old": old, "new": new}
        for r in range(int(lock["replicates"])):
            order = ["old", "new", "new", "old"] if r % 2 == 0 else ["new", "old", "old", "new"]
            for qi, q in enumerate(lock["questions"]):
                for pos, arm in enumerate(order):
                    c0 = b4.calls
                    t0 = time.perf_counter()
                    res = await arms[arm].expand_query(q, b4.embed)
                    dt = time.perf_counter() - t0
                    if b4.capped:
                        abort(rec, "over the lock's max_embed_calls (%d)" % b4.max_calls)
                    rec["runs"].append({"replicate": r, "question": qi, "pos": pos, "arm": arm,
                                        "seconds": dt, "calls": b4.calls - c0, "result": comparable(res)})
            await canary(b4, lock, rec, "after replicate %d" % r)
        rec["end"] = await server_state(b4)
    except httpx.HTTPError as e:
        # The server path itself failed (not an embed inside expand_query, which it counts as degraded).
        abort(rec, "server request failed: %s" % safe_error(e))
    except EmbedFailed as e:
        # A canary or another embed outside expand_query failed (CD-1).
        abort(rec, "embed request failed outside expand_query: %s" % e)
    except CapReached:
        # A canary crossed the cap (CD-3); inside expand_query the flag above catches it.
        abort(rec, "over the lock's max_embed_calls (%d)" % b4.max_calls)
    except Exception as e:
        # CX: anything else (a reply that is not JSON, a list where a dict was expected, a string duration) is a
        # run fault, exit 2, never "ran, degraded". Only the type name is kept: the message may hold the address.
        abort(rec, "run fault (not a measurement): %s" % type(e).__name__)
    finally:
        await b4.client.aclose()
        rec["total_embed_calls"] = b4.calls
        rec["embed_errors"] = b4.errors
        with open(os.path.join(args.out, "run.json"), "w", encoding="utf-8") as f:
            f.write(redact(json.dumps(rec, indent=1)))

    void = []
    if rec["end"]["version"] != rec["start"]["version"]:
        void.append("server version changed")
    if rec["end"]["digest"] != rec["start"]["digest"]:
        void.append("model digest changed")
    summary = summarize(rec, lock, void)
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as f:
        f.write(redact(json.dumps(summary, indent=1)))
    print(redact(json.dumps(summary, indent=1)))
    if void:
        return 2
    if summary["old_vs_new_differ"] or summary["degraded_runs"]["old"] or summary["degraded_runs"]["new"]:
        return 1
    return 0


def entry() -> int:
    """CX: a crash before or after the server part (an --out folder that exists, a summary over a bad record)
    exits 2 as a run fault, never 1, which means "ran, degraded". Only the exception's type name is printed."""
    try:
        return asyncio.run(main())
    except Exception as e:
        print("ABORT: run fault (not a measurement): %s" % type(e).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(entry())
