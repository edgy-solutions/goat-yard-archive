"""Prove the D-009 born-test's guards are live, by mutation.

A passing suite is not evidence that it would catch the defect. Each mutation
below reintroduces one real failure mode, runs the suite, and asserts what it
must do -- naming which test has to be the one to catch it. Every file is
restored and the restoration is verified by sha256, so this script cannot
leave the tree changed.

Run: python -X utf8 -u backend/mutate_d009_born_test.py

It is committed because the born-test's 19/19 mutation result is cited in the
commit message and in docs/defects/D-009. A measurement that is not persisted
is a comment, and a suite proved live only by a green run has not been proved
live at all.

Each row declares a MODE, because "the suite went red" is not the same claim
as "this guard fired":

  fail         the suite must fail AND the named test must be among the
               FAILures. The check is on the string "FAIL <name>", not on the
               name appearing anywhere in the output: a PASS line contains the
               name too, and an earlier version of this harness scored a row
               green on exactly that.
  abort        the suite must abort before any test runs, with the given text
               in its output -- the import-time guards, and the collected-count
               assertion.
  unreachable  the mutation must change NOTHING. One defensive branch in
               printed_pages.resolve() cannot be reached while the import-time
               guards hold. Recording it as proved would be false; dropping it
               would hide that the branch is untested. It is listed, run, and
               asserted to be inert.

Two results here are worth keeping beside the counts:

  * Giving volume 7 volume 1's offset -- the single error D-009's acceptance
    named -- does not reach a test at all. The import-time guard refuses it,
    because file 28 - 88 is -60 and a non-positive printed page must be
    impossible rather than clamped. The guard sits at the earliest point its
    inputs exist, so that mapping cannot even be imported. The off-by-one
    mutations exist to exercise the readings-based tests, which a mutation
    that aborts at import can never reach.
  * -B and a cleared __pycache__ are not hygiene theatre. Several mutations
    are byte-for-byte the same LENGTH as the text they replace ("offset=26,"
    -> "offset=88,", "None, BASIS_VOLUME_NOT_MAPPED" -> "int(file_page),
    BASIS_DERIVED") and are written within the same second as the restore
    before them. Python invalidates a .pyc on source mtime-to-the-second plus
    size, so a same-size write inside one second reuses the bytecode compiled
    from the PREVIOUS mutation. That reported one mutation as caught by a
    guard that never ran: a result about a stale cache dressed up as a result
    about the code.
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(ROOT, "backend")
PY = sys.executable
SUITE_NAME = "test_printed_pages.py"
SUITE = os.path.join(BACKEND, SUITE_NAME)
GREEN = "29/29 passed"

PP = os.path.join(BACKEND, "printed_pages.py")
RJ = os.path.join(BACKEND, "data", "printed_page_readings.json")
GS = os.path.join(BACKEND, "gill_search.py")
MAIN = os.path.join(BACKEND, "main.py")
BOT = os.path.join(BACKEND, "bot.py")
APP = os.path.join(ROOT, "frontend", "src", "App.tsx")
GAL = os.path.join(ROOT, "frontend", "src", "components", "ScanGallery.tsx")
PPTS = os.path.join(ROOT, "frontend", "src", "printedPages.ts")

MUTATIONS = [
    (PP, "offset=26,", "offset=88,",
     "would render printed page -60 at the start of its own domain",
     "abort", "volume 7 given volume 1's offset -- the error the acceptance "
              "forbade. Refused at import, before any test can see it."),
    (PP, "offset=26,", "offset=25,",
     "test_modal_offset_recomputed_from_readings_equals_the_mapping",
     "fail", "volume 7 off by one -- small enough to pass the import guard, so "
             "the recorded readings have to be what catches it"),
    (PP, "offset=26,", "offset=25,",
     "test_agreeing_body_fixtures_are_reproduced_by_the_mapping",
     "fail", "same off-by-one: 16 recorded readings stop reproducing"),
    (PP, "offset=26,", "offset=25,",
     "test_readings_file_agrees_with_the_module_on_offset_and_domain",
     "fail", "same off-by-one: the two committed artifacts drift apart"),
    (PP, "    if fp < m.file_page_first:", "    if fp < m.file_page_first - 1:",
     "test_below_the_domain_is_never_negative_or_clamped",
     "fail", "the front-matter boundary moved by one leaf, so the unnumbered "
             "title leaf acquires a printed number"),
    (PP, "file_page_first=90,", "file_page_first=91,",
     "D-009: vol 1 must record the derivation sample beside the offset",
     "abort", "a domain edited without re-recording the derivation it was read "
              "over -- the record and the number must move together"),
    (PP, "        return PrintedPage(None, BASIS_VOLUME_NOT_MAPPED)",
     "        return PrintedPage(int(file_page), BASIS_DERIVED)",
     "test_unmapped_volume_is_named_not_defaulted",
     "fail", "an unmapped volume falls back to the file page -- the defect itself"),
    (PP, '        return "[Vol %s, p. %d]" % (vol_s, r.printed)',
     '        return "[Vol %s, p. %d]" % (vol_s, int(file_page))',
     "test_citation_carries_the_printed_page_and_never_the_file_page",
     "fail", "the citation re-acquires the file page"),
    (PP, "    if printed < 1:\n        return PrintedPage(None, BASIS_FRONT_MATTER)",
     "    if printed < 1:\n        return PrintedPage(1, BASIS_DERIVED)",
     "test_below_the_domain_is_never_negative_or_clamped",
     "unreachable",
     "the clamp branch inside the domain. Unreachable while the import-time "
     "guards hold, so no test can see it change: defense in depth, NOT tested."),
    (RJ, '"file_page": 90,\n          "printed_page_as_read": 2,',
     '"file_page": 90,\n          "printed_page_as_read": 3,',
     "test_agreeing_body_fixtures_are_reproduced_by_the_mapping",
     "fail", "a recorded reading edited to agree with something else"),
    (RJ, '"body_fixtures_agreeing": 19', '"body_fixtures_agreeing": 18',
     "test_fixture_counts_are_pinned_per_volume",
     "fail", "the pinned agreeing count shrinks -- a sample that quietly "
             "narrows must read as a failure, not as silence"),
    (GS, "printed_pages.citation(", "_old_citation(",
     "test_gill_search_builds_citations_through_the_one_named_place",
     "fail", "the search layer stops going through the one named place"),
    (MAIN, "        page_mappings=page_mappings,", "",
     "test_main_declares_and_serves_the_printed_page_fields",
     "fail", "declared but not served -- the frontend gets {} and can label "
             "nothing, which is a blank label rather than a loud failure"),
    (APP, "`/scans/vol${vol}_page${p}_image${vol}.png`",
     "`/scans/vol${vol}_page${printed}_image${vol}.png`",
     "test_scan_url_still_resolves_from_the_file_page",
     "fail", "the PNG url built from the printed page -- every scan 404s"),
    (GAL, "                {page.printedLabel}", "                Page {page.page}",
     "test_gallery_renders_the_printed_label_not_the_file_page",
     "fail", "the gallery label reverts to the file page"),
    (PPTS, "    const printed = filePage - m.offset;",
     "    const printed = filePage - 88;",
     "test_no_frontend_file_contains_an_offset",
     "fail", "an offset hardcoded in the frontend -- right for volume 1, wrong "
             "for volume 7"),
    (PPTS, "    if (!m) return { printed: null, basis: 'volume-not-mapped' };",
     "    if (!m) return { printed: filePage, basis: 'derived-offset' };",
     "test_frontend_never_falls_back_to_the_file_page",
     "fail", "a missing mapping papered over with the file page"),
    (BOT, "import json\nimport os", "import json\nimport os\nPRINTED_OFFSET = 88",
     "test_no_other_backend_module_does_page_offset_arithmetic",
     "fail", "a second copy of the offset in another backend module"),
    (SUITE, "def test_resolve_never_raises_on_junk",
     "def _disabled_resolve_never_raises_on_junk",
     "collected 28 tests, expected 29",
     "abort", "a test lost to an edit must shrink the run loudly"),
]


def sha(p):
    return hashlib.sha256(io.open(p, "rb").read()).hexdigest()


def read(p):
    return io.open(p, encoding="utf-8", newline="").read()


def write(p, t):
    io.open(p, "w", encoding="utf-8", newline="").write(t)


def run_suite():
    shutil.rmtree(os.path.join(BACKEND, "__pycache__"), ignore_errors=True)
    r = subprocess.run([PY, "-B", "-X", "utf8", "-u", SUITE_NAME],
                       cwd=BACKEND, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main():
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
            print("%02d %-11s %-22s %-50s rc=%d"
                  % (i, "OK" if ok else "MISS", name, catcher[:50], rc))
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
    print("\nall %d mutations behaved as declared (15 caught by the named "
          "test, 2 refused by an import-time guard, 1 by the collected-count "
          "assertion, 1 inert by design)" % len(MUTATIONS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
