"""Prove the D-008 born-test's guards are live, by mutation.

A passing suite is not evidence that it would catch the defect. Each mutation
below reintroduces one real failure mode, runs the suite, and asserts what it
must do -- naming which test has to be the one to catch it. Every file is
restored and the restoration is verified by sha256, so this script cannot
leave the tree changed.

Run from the repo root:

  python -X utf8 -u frontend/mutate_d008_born_test.py

It is committed because the mutation result is cited in the commit message and
in docs/defects/D-008. A measurement that is not persisted is a comment, and a
suite proved live only by a green run has not been proved live at all.

Each row declares a MODE, because "the suite went red" is not the same claim as
"this guard fired":

  fail   the suite must fail AND the named test must be among the FAILures.
         The check is on the string "FAIL <name>", not on the name appearing
         anywhere in the output: a PASS line contains the name too.
  abort  the suite must stop before any test runs, with the given text in its
         output -- the registry/source disagreement check and the pinned count.
  blind  the suite must stay GREEN. The mutation is a real defect that this
         suite CANNOT see. Recording it as caught would be false and leaving
         it out would hide a hole, so it is listed, run, and asserted inert.
         See the D-008 entry's "what this does not solve".

Two notes worth keeping beside the counts:

  * The three component-source tests are the only thing standing between the
    pure module and a viewer that quietly stops calling it. They match on the
    OLD TEXT of each removed rule, so they catch a revert and they do not
    catch a re-implementation in different words. Row 19 is exactly that, and
    it is declared blind rather than scored.
  * The .pyc staleness trap that corrupted a row of the D-009 harness does not
    apply here: node compiles per process and caches nothing on disk, and the
    mutated files are read fresh by each run. Nothing about that is luck, but
    it is also not a property of this harness, so it is stated rather than
    assumed.
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(HERE, "src")
SUITE_REL = os.path.join("frontend", "tests", "test_viewerFocus.ts")
SUITE = os.path.join(ROOT, SUITE_REL)
NODE = shutil.which("node")
GREEN = "28/28 passed"

VF = os.path.join(SRC, "viewerFocus.ts")
PP = os.path.join(SRC, "printedPages.ts")
GAL = os.path.join(SRC, "components", "ScanGallery.tsx")
APP = os.path.join(SRC, "App.tsx")

MUTATIONS = [
    # --- the scroll target ---------------------------------------------
    (VF, "    if (top < floor) {", "    if (top < 0) {",
     "test_branch_b_centering_is_clamped_to_the_cited_leaf",
     "fail", "the floor removed: centring a box near the top of the cited leaf "
             "puts the previous leaf back on screen"),
    (VF, "        return { top: floor, basis: 'cited-page-top' };",
     "        return { top: 0, basis: 'cited-page-top' };",
     "test_branch_a_no_boxes_scrolls_to_the_cited_leaf",
     "fail", "branch A itself: a citation with no coordinates lands on "
             "scrollTop 0, which is the leaf before it"),
    (VF, "        return { top: 0, basis: 'cited-page-absent' };",
     "        return { top: 0, basis: 'cited-page-top' };",
     "test_a_cited_leaf_absent_from_the_list_is_named",
     "fail", "a citation the page list does not contain reported as a scroll "
             "to the cited leaf -- the same position, a false basis"),
    (VF, "    if (!(input.viewportHeight > 0)) {", "    if (input.viewportHeight < 0) {",
     "test_an_unmeasured_viewport_is_named_not_averaged",
     "fail", "arithmetic on an unmeasured container: centring in a viewport of "
             "height 0 silently reports a centred highlight"),
    (VF, "    if (h > input.viewportHeight * TOP_ALIGN_ABOVE_SHARE) {",
     "    if (h > input.viewportHeight * 2) {",
     "test_a_highlight_taller_than_the_viewport_is_top_aligned",
     "fail", "a highlight taller than the screen centred rather than "
             "top-aligned, so its start is above the fold"),
    (VF, "    const clamp = (v: number): number => Math.min(Math.max(0, v), maxTop);",
     "    const clamp = (v: number): number => Math.max(0, v);",
     "test_the_target_never_leaves_the_scrollable_range",
     "fail", "a target past the end of the scrollable range"),

    # --- the visibility decision ----------------------------------------
    (VF, "    if (bestShare - currentShare > threshold) {",
     "    if (bestShare - currentShare > threshold * 2) {",
     "test_branch_b_the_old_ratio_rule_held_on_the_previous_leaf",
     "fail", "a threshold too large for the unit reproduces branch B: the "
             "caption holds on the previous leaf while the cited one fills 65% "
             "of the screen"),
    (VF, "    if (bestShare - currentShare > threshold) {",
     "    if (bestShare - currentShare >= threshold) {",
     "test_the_threshold_is_in_share_of_viewport",
     "fail", "the boundary: a rival exactly at the threshold must not take the "
             "caption, or the hysteresis is one pixel of scroll wide"),
    (VF, "    return Math.min(1, Math.max(0, intersectionHeight / viewportHeight));",
     "    return Math.max(0, intersectionHeight / viewportHeight);",
     "test_the_share_is_clamped_to_one",
     "fail", "a share above 1 from an intersection taller than the viewport, "
             "which makes the threshold comparison meaningless"),
    (VF, "    if (currentShare === 0) {", "    if (currentShare < 0) {",
     "test_a_current_leaf_that_left_view_is_replaced",
     "fail", "the caption keeps naming a leaf that has left the screen "
             "entirely, because no rival can beat a difference it is not there "
             "to contribute to"),
    (VF, " || (s === bestShare && e.page < bestPage)", "",
     "test_a_tie_is_broken_by_the_lower_file_page",
     "fail", "the answer depends on observer callback order"),

    # --- the caption decision -------------------------------------------
    (VF, "    return { page: mostVisible, basis: 'reader-scrolled-away', citedPage };",
     "    return { page: citedPage, basis: 'cited-page', citedPage };",
     "test_a_reader_who_scrolled_away_is_told_so",
     "fail", "an unconditional fallback to the cited page -- the defect "
             "pointed the other way: the badge claims page 18 while 17 fills "
             "the screen"),
    (VF, "    const claimed = highlightPages.length > 0 ? highlightPages : [citedPage];",
     "    const claimed = highlightPages;",
     "test_a_citation_with_no_coordinates_still_claims_its_leaf",
     "fail", "a citation with no rectangles claims nothing, so standing on it "
             "reads as having scrolled away"),

    # --- what must load before the target can be measured ---------------
    (VF, "        const needed = p.page <= citedPage || p.hasBoxes;",
     "        const needed = p.hasBoxes;",
     "test_the_blocking_set_is_the_leaves_the_target_depends_on",
     "fail", "the cited leaf's own offsetTop measured over unloaded images "
             "above it"),
    (VF, "        const needed = p.page <= citedPage || p.hasBoxes;",
     "        const needed = p.page <= citedPage;",
     "test_the_blocking_set_is_the_leaves_the_target_depends_on",
     "fail", "a highlight after the cited leaf scaled by an unrendered image "
             "height"),

    # --- the badge -------------------------------------------------------
    (PP, "        return `${shown} · cited: ${pageLabel(vol, target.citedPage, mappings)}`;",
     "        return shown;",
     "test_branch_a_old_position_would_have_captioned_the_previous_leaf",
     "fail", "a bare number again: the badge names a leaf without saying "
             "whether it is the cited one"),
    (PP, "    const shown = volumePageLabel(vol, target.page, mappings);",
     "    const shown = `Vol. ${vol} — Page ${target.page}`;",
     "test_the_badge_never_shows_a_file_page",
     "fail", "the badge renders the scan file page -- D-009's defect "
             "reintroduced through D-008's new surface"),

    # --- the components must go through the module -----------------------
    (GAL, "                        visibleHeightRef.current.set(pageNum, entry.intersectionRect.height);",
     "                        visibleHeightRef.current.set(pageNum, entry.intersectionRatio);",
     "test_the_gallery_decides_nothing_for_itself",
     "fail", "the wrong quantity measured again: the decision is correct and "
             "its input is an element-fraction"),
    (GAL, "                const decision = pickMostVisible(",
     "                const decision = _oldPick(",
     "test_the_gallery_decides_nothing_for_itself",
     "fail", "the gallery stops going through the one named place"),
    (GAL, "        if (citedPage === null || pages.length === 0) return;",
     "        if (citedPage === null || pages.length === 0) return;\n"
     "        if (pages.filter(p => p.boxes.length > 0).length === 0) return;",
     "(nothing -- this suite is blind to it)",
     "blind", "branch A's early return, REWORDED. The component-source tests "
              "match the old text, so a revert is caught and a "
              "re-implementation is not. The pure functions are not executed "
              "by any test of the component, so nothing here can see it. Named "
              "in the defect entry as the residual it is"),
    (APP, "                        citedPage={activeEvidence ? activeEvidence.page : null}",
     "                        citedPage={null}",
     "test_the_badge_goes_through_the_caption_decision",
     "fail", "the gallery never told which leaf the citation claims, so it "
             "never scrolls at all"),
    (APP, "captionTarget(activeEvidence.page, highlightPages, visiblePage)",
     "captionTarget(visiblePage || activeEvidence.page, highlightPages, visiblePage)",
     "test_the_badge_goes_through_the_caption_decision",
     "fail", "the old bare fallback smuggled back in as the cited page, so "
             "every leaf the reader scrolls to reads as the citation"),
    (APP, "        () => galleryPages.filter(p => p.boxes.length > 0).map(p => p.page),",
     "        () => galleryPages.map(p => p.page),",
     "test_the_badge_goes_through_the_caption_decision",
     "fail", "every rendered leaf treated as claimed, which makes "
             "'reader-scrolled-away' unreachable"),

    # --- the suite's own count ------------------------------------------
    (SUITE, "    test_the_share_is_clamped_to_one,\n", "",
     "the test list and the test functions disagree",
     "abort", "a test defined and never run -- the registry and the source "
              "must agree before anything executes"),
    (SUITE, "const EXPECTED_TEST_COUNT = 28;", "const EXPECTED_TEST_COUNT = 27;",
     "collected 28 tests, expected 27",
     "abort", "the pinned count is the guard on the guard"),
]


def sha(p):
    return hashlib.sha256(io.open(p, "rb").read()).hexdigest()


def read(p):
    return io.open(p, encoding="utf-8", newline="").read()


def write(p, t):
    io.open(p, "w", encoding="utf-8", newline="").write(t)


def run_suite():
    r = subprocess.run([NODE, "--experimental-strip-types", SUITE_REL],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main():
    if not NODE:
        print("node is not on PATH")
        return 2

    rc, out = run_suite()
    if rc != 0 or GREEN not in out:
        print("suite is not green BEFORE mutating:\n" + out[-3000:])
        return 1
    print("green before: " + GREEN)

    baseline = {p: sha(p) for p in {m[0] for m in MUTATIONS}}
    problems = []

    for i, (path, old, new, catcher, mode, why) in enumerate(MUTATIONS, 1):
        name = os.path.basename(path)
        src = read(path)
        n = src.count(old)
        if n != 1:
            problems.append("%02d anchor matched %d times in %s: %r"
                            % (i, n, name, old[:60]))
            print("%02d ANCHOR-FAIL  %s (%d matches)" % (i, name, n))
            continue
        write(path, src.replace(old, new))
        try:
            rc, out = run_suite()
            fails = sorted(set(re.findall(r"FAIL (test_\w+)", out)))
            if mode == "fail":
                ok = rc != 0 and ("FAIL " + catcher) in out
            elif mode == "abort":
                ok = rc != 0 and catcher in out and not fails
            else:
                ok = rc == 0 and GREEN in out
            print("%02d %-6s %-10s %-18s %-46s rc=%d"
                  % (i, "OK" if ok else "MISS", mode, name, catcher[:46], rc))
            if not ok:
                problems.append("%02d %s [%s] %s\n   rc=%d fails=%s\n%s"
                                % (i, name, mode, why, rc, fails, out[-1200:]))
        finally:
            write(path, src)
            if sha(path) != baseline[path]:
                print("RESTORE FAILED on %s" % path)
                return 2

    for p, h in baseline.items():
        if sha(p) != h:
            print("file not restored: %s" % p)
            return 2
    print("all %d touched files restored (sha256 verified)" % len(baseline))

    rc, out = run_suite()
    if rc != 0 or GREEN not in out:
        print("suite is not green AFTER mutating:\n" + out[-3000:])
        return 1
    print("green after: " + GREEN)

    if problems:
        print("\n=== %d MUTATION(S) DID NOT BEHAVE AS DECLARED ===" % len(problems))
        for r in problems:
            print(r)
        return 1
    n_blind = sum(1 for m in MUTATIONS if m[4] == "blind")
    n_abort = sum(1 for m in MUTATIONS if m[4] == "abort")
    n_fail = sum(1 for m in MUTATIONS if m[4] == "fail")
    print("\nall %d mutations behaved as declared (%d caught by the named test, "
          "%d by a pre-run check, %d UNCAUGHT and declared blind)"
          % (len(MUTATIONS), n_fail, n_abort, n_blind))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
