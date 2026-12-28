"""F39: chapter heading numbers come from the raw read; F29 step 2 does not count markers step 3 places.

Page text comes from the normalized rewrite (<page>_normalized.md) when it exists. The rewrite sometimes
renumbers a chapter heading or adds one. Now extract_verses_regex takes the raw vision read (raw_text) and
(A) gives each normalized heading the raw number (same count), or drops a normalized heading whose number is
not in the raw read (different count); (B) F29 step 2 counts only the markers step 3 cannot place.

Plain script (no pytest). Does NOT import align_verses (it imports baml_client and calls load_dotenv):
the stand-in object comes from load_stub of test_align_chapter_mid_page_f29.py, loaded with importlib.
BASE = `git show 3f21e47:pipeline/scripts/align_verses.py` (the F38 fix, before this change).
All page texts here are made up, in plain English words, with made-up book names.

Run:  .venv/bin/python -B -I pipeline/scripts/test_align_heading_numbers_f39.py
Env:  ALIGN_SRC=<path> tests another copy of align_verses.py (mutant proofs).
"""
import importlib.util
import logging
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_PATH = os.environ.get("ALIGN_SRC") or os.path.join(HERE, "align_verses.py")
BASE_COMMIT = "3f21e47"
EXPECTED_CHECKS = 47

checks = 0
failures = 0


def check(cond, label):
    global checks, failures
    checks += 1
    if cond:
        print(f"PASS: {label}")
    else:
        failures += 1
        print(f"FAIL: {label}")


