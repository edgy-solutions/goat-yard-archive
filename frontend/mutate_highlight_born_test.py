"""Prove the highlight born-test's guards are live, by mutation (RULING_20261220p item 1).

Each row reintroduces one real failure mode, runs
frontend/tests/test_highlightBoxes.ts, and asserts that the suite FAILS and that
the named test is among the failures (the check is on "FAIL <name>", because a
PASS line contains the name too). Every file is restored and the restoration is
verified by sha256, so this script cannot leave the tree changed.

Run from the repo root:

  python -X utf8 -u frontend/mutate_highlight_born_test.py

Committed because the result is cited in the pull request: a measurement that
is not persisted is a comment.
"""
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUITE = ["node", "--experimental-strip-types", "frontend/tests/test_highlightBoxes.ts"]
HB = "frontend/src/highlightBoxes.ts"
APP = "frontend/src/App.tsx"
GAL = "frontend/src/components/ScanGallery.tsx"

# (label, file, old, new, test that must fail)
MUTANTS = [
    ("draw every box again", HB,
     "b.w >= MIN_HIGHLIGHT_WIDTH", "b.w >= 0",
     "test_luke_8_11_keeps_only_its_block"),
    ("boundary exclusive", HB,
     "b.w >= MIN_HIGHLIGHT_WIDTH", "b.w > MIN_HIGHLIGHT_WIDTH",
     "test_the_boundary_is_1024_inclusive"),
    ("threshold moved to half a column", HB,
     "export const MIN_HIGHLIGHT_WIDTH = 1024;", "export const MIN_HIGHLIGHT_WIDTH = 735;",
     "test_the_boundary_is_1024_inclusive"),
    ("filter on height, not width", HB,
     "Number.isFinite(b.w) && b.w >= MIN_HIGHLIGHT_WIDTH", "Number.isFinite(b.h) && b.h >= MIN_HIGHLIGHT_WIDTH",
     "test_luke_8_11_keeps_only_its_block"),
    ("infinite width drawn", HB,
     "Number.isFinite(b.w) && b.w >= MIN_HIGHLIGHT_WIDTH", "b.w >= MIN_HIGHLIGHT_WIDTH",
     "test_a_malformed_width_is_not_drawn"),
    ("null input throws", HB,
     "    if (!boxes) return [];\n", "",
     "test_no_boxes_is_an_empty_list"),
    ("App.tsx passes the raw boxes", APP,
     "boxes: h ? columnWideBoxes(h.boxes) : [],", "boxes: h ? h.boxes : [],",
     "test_app_filters_the_boxes_where_the_gallery_pages_are_built"),
    ("a second raw read of h.boxes in App.tsx", APP,
     "boxes: h ? columnWideBoxes(h.boxes) : [],",
     "boxes: h ? columnWideBoxes(h.boxes) : [], rawBoxes: h ? h.boxes : [],",
     "test_app_filters_the_boxes_where_the_gallery_pages_are_built"),
    ("the gallery reads the raw scan field", GAL,
     "interface Rect { x: number; y: number; w: number; h: number; }",
     "interface Rect { x: number; y: number; w: number; h: number; scan?: unknown; }",
     "test_the_gallery_draws_and_scrolls_from_page_boxes_only"),
    ("a copy of the number in the gallery", GAL,
     "interface Rect { x: number; y: number; w: number; h: number; }",
     "interface Rect { x: number; y: number; w: number; h: number; }\nconst MIN_W = 1024;",
     "test_the_threshold_has_exactly_one_home"),
]


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def run_suite():
    p = subprocess.run(SUITE, cwd=ROOT, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def main():
    os.chdir(ROOT)
    rc, out = run_suite()
    if rc != 0:
        print("ABORT  the unmutated suite fails; mutants would prove nothing\n" + out)
        return 2
    files = sorted({m[1] for m in MUTANTS})
    before = {f: sha(f) for f in files}
    bad = 0
    try:
        for label, path, old, new, must in MUTANTS:
            src = open(path, encoding="utf-8").read()
            if src.count(old) != 1:
                print("BAD    %-45s mutation site not unique (%d)" % (label, src.count(old)))
                bad += 1
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(src.replace(old, new))
            try:
                rc, out = run_suite()
            finally:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(src)
            caught = rc != 0 and ("FAIL " + must) in out
            print("%s %-45s %s" % ("caught" if caught else "MISSED", label, must))
            if not caught:
                bad += 1
    finally:
        after = {f: sha(f) for f in files}
        if after != before:
            print("RESTORE FAILED: %s" % [f for f in files if after[f] != before[f]])
            return 3
    print("\n%d/%d mutants caught by the named test; files restored (sha256 verified)"
          % (len(MUTANTS) - bad, len(MUTANTS)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
