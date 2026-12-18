"""Gate-nikud AUDIT — the ADR claim needs "the gate never accepted nikud across the CORPUS", not just
27 pages. run_vol1 logged recrop COUNTS, not change-texts, so this re-runs ONLY the recrop-active pages
(from recrop_pages.json) capturing the full recrop_changes, and flags ANY accepted change containing a
Hebrew point. The gate rejects nikud by construction (_gate_accept); this is defense-in-depth empirical
confirmation. Checkpointed/resumable. Endpoint: --endpoint <ID>, required -- there is no default, and a bare host (--host or
$OLLAMA_HOST) is refused (ollama_endpoint.host_from_endpoint_arg; RULING d9e5cff11242fd5b C).
It used to default to .179, endpoint E, which is closed."""
import sys, os, re, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import assembler as A
from ollama_endpoint import host_from_endpoint_arg   # the one route to an address here
from extract_apparatus import extract_page

IMGDIR = Path("c:/Users/cnogr/git/dr-voluminous/commentary/volume1")
D = Path(os.getenv("AUDIT_DIR", str(Path(__file__).parent)))
# LAZY, not module-level: loading the page list at import made the script die on a missing data
# file BEFORE the endpoint check could refuse. It still exited non-zero, but for the wrong reason.
def _pages():
    return json.loads((D / "recrop_pages.json").read_text())
OUT = D / "recrop_audit.jsonl"
NIKUD = re.compile(r"[֑-ׇ]")

def done():
    if not OUT.exists(): return set()
    return {json.loads(l)["page"] for l in OUT.read_text(encoding="utf-8").splitlines() if l.strip()}

def main():
    # Resolved here and not at module scope: see ollama_endpoint.py. At module scope this
    # would refuse at IMPORT, so importing this file to read `done()` or the page list would fail
    # rather than refuse at the point of work.
    host = host_from_endpoint_arg("nikud_audit_run")
    print(f"endpoint: {host}   (record this with the result - runs from different endpoints are not comparable)", flush=True)
    profile = A.load_profile(str(Path(__file__).parent / "book_profile.gill.yaml"))
    pages = _pages()
    d = done(); todo = [p for p in pages if p not in d]
    print(f"nikud audit: {len(pages)} recrop-active pages, {len(todo)} to go", flush=True)
    violations = 0
    with OUT.open("a", encoding="utf-8") as f:
        for i, pg in enumerate(todo):
            img = IMGDIR / f"page{pg}_image1.png"
            try:
                r = extract_page(str(img), profile, host)
                changes = r.get("recrop_changes", [])
                bad = [c for c in changes if c.get("accepted") and NIKUD.search(c.get("new", ""))]
                violations += len(bad)
                rec = {"page": pg, "changes": [{"old": c["old"], "new": c["new"], "accepted": c.get("accepted")} for c in changes],
                       "NIKUD_VIOLATION": bool(bad)}
                if bad: print(f"  !!! p{pg} GATE FAILURE: accepted nikud {bad}", flush=True)
            except Exception as e:
                rec = {"page": pg, "error": str(e)[:150]}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
            if i % 25 == 0: print(f"  ...{pg} ({i+1}/{len(todo)}) violations-so-far={violations}", flush=True)
    print(f"DONE nikud audit — {violations} gate failures (expect 0)", flush=True)

if __name__ == "__main__": sys.exit(main() or 0)