def load_f29_module():
    spec = importlib.util.spec_from_file_location("t29", os.path.join(HERE, "test_align_chapter_mid_page_f29.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


def run(stub, text, chapter, verse, raw="OMIT", page="page12_image1", book="BOOKX"):
    """Returns (full output, ERROR records, WARNING records). raw="OMIT" leaves the argument out."""
    md = {"book_name": book, "chapter": chapter, "verse": verse}
    cap = Capture()
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    try:
        if raw == "OMIT":
            out = stub.extract_verses_regex(text, md, page)
        else:
            out = stub.extract_verses_regex(text, md, page, raw_text=raw)
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
    pick = lambda lv: [r for r in cap.records if r.levelno == lv]
    return out, pick(logging.ERROR), pick(logging.WARNING)


def refs_of(out):
    return [v["verse_ref"] for v in out]


def f39(records):
    return [r for r in records if "[F39]" in r.getMessage()]


def main():
    t29 = load_f29_module()
    new_src = open(NEW_PATH, encoding="utf-8").read()
    base_src = subprocess.run(
        ["git", "show", f"{BASE_COMMIT}:pipeline/scripts/align_verses.py"],
        cwd=HERE, check=True, capture_output=True, text=True).stdout
    base = t29.load_stub(base_src, need_module=False)  # the original names: the base has no F39 code
    t29.MODULE_NAMES = t29.MODULE_NAMES + ("RAW_CHAPTER_HEAD_RE", "RAW_HEADLIKE_RE", "raw_chapter_heads",
                                           "raw_unparsed_headlike")
    t29.METHODS = t29.METHODS + ("load_raw_read",)
    try:
        new = t29.load_stub(new_src)
    except AssertionError as e:
        print(f"FAIL: the module functions or methods could not be read from {NEW_PATH}: {e}")
        print("checks 0, failures 1")
        sys.exit(1)
    ns = new.ns
    ns["get_kjv_lengths"] = lambda: None  # no real Bible lookup
    base.ns["get_kjv_lengths"] = lambda: None

    # ---- a. same count, renumbered
    txt = "Ver. 30. aa bb\nVer. 31. cc dd\n# Chapter 3\nVer. 1. ee ff"
    raw = "Ver. 30. aa bb\nVer. 31. cc dd\nCHAP. IV.\nVer. 1. ee ff"
    out, errs, warns = run(new, txt, 4, "30-31", raw=raw)
    check(refs_of(out) == ["BOOKX 3:30", "BOOKX 3:31", "BOOKX 4:1"], f"a: labels follow chapter 4: {refs_of(out)}")
    check(len(f39(warns)) == 1 and "3" in f39(warns)[0].getMessage() and "4" in f39(warns)[0].getMessage()
          and "page12_image1" in f39(warns)[0].getMessage(), "a: one [F39] WARNING naming the page, old and new number")
    o_none = run(new, txt, 4, "30-31", raw=None)[0]
    check(refs_of(o_none) == ["BOOKX 4:30", "BOOKX 4:31", "BOOKX 3:1"], f"a: without the raw read the printed 3 is trusted: {refs_of(o_none)}")
    check(not errs, "a: no ERROR")

    # ---- b. an extra normalized heading not in the raw read is dropped
    txt = "Ver. 30. aa bb\n# Chapter 5\nVer. 1. cc dd\n# Chapter 6\nVer. 2. ee ff"
    raw = "Ver. 30. aa bb\nCHAP. V.\nVer. 1. cc dd\nVer. 2. ee ff"
    out, errs, warns = run(new, txt, 4, "30-30", raw=raw)
    check(refs_of(out) == ["BOOKX 4:30", "BOOKX 5:1", "BOOKX 5:2"], f"b: labels as if the extra heading were absent: {refs_of(out)}")
    check(len(f39(warns)) == 1 and "6" in f39(warns)[0].getMessage(), "b: one [F39] WARNING naming the dropped heading 6")
    r_b = refs_of(run(new, txt, 4, "30-30", raw=None)[0])
    check(r_b == ["BOOKX 4:30", "BOOKX 5:1", "BOOKX 6:2"], f"b: without the raw read the extra heading 6 is trusted: {r_b}")

    # ---- c. the raw read has no heading: nothing changes
    raw_nohead = "Ver. 30. aa bb\nVer. 31. cc dd\nVer. 1. ee ff"
    txt = "Ver. 30. aa bb\nVer. 31. cc dd\n# Chapter 3\nVer. 1. ee ff"
    o_c, _, w_c = run(new, txt, 4, "30-31", raw=raw_nohead)
    o_n, _, _ = run(new, txt, 4, "30-31", raw=None)
    check(o_c == o_n, "c: raw read with no heading: output identical to raw_text=None")
    check(not f39(w_c), "c: no [F39] WARNING")

    # ---- d. raw_text None: identical to leaving the argument out (full chunk lists)
    for t, m, v in ((txt, 4, "30-31"), ("Ver. 1. aa bb\nVer. 2. cc dd", 4, "1-2"),
                    ("Ver. 30. aa\n# Chapter 5\nVer. 1. bb\n# Chapter 6\nVer. 2. cc", 4, "30-30")):
        check(run(new, t, m, v, raw=None)[0] == run(new, t, m, v)[0], f"d: raw_text None equals no argument ({t[:12]!r})")
    check(run(new, txt, 4, "30-31")[0] == run(base, txt, 4, "30-31")[0], "d: no argument equals the base output")

    # ---- e. raw heading forms
    rh = ns["raw_chapter_heads"]
    for f in ("C H A P. IV.", "**CHAP. IV.**", "CHAPTER IV.", "CHAP IV.", "## C H A P. IV.", "**C H A P. IV.**",
              "# Chapter 4", "CHAP. IV.", "# CHAPTER IV."):
        check(rh("alpha\n" + f + "\nbeta") == [4], f"e: {f!r} is chapter 4")
    check(rh("CHAP. IV.\nCHAP. IV.\nCHAP. V.\nCHAP. IV.") == [4, 5, 4], "e: consecutive equal numbers collapse")
    raw = "Ver. 30. aa bb\nVer. 31. cc dd\nC H A P. IV.\nVer. 1. ee ff"
    out, errs, warns = run(new, "Ver. 30. aa bb\nVer. 31. cc dd\n# Chapter 3\nVer. 1. ee ff", 4, "30-31", raw=raw)
    check(refs_of(out) == ["BOOKX 3:30", "BOOKX 3:31", "BOOKX 4:1"], f"e: the spaced raw heading renumbers: {refs_of(out)}")

    # ---- f. a running head and prose are not headings
    check(rh("CH. XV. V. 20, 21.\nalpha") == [], "f: the running head 'CH. XV. V. 20, 21.' is not a heading")
    check(rh("as the Chapter IV. says, and CHAP. V. too") == [], "f: 'Chapter' / 'CHAP.' inside a prose line is not a heading")
    check(ns["raw_unparsed_headlike"]("CH. XV. V. 20, 21.\nsee the Chapter IV. here") == [],
          "f: neither line is heading-like")
    out, errs, warns = run(new, "Ver. 30. aa bb\nVer. 31. cc dd\n# Chapter 3\nVer. 1. ee ff", 4, "30-31",
                           raw="CH. XV. V. 20, 21.\nVer. 30. aa bb")
    check(out == o_n and not f39(warns), "f: a raw read with only a running head changes nothing")

    # ---- g. an unparsable heading-like raw line
    raw = "Ver. 30. aa bb\nCHAP. IV.\nCHAP. the fifth\nVer. 1. ee ff"
    out, errs, warns = run(new, "Ver. 30. aa bb\nVer. 31. cc dd\n# Chapter 3\nVer. 1. ee ff", 4, "30-31", raw=raw)
    check(out == o_n, "g: nothing changed when a heading-like raw line is not understood")
    check(len(f39(warns)) == 1 and "page12_image1" in f39(warns)[0].getMessage(), "g: one [F39] WARNING naming the page")

    # ---- k1 (round 2). the raw read has MORE headings than the normalized text: different count, drop rule
    # normalized heading 6 is among the raw numbers [5, 6]: kept as 6 (a "same count" zip would turn it into 5)
    out, errs, warns = run(new, "Ver. 30. aa bb\n# Chapter 6\nVer. 1. cc dd", 5, "30-30",
                           raw="Ver. 30. aa bb\nCHAP. V.\nVer. 1. xx\nCHAP. VI.\nVer. 1. cc dd")
    check(refs_of(out) == ["BOOKX 5:30", "BOOKX 6:1"], f"k1: raw has more headings, the normalized 6 is kept: {refs_of(out)}")
    check(not f39(warns), "k1: no [F39] WARNING when nothing is dropped")
    # equal count, raw [7] against normalized [6] (differing sets): the heading takes the raw number
    out, errs, warns = run(new, "Ver. 30. aa bb\n# Chapter 6\nVer. 1. cc dd", 6, "30-30",
                           raw="Ver. 30. aa bb\nCHAP. VII.\nVer. 1. cc dd")
    check(refs_of(out) == ["BOOKX 6:30", "BOOKX 7:1"], f"k1: equal count, differing sets: the raw number by order: {refs_of(out)}")

    # ---- k2 (round 2). two headings, equal count, distinct raw numbers: each takes its own raw number in order
    out, errs, warns = run(new, "Ver. 30. aa\n# Chapter 3\nVer. 1. bb\n# Chapter 4\nVer. 2. cc", 4, "30-30",
                           raw="Ver. 30. aa\nCHAP. IV.\nVer. 1. bb\nCHAP. V.\nVer. 2. cc")
    check(refs_of(out) == ["BOOKX 3:30", "BOOKX 4:1", "BOOKX 5:2"], f"k2: normalized [3, 4], raw [4, 5]: {refs_of(out)}")
    check(len(f39(warns)) == 2, "k2: two [F39] WARNINGs, one per renumbered heading")

    # ---- h and i. step 2 (a tiny made-up KJV table; chapter -> last verse)
    table = {"BOOKX": {1: 30, 2: 25, 3: 24, 4: 26, 5: 32, 6: 22, 7: 24, 8: 22, 9: 29}}
    ns["get_kjv_lengths"] = lambda: table
    base.ns["get_kjv_lengths"] = lambda: table
    # meta 6, heading 6: reading B (top 5, then 6). Verse 23 after the heading is impossible in 6 (22 verses)
    # but possible in 5 (32): step 3 places it in chapter 5. Reading A (top 6, then 7) fits every marker.
    p = "Ver. 20. aa bb\n# Chapter 6\nVer. 1. cc dd\nVer. 23. ee ff"
    out, errs, warns = run(new, p, 6, "20-20")
    check(refs_of(out) == ["BOOKX 5:20", "BOOKX 6:1", "BOOKX 5:23"], f"h: step 2 does not switch for a marker step 3 places: {refs_of(out)}")
    check(not [w for w in warns if "conflicts" in w.getMessage()], "h: no step 2 conflict WARNING")
    out_b, _, warns_b = run(base, p, 6, "20-20")
    check(refs_of(out_b) == ["BOOKX 6:20", "BOOKX 7:1", "BOOKX 7:23"]
          and any("conflicts" in w.getMessage() for w in warns_b),
          f"h: the base switched the reading only because of that marker: {refs_of(out_b)}")
    # i. an impossible marker that step 3 cannot place (no heading before it): step 2 still switches
    p730 = "Ver. 30. alpha beta\nVer. 31. gamma delta\n# Chapter 5\nVer. 1. epsilon zeta"
    out, errs, warns = run(new, p730, 5, "30-31")
    check(refs_of(out) == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6:1"] and not errs
          and any("conflicts" in w.getMessage() for w in warns), f"i: step 2 still switches: {refs_of(out)}")
    # a marker after a heading, impossible in both chapters (step 3 cannot place it): still counted
    p2 = "Ver. 30. aa bb\nVer. 31. cc dd\n# Chapter 5\nVer. 1. ee ff\nVer. 40. gg hh"
    out, errs, warns = run(new, p2, 5, "30-31")
    out_b2, _, _ = run(base, p2, 5, "30-31")
    check(out == out_b2, "i: a marker impossible in every chapter gives the base output")
    # k3 (round 2). a marker after the SECOND heading that step 3 places with the chapter before that heading
    # (hc[0], not the page-top chapter). Reading B: top 2 (5 verses), headings 3 (20), 4 (8). Verse 15 after heading 4
    # is impossible in 4, impossible in the top chapter 2, possible in 3. Reading A (top 3, headings 4, 5 (20)) fits all.
    table2 = {"BOOKX": {1: 10, 2: 5, 3: 20, 4: 8, 5: 20}}
    ns["get_kjv_lengths"] = lambda: table2
    base.ns["get_kjv_lengths"] = lambda: table2
    p3 = "Ver. 3. aa bb\n# Chapter 3\nVer. 1. cc dd\n# Chapter 4\nVer. 15. ee ff"
    out, errs, warns = run(new, p3, 3, "3-3")
    check(refs_of(out) == ["BOOKX 2:3", "BOOKX 3:1", "BOOKX 3:15"] and not errs,
          f"k3: the marker after the second heading is placed by hc[0]; step 2 keeps reading B: {refs_of(out)}")
    check(not [w for w in warns if "conflicts" in w.getMessage()], "k3: no step 2 conflict WARNING")
    out_b3, _, warns_b3 = run(base, p3, 3, "3-3")
    check(refs_of(out_b3) == ["BOOKX 3:3", "BOOKX 4:1", "BOOKX 5:15"] and any("conflicts" in w.getMessage() for w in warns_b3),
          f"k3: the base switched to reading A: {refs_of(out_b3)}")
    ns["get_kjv_lengths"] = lambda: None
    base.ns["get_kjv_lengths"] = lambda: None

    # ---- j. load_raw_read
    with tempfile.TemporaryDirectory() as td:
        new.extracted_dir = pathlib.Path(td)
        check(new.load_raw_read("pageA_image1") is None, "j: no qwen folder: None")
        q = pathlib.Path(td) / "qwen_x"
        q.mkdir()
        (q / "pageA_image1.md").write_text("raw words", encoding="utf-8")
        check(new.load_raw_read("pageA_image1") is None, "j: raw file only, no normalized file: None")
        (q / "pageA_image1_normalized.md").write_text("normalized words", encoding="utf-8")
        check(new.load_raw_read("pageA_image1") == "raw words", "j: normalized file exists: the raw text")
        (q / "pageB_image1_normalized.md").write_text("normalized words", encoding="utf-8")
        check(new.load_raw_read("pageB_image1") is None, "j: normalized file but no raw file: None")

    if checks != EXPECTED_CHECKS:
        print(f"FAIL: expected {EXPECTED_CHECKS} checks, ran {checks}")
        print(f"checks {checks}, failures {failures + 1}")
        sys.exit(1)
    print(f"checks {checks}, failures {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
