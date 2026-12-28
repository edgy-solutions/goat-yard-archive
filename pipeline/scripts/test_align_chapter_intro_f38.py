"""F38: a chapter introduction after a chapter heading in the MIDDLE of a page.

Before F38 the heading line and the new chapter's introduction ("THIS chapter gives an account of ...")
became part of the verse marker's text before it (the introduction to chapter 6 was stored in 5:31).
Now, for a trusted heading (F29) inside one marker's span, the verse keeps only the text before the
heading; the heading line is dropped; the rest up to the next such heading is one more chunk labelled
"<BOOK> <n>" (the form the top-of-page path uses). Exception: a heading at or after a new-book heading
(numbered 1) that no title line confirms (F37) gets the unknown-chapter form, with an [F38] ERROR.
Untrusted headings never cut; pages with no heading and top-of-page headings are as before.

Plain script (no pytest). Does NOT import align_verses (it imports baml_client and calls load_dotenv):
the stand-in object comes from load_stub of test_align_chapter_mid_page_f29.py, loaded with importlib.
BASE = `git show 511ed78:pipeline/scripts/align_verses.py` (the F37 fix, before this change).
All page texts here are made up, in plain English words, with made-up book names.

Run:  .venv/bin/python -B -I pipeline/scripts/test_align_chapter_intro_f38.py
Env:  ALIGN_SRC=<path> tests another copy of align_verses.py (mutant proofs).
"""
import importlib.util
import logging
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_PATH = os.environ.get("ALIGN_SRC") or os.path.join(HERE, "align_verses.py")
BASE_COMMIT = "511ed78"
EXPECTED_CHECKS = 34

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


def run(stub, text, chapter, verse, page="page12_image1", book="BOOKX"):
    """Returns (full output, ERROR records, WARNING records, INFO records)."""
    md = {"book_name": book, "chapter": chapter, "verse": verse}
    cap = Capture()
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    try:
        out = stub.extract_verses_regex(text, md, page)
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
    pick = lambda lv: [r for r in cap.records if r.levelno == lv]
    return out, pick(logging.ERROR), pick(logging.WARNING), pick(logging.INFO)


def refs_of(out):
    return [v["verse_ref"] for v in out]


def phr(out):
    return [(v["verse_ref"], v["start_phrase"], v["end_phrase"]) for v in out]


def f38(records):
    return [r for r in records if "[F38]" in r.getMessage()]


