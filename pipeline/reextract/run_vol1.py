"""Full-vol1 INSTRUMENTED dry-run — the first corpus-scale look (the answer to the two-volume dread:
the unknown-unknowns tail surfaces in ONE batch, not one dreaded page at a time). ~870-958 pages
through the CURRENT pipeline (gated recrop on), every assertion armed, accumulating per-page:
status, note count, Hebrew flag, anchor-match summary + fail-loud unanchored counts, recrop
accept/gated stats, presplit mode + footnote-gutter + rule geometry, furniture dropped.

CHECKPOINTED per-page (JSONL append): a crash RESUMES (skips pages already in the file), never
restarts. Re-running when stage-3 changes outputs is free. Summarize with summarize_vol1.py.
Endpoint: --endpoint <ID>, required -- no default; a bare host refuses. It used to default to .179,
endpoint E, which is closed. The realized address and its endpoint letter go in the run
header, per Chris s ruling of 2026-12-06.
"""
import sys, os, re, json, time, hashlib, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import assembler as A
from ollama_endpoint import host_from_endpoint_arg, endpoint_label   # the one route to an address
from extract_apparatus import extract_page
from data_config import data_path                      # the one data root (private dr-voluminous)

IMGDIR = Path(os.getenv("VOL1_IMG", "c:/Users/cnogr/git/dr-voluminous/commentary/volume1"))
BODYDIR = IMGDIR / "qwen_qwen3-vl-235b-a22b-thinking"
# output is DATA -> private root, never the code tree (default), overridable with VOL1_OUT
OUT = Path(os.getenv("VOL1_OUT", str(data_path("vol1_apparatus.jsonl"))))
PROFILE = Path(__file__).parent / "book_profile.gill.yaml"

def config_hash(host, endpoint):
    """Answerable provenance: the code commit + the profile bytes this run extracts under. The full run
    must PROVE it is the same pipeline the 47-page truthset was adjudicated against — this hash is how."""
    try:
        head = subprocess.check_output(["git", "-C", str(Path(__file__).parent), "rev-parse", "HEAD"]).decode().strip()
    except Exception:
        head = "unknown"
    prof = hashlib.sha256(PROFILE.read_bytes()).hexdigest()[:16] if PROFILE.exists() else "missing"
    return {"kind": "config_header", "git_head": head, "profile_sha16": prof,
            # The address actually sent to, and the letter derived FROM it. Never the
            # reverse: a letter cannot reconstruct a past run's address, because the
            # address behind a letter changes (C moved off .169 on 2026-12-06).
            "endpoint_address": host, "endpoint_id": endpoint,
            "profile": PROFILE.name, "extractor": "extract_apparatus.extract_page",
            "started": time.strftime("%Y-%m-%dT%H:%M:%S")}

def refine_status(r):
    """Split the coarse 'no_apparatus' into WHY, for the next run's observability (this run reconciles
    as-is). Read from the fields extract_page already returns — no change to the frozen extractor:
      NO_BAND        — geometry found no footnote rule (presplit returned no band)
      CROP_REFUSED   — the crop gate declined (blank/near-blank crop went through the gate)
      READER_EMPTY   — a band was present but the reader returned nothing (incl. an honest refusal)
      FRONT_MATTER   — before commentary_start_page; a deliberate skip, not a detection
    Everything else (OK / ANCHOR_* / STITCH_VIOLATION / *_SUSPECT) passes through unchanged."""
    if r.get("status") != "no_apparatus":
        return r.get("status")
    reason = r.get("reason")
    if reason == "front_matter":   return "FRONT_MATTER"
    if reason == "model-refusal":  return "READER_EMPTY"
    if "crop_gate" in r:           return "CROP_REFUSED"
    if "info" in r and not r.get("notes"): return "NO_BAND"
    return "READER_EMPTY"

def done_pages():
    if not OUT.exists(): return set()
    d = set()
    for line in OUT.read_text(encoding="utf-8").splitlines():
        try: d.add(json.loads(line)["page"])
        except Exception: pass
    return d

def main():
    # First line of main, before the profile load and before OUT.parent.mkdir: a refusal
    # must not leave a directory or an empty JSONL behind. Resolved here and not at
    # module scope -- see ollama_endpoint.py -- because at module scope this would refuse
    # at IMPORT, and summarize_vol1.py imports this file.
    host = host_from_endpoint_arg("run_vol1")
    profile = A.load_profile(str(PROFILE))
    imgs = sorted(IMGDIR.glob("page*_image1.png"),
                  key=lambda p: int(re.search(r"page(\d+)", p.name).group(1)))
    done = done_pages()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fresh = not OUT.exists() or OUT.stat().st_size == 0
    print(f"vol1 -> {OUT}\n  {len(imgs)} images, {len(done)} already done, {len(imgs)-len(done)} to go", flush=True)
    with OUT.open("a", encoding="utf-8") as f:
        if fresh:                                        # pin provenance as the first line of a fresh run
            hdr = config_hash(host, endpoint_label(host)); f.write(json.dumps(hdr, ensure_ascii=False) + "\n"); f.flush()
            print(f"  config: git {hdr['git_head'][:12]} profile {hdr['profile_sha16']}", flush=True)
        for i, img in enumerate(imgs):
            pg = int(re.search(r"page(\d+)", img.name).group(1))
            if pg in done: continue
            body = str(BODYDIR / f"{img.stem}.md")
            t0 = time.perf_counter()
            try:
                r = extract_page(str(img), profile, host, body_md=body if Path(body).exists() else None)
                rc = r.get("recrop_changes", []); m = r.get("anchor_match") or {}
                info = r.get("presplit_info") or {}
                rec = {"page": pg, "status": refine_status(r), "n_notes": r.get("n_notes"),
                       # THE INGESTABLE ARTIFACT: per-note marker + text, persisted (the 08-10 dry-run
                       # counted then discarded this — which is why it produced no ingest candidate).
                       "notes": [{"marker": n["marker"], "text": n["text"]} for n in r.get("notes", [])],
                       "hebrew": any(re.search(r"[֐-׿]", n["text"]) for n in r.get("notes", [])),
                       "anchor_status": m.get("status"), "n_anchors": m.get("n_anchors"),
                       "unanchored": len(m.get("unanchored", [])),
                       "recrop_accepted": sum(1 for c in rc if c.get("accepted")),
                       "recrop_gated": sum(1 for c in rc if not c.get("accepted")),
                       "presplit_mode": info.get("mode"), "fn_gutter": info.get("fn_gutter"),
                       "rules": info.get("rules"), "dropped_furniture": len(r.get("dropped_furniture", [])),
                       "secs": round(time.perf_counter() - t0, 1)}
            except Exception as e:
                rec = {"page": pg, "status": "ERROR", "error": str(e)[:200], "secs": round(time.perf_counter() - t0, 1)}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
            if i % 25 == 0:
                print(f"  ...{pg} [{rec['status']}] ({i+1}/{len(imgs)})", flush=True)
    print("DONE vol1 run", flush=True)

if __name__ == "__main__": main()
