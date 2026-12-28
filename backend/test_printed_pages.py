"""printed_pages born tested. D-009: the printed page, never the scan file page.

Run: python test_printed_pages.py   (from backend/)

WHERE THE EXPECTATIONS COME FROM
--------------------------------
Every printed number asserted here is a RECORDED READING of a running head,
committed in `backend/data/printed_page_readings.json` and read out of the
ingestion pipeline's Tesseract word boxes by Lane A1 on 2026-11-22. Not one of
them was computed by the mapping under test. A suite that derives its
expectation from the code it checks agrees by construction and proves nothing.

The body fixtures were selected BY POSITION ONLY -- every Nth file page across
each volume's domain -- deliberately blind to whether the reading agrees with
the offset. Choosing fixtures because they agree would be choosing the
hypothesis. `agrees` is recorded as an OUTCOME, and all three populations are
counted here: the ones that agree, the ones Tesseract misread, and the ones it
abstained on. So a changed offset breaks the agreeing readings, and quietly
"fixing" an inconvenient fixture breaks a count.

Counts are pinned per volume, per D-009's acceptance, so a sample that silently
shrinks reads as a failure rather than as silence.

PROVED BY MUTATION, NOT BY GREEN
--------------------------------
`backend/mutate_d009_born_test.py` reintroduces 19 real failure modes one at a
time and asserts what each must do. Result 19/19: 15 caught by the named test,
2 refused by an import-time guard before any test could run, 1 by the
collected-count assertion, and 1 inert by design. Two things it showed that a
green run could not:

  * Giving volume 7 volume 1's offset -- the one error the acceptance named --
    never reaches a test. The import guard refuses it, because file 28 - 88 is
    -60. The off-by-one mutations exist because a mutation that aborts at
    import can never exercise the readings-based tests.
  * The `printed < 1` branch in `resolve()` is UNREACHABLE while those guards
    hold: mutating it changes no test outcome. It is defense in depth, and it
    is not tested. Recorded here rather than counted as covered.

WHAT THIS SUITE DOES NOT ESTABLISH
----------------------------------
* Not that any page Tesseract misread or abstained on carries the printed
  number the mapping computes for it. The offset is supported by hundreds of
  agreeing readings and by the absence of a contiguous alternative; it is not a
  per-page verification.
* The source assertions below catch an offset written as arithmetic or assigned
  to something named "offset". An offset loaded from config, or arrived at by
  some other computation, would pass them. They are a guard against the obvious
  regression -- a second copy of the number -- not a proof of uniqueness.
* Nothing here executes the frontend. The TypeScript checks read source text.
  The frontend was not typechecked or built in this session (no node_modules),
  which the 0.3.4 gate run has to do.
"""
import io
import json
import os
import re
import tokenize

import printed_pages as PP

BACKEND = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BACKEND)
FRONTEND_SRC = os.path.join(ROOT, "frontend", "src")
READINGS_PATH = os.path.join(BACKEND, "data", "printed_page_readings.json")

READINGS = json.load(io.open(READINGS_PATH, encoding="utf-8"))

# Pinned sample sizes. Volume -> (body, agreeing, misread, abstained, front, back).
# body == agreeing + misread + abstained is asserted, so these cannot drift apart
# silently: the three populations have to account for every selected page.
FIXTURE_COUNTS = {
    "1": (24, 19, 3, 2, 6, 2),
    "7": (24, 16, 4, 4, 6, 2),
}

# The two worked examples in docs/defects/D-009. A reader sent to "p. 106" of
# volume 1 and opening the book finds page 18 there.
D009_WORKED_EXAMPLES = [(1, 106, 18), (1, 105, 17)]


# --- source readers -----------------------------------------------------
# A comment is prose. Asserting over un-stripped source lets a comment -- or
# this suite's own docstring -- satisfy a check about code, which is how a
# source assertion passes on nothing.