def main():
    t29 = load_f29_module()
    new_src = open(NEW_PATH, encoding="utf-8").read()
    base_src = subprocess.run(
        ["git", "show", f"{BASE_COMMIT}:pipeline/scripts/align_verses.py"],
        cwd=HERE, check=True, capture_output=True, text=True).stdout
    try:
        new = t29.load_stub(new_src)
    except AssertionError as e:
        print(f"FAIL: the module functions or methods could not be read from {NEW_PATH}: {e}")
        print("checks 0, failures 1")
        sys.exit(1)
    base = t29.load_stub(base_src, need_module=False)
    new.ns["get_kjv_lengths"] = lambda: None  # no real Bible lookup

    # ---- a. the basic case
    txt = "Ver. 30. aa\nVer. 31. bb cc\nCHAP. VI.\nTHIS chapter dd ee\nVer. 1. ff\nVer. 2. gg"
    want = [("BOOKX 5:30", "aa", "aa"), ("BOOKX 5:31", "bb cc", "bb cc"),
            ("BOOKX 6", "THIS chapter dd ee", "THIS chapter dd ee"),
            ("BOOKX 6:1", "ff", "ff"), ("BOOKX 6:2", "gg", "gg")]
    out, errs, warns, infos = run(new, txt, 5, "30-31")
    check(refs_of(out) == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6", "BOOKX 6:1", "BOOKX 6:2"], f"a: refs {refs_of(out)}")
    check(phr(out) == want, f"a: start and end phrases {phr(out)}")
    check(len(f38(infos)) == 1 and "page12_image1" in f38(infos)[0].getMessage()
          and "BOOKX 6" in f38(infos)[0].getMessage() and "31" in f38(infos)[0].getMessage(),
          "a: one [F38] INFO naming the page, the verse and the new label")
    check(not errs, "a: no ERROR")
    o_base = run(base, txt, 5, "30-31")[0]
    check(refs_of(o_base) == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6:1", "BOOKX 6:2"]
          and "THIS chapter dd ee" in o_base[1]["end_phrase"], "a: BASE kept the introduction inside 5:31")

    # ---- b. the other heading forms
    for form in ("# Chapter VI", "**CHAP. VI.**", "## CHAP. VI."):
        t = f"Ver. 30. aa\nVer. 31. bb cc\n{form}\nTHIS chapter dd ee\nVer. 1. ff\nVer. 2. gg"
        out, errs, _, _ = run(new, t, 5, "30-31")
        check(phr(out) == want and not errs, f"b: heading form {form!r}: {phr(out)}")

    # ---- c. a heading straight before "Ver. 1."
    txt = "Ver. 30. aa\nVer. 31. bb cc\nCHAP. VI.\nVer. 1. ff\nVer. 2. gg"
    out, errs, _, infos = run(new, txt, 5, "30-31")
    o_base = run(base, txt, 5, "30-31")[0]
    check(refs_of(out) == refs_of(o_base) == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6:1", "BOOKX 6:2"],
          f"c: labels as BASE: {refs_of(out)}")
    check(out[1]["end_phrase"] == "bb cc" and not f38(infos) and not errs, "c: no introduction chunk, 5:31 ends at 'bb cc'")
    out = run(new, "Ver. 30. aa\nVer. 31. bb cc\nCHAP. VI.\n  \n", 5, "30-31")[0]
    check(refs_of(out) == ["BOOKX 5:30", "BOOKX 5:31"], f"c: a heading with only white space after it makes no chunk: {refs_of(out)}")

    # a doubled heading: no chapter-heading line stays in the introduction
    out = run(new, "Ver. 31. bb cc\n# Chapter VI\nCHAP. VI.\nintro words\nVer. 1. ff", 5, "31-31")[0]
    check(phr(out) == [("BOOKX 5:31", "bb cc", "bb cc"), ("BOOKX 6", "intro words", "intro words"),
                       ("BOOKX 6:1", "ff", "ff")], f"c: a doubled heading leaves exactly the intro words: {phr(out)}")

    # ---- d. two headings on one page, and two headings in one span
    txt = ("Ver. 30. aa\nVer. 31. bb cc\nCHAP. VI.\nTHIS chapter dd ee\nVer. 1. ff\nVer. 2. gg\n"
           "CHAP. VII.\nTHIS other hh ii\nVer. 1. jj")
    out, errs, _, infos = run(new, txt, 5, "30-31")
    check(refs_of(out) == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6", "BOOKX 6:1", "BOOKX 6:2", "BOOKX 7", "BOOKX 7:1"],
          f"d: refs {refs_of(out)}")
    check(phr(out)[4] == ("BOOKX 6:2", "gg", "gg") and phr(out)[5] == ("BOOKX 7", "THIS other hh ii", "THIS other hh ii")
          and phr(out)[6] == ("BOOKX 7:1", "jj", "jj"), f"d: phrases of 6:2, 7, 7:1: {phr(out)[4:]}")
    check(len(f38(infos)) == 2 and not errs, "d: two [F38] INFO, no ERROR")
    txt = "Ver. 31. bb cc\nCHAP. VI.\nintro one\nCHAP. VII.\nintro two\nVer. 1. ff"
    out, errs, _, infos = run(new, txt, 5, "31-31")
    check(phr(out) == [("BOOKX 5:31", "bb cc", "bb cc"), ("BOOKX 6", "intro one", "intro one"),
                       ("BOOKX 7", "intro two", "intro two"), ("BOOKX 7:1", "ff", "ff")] and not errs,
          f"d: two headings in one span: {phr(out)}")
    txt = "Ver. 31.\nCHAP. VI.\nTHIS chapter dd\nVer. 1. ff"
    out, errs, _, _ = run(new, txt, 5, "31-31")
    check(phr(out) == [("BOOKX 6", "THIS chapter dd", "THIS chapter dd"), ("BOOKX 6:1", "ff", "ff")] and not errs,
          f"d: a marker with nothing before the heading gives no chunk, the introduction still does: {phr(out)}")

    # ---- e. an untrusted heading never cuts
    txt = "Ver. 30. aa\nVer. 31. bb cc\n# Chapter 50\nintro words\nVer. 32. dd"
    out, errs, warns, infos = run(new, txt, 5, "30-32")
    o_base, _, _, _ = run(base, txt, 5, "30-32")
    check(any("heading ignored" in w.getMessage() and "50" in w.getMessage() for w in warns),
          "e: the heading 50 is ignored as untrusted (WARNING exists)")
    check(out == o_base, "e: whole output equals BASE")
    check(refs_of(out) == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 5:32"] and "intro words" in out[1]["end_phrase"]
          and not f38(infos), f"e: no cut: {phr(out)[1]}")
    txt = "Ver. 31. bb cc\nCHAP. VI.\nTHIS chapter dd\nVer. 1. ff\n# Chapter 50\nmore words\nVer. 2. gg"
    out, errs, warns, infos = run(new, txt, 5, "31-31")
    check(refs_of(out) == ["BOOKX 5:31", "BOOKX 6", "BOOKX 6:1", "BOOKX 6:2"]
          and out[2]["end_phrase"] == "ff # Chapter 50 more words" and len(f38(infos)) == 1,
          f"e: a trusted heading cuts, a later untrusted one does not: {phr(out)}")

    # ---- f. a heading at the top of the page (the spillover path) and a page with no heading
    for txt, meta_v in (("CHAP. VI.\nTHIS chapter dd ee\nVer. 1. ff\nVer. 2. gg", "1-2"),
                        ("tail words\nCHAP. VI.\nTHIS chapter dd ee\nVer. 1. ff\nVer. 2. gg", "1-2")):
        out, errs, _, infos = run(new, txt, 5, meta_v)
        o_base = run(base, txt, 5, meta_v)[0]
        want_refs = (["BOOKX 5 End"] if txt.startswith("tail") else []) + ["BOOKX 6", "BOOKX 6:1", "BOOKX 6:2"]
        check(out == o_base and refs_of(out) == want_refs and not f38(infos), f"f: top-of-page heading as BASE: {refs_of(out)}")
    txt = "Ver. 30. aa\nVer. 31. bb cc"
    out = run(new, txt, 5, "30-31")[0]
    check(out == run(base, txt, 5, "30-31")[0], "f: a page with no heading equals BASE")

    # ---- g. the new-book case: no title line, a title line before the heading, a title line after it
    pg = "page794_image1"
    pre = "BOOKY FILEPAGE794:34"
    txt = "Ver. 34. aa\nCHAP. I.\nintro words\nVer. 1. bb"
    out, errs, _, infos = run(new, txt, 1, "34-34", pg, "BOOKY")
    f38e = f38(errs)
    check(refs_of(out) == [pre, "BOOKY FILEPAGE794", "BOOKY FILEPAGE794:1"], f"g: no title: held form {refs_of(out)}")
    check(len(f38e) == 1 and pg in f38e[0].getMessage() and not f38(infos),
          "g: no title: one [F38] ERROR naming the page, no [F38] INFO")
    check(out[1]["start_phrase"] == "intro words", "g: no title: the introduction chunk is the intro words")
    o_base = run(base, txt, 1, "34-34", pg, "BOOKY")[0]
    check(refs_of(o_base) == [pre, "BOOKY FILEPAGE794:1"], f"g: BASE: no introduction chunk {refs_of(o_base)}")
    txt = "Ver. 34. aa\nBOOKY.\nCHAP. I.\nintro words\nVer. 1. bb"
    out, errs, _, infos = run(new, txt, 1, "34-34", pg, "BOOKY")
    check(refs_of(out) == [pre, "BOOKY 1", "BOOKY 1:1"] and out[1]["start_phrase"] == "intro words",
          f"g: title before the heading: {phr(out)}")
    check(not f38(errs) and len(f38(infos)) == 1, "g: with a title: no [F38] ERROR, one [F38] INFO")
    txt = "Ver. 34. aa\nCHAP. I.\nBOOKY.\nintro words\nVer. 1. bb"
    out, errs, _, _ = run(new, txt, 1, "34-34", pg, "BOOKY")
    check(refs_of(out) == [pre, "BOOKY 1", "BOOKY 1:1"] and out[1]["start_phrase"] == "BOOKY. intro words" and not f38(errs),
          f"g: title after the heading: {phr(out)}")

    # ---- i. F29 step 2: the printed heading number conflicts with the KJV chapter lengths; the intro takes
    # the corrected chapter, not the printed one (same made-up table as the f29 test's page730 shape)
    table = {"BOOKX": {1: 30, 2: 25, 3: 24, 4: 26, 5: 32, 6: 22, 7: 24, 8: 22, 9: 29}}
    new.ns["get_kjv_lengths"] = lambda: table
    txt = "Ver. 30. alpha beta\nVer. 31. gamma delta\n# Chapter 5\nintro words\nVer. 1. epsilon zeta"
    out, errs, warns, infos = run(new, txt, 5, "30-31")
    new.ns["get_kjv_lengths"] = lambda: None
    check(any("conflicts with KJV chapter lengths" in w.getMessage() for w in warns),
          "i: step 2 switched readings (the conflict WARNING exists)")
    check(phr(out) == [("BOOKX 5:30", "alpha beta", "alpha beta"), ("BOOKX 5:31", "gamma delta", "gamma delta"),
                       ("BOOKX 6", "intro words", "intro words"), ("BOOKX 6:1", "epsilon zeta", "epsilon zeta")]
          and not errs, f"i: the intro is labelled with the corrected chapter 6, not the printed 5: {phr(out)}")

    # ---- other: the intro cut does not touch found verse numbers or a later marker's own text
    txt = "Ver. 30. aa\nVer. 31. bb cc\nCHAP. VI.\nTHIS chapter dd ee\nVer. 1. ff\nVer. 2. gg"
    out = run(new, txt, 5, "30-31")[0]
    check(all(v["verse_ref"] and "?" not in v["verse_ref"] for v in out), "refs never carry '?'")

    if checks != EXPECTED_CHECKS:
        print(f"FAIL: expected {EXPECTED_CHECKS} checks, ran {checks}")
        print(f"checks {checks}, failures {failures + 1}")
        sys.exit(1)
    print(f"checks {checks}, failures {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
