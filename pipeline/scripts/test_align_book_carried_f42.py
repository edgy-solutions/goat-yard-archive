"""F42: verse markers that stand before a new book's first chapter heading (F37 held them, book unknown),
on a page that follows the last page of the book before.

Shape (vol.1 file page 794, made-up names here): the page ends one book with "Ver. 33." and "Ver. 34.", then
the title of the next book and its "CHAP. I.". Its metadata is the new book, chapter 1. The page before ends
the old book's chapter in force (its verse field ends at 32). f42_carried_book(current, previous, marker_nums,
lengths) returns (previous book, previous chapter in force) when the previous page has another book, a
parseable verse field with every marker above its last verse, and every marker a verse of that chapter in the
KJV table. extract_verses reads the page before from its files (the F41 page-info cache), so the result does
not depend on run order and no file is changed. Where the rule returns None, F37's hold and ERROR are as before.

Plain script (no pytest). Does NOT import align_verses (it imports baml_client and calls load_dotenv):
the stand-in object comes from load_stub of test_align_chapter_mid_page_f29.py, loaded with importlib.
All page texts here are made up, in plain English words, with made-up book names and a made-up KJV table.

Run:  .venv/bin/python -B -I pipeline/scripts/test_align_book_carried_f42.py
Env:  ALIGN_SRC=<path> tests another copy of align_verses.py (mutant proofs).
"""
import asyncio
import importlib.util
import json
import logging
import os
import pathlib
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_PATH = os.environ.get("ALIGN_SRC") or os.path.join(HERE, "align_verses.py")
EXPECTED_CHECKS = 50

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


# made-up KJV table
TABLE = {"LEVX": {26: 46, 27: 34}, "NUMX": {1: 54, 2: 34}, "OTHERX": {1: 10}}


def C(book, chapter="1", vf="1"):
    return {"page": 6, "book": book, "chapter": chapter, "verse_field": vf, "has_heading": False,
            "last_heading": None}


def P(book, chapter, vf, head=False, last=None, page=5):
    return {"page": page, "book": book, "chapter": chapter, "verse_field": vf, "has_heading": head,
            "last_heading": last}