def _py_code(path):
    """Python source with COMMENT tokens removed. Strings are KEPT.

    Docstrings and f-strings stay in, on purpose: the D-009 defect WAS an
    f-string (`f"[Vol {vol}, p. {page}]"`), so a check that dropped string
    tokens would be blind to the exact shape of the bug. The cost is that
    prose inside a docstring is still visible to these patterns. If a future
    docstring trips one, the fix is to reword the prose, not to loosen the
    check.
    """
    lines = io.open(path, encoding="utf-8").read().split("\n")
    with io.open(path, "rb") as fh:
        spans = [t for t in tokenize.tokenize(fh.readline)
                 if t.type == tokenize.COMMENT]
    for t in spans:
        r, c0 = t.start[0] - 1, t.start[1]
        lines[r] = lines[r][:c0]
    return "\n".join(lines)


def _ts_code(path):
    """TypeScript/TSX source with // and /* */ comments removed.

    String and template literals are tracked so that "https://" inside a URL
    is not mistaken for a comment -- which would silently delete the rest of
    that line and make this a check that cannot see its target.
    """
    s = io.open(path, encoding="utf-8").read()
    out = []
    i, n = 0, len(s)
    quote = None
    while i < n:
        ch = s[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(s[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in "'\"`":
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and s[i + 1] == "/":
            while i < n and s[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and s[i + 1] == "*":
            j = s.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _frontend_files():
    found = []
    for dirpath, _dirs, names in os.walk(FRONTEND_SRC):
        for nm in names:
            if nm.endswith((".ts", ".tsx")):
                found.append(os.path.join(dirpath, nm))
    assert found, "D-009: no frontend sources found under %s -- a source check " \
                  "that matches no files passes on nothing" % FRONTEND_SRC
    return sorted(found)


# The two offsets, as patterns. Built from the module's own values so that
# adding a third volume cannot leave this check scanning for stale numbers.
_OFFSETS = sorted({m.offset for m in PP.VOLUMES.values()})
_OFF_ALT = "|".join(str(o) for o in _OFFSETS)
ARITH_RE = re.compile(r"(?<![\w.])[-+]\s*(?:%s)(?![\w.])" % _OFF_ALT)
OFFSET_ASSIGN_RE = re.compile(r"(?i)offset\s*[:=]\s*(?:%s)(?![\w.])" % _OFF_ALT)


# --- the mapping itself -------------------------------------------------

def test_module_maps_exactly_the_two_served_volumes():
    vols = PP.mapped_volumes()
    assert vols == (1, 7), vols
    # Count pinned: a volume quietly dropped from the mapping would otherwise
    # read as "no printed number" at every label rather than as a failure.
    assert len(vols) == 2 and len(PP.VOLUMES) == 2


def test_the_two_volumes_do_not_share_an_offset():
    # The acceptance forbade assuming volume 1's 88 for volume 7. Had it been
    # assumed, every volume-7 citation would have been 62 pages wrong.
    assert PP.VOLUMES[1].offset == 88 and PP.VOLUMES[7].offset == 26
    assert PP.VOLUMES[1].offset != PP.VOLUMES[7].offset
    assert PP.VOLUMES[7].offset - PP.VOLUMES[1].offset == -62


def test_the_d009_worked_examples():
    for vol, file_page, printed in D009_WORKED_EXAMPLES:
        r = PP.resolve(vol, file_page)
        assert (r.printed, r.basis) == (printed, PP.BASIS_DERIVED), (vol, file_page, r)
        assert PP.citation(vol, file_page) == "[Vol %d, p. %d]" % (vol, printed)
    assert len(D009_WORKED_EXAMPLES) == 2


# --- the recorded readings ----------------------------------------------

def test_readings_file_carries_its_provenance():
    for key in ("what", "source_repo", "source_path", "reader", "read_date",
                "read_by", "selection", "rule", "volumes"):
        assert READINGS.get(key), "readings file is missing %r" % key
    # The reader has to be nameable and has to say it is not a model call:
    # tonight's ruling forbade model calls, and a reading whose source cannot
    # be named is not evidence.
    assert "Tesseract" in READINGS["reader"]
    assert "Not a model call" in READINGS["reader"]
    assert READINGS["read_date"] == "2026-11-22"
    # Selection must state that it was blind to agreement, or the fixtures are
    # the hypothesis rather than a test of it.
    assert "position" in READINGS["selection"].lower()
    assert sorted(READINGS["volumes"]) == ["1", "7"]


def test_fixture_counts_are_pinned_per_volume():
    assert sorted(FIXTURE_COUNTS) == sorted(READINGS["volumes"])
    for vk, (body, agree, misread, abstain, front, back) in FIXTURE_COUNTS.items():
        v = READINGS["volumes"][vk]
        assert len(v["body_fixtures"]) == body, (vk, len(v["body_fixtures"]))
        assert len(v["front_matter_fixtures"]) == front, vk
        assert len(v["back_matter_fixtures"]) == back, vk
        assert v["body_fixtures_agreeing"] == agree, vk
        # Every selected page lands in exactly one population.
        assert agree + misread + abstain == body, vk


def test_agreeing_body_fixtures_are_reproduced_by_the_mapping():
    total = 0
    for vk, v in READINGS["volumes"].items():
        vol = int(vk)
        agreeing = [f for f in v["body_fixtures"] if f["agrees"]]
        # Re-derived from the rows, then checked against the number pinned in
        # the file: the count cannot drift from the rows it counts.
        assert len(agreeing) == v["body_fixtures_agreeing"] == FIXTURE_COUNTS[vk][1]
        for f in agreeing:
            r = PP.resolve(vol, f["file_page"])
            assert r.basis == PP.BASIS_DERIVED, (vk, f["file_page"], r)
            assert r.printed == f["printed_page_as_read"], (
                "vol %s file %s: running head read %r as printed %s, mapping "
                "says %s" % (vk, f["file_page"], f["running_head_as_read"],
                             f["printed_page_as_read"], r.printed))
            total += 1
    assert total == FIXTURE_COUNTS["1"][1] + FIXTURE_COUNTS["7"][1] == 35


def test_misread_body_fixtures_are_counted_and_still_disagree():
    # These are Tesseract digit confusions (229 read as 209, 818 as 518). They
    # are kept, counted and asserted to DISAGREE: a run where one of them
    # starts matching the mapping means either the offset moved or somebody
    # edited the reading, and both deserve to fail loudly.
    for vk, v in READINGS["volumes"].items():
        vol = int(vk)
        misread = [f for f in v["body_fixtures"]
                   if not f["agrees"] and f["printed_page_as_read"] is not None]
        assert len(misread) == FIXTURE_COUNTS[vk][2], (vk, len(misread))
        for f in misread:
            assert PP.resolve(vol, f["file_page"]).printed != f["printed_page_as_read"], (
                vk, f["file_page"], f["running_head_as_read"])


def test_abstained_body_fixtures_recorded_no_reading():
    # A page whose margins did not discriminate ABSTAINS. Recording the
    # abstention as a reading of 0, or dropping the row, would both have been
    # a fabricated number where there was none.
    for vk, v in READINGS["volumes"].items():
        abst = [f for f in v["body_fixtures"]
                if not f["agrees"] and f["printed_page_as_read"] is None]
        assert len(abst) == FIXTURE_COUNTS[vk][3], (vk, len(abst))
        for f in abst:
            assert f["printed_page_as_read"] is None
            # Still inside the domain, so the mapping does give a number --
            # the abstention is the reader's, not the mapping's.
            assert PP.resolve(int(vk), f["file_page"]).basis == PP.BASIS_DERIVED


def test_modal_offset_recomputed_from_readings_equals_the_mapping():
    # The independent witness. Nothing here calls the mapping: the offset is
    # recomputed from (file page - printed number as read) over the readings,
    # and must come out as the constant the module carries. If the module's
    # offset were wrong, this fails -- which is the whole point of not deriving
    # the expectation from the code under test.
    for vk, v in READINGS["volumes"].items():
        counts = {}
        for f in v["body_fixtures"]:
            if f["printed_page_as_read"] is None:
                continue
            o = f["file_page"] - f["printed_page_as_read"]
            counts[o] = counts.get(o, 0) + 1
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        assert ranked, vk
        modal, n = ranked[0]
        assert modal == PP.VOLUMES[int(vk)].offset, (vk, ranked[:3])
        # And the mode has to be a mode, not a tie: a plurality of one is not
        # a derivation.
        runner_up = ranked[1][1] if len(ranked) > 1 else 0
        assert n > runner_up, (vk, ranked[:3])
        assert n >= 10, (vk, n)


def test_front_matter_fixtures_have_no_printed_number():
    seen = 0
    for vk, v in READINGS["volumes"].items():
        fx = v["front_matter_fixtures"]
        assert len(fx) == FIXTURE_COUNTS[vk][4], vk
        for f in fx:
            assert f["printed_page_as_read"] is None, (vk, f)
            r = PP.resolve(int(vk), f["file_page"])
            assert (r.printed, r.basis) == (None, PP.BASIS_FRONT_MATTER), (vk, f, r)
            assert r.has_number is False
            seen += 1
    assert seen == 12


def test_back_matter_fixtures_have_no_printed_number():
    for vk, v in READINGS["volumes"].items():
        fx = v["back_matter_fixtures"]
        assert len(fx) == FIXTURE_COUNTS[vk][5], vk
        for f in fx:
            r = PP.resolve(int(vk), f["file_page"])
            assert (r.printed, r.basis) == (None, PP.BASIS_BACK_MATTER), (vk, f, r)


def test_below_the_domain_is_never_negative_or_clamped():
    # file 1 - 88 is negative and file 89 - 88 is 1, which would read as a
    # plausible printed page 1 for an unnumbered title leaf. Neither may be
    # emitted: the whole front matter is a NAMED state, not a number.
    for vol, m in PP.VOLUMES.items():
        for fp in range(1, m.file_page_first):
            r = PP.resolve(vol, fp)
            assert r.printed is None, (vol, fp, r)
            assert r.basis == PP.BASIS_FRONT_MATTER, (vol, fp, r)
        # The first page in the domain is printed 2, not 1: the leaf below it
        # reads "AN EXPOSITION" and carries no number.
        assert PP.resolve(vol, m.file_page_first).printed == 2, vol


def test_above_the_domain_has_no_number():
    for vol, m in PP.VOLUMES.items():
        assert PP.resolve(vol, m.file_page_last).printed == m.file_page_last - m.offset
        for fp in (m.file_page_last + 1, m.file_page_last + 50):
            r = PP.resolve(vol, fp)
            assert (r.printed, r.basis) == (None, PP.BASIS_BACK_MATTER), (vol, fp, r)


def test_unmapped_volume_is_named_not_defaulted():
    # "No printed number can be stated for this volume" and "this leaf has no
    # printed number" are different facts, and one of them is a bug.
    for vol in (2, 3, 4, 5, 6, 8, 99):
        r = PP.resolve(vol, 100)
        assert (r.printed, r.basis) == (None, PP.BASIS_VOLUME_NOT_MAPPED), (vol, r)
    assert PP.printed_page(3, 100) is None
    assert PP.citation(3, 100) == "[Vol 3, page not mapped]"


def test_mapping_for_volumes_omits_the_unmapped_and_keys_by_string():
    out = PP.mapping_for_volumes({1, 3, 7, None, "x"})
    assert sorted(out) == ["1", "7"], out
    assert out["1"] == {"offset": 88, "file_page_first": 90, "file_page_last": 959}
    assert out["7"]["offset"] == 26
    # An absent key, not a null entry: a consumer that finds no record shows no
    # page number, and absence says that without inventing a domain.
    assert "3" not in out
    assert PP.mapping_for_volumes([]) == {}


def test_resolve_never_raises_on_junk():
    for vol, fp in ((1, 0), (1, -5), (1, "x"), (1, None), ("x", 100), (None, None),
                    (1, 1.5), (1, [1])):
        r = PP.resolve(vol, fp)
        assert r.printed is None, (vol, fp, r)
        assert r.basis in PP.NO_NUMBER_BASES, (vol, fp, r)


def test_citation_carries_the_printed_page_and_never_the_file_page():
    for vk, v in READINGS["volumes"].items():
        vol = int(vk)
        for f in [x for x in v["body_fixtures"] if x["agrees"]][:8]:
            fp = f["file_page"]
            c = PP.citation(vol, fp)
            assert "p. %d]" % f["printed_page_as_read"] in c, (vk, fp, c)
            assert "p. %d]" % fp not in c, (vk, fp, c)
            assert str(fp) not in c.split("p. ")[1], (vk, fp, c)


def test_citation_names_the_state_when_there_is_no_number():
    assert PP.citation(1, 89) == "[Vol 1, front matter]"
    assert PP.citation(1, 960) == "[Vol 1, unnumbered]"
    assert PP.citation(1, 0) == "[Vol 1, page not mapped]"
    # No form of this string shows the file page.
    for args in ((1, 89), (1, 960), (1, 0), (3, 100)):
        assert "p. " not in PP.citation(*args), args


def test_no_number_label_covers_every_no_number_basis():
    # A basis with no label would render an empty string where a reader needs
    # a word. Every state that can reach a renderer has to be sayable.
    assert set(PP.NO_NUMBER_LABEL) == set(PP.NO_NUMBER_BASES)
    assert PP.BASIS_DERIVED not in PP.NO_NUMBER_LABEL
    for lbl in PP.NO_NUMBER_LABEL.values():
        assert lbl and not any(ch.isdigit() for ch in lbl), lbl


# --- drift between the two committed artifacts --------------------------

def test_readings_file_agrees_with_the_module_on_offset_and_domain():
    for vk, v in READINGS["volumes"].items():
        m = PP.VOLUMES[int(vk)]
        assert v["offset"] == m.offset, vk
        assert v["file_page_first"] == m.file_page_first, vk
        assert v["file_page_last"] == m.file_page_last, vk
        assert v["printed_page_first"] == m.file_page_first - m.offset, vk
        assert v["printed_page_last"] == m.file_page_last - m.offset, vk


def test_module_derivation_prose_matches_the_census_numbers():
    # The module's docstring and each volume's `derivation` string state the
    # census that licensed the offset. Prose that drifts from the recorded
    # numbers is a false record of how this was derived, so the numbers are
    # checked against the census block rather than trusted.
    for vk, v in READINGS["volumes"].items():
        c = v["census"]
        d = PP.VOLUMES[int(vk)].derivation
        assert "%d readings resolved" % c["readings_resolved"] in d, (vk, d)
        assert "%d agree on offset %d" % (c["agreeing_with_offset"],
                                          v["offset"]) in d, (vk, d)
        assert "non-agreeing run %d page" % c["longest_contiguous_nonmodal_run"] in d, (vk, d)
        assert str(v["file_page_first"]) in d, vk
        # The run length is the test that could have come back the other way:
        # a numbering discontinuity shows up as a LONG contiguous run at a
        # different offset, and would mean a single integer is the wrong model.
        assert c["longest_contiguous_nonmodal_run"] <= 2, (vk, c)
        assert c["agreement_density_20_below_domain"] == 0.0, vk
        assert c["agreement_density_20_above_domain"] == 0.0, vk
        assert c["readings_resolved"] + c["readings_abstained"] == c["pages_with_ocr"], vk


# --- one named place: source assertions ---------------------------------

def test_no_other_backend_module_does_page_offset_arithmetic():
    # Three files by name, never a wildcard: excluding every "test_*.py" or
    # "mutate_*.py" would quietly drop whole modules from this check, and the
    # point of it is coverage. printed_pages.py IS the one named place; this
    # suite asserts the offsets; the mutation harness carries them as payloads.
    mine = {os.path.basename(__file__), "printed_pages.py",
            "mutate_d009_born_test.py"}
    checked = []
    for nm in sorted(os.listdir(BACKEND)):
        if not nm.endswith(".py") or nm in mine:
            continue
        code = _py_code(os.path.join(BACKEND, nm))
        hit = ARITH_RE.search(code) or OFFSET_ASSIGN_RE.search(code)
        assert not hit, (
            "D-009: %s contains page-offset arithmetic %r -- the offsets live "
            "in printed_pages.py and nowhere else" % (nm, hit.group(0)))
        checked.append(nm)
    # A source check that matched no files would pass on nothing.
    assert len(checked) >= 10, checked


def test_no_frontend_file_contains_an_offset():
    files = _frontend_files()
    for path in files:
        code = _ts_code(path)
        hit = ARITH_RE.search(code) or OFFSET_ASSIGN_RE.search(code)
        assert not hit, (
            "D-009: %s contains page-offset arithmetic %r -- the frontend holds "
            "no offsets and consumes the server's mapping"
            % (os.path.basename(path), hit.group(0)))
    # printedPages.ts is the one that would be tempting to hardcode. Its code
    # must contain neither offset as a bare literal at all.
    pp_ts = _ts_code(os.path.join(FRONTEND_SRC, "printedPages.ts"))
    for off in _OFFSETS:
        assert not re.search(r"(?<![\w.])%d(?![\w.])" % off, pp_ts), off
    assert len(files) >= 5, files


def test_frontend_never_falls_back_to_the_file_page():
    pp_ts = _ts_code(os.path.join(FRONTEND_SRC, "printedPages.ts"))
    # An absent mapping record must be named, not papered over with the file
    # page -- substituting it is the whole of D-009.
    assert "'volume-not-mapped'" in pp_ts
    assert not re.search(r"printed\s*:\s*filePage", pp_ts)
    # `?? filePage` / `|| filePage` as a VALUE is the fallback this forbids.
    # The negative lookahead is not slack: `|| filePage < 1` is a validity
    # guard, and a pattern that fires on it would fail on correct code
    # forever, which is a check that cannot pass rather than a check.
    assert not re.search(r"(?:\?\?|\|\|)\s*filePage(?!\s*[<>=!])", pp_ts)
    # Guard on the guard: the three `|| filePage ...` occurrences in that file
    # are null/undefined/range tests, so the pattern above must be able to
    # tell them from a fallback rather than pass because it matched nothing.
    assert len(re.findall(r"(?:\?\?|\|\|)\s*filePage", pp_ts)) == 3, pp_ts
    # Every basis the backend can emit has to exist on the frontend union, or
    # a state the server reports is a state the UI cannot name.
    backend_bases = {getattr(PP, n) for n in dir(PP) if n.startswith("BASIS_")}
    ts_bases = set(re.findall(r"\|\s*'([a-z-]+)'", pp_ts))
    assert backend_bases <= ts_bases, (backend_bases - ts_bases)
    assert len(backend_bases) == 5, backend_bases


def test_gill_search_builds_citations_through_the_one_named_place():
    code = _py_code(os.path.join(BACKEND, "gill_search.py"))
    assert "printed_pages.citation(" in code
    assert "printed_pages.printed_page(" in code
    assert '"printed_page_basis"' in code
    # The defect itself, gone: the old citation was an f-string carrying the
    # file page.
    assert "[Vol {vol_val}, p. {page_val}]" not in code
    # The file page is still carried under its own name -- it resolves the PNG.
    assert '"page": page_val' in code


def test_main_declares_and_serves_the_printed_page_fields():
    code = _py_code(os.path.join(BACKEND, "main.py"))
    for frag in ("from . import printed_pages",
                 "printed_page: Optional[int] = None",
                 "printed_page_basis: Optional[str] = None",
                 "page_mappings: Dict[str, Dict[str, int]] = {}",
                 "printed_pages.mapping_for_volumes(",
                 "page_mappings=page_mappings,"):
        assert frag in code, frag
    # Declared is not served: the field has to be both on the model and passed
    # on the response, which is two different lines.
    assert code.count("page_mappings") >= 4, code.count("page_mappings")


def test_scan_url_still_resolves_from_the_file_page():
    # D-009's acceptance names this explicitly. The split renames what is
    # SHOWN; it must not change what resolves a PNG, or every scan 404s.
    # The page builder lives in galleryPages.ts (moved out of App.tsx in the
    # read-through 21 fix); App.tsx must still build the gallery through it.
    gp = _ts_code(os.path.join(FRONTEND_SRC, "galleryPages.ts"))
    app = _ts_code(os.path.join(FRONTEND_SRC, "App.tsx"))
    url = "`/scans/vol${vol}_page${p}_image${vol}.png`"
    assert url in gp, "the scan URL template changed"
    assert "printed" not in url
    assert "/scans/vol" not in app, "App.tsx builds a page-scan URL of its own"
    # Other names may share the import (main's #83 added emptyViewerMessage to it),
    # but galleryPages must itself be an imported name, never only an alias.
    assert re.search(r"import\s*\{(?:[^}]*,)?\s*galleryPages\b(?:\s+as\s+\w+)?\s*(?:,[^}]*)?\}\s*from\s*'\./galleryPages(\.ts)?'", app)
    # The gallery row carries both: the file page under `page`, the label
    # separately.
    assert "printedLabel: pageLabel(vol, p, mappings)" in gp
    assert re.search(r"page:\s*p\b", gp)


def test_gallery_renders_the_printed_label_not_the_file_page():
    g = _ts_code(os.path.join(FRONTEND_SRC, "components", "ScanGallery.tsx"))
    assert "printedLabel: string;" in g
    assert "{page.printedLabel}" in g
    assert "alt={page.printedLabel}" in g
    # The old labels are gone from every render site in this component.
    assert "Page {page.page}" not in g
    assert "`Page ${page.page}`" not in g
    # And the file page is still here, because it resolves the url and the
    # scroll anchor.
    assert "page: number;" in g


def test_import_time_guards_are_live():
    # Proved by mutation, not by green: a domain whose first page would render
    # a non-positive printed number must fail at IMPORT, which is the earliest
    # point the inputs exist. Executed as a fresh namespace so the real module
    # is untouched.
    src = io.open(os.path.join(BACKEND, "printed_pages.py"), encoding="utf-8").read()
    mutations = [
        ("offset=88,", "offset=200,"),          # printed page would be -110
        ("file_page_first=90,", "file_page_first=1,"),
        ("file_page_last=959,", "file_page_last=1,"),  # empty domain
    ]
    for old, new in mutations:
        assert src.count(old) == 1, (old, src.count(old))
        mutated = src.replace(old, new)
        try:
            exec(compile(mutated, "<mutated printed_pages>", "exec"), {"__name__": "m"})
        except AssertionError as exc:
            assert "D-009" in str(exc), (old, exc)
        else:
            raise AssertionError(
                "import-time guard did not fire for mutation %r -> %r" % (old, new))
    # Green before and after: the unmutated source still imports clean.
    exec(compile(src, "<printed_pages>", "exec"), {"__name__": "m"})
    assert len(mutations) == 3


if __name__ == "__main__":
    import traceback
    fns = [v for k, v in sorted(globals().items())
           if k.startswith("test_") and callable(v)]
    # Pinned, per the house rule that a hand-rolled suite must assert its own
    # check count: an exception at import or a test lost to an edit would
    # otherwise shrink the run silently.
    EXPECTED_TEST_COUNT = 29
    assert len(fns) == EXPECTED_TEST_COUNT, \
        "collected %d tests, expected %d" % (len(fns), EXPECTED_TEST_COUNT)
    p = f = 0
    for fn in fns:
        try:
            fn(); p += 1; print("  PASS %s" % fn.__name__)
        except Exception:
            f += 1; print("  FAIL %s" % fn.__name__); traceback.print_exc()
    print("\n%d/%d passed" % (p, p + f))
    raise SystemExit(1 if f else 0)
