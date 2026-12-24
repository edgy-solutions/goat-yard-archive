"""F41: a page with no chapter heading whose metadata chapter was read one too high, or a book's first page
that kept the chapter of the book before.

The metadata takes a page's chapter from the printed running head. On a run of pages with no heading the head
was read one chapter too high, so every verse took the wrong chapter. f41_carried_chapter(current, earlier,
marker_nums, lengths) walks the earlier pages (nearest first, at most 30) and returns the lower chapter (rule A)
or, for a book's first page whose chapter the book does not have, chapter 1 (rule B). extract_verses reads the
earlier pages' files, so the result does not depend on run order, and never changes a metadata file.

Plain script (no pytest). Does NOT import align_verses (it imports baml_client and calls load_dotenv):
the stand-in object comes from load_stub of test_align_chapter_mid_page_f29.py, loaded with importlib.
All page texts here are made up, in plain English words, with made-up book names and a made-up KJV table.

Run:  .venv/bin/python -B -I pipeline/scripts/test_align_chapter_carried_f41.py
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
EXPECTED_CHECKS = 62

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
TABLE = {"BOOKX": {40: 30, 41: 57, 42: 38, 43: 20}, "BOOKY": {1: 20, 2: 20}, "BOOKZ": {39: 30, 40: 30}}


def P(book, chapter, vf, head=False, last=None, page=None, first=None):
    return {"page": page, "book": book, "chapter": chapter, "verse_field": vf, "has_heading": head,
            "last_heading": last, "first_heading": first}


def main():
    t29 = load_f29_module()
    new_src = open(NEW_PATH, encoding="utf-8").read()
    t29.MODULE_NAMES = t29.MODULE_NAMES + ("RAW_CHAPTER_HEAD_RE", "RAW_HEADLIKE_RE", "raw_chapter_heads",
                                           "raw_unparsed_headlike", "F41_MARKER_RE", "F41_WALK_LIMIT",
                                           "f41_carried_chapter")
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
    f41_raw = ns["f41_carried_chapter"]

    def f41(cur, earlier, marks, lengths, later="OK"):
        """later="OK": one later page whose first heading is the current chapter (forward confirmation)."""
        if later == "OK":
            later = [P(cur.get("book"), cur.get("chapter"), "99", head=True, first=cur.get("chapter"), last=99)]
        return f41_raw(cur, earlier, marks, lengths, later)

    nums = lambda a, b: list(range(a, b + 1))

    # ---- a. a run like vol.1 349-352 (made-up book): the earlier page is chapter 41, the run has 42
    earlier = [P("BOOKX", 42, "28-31", page=351), P("BOOKX", 42, "24-27", page=350), P("BOOKX", 41, "20-23", page=349)]
    r, why = f41(P("BOOKX", 42, "32-38", page=352), earlier, nums(32, 38), TABLE)
    check(r == 41, f"a: the run gives chapter 41: {r}")
    check("rule A" in why and "351" in why and "349" in why, f"a: the reason names the rule and the pages: {why}")
    r, _ = f41(P("BOOKX", 42, "22-24", page=350), [P("BOOKX", 41, "20-21", page=349)], [22, 23, 24], TABLE)
    check(r == 41, "a: the first page of the run (one page back) gives 41")

    # ---- b. the walk through two same-chapter pages to the lower one
    r, _ = f41(P("BOOKX", 42, "30-31"), [P("BOOKX", 42, "25-29"), P("BOOKX", 42, "22-24"), P("BOOKX", 41, "20-21")],
               [30, 31], TABLE)
    check(r == 41, "b: two same-chapter pages walked, then the lower chapter")
    r, _ = f41(P("BOOKX", 42, "30-31"), [P("BOOKX", 42, "25-29"), P("BOOKX", 42, "22-24")], [30, 31], TABLE)
    check(r is None, "b: no lower page reached: None")
    r, _ = f41(P("BOOKX", 42, "30-31"), [], [30, 31], TABLE)
    check(r is None, "b: no earlier page: None")

    # ---- c. verse restart
    r, _ = f41(P("BOOKX", 42, "1-5"), [P("BOOKX", 41, "20-21")], nums(1, 5), TABLE)
    check(r is None, "c: the current page starts below the last verse before: None")
    r, _ = f41(P("BOOKX", 42, "30-31"), [P("BOOKX", 42, "25-29"), P("BOOKX", 42, "30-33"), P("BOOKX", 41, "20-21")],
               [30, 31], TABLE)
    check(r is None, "c: a restart deeper in the walk (the page before 25-29 ends at 33): None")
    r, _ = f41(P("BOOKX", 42, "21-22"), [P("BOOKX", 41, "20-21")], [21, 22], TABLE)
    check(r == 41, "c: the same verse shared by two pages is allowed")
    r, _ = f41(P("BOOKX", 42, "24-26"), [P("BOOKX", 41, "20-25")], [24, 25, 26], TABLE)
    check(r is None, "c: the current page starts exactly one verse below the earlier page's last verse: None")

    # ---- d. step of two chapters
    r, _ = f41(P("BOOKX", 43, "10-12"), [P("BOOKX", 41, "5-9")], [10, 11, 12], TABLE)
    check(r is None, "d: the page before is two chapters lower: None")
    r, _ = f41(P("BOOKX", 42, "10-12"), [P("BOOKX", 43, "5-9")], [10, 11, 12], TABLE)
    check(r is None, "d: the page before is a chapter higher: None")

    # ---- e. a marker impossible in the lower chapter
    r, _ = f41(P("BOOKX", 43, "10-12"), [P("BOOKX", 42, "5-9")], [10, 11, 39], TABLE)
    check(r is None, "e: marker 39 is not a verse of chapter 42 (38 verses): None")
    r, _ = f41(P("BOOKX", 43, "10-12"), [P("BOOKX", 42, "5-9")], [10, 11, 12], TABLE)
    check(r == 42, "e: the same page with possible markers: 42")

    # ---- f. the current page has a heading
    r, _ = f41(P("BOOKX", 42, "32-38", head=True, last=42), earlier, nums(32, 38), TABLE)
    check(r is None, "f: the current page has a heading: None")

    # ---- g. an earlier page with a heading
    r, _ = f41(P("BOOKX", 42, "10-12"), [P("BOOKX", 42, "5-9", head=True, last=41)], [10, 11, 12], TABLE)
    check(r == 41, "g: the earlier page's last heading is current - 1: 41")
    r, _ = f41(P("BOOKX", 42, "10-12"), [P("BOOKX", 41, "5-9", head=True, last=42)], [10, 11, 12], TABLE)
    check(r is None, "g: the earlier page's last heading is the current chapter: None")
    r, _ = f41(P("BOOKX", 42, "10-12"), [P("BOOKX", 41, "5-9", head=True, last=None)], [10, 11, 12], TABLE)
    check(r is None, "g: a heading page with no heading number: None")

    # ---- h. another book in the walk (rule A)
    r, _ = f41(P("BOOKX", 42, "30-31"), [P("BOOKX", 42, "25-29"), P("BOOKZ", 41, "20-21")], [30, 31], TABLE)
    check(r is None, "h: another book in the walk: None")
    r, _ = f41(P("BOOKX", 42, "30-31"), [P("BOOKX", 42, "25-29"), P(None, None, None)], [30, 31], TABLE)
    check(r is None, "h: a page with no metadata in the walk: None")

    # ---- i. rule B: a book's first page that kept the book before's chapter
    r, why = f41(P("BOOKY", 40, "1-5", page=629), [P("BOOKZ", 40, "20-30", page=628)], nums(1, 5), TABLE)
    check(r == 1 and "rule B" in why, f"i: BOOKY 40 after a BOOKZ page: 1 ({why})")
    r, _ = f41(P("BOOKY", 2, "1-5"), [P("BOOKZ", 40, "20-30")], nums(1, 5), TABLE)
    check(r is None, "i: BOOKY 2 after a BOOKZ page (the book has chapter 2): None")
    r, _ = f41(P("BOOKY", 40, "1-5", head=True, last=1), [P("BOOKZ", 40, "20-30")], nums(1, 5), TABLE)
    check(r is None, "i: rule B with a heading on the page: None")
    r, _ = f41(P("BOOKY", 40, "1-5"), [P("BOOKY", 40, "1-3")], nums(1, 5), TABLE)
    check(r is None, "i: rule B needs another book before: None")

    # ---- j. a verse field with ":"
    r, _ = f41(P("BOOKX", 42, "32-38"), [P("BOOKX", 41, "41:20-21")], nums(32, 38), TABLE)
    check(r is None, "j: the earlier page's verse field has a colon: None")
    r, _ = f41(P("BOOKX", 42, "42:32-38"), [P("BOOKX", 41, "20-21")], nums(32, 38), TABLE)
    check(r is None, "j: the current page's verse field has a colon: None")
    r, _ = f41(P("BOOKX", 42, ""), [P("BOOKX", 41, "20-21")], nums(32, 38), TABLE)
    check(r is None, "j: an empty verse field: None")

    # ---- k. no KJV table
    r, _ = f41(P("BOOKX", 42, "32-38"), [P("BOOKX", 41, "20-21")], nums(32, 38), None)
    check(r is None, "k: lengths None: None")
    # the book is not in the table (label_possible gives None, not False): not a possible verse, so None
    r, _ = f41(P("BOOKQ", 42, "32-38"), [P("BOOKQ", 41, "20-21")], nums(32, 38), TABLE)
    check(r is None, "k: the book is not in the KJV table (label_possible None): None")
    # the lower chapter is not in the book's table (label_possible gives False): None
    r, _ = f41(P("BOOKX", 40, "10-12"), [P("BOOKX", 39, "5-9")], [10, 11, 12], TABLE)
    check(r is None, "k: the lower chapter is not in the book's table: None")

    # ---- l. more than 30 pages walked
    same = [P("BOOKX", 42, "30-30") for _ in range(30)]
    r, _ = f41(P("BOOKX", 42, "30-31"), same + [P("BOOKX", 41, "20-21")], [30, 31], TABLE)
    check(r is None, "l: the lower page is the 31st: None")
    r, _ = f41(P("BOOKX", 42, "30-31"), same[:29] + [P("BOOKX", 41, "20-21")], [30, 31], TABLE)
    check(r == 41, "l: the lower page is the 30th: 41")

    # ---- n. forward confirmation (round 3)
    cur42 = P("BOOKX", 42, "25-28")
    back = [P("BOOKX", 41, "15-20")]
    mk = nums(25, 28)
    r, why = f41_raw(cur42, back, mk, TABLE, [P("BOOKX", 42, "29-30"), P("BOOKX", 42, "31-33", head=True, first=42, last=42)])
    check(r == 41 and "forward" in why and "back" in why, f"n: a heading numbered 42 after a same-chapter page confirms: {r} {why}")
    r, _ = f41_raw(cur42, back, mk, TABLE, [P("BOOKX", 43, "1-2", head=True, first=43, last=43)])
    check(r is None, "n: the next heading is cur + 1 (a real chapter start whose heading was missed): None")
    r, _ = f41_raw(cur42, back, mk, TABLE, [])
    check(r is None, "n: no later page: None")
    r, _ = f41_raw(cur42, back, mk, TABLE)
    check(r is None, "n: later omitted: None")
    r, _ = f41_raw(cur42, back, mk, TABLE, [P("BOOKX", 42, "29-30") for _ in range(30)])
    check(r is None, "n: no heading within the limit: None")
    heads = [P("BOOKX", 42, "29-30") for _ in range(29)] + [P("BOOKX", 42, "31-33", head=True, first=42, last=42)]
    r, _ = f41_raw(cur42, back, mk, TABLE, heads)
    check(r == 41, "n: the confirming heading is the 30th later page: 41")
    r, _ = f41_raw(cur42, back, mk, TABLE, heads[:29] + [P("BOOKX", 42, "29-30")] + heads[29:])
    check(r is None, "n: the confirming heading is the 31st later page: None")
    r, _ = f41_raw(cur42, back, mk, TABLE, [P("BOOKZ", 42, "29-30", head=True, first=42, last=42)])
    check(r is None, "n: another book forward: None")
    r, _ = f41_raw(cur42, back, mk, TABLE, [P("BOOKX", 42, "29-30"), P(None, None, None)])
    check(r is None, "n: a later page with no metadata: None")
    r, _ = f41_raw(cur42, back, mk, TABLE, [P("BOOKX", 43, "29-30"), P("BOOKX", 42, "31-33", head=True, first=42, last=42)])
    check(r is None, "n: a later page with no heading and another chapter, then a heading numbered 42: None")
    r, _ = f41_raw(cur42, back, mk, TABLE, [P("BOOKX", 42, "29-30", head=True, first=43, last=42)])
    check(r is None, "n: the FIRST heading counts, not the last (first 43, last 42): None")
    r, _ = f41_raw(cur42, back, mk, TABLE, [P("BOOKX", 42, "29-30", head=True, first=42, last=43)])
    check(r == 41, "n: the first heading 42, the last 43: 41")

    # ---- o. the walk compares each page with the page just after it
    r, _ = f41(P("BOOKX", 42, "30-31"), [P("BOOKX", 42, "25-29"), P("BOOKX", 42, "10-27"), P("BOOKX", 41, "5-9")],
               [30, 31], TABLE)
    check(r is None, "o: 25-29 then 10-27: the page before 25-29 ends above its start: None")

    # ---- p. rule B markers
    r, _ = f41(P("BOOKQ", 40, "1-5"), [P("BOOKZ", 40, "20-30")], [], TABLE)
    check(r is None, "p: rule B for a book not in the KJV table: None")
    r, _ = f41(P("BOOKY", 40, "15-18"), [P("BOOKZ", 40, "20-30")], nums(15, 25), TABLE)
    check(r is None, "p: rule B with a marker (25) impossible in chapter 1 (20 verses): None")

    # ---- m. through extract_verses, with synthetic page files
    cap = Capture()
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    try:
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            new.extracted_dir = d

            def page(n, chapter, vf, body, book="BOOKX"):
                (d / f"page{n}_image1_metadata.json").write_text(
                    json.dumps({"book_name": book, "chapter": chapter, "verse": vf}), encoding="utf-8")
                (d / f"page{n}_image1.md").write_text(body, encoding="utf-8")

            page(8, 41, "30-31", "Ver. 30. aa bb\nVer. 31. cc dd")
            page(9, 42, "32-34", "Ver. 32. ee ff\nVer. 33. gg hh\nVer. 34. ii jj")
            body = "Ver. 35. kk ll\nVer. 36. mm nn"
            page(10, 42, "35-36", body)
            page(11, 42, "37-38", "Ver. 37. oo pp\nVer. 38. qq rr")
            page(12, 42, "1-1", "# Chapter 42\nVer. 1. ss tt")  # the run ends at a heading numbered 42
            before = (d / "page10_image1_metadata.json").read_bytes()
            cap.records.clear()
            lm_calls = []
            orig_lm = new.load_markdown
            new.load_markdown = lambda name, **kw: (lm_calls.append(name), orig_lm(name, **kw))[1]
            out = new.extract_verses(body, "page10_image1")
            refs = [v["verse_ref"] for v in out]
            warns = [r.getMessage() for r in cap.records if r.levelno == logging.WARNING and "[F41]" in r.getMessage()]
            check(refs == ["BOOKX 41:35", "BOOKX 41:36"], f"m: the labels take chapter 41: {refs}")
            check(len(warns) == 1 and "page10_image1" in warns[0] and "42" in warns[0] and "41" in warns[0],
                  f"m: one [F41] WARNING naming the page and both chapters: {warns}")
            check((d / "page10_image1_metadata.json").read_bytes() == before, "m: the metadata file is not changed")
            out11 = new.extract_verses("Ver. 37. oo pp\nVer. 38. qq rr", "page11_image1")
            check([v["verse_ref"] for v in out11] == ["BOOKX 41:37", "BOOKX 41:38"]
                  and lm_calls.count("page9_image1") == 1,
                  f"m: the next page of the run also changes, and page 9 was read once in two walks: {lm_calls.count('page9_image1')}")
            new.load_markdown = orig_lm

            # nothing changes: the earlier pages are the same chapter all the way back (no lower page)
            page(20, 42, "30-31", "Ver. 30. aa bb\nVer. 31. cc dd")
            page(21, 42, "32-33", "Ver. 32. ee ff\nVer. 33. gg hh")
            cap.records.clear()
            out = new.extract_verses("Ver. 32. ee ff\nVer. 33. gg hh", "page21_image1")
            refs = [v["verse_ref"] for v in out]
            warns = [r.getMessage() for r in cap.records if "[F41]" in r.getMessage()]
            check(refs == ["BOOKX 42:32", "BOOKX 42:33"] and not warns, f"m: nothing changes: {refs}, {warns}")
            # the first page of the files: no earlier file, nothing changes
            cap.records.clear()
            out = new.extract_verses("Ver. 30. aa bb\nVer. 31. cc dd", "page20_image1")
            refs = [v["verse_ref"] for v in out]
            check(refs == ["BOOKX 42:30", "BOOKX 42:31"] and not [r for r in cap.records if "[F41]" in r.getMessage()],
                  f"m: no earlier file: nothing changes: {refs}")

            # ---- q. scenes with their own folders (a qwen folder with normalized and raw reads)
            seen = []
            orig_regex = new.extract_verses_regex
            new.extract_verses_regex = lambda text, md, pn=None, raw_text=None: (
                seen.append(md), orig_regex(text, md, pn, raw_text=raw_text))[1]

            def mkpage(path, n, chapter, vf, norm=None, raw=None, book="BOOKX", meta_text=None, norm_bytes=None):
                (path / f"page{n}_image1_metadata.json").write_text(
                    meta_text or json.dumps({"book_name": book, "chapter": chapter, "verse": vf}), encoding="utf-8")
                if raw is None:
                    target = path / f"page{n}_image1.md"
                else:
                    (path / "qwen_x").mkdir(exist_ok=True)
                    target = path / "qwen_x" / f"page{n}_image1_normalized.md"
                    (path / "qwen_x" / f"page{n}_image1.md").write_text(raw, encoding="utf-8")
                if norm_bytes is not None:
                    target.write_bytes(norm_bytes)
                else:
                    target.write_text(norm if norm is not None else "", encoding="utf-8")

            def go(path, n, body):
                """(refs or None when it raised, F41 warnings, ERROR records, metadata passed on)"""
                new.extracted_dir = path
                new.__dict__.pop("_f41_cache", None)
                new.__dict__.pop("_f41_vdirs", None)
                cap.records.clear()
                del seen[:]
                try:
                    out = new.extract_verses(body, f"page{n}_image1")
                    refs = [v["verse_ref"] for v in out]
                except Exception as e:  # noqa: BLE001 - a raise is a failed check, not an abort
                    refs = None
                    print(f"  raised {type(e).__name__}: {e}")
                warns = [r.getMessage() for r in cap.records if r.levelno == logging.WARNING and "[F41]" in r.getMessage()]
                errs = [r.getMessage() for r in cap.records if r.levelno >= logging.ERROR]
                return refs, warns, errs, (seen[-1] if seen else None)

            cur_body = "Ver. 10. ee ff\nVer. 11. gg hh\nVer. 12. ii jj"
            # R1: the headings stand in the raw reads only (the normalized reads have none)
            with tempfile.TemporaryDirectory() as t1:
                p1 = pathlib.Path(t1)
                mkpage(p1, 9, 43, "5-9", "Ver. 5. aa bb\nVer. 9. cc dd", raw="CHAP. XLII.\nVer. 5. aa bb\nVer. 9. cc dd")
                mkpage(p1, 10, 43, "10-12", cur_body)
                mkpage(p1, 11, 43, "13-14", "Ver. 13. kk ll", raw="CHAP. XLIII.\nVer. 13. kk ll")
                refs, warns, errs, md = go(p1, 10, cur_body)
                check(refs == ["BOOKX 42:10", "BOOKX 42:11", "BOOKX 42:12"] and len(warns) == 1 and not errs,
                      f"q: headings only in the raw reads (earlier and later page): chapter 42: {refs}")
                check(md is not None and md["chapter"] == 42, f"q: an int chapter stays an int: {md}")
            # R2: the raw and the normalized heading numbers differ; the raw numbers win. String chapters.
            with tempfile.TemporaryDirectory() as t2:
                p2 = pathlib.Path(t2)
                mkpage(p2, 9, "43", "5-9", "# Chapter 41\nVer. 5. aa bb", raw="CHAP. XLII.\nVer. 5. aa bb")
                mkpage(p2, 10, "43", "10-12", cur_body)
                mkpage(p2, 11, "43", "13-14", "# Chapter 44\nVer. 13. kk ll", raw="CHAP. XLIII.\nVer. 13. kk ll")
                refs, warns, errs, md = go(p2, 10, cur_body)
                check(refs == ["BOOKX 42:10", "BOOKX 42:11", "BOOKX 42:12"] and len(warns) == 1,
                      f"q: the raw heading numbers win over the normalized ones: {refs}")
                check(md is not None and md["chapter"] == "42", f"q: a str chapter stays a str: {md}")
            # S2: a real chapter start whose heading was missed; the next heading is 43, not 42
            with tempfile.TemporaryDirectory() as t3:
                p3 = pathlib.Path(t3)
                mkpage(p3, 8, 41, "15-20", "Ver. 15. aa bb\nVer. 20. cc dd")
                s2_body = "Ver. 25. ee ff\nVer. 26. gg hh\nVer. 27. ii jj\nVer. 28. kk ll"
                mkpage(p3, 9, 42, "25-28", s2_body)
                mkpage(p3, 10, 43, "1-2", "# Chapter 43\nVer. 1. mm nn")
                refs, warns, errs, md = go(p3, 9, s2_body)
                check(refs == ["BOOKX 42:25", "BOOKX 42:26", "BOOKX 42:27", "BOOKX 42:28"] and not warns,
                      f"q: the next heading is cur + 1: nothing changes: {refs} {warns}")
            # N1: an earlier page that is not UTF-8, and one whose metadata is a JSON list
            with tempfile.TemporaryDirectory() as t4:
                p4 = pathlib.Path(t4)
                mkpage(p4, 9, 41, "30-31", norm_bytes=b"\xff\xfe\x80 Ver. 30. aa")
                mkpage(p4, 10, 42, "35-36", body)
                mkpage(p4, 11, 42, "1-1", "# Chapter 42\nVer. 1. ss tt")
                refs, warns, errs, md = go(p4, 10, body)
                check(refs == ["BOOKX 42:35", "BOOKX 42:36"] and not warns,
                      f"q: an earlier page that is not UTF-8: no raise, nothing changes: {refs}")
            with tempfile.TemporaryDirectory() as t5:
                p5 = pathlib.Path(t5)
                mkpage(p5, 9, 41, "30-31", "Ver. 30. aa", meta_text="[1, 2]")
                mkpage(p5, 10, 42, "35-36", body)
                mkpage(p5, 11, 42, "1-1", "# Chapter 42\nVer. 1. ss tt")
                refs, warns, errs, md = go(p5, 10, body)
                check(refs == ["BOOKX 42:35", "BOOKX 42:36"] and not warns,
                      f"q: an earlier page whose metadata is a JSON list: no raise, nothing changes: {refs}")
            with tempfile.TemporaryDirectory() as t6:
                p6 = pathlib.Path(t6)
                mkpage(p6, 9, 41, "30-31", "Ver. 30. aa")
                mkpage(p6, 10, 42, "35-36", body)
                mkpage(p6, 11, 42, "1-1", "# Chapter 42\nVer. 1. ss tt", meta_text="[1, 2]")
                refs, warns, errs, md = go(p6, 10, body)
                check(refs == ["BOOKX 42:35", "BOOKX 42:36"] and not warns,
                      f"q: a later page whose metadata is a JSON list: no raise, nothing changes: {refs}")
            # quiet: a walked page with an empty read logs no F36 ERROR
            with tempfile.TemporaryDirectory() as t7:
                p7 = pathlib.Path(t7)
                mkpage(p7, 9, 41, "30-31", "")
                mkpage(p7, 10, 42, "35-36", body)
                mkpage(p7, 11, 42, "1-1", "# Chapter 42\nVer. 1. ss tt")
                refs, warns, errs, md = go(p7, 10, body)
                check(refs == ["BOOKX 41:35", "BOOKX 41:36"] and not [e for e in errs if "F36" in e],
                      f"q: a walked empty earlier read logs no F36 ERROR: {refs} {errs}")
            new.extract_verses_regex = orig_regex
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
