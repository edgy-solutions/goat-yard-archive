"""SF1 -- unit identity of the vectorised ink_components / stroke_w against the retained reference
bodies (_ink_components_ref / _stroke_w_ref). PREDICTION_speed_fix_ink_cc_20261122.md.

Runs build_verse_regions.main() (read off, hold) over the lock's page set -- the 20-page set, 627/741/747
and every file_page in the held pairs of R0bbh -- with verse_regions.ink_components and .stroke_w wrapped
so EVERY call the pipeline makes (stroke_population_page, apply_ink_box_page, seam_descenders) is compared
new == ref on the exact input, in order, as list/float equality. Counts per page are asserted > 0.
Private data: exits 2 if any input is missing.

Env: SF_FAILFAST (stop at first inequality; used for the mutation checks), SF_HELD_JSONL (R0bbh path), SF_GEOMETRY, SF_VOLUME_DIR, SF_WITNESS_DIR, SF_OUT_DIR."""
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verse_regions as VR
import build_verse_regions as BVR

SCRATCH = r"C:\Users\cnogr\AppData\Local\Temp\claude\f5b77e654cb766b7\20133971-29e4-4c59-a118-64dc3d8ff470\scratchpad\fullrun"
R0BBH = os.environ.get("SF_HELD_JSONL", r"C:\tmp\a2\baseline\R0bbh_stage1_readoff_vol1.jsonl")
GEOMETRY = os.environ.get("SF_GEOMETRY", SCRATCH + r"\volume1_page_geometry_bodybottom.jsonl")
VOLUME_DIR = os.environ.get("SF_VOLUME_DIR", r"C:/Users/cnogr/git/dr-voluminous-a2run/commentary/volume1")
WITNESS_DIR = os.environ.get("SF_WITNESS_DIR", VOLUME_DIR + "/qwen_qwen3-vl-235b-a22b-thinking")
OUT_DIR = os.environ.get("SF_OUT_DIR", SCRATCH + r"\speedfix")

TWENTY = [90, 91, 92, 126, 127, 128, 129, 130, 151, 197, 198, 199, 200, 402, 403, 404, 745, 923, 924, 925]
A26 = [627, 741, 747]


def held_pages():
    with open(R0BBH, encoding="utf-8") as fh:
        h = json.loads(fh.readline())
    return sorted({p["file_page"] for p in h["ink_box_overlap"]["held_pairs"]})


def main():
    held = held_pages()
    pages = sorted(set(TWENTY) | set(A26) | set(held))
    missing = [fp for fp in pages if not (Path(VOLUME_DIR) / f"page{fp}_image1.png").exists()]
    if missing or not Path(GEOMETRY).exists():
        print(f"MISSING inputs: pages {missing} geometry={Path(GEOMETRY).exists()}")
        return 2
    print(f"pages={len(pages)} held_pages={held}")

    cur = {"fp": None, "in_seam": False}
    ic = Counter(); sw = Counter(); ic_seam = Counter(); ic_tot = Counter()
    bad = []
    orig_ic, orig_sw = VR.ink_components, VR.stroke_w
    orig_ink, orig_seam = BVR.PageStore.ink, VR.seam_descenders

    def ink_wrap(self, fp):
        cur["fp"] = fp
        return orig_ink(self, fp)

    def ic_wrap(mask):
        new = orig_ic(mask)
        ref = VR._ink_components_ref(mask)
        fp = cur["fp"]
        ic[fp] += 1
        if cur["in_seam"]:
            ic_seam[fp] += 1
        ic_tot[fp] += len(ref)
        types_ok = all(type(v) is int for b in new for v in b) and type(new) is list and all(type(b) is tuple for b in new)
        if new != ref or not types_ok:
            bad.append(("ink_components", fp, tuple(mask.shape)))
            if os.environ.get("SF_FAILFAST"):
                raise RuntimeError(f"inequality ink_components page {fp}")
        return new

    def sw_wrap(ink, x0, y0, x1, y1):
        new = orig_sw(ink, x0, y0, x1, y1)
        ref = VR._stroke_w_ref(ink, x0, y0, x1, y1)
        sw[cur["fp"]] += 1
        if new != ref or type(new) is not float:
            bad.append(("stroke_w", cur["fp"], (x0, y0, x1, y1), new, ref))
            if os.environ.get("SF_FAILFAST"):
                raise RuntimeError(f"inequality stroke_w page {cur['fp']}")
        return new

    def seam_wrap(regions, s1_by_page, ink_by_page_fn, stroke_cutoff):
        cur["in_seam"] = True
        try:
            return orig_seam(regions, s1_by_page, ink_by_page_fn, stroke_cutoff)
        finally:
            cur["in_seam"] = False

    os.makedirs(OUT_DIR, exist_ok=True)
    out = tempfile.NamedTemporaryFile(suffix=".jsonl", dir=OUT_DIR, delete=False).name
    VR.ink_components, VR.stroke_w, VR.seam_descenders = ic_wrap, sw_wrap, seam_wrap
    BVR.PageStore.ink = ink_wrap
    try:
        rc = BVR.main(["--pages", *map(str, pages), "--geometry", GEOMETRY, "--volume-dir", VOLUME_DIR,
                       "--witness-dir", WITNESS_DIR, "--metadata-dir", VOLUME_DIR, "--read", "off",
                       "--ink-overlap", "hold", "--out", out])
    finally:
        VR.ink_components, VR.stroke_w, VR.seam_descenders = orig_ic, orig_sw, orig_seam
        BVR.PageStore.ink = orig_ink
        try:
            os.remove(out)
        except OSError:
            pass

    fails = 0
    if rc != 0:
        print(f"FAIL main returned {rc}"); fails += 1
    zero = [fp for fp in pages if ic[fp] == 0 or sw[fp] == 0]
    if zero:
        print(f"FAIL zero compared (probe missed) on pages {zero}"); fails += 1
    heldzero = [fp for fp in held if ic_seam[fp] == 0]
    print(f"held pages with no seam-mask comparison (informational): {heldzero}")
    if bad:
        print(f"FAIL {len(bad)} inequalities, first 5: {bad[:5]}"); fails += 1
    print(f"masks compared={sum(ic.values())} (seam masks={sum(ic_seam.values())}, components={sum(ic_tot.values())}) "
          f"stroke_w calls compared={sum(sw.values())} min per page: masks={min(ic[p] for p in pages)} "
          f"calls={min(sw[p] for p in pages)}")
    print(f"{'PASS' if not fails else 'FAIL'}: {len(pages)} pages, {fails} failed checks, {len(bad)} inequalities")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