def main():
    t29 = load_f29_module()
    new_src = open(NEW_PATH, encoding="utf-8").read()
    t29.MODULE_NAMES = t29.MODULE_NAMES + ("RAW_CHAPTER_HEAD_RE", "RAW_HEADLIKE_RE", "raw_chapter_heads",
                                           "raw_unparsed_headlike", "F41_MARKER_RE", "F41_WALK_LIMIT",
                                           "f41_carried_chapter", "f42_previous_last", "f42_carried_book")
    t29.METHODS = t29.METHODS + ("extract_verses", "load_metadata", "load_markdown", "load_raw_read")
    try:
        new = t29.load_stub(new_src)
    except AssertionError as e:
        print(f"FAIL: the module functions or methods could not be read from {NEW_PATH}: {e}")
        print("checks 0, failures 1")
        sys.exit(1)
    ns = new.ns
    ns["json"] = json
    ns["asyncio"] = asyncio
    ns["get_kjv_lengths"] = lambda: TABLE
    f42 = ns["f42_carried_book"]

    # ---- a. the page-794 shape
    r, why = f42(C("NUMX"), P("LEVX", "27", "30-32", page=5), [33, 34], TABLE)
    check(r == ("LEVX", 27), f"a: the page-794 shape gives (LEVX, 27): {r}")
    check("F42" in why and "LEVX" in why and "27" in why and "32" in why, f"a: the reason names rule, book, chapter, last verse: {why}")
    r, _ = f42(C("NUMX"), P("LEVX", 27, "30-32"), [33], TABLE)
    check(r == ("LEVX", 27), "a: an int chapter and one marker also work")
    r, _ = f42(C("NUMX"), P("LEVX", "27", "32"), [33, 34], TABLE)
    check(r == ("LEVX", 27), "a: a single-number verse field works")

    # ---- b. the previous page has a heading whose last heading differs from its metadata chapter
    r, why = f42(C("NUMX"), P("LEVX", "27", "1-32", head=True, last=26), [33, 34], TABLE)
    check(r is None and "26" in why and "27" in why, f"b: heading 26 with metadata 27 holds, the reason names both: {why}")
    r, _ = f42(C("NUMX"), P("LEVX", "26", "1-32", head=True, last=27), [33, 34], TABLE)
    check(r is None, f"b: heading 27 with metadata 26 holds: {r}")
    r, _ = f42(C("NUMX"), P("LEVX", "27", "1-32", head=True, last=27), [33, 34], TABLE)
    check(r == ("LEVX", 27), f"b: heading 27 with metadata 27 is labelled: {r}")
    r, _ = f42(C("NUMX"), P("LEVX", "27", "1-32", head=True, last="x"), [33, 34], TABLE)
    check(r is None, f"b: a heading that is not a number holds: {r}")
    r, _ = f42(C("NUMX"), P("LEVX", "27", "1-32", head=True, last=None), [33, 34], TABLE)
    check(r is None, f"b: a heading with no number holds: {r}")
    r, _ = f42(C("NUMX"), P("LEVX", "27", "1-32", head=False, last=26), [33, 34], TABLE)
    check(r == ("LEVX", 27), "b: without a heading the metadata chapter is used")

    # ---- c. a marker not above the previous last verse
    r, _ = f42(C("NUMX"), P("LEVX", "27", "30-33"), [33, 34], TABLE)
    check(r is None, "c: marker 33 is not above last verse 33: None")
    r, _ = f42(C("NUMX"), P("LEVX", "27", "30-32"), [34, 31], TABLE)
    check(r is None, "c: one marker (31) below the last verse among others: None")

    # ---- d. a marker impossible in that chapter
    r, _ = f42(C("NUMX"), P("LEVX", "27", "30-32"), [33, 35], TABLE)
    check(r is None, "d: marker 35 is not a verse of LEVX 27 (34 verses): None")
    r, _ = f42(C("NUMX"), P("LEVX", "99", "30-32"), [33], TABLE)
    check(r is None, "d: the chapter does not exist in the book: None")

    # ---- e. the same book on the previous page
    r, _ = f42(C("LEVX"), P("LEVX", "27", "30-32"), [33, 34], TABLE)
    check(r is None, "e: same book: None")

    # ---- f. the previous page missing or without metadata
    r, _ = f42(C("NUMX"), None, [33, 34], TABLE)
    check(r is None, "f: previous missing: None")
    r, _ = f42(C("NUMX"), {}, [33, 34], TABLE)
    check(r is None, "f: previous empty: None")
    r, _ = f42(C("NUMX"), P(None, "27", "30-32"), [33, 34], TABLE)
    check(r is None, "f: previous without a book: None")
    r, _ = f42(C("NUMX"), P("LEVX", None, "30-32"), [33, 34], TABLE)
    check(r is None, "f: previous without a chapter: None")
    r, _ = f42(C("NUMX"), P("LEVX", "twenty", "30-32"), [33, 34], TABLE)
    check(r is None, "f: previous chapter not a number: None")

    # ---- g. a verse field with ":" (or none)
    r, _ = f42(C("NUMX"), P("LEVX", "27", "27:30-32"), [33, 34], TABLE)
    check(r is None, "g: verse field with a colon: None")
    r, _ = f42(C("NUMX"), P("LEVX", "27", ""), [33, 34], TABLE)
    check(r is None, "g: empty verse field: None")
    r, _ = f42(C("NUMX"), P("LEVX", "27", None), [33, 34], TABLE)
    check(r is None, "g: missing verse field: None")

    # ---- h. lengths None
    r, _ = f42(C("NUMX"), P("LEVX", "27", "30-32"), [33, 34], None)
    check(r is None, "h: no KJV table: None")

    # ---- i. an empty marker list
    r, _ = f42(C("NUMX"), P("LEVX", "27", "30-32"), [], TABLE)
    check(r is None, "i: no markers: None")

    # ---- j. a book absent from the KJV table
    r, _ = f42(C("NUMX"), P("NOSUCH", "27", "30-32"), [33, 34], TABLE)
    check(r is None, "j: the previous book is not in the table: None")

    # ---- k. through extract_verses, with synthetic page files
    cap = Capture()
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    try:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            new.extracted_dir = d
            old_cwd = os.getcwd()
            os.chdir(td)  # extract_verses_regex writes debug_missing_verses.txt in the cwd

            def page(n, book, chapter, vf, body):
                (d / f"page{n}_image1_metadata.json").write_text(
                    json.dumps({"book_name": book, "chapter": chapter, "verse": vf}), encoding="utf-8")
                (d / f"page{n}_image1.md").write_text(body, encoding="utf-8")

            body_prev = "Ver. 30. aa bb\nVer. 31. cc dd\nVer. 32. ee ff"
            body = ("Ver. 33. gg hh\nVer. 34. ii jj\n\nNUMX.\n\nCHAP. I.\n\nVer. 1. kk ll\nVer. 2. mm nn")
            page(5, "LEVX", "27", "30-32", body_prev)
            page(6, "NUMX", "1", "1", body)
            before = {p.name: p.read_bytes() for p in d.iterdir()}
            cap.records.clear()
            out = new.extract_verses(body, "page6_image1")
            refs = [v["verse_ref"] for v in out]
            f42w = [r for r in cap.records if r.levelno == logging.WARNING and "[F42]" in r.getMessage()]
            f37e = [r for r in cap.records if r.levelno == logging.ERROR and "[F37]" in r.getMessage()]
            check(refs == ["LEVX 27:33", "LEVX 27:34", "NUMX 1:1", "NUMX 1:2"],
                  f"k: the markers before the heading take LEVX 27, those after are untouched: {refs}")
            check(len(f42w) == 1, f"k: one [F42] WARNING: {len(f42w)}")
            m42 = f42w[0].getMessage() if f42w else ""
            check("page6_image1" in m42 and "[33, 34]" in m42 and "LEVX 27" in m42 and "first heading" in m42,
                  f"k: the warning names page, verses, book and chapter: {m42}")
            check(not f37e, f"k: no [F37] error: {len(f37e)}")
            check(not [r for r in cap.records if r.levelno >= logging.ERROR], "k: no ERROR at all")
            check({p.name: p.read_bytes() for p in d.iterdir()} == before, "k: no file is changed")
            check("_f42_previous" not in new.__dict__, "k: the reader is not left on the object")

            # the page before is read once per aligner (the cache), also over two pages
            lm_calls = []
            orig_lm = new.load_markdown
            new.load_markdown = lambda name, **kw: (lm_calls.append(name), orig_lm(name, **kw))[1]
            new.__dict__.pop("_f41_cache", None)
            new.extract_verses(body, "page6_image1")
            new.extract_verses(body, "page6_image1")
            check(lm_calls.count("page5_image1") == 1, f"k: page 5 is read once over two runs: {lm_calls.count('page5_image1')}")
            new.load_markdown = orig_lm

            # a page whose markers are after the heading only: the rule is not asked
            page(8, "NUMX", "1", "1-2", "CHAP. I.\n\nVer. 1. kk ll\nVer. 2. mm nn")
            cap.records.clear()
            out = new.extract_verses("CHAP. I.\n\nVer. 1. kk ll\nVer. 2. mm nn", "page8_image1")
            check([v["verse_ref"] for v in out] == ["NUMX 1:1", "NUMX 1:2"]
                  and not [r for r in cap.records if "[F42]" in r.getMessage()],
                  "k: a page with no marker before its heading is as before, no [F42]")

            # ---- l. the rule refuses: F37's hold and ERROR are as before
            page(5, "LEVX", "27", "30-33", "Ver. 30. aa bb\nVer. 33. ee ff")  # 33 is not above its last verse
            new.__dict__.pop("_f41_cache", None)
            cap.records.clear()
            out = new.extract_verses(body, "page6_image1")
            refs = [v["verse_ref"] for v in out]
            f42w = [r for r in cap.records if "[F42]" in r.getMessage()]
            f37e = [r for r in cap.records if r.levelno == logging.ERROR and "[F37]" in r.getMessage()]
            check(refs[:2] == ["NUMX FILEPAGE6:33", "NUMX FILEPAGE6:34"], f"l: the markers stay held: {refs}")
            check(len(f37e) == 2 and "its book is not known from this page" in f37e[0].getMessage(),
                  f"l: the F37 ERROR is logged for each marker: {len(f37e)}")
            check(not f42w, "l: no [F42] record when the rule refuses")

            # the page before is of the same book: refuses
            page(5, "NUMX", "27", "30-32", body_prev)
            new.__dict__.pop("_f41_cache", None)
            cap.records.clear()
            out = new.extract_verses(body, "page6_image1")
            check([v["verse_ref"] for v in out][:2] == ["NUMX FILEPAGE6:33", "NUMX FILEPAGE6:34"],
                  "l: the page before is the same book: held")

            # no file for the page before: refuses
            (d / "page5_image1_metadata.json").unlink()
            new.__dict__.pop("_f41_cache", None)
            cap.records.clear()
            out = new.extract_verses(body, "page6_image1")
            check([v["verse_ref"] for v in out][:2] == ["NUMX FILEPAGE6:33", "NUMX FILEPAGE6:34"]
                  and len([r for r in cap.records if r.levelno == logging.ERROR and "[F37]" in r.getMessage()]) == 2,
                  "l: no metadata for the page before: held, F37 ERROR as before")

            # a first file page (no page before): refuses
            page(1, "NUMX", "1", "1", body)
            new.__dict__.pop("_f41_cache", None)
            out = new.extract_verses(body, "page1_image1")
            check([v["verse_ref"] for v in out][:2] == ["NUMX FILEPAGE1:33", "NUMX FILEPAGE1:34"],
                  "l: page 1 has no page before: held")
            # the page-1 guard: a stray page0 file must never be read or used for page 1
            page(0, "LEVX", "27", "30-32", body_prev)
            new.__dict__.pop("_f41_cache", None)
            lm_calls = []
            orig_lm = new.load_markdown
            new.load_markdown = lambda name, **kw: (lm_calls.append(name), orig_lm(name, **kw))[1]
            out = new.extract_verses(body, "page1_image1")
            new.load_markdown = orig_lm
            check([v["verse_ref"] for v in out][:2] == ["NUMX FILEPAGE1:33", "NUMX FILEPAGE1:34"]
                  and "page0_image1" not in lm_calls,
                  f"l: page 1 never reads a page0 file: {lm_calls}")

            # an exception in the F41 walk leaves no reader on the aligner
            page(7, "NUMX", "1", "1", "Ver. 1. aa bb")  # no heading: the F41 walk runs
            page(6, "NUMX", "1", "1", "Ver. 1. aa bb")
            orig_kjv = ns["get_kjv_lengths"]

            def _boom():
                raise RuntimeError("boom")
            ns["get_kjv_lengths"] = _boom
            new.__dict__.pop("_f41_cache", None)
            raised = False
            try:
                new.extract_verses("Ver. 1. aa bb", "page7_image1")
            except RuntimeError:
                raised = True
            ns["get_kjv_lengths"] = orig_kjv
            check(raised and "_f42_previous" not in new.__dict__, "l: an exception in the F41 walk leaves no reader set")

            # a direct call of extract_verses_regex (no reader): as before
            cap.records.clear()
            out = new.extract_verses_regex(body, {"book_name": "NUMX", "chapter": "1", "verse": "1"}, "page6_image1")
            check([v["verse_ref"] for v in out][:2] == ["NUMX FILEPAGE6:33", "NUMX FILEPAGE6:34"],
                  "l: a direct call without the reader: held")

            # a marker after the heading is never relabelled, even when the rule applies
            page(5, "LEVX", "27", "30-32", body_prev)
            new.__dict__.pop("_f41_cache", None)
            out = new.extract_verses(body, "page6_image1")
            check([v["verse_ref"] for v in out][2:] == ["NUMX 1:1", "NUMX 1:2"],
                  "l: the markers after the heading keep the new book")

            # ---- m. round 2: the spillover before the first held marker
            def run_sp(text):
                new.__dict__.pop("_f41_cache", None)
                cap.records.clear()
                o = [v["verse_ref"] for v in new.extract_verses(text, "page6_image1")]
                return (o, [r for r in cap.records if "[F42]" in r.getMessage()],
                        [r for r in cap.records if r.levelno == logging.ERROR and "[F37]" in r.getMessage()])

            tail = "the end of the thirty second verse here\n\n"
            tail_head = "NUMX.\n\nCHAP. I.\n\nVer. 1. kk ll\nVer. 2. mm nn"
            lm_calls = []
            orig_lm = new.load_markdown
            new.load_markdown = lambda name, **kw: (lm_calls.append(name), orig_lm(name, **kw))[1]
            o, w, e = run_sp(tail + "Ver. 33. gg hh\nVer. 34. ii jj\n\n" + tail_head)
            new.load_markdown = orig_lm
            check(o == ["LEVX 27:32", "LEVX 27:33", "LEVX 27:34", "NUMX 1:1", "NUMX 1:2"],
                  f"m: contiguous spillover is labelled LEVX 27:32: {o}")
            check(len(w) == 1 and not e and lm_calls.count("page5_image1") == 1,
                  f"m: one [F42] warning, no F37 error, page 5 read once: {len(w)} {len(e)} {lm_calls.count('page5_image1')}")
            o, w, e = run_sp(tail + "Ver. 34. ii jj\n\n" + tail_head)
            check(o[:2] == ["NUMX 1 FILEPAGE6", "LEVX 27:34"] and len(w) == 1 and not e,
                  f"m: first marker 34 after last verse 32: spillover stays unplaced, marker labelled: {o}")
            page(5, "NUMX", "27", "30-32", body_prev)  # the rule declines: the same book
            o, w, e = run_sp(tail + "Ver. 33. gg hh\nVer. 34. ii jj\n\n" + tail_head)
            check(o[:3] == ["NUMX 1 FILEPAGE6", "NUMX FILEPAGE6:33", "NUMX FILEPAGE6:34"] and not w and len(e) == 2,
                  f"m: the rule declines: spillover unplaced, markers held: {o}")
            page(5, "LEVX", "27", "30-32", body_prev)
            check(ns["f42_previous_last"](P("LEVX", "27", "30-32")) == 32
                  and ns["f42_previous_last"](P("LEVX", "27", "27:30-32")) is None
                  and ns["f42_previous_last"](None) is None, "m: f42_previous_last: last verse, None on a colon or no page")
            os.chdir(old_cwd)
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)

    if checks != EXPECTED_CHECKS:
        print(f"FAIL: expected {EXPECTED_CHECKS} checks, ran {checks}")
        print(f"checks {checks}, failures {failures + 1}")
        sys.exit(1)
    print(f"checks {checks}, failures {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
