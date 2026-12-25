"""F29: a chapter heading in the middle of a page. extract_verses_regex must label each verse with the
chapter in force where the verse stands, not with the page metadata's one chapter.

Plain script (no pytest). Does NOT import align_verses (it imports baml_client and calls load_dotenv).
The module-level chapter functions and the method sources are read with ast, compiled into one
namespace, and called on a stand-in object. OLD = `git show 416a0a7:pipeline/scripts/align_verses.py`
(the F6 fix, before F29). All page texts here are made up, in plain English words.

Run:  .venv/bin/python -B -I pipeline/scripts/test_align_chapter_mid_page_f29.py
Env:  ALIGN_SRC=<path> tests another copy of align_verses.py (mutant proofs and the OLD born test).
"""
import ast
import logging
import os
import pathlib
import re
import tempfile
import subprocess
import sys
import textwrap
import typing

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_PATH = os.environ.get("ALIGN_SRC") or os.path.join(HERE, "align_verses.py")
OLD_COMMIT = "416a0a7"
METHODS = ("extract_verses_regex", "_create_verse_chunk")
MODULE_NAMES = ("CHAPTER_HEAD_RE", "chapter_number", "chapter_heads", "page_start_chapter", "chapter_at",
                "_KJV_CACHE", "kjv_usfm_directory", "kjv_chapter_lengths", "get_kjv_lengths", "label_possible",
                "kjv_guard_book", "trusted_heads")
EXPECTED_CHECKS = 204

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


def load_stub(src, need_module=True):
    """Stand-in object with VerseAligner's methods from `src`, and the module-level chapter code."""
    tree = ast.parse(src)
    cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "VerseAligner"]
    assert len(cls) == 1, "VerseAligner not found exactly once"
    ns = {"re": re, "logging": logging, "Dict": typing.Dict, "List": typing.List, "Tuple": typing.Tuple,
          "Optional": typing.Optional, "Any": typing.Any, "os": os, "Path": pathlib.Path, "__file__": NEW_PATH}
    found_mod = []
    for node in tree.body:
        is_fn = isinstance(node, ast.FunctionDef) and node.name in MODULE_NAMES
        is_as = (isinstance(node, ast.Assign) and len(node.targets) == 1
                 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in MODULE_NAMES)
        if is_fn or is_as:
            name = node.name if is_fn else node.targets[0].id
            exec(compile(ast.Module(body=[node], type_ignores=[]), f"<{name}>", "exec"), ns)
            found_mod.append(name)
    if need_module:
        assert sorted(found_mod) == sorted(MODULE_NAMES), found_mod
    found = []
    for node in cls[0].body:
        if isinstance(node, ast.FunctionDef) and node.name in METHODS:
            seg = ast.get_source_segment(src, node)
            first, _, rest = seg.partition("\n")
            code = textwrap.dedent(" " * node.col_offset + first + "\n" + rest)
            exec(compile(code, f"<{node.name}>", "exec"), ns)
            found.append(node.name)
    assert sorted(found) == sorted(METHODS), found
    pats = [l for l in src.splitlines() if l.strip().startswith("self.verse_pattern = re.compile(")]
    assert len(pats) == 1, f"verse_pattern line found {len(pats)} times"
    stub = type("Stub", (), {})()
    stub.verse_pattern = eval(pats[0].split("self.verse_pattern = ", 1)[1], {"re": re})
    for name in found:
        setattr(stub, name, ns[name].__get__(stub))
    stub.ns = ns
    return stub


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


def run(stub, text, chapter, verse="3-4", page="page12_image1", book="BOOKX"):
    """Returns (full output, ERROR records, WARNING records)."""
    md = {"book_name": book}
    if chapter is not None:
        md["chapter"] = chapter
    if verse is not None:
        md["verse"] = verse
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
    errors = [r for r in cap.records if r.levelno == logging.ERROR]
    warns = [r for r in cap.records if r.levelno == logging.WARNING]
    return out, errors, warns


def refs_of(out):
    return [v["verse_ref"] for v in out]


def main():
    new_src = open(NEW_PATH, encoding="utf-8").read()
    old_src = subprocess.run(
        ["git", "show", f"{OLD_COMMIT}:pipeline/scripts/align_verses.py"],
        cwd=HERE, check=True, capture_output=True, text=True).stdout
    try:
        new = load_stub(new_src)
    except AssertionError as e:
        print(f"FAIL: the module functions or methods could not be read from {NEW_PATH}: {e}")
        print("checks 0, failures 1")
        sys.exit(1)
    old = load_stub(old_src, need_module=False)
    ns = new.ns
    # Round 1 checks run without the KJV table (the real lookup would read the machine's Bible files).
    # The round 2 checks at the end inject a tiny table.
    ns["get_kjv_lengths"] = lambda: None

    # ---- the module functions
    check([ns["chapter_number"](t) for t in ("I", "IV", "IX", "XIV", "XL", "XLIX", "C", "7", "12")]
          == [1, 4, 9, 14, 40, 49, 100, 7, 12], "chapter_number: Roman and digits")
    forms = ["# Chapter VI", "## Chapter VI", "# Chapter VI.", "CHAP. VI.", "## CHAP. VI.", "**CHAP. VI.**"]
    for f in forms:
        check(ns["chapter_heads"]("alpha\n" + f + "\nbeta") == [(6, 6)], f"chapter_heads sees the form {f!r}")
    check(ns["chapter_heads"]("# Chapter 12\nbeta") == [(0, 12)], "chapter_heads: digits")
    check(ns["chapter_heads"]("# Chapter II\nCHAP. II.\nbeta") == [(0, 2)], "chapter_heads: doubled heading is one")
    check([n for _, n in ns["chapter_heads"]("# Chapter II\nbeta\nCHAP. II.\ngamma")] == [2],
          "chapter_heads: a repeat after other text is still dropped (same number as the previous heading)")
    check([n for _, n in ns["chapter_heads"]("CHAP. II.\nbeta\nCHAP. III.\nCHAP. III.\nCHAP. IV.")] == [2, 3, 4],
          "chapter_heads: order kept, repeats dropped")
    for t in ("alpha see Chapter VI here", "alpha as in CHAP. VI. said", "alpha # Chapter VI", "alpha **CHAP. VI.**",
              "Chapter VI of the book", "the CHAP. VI. text"):
        check(ns["chapter_heads"](t) == [], f"chapter_heads ignores a mid-line or unmarked {t!r}")
    check(ns["chapter_heads"]("alpha beta\n# Chapter VII.") == [(11, 7)], "chapter_heads: position is the line start")

    psc = ns["page_start_chapter"]
    check(psc(5, []) == 5, "page_start_chapter: no heads gives the metadata chapter")
    check(psc(5, [(10, 6)]) == 5, "page_start_chapter: meta = n0 - 1")
    check(psc(6, [(10, 6)]) == 5, "page_start_chapter: meta = n0")
    check(psc(5, [(10, 1)]) == 5, "page_start_chapter: head 1, meta not 1")
    check(psc(1, [(10, 1)]) is None, "page_start_chapter: head 1, meta 1 is not known")
    logging.getLogger().setLevel(logging.DEBUG)
    cap = Capture()
    logging.getLogger().addHandler(cap)
    r = psc(9, [(10, 6)])
    logging.getLogger().removeHandler(cap)
    check(r == 9 and any(x.levelno == logging.WARNING and "9" in x.getMessage() and "6" in x.getMessage()
                         for x in cap.records), "page_start_chapter: mismatch gives meta and a WARNING naming both")
    ca = ns["chapter_at"]
    hs = [(10, 6), (50, 7)]
    check([ca(0, hs, 5), ca(9, hs, 5), ca(10, hs, 5), ca(49, hs, 5), ca(50, hs, 5), ca(900, hs, 5)]
          == [5, 5, 6, 6, 7, 7], "chapter_at: start before the first head, then each head")
    check(ca(3, [], 4) == 4 and ca(3, [], None) is None, "chapter_at: no heads")

    # ---- made-up pages with a head in the middle
    body = "Ver. 3. alpha beta gamma\nVer. 4. delta epsilon\n{H}\nVer. 1. zeta eta theta\nVer. 2. iota kappa lambda"
    want = ["BOOKX 5:3", "BOOKX 5:4", "BOOKX 6:1", "BOOKX 6:2"]
    for f in forms + ["# Chapter 6"]:
        for meta in (5, 6, "5", "6"):
            out, errs, _ = run(new, body.replace("{H}", f), meta, "3-4" if str(meta) == "5" else "1-2")
            check(refs_of(out) == want and not errs, f"head form {f!r}, meta {meta!r}: labels {refs_of(out)}")
    # OLD shows the fault
    o_old, _, _ = run(old, body.replace("{H}", forms[0]), 5)
    check(refs_of(o_old) == ["BOOKX 5:3", "BOOKX 5:4", "BOOKX 5:1", "BOOKX 5:2"], "OLD labels the new chapter with the old one")
    o_old, _, _ = run(old, body.replace("{H}", forms[0]), 6)
    check(refs_of(o_old) == ["BOOKX 6:3", "BOOKX 6:4", "BOOKX 6:1", "BOOKX 6:2"], "OLD labels the old chapter with the new one")

    # doubled heading
    out, errs, _ = run(new, body.replace("{H}", "# Chapter VI\nCHAP. VI."), 5)
    check(refs_of(out) == want and not errs, f"doubled heading is one head: {refs_of(out)}")
    out, errs, _ = run(new, body.replace("{H}", "# Chapter VI\nCHAP. VI."), 6)
    check(refs_of(out) == want and not errs, f"doubled heading, meta new chapter: {refs_of(out)}")

    # two different heads on one page
    two = "Ver. 8. alpha beta\n# Chapter VI\nVer. 1. gamma delta\nCHAP. VII.\nVer. 1. epsilon zeta"
    out, errs, _ = run(new, two, 5, "8-8")
    check(refs_of(out) == ["BOOKX 5:8", "BOOKX 6:1", "BOOKX 7:1"] and not errs, f"two heads: {refs_of(out)}")

    # head with no verse after it
    nov = "Ver. 3. alpha beta gamma\nVer. 4. delta epsilon\n# Chapter VI\nsome closing words"
    for meta in (5, 6):
        out, errs, _ = run(new, nov, meta)
        # F38 20261224: the introduction after the heading is its own chunk
        check(refs_of(out) == ["BOOKX 5:3", "BOOKX 5:4", "BOOKX 6"] and not errs, f"head with no verse after, meta {meta}: {refs_of(out)}")

    # head numbered 1 in the middle of the page: a new book, not known from this page
    one = "Ver. 27. alpha beta gamma\nVer. 28. delta epsilon\n# Chapter I\nVer. 1. zeta eta\nVer. 2. iota kappa"
    out, errs, _ = run(new, one, 28, "27-28")
    check(refs_of(out) == ["BOOKX 28:27", "BOOKX 28:28", "BOOKX FILEPAGE12:1", "BOOKX FILEPAGE12:2"],
          f"head numbered 1 mid-page: {refs_of(out)}")
    check(len(errs) == 2 and all("1" in e.getMessage() for e in errs), "head numbered 1 mid-page: an ERROR per verse")
    out, errs, _ = run(new, one, 28, "27-28", page="page12_image7")
    check(refs_of(out)[2:] == ["BOOKX FILEPAGE12IMAGE7:1", "BOOKX FILEPAGE12IMAGE7:2"],
          f"head numbered 1 mid-page: the F6 page token carries the volume: {refs_of(out)}")
    one_c = "CHAP. I.\n".join(["Ver. 27. alpha beta gamma\nVer. 28. delta epsilon\n", "Ver. 1. zeta eta\nVer. 2. iota kappa"])
    out, errs, _ = run(new, one_c, 28, "27-28")
    check(refs_of(out)[2:] == ["BOOKX FILEPAGE12:1", "BOOKX FILEPAGE12:2"], "head numbered 1, CHAP. form")
    # a head 1, then a later head, still unplaced
    one_two = one + "\n# Chapter II\nVer. 1. mu nu"
    out, errs, _ = run(new, one_two, 28, "27-28")
    check(refs_of(out)[2:] == ["BOOKX FILEPAGE12:1", "BOOKX FILEPAGE12:2", "BOOKX FILEPAGE12:1"],
          f"verses after a mid-page head 1 stay unplaced after a later head: {refs_of(out)}")
    # head 1 mid-page, meta chapter 1, nothing before it known. F37 (20261224): the marker before the head is
    # held too (it was given the metadata chapter, which on vol.1 page 794 stored Leviticus 27:33 as NUMBERS 1:33)
    one_m1 = "Ver. 1. alpha beta\n# Chapter I\nVer. 1. gamma delta"
    out, errs, warns = run(new, one_m1, 1, "1-1")
    check(refs_of(out) == ["BOOKX FILEPAGE12:1", "BOOKX FILEPAGE12:1"]
          and any("[F37]" in e.getMessage() for e in errs),
          f"head 1, meta 1: {refs_of(out)}, both held, and an [F37] ERROR")

    # spillover that contains a head
    sp = "tail words here\n{H}\nintro words here\nVer. 1. aa bb\nVer. 2. cc dd"
    for f in ("# Chapter VI", "CHAP. VI.", "**CHAP. VI.**", "## CHAP. VI."):
        for meta in (5, 6):
            out, errs, _ = run(new, sp.replace("{H}", f), meta, "1-2")
            check(refs_of(out) == ["BOOKX 5 End", "BOOKX 6", "BOOKX 6:1", "BOOKX 6:2"] and not errs,
                  f"spillover with head {f!r}, meta {meta}: {refs_of(out)}")
    out, _, _ = run(new, sp.replace("{H}", "# Chapter VI"), 6, "1-2")
    check(refs_of(out)[:2] == ["BOOKX 5 End", "BOOKX 6"] and len(out) == 4, "spillover split gives four chunks")
    only_hdr = "# Chapter VI\nintro words here\nVer. 1. aa bb"
    out, _, _ = run(new, only_hdr, 6, "1-1")
    check(refs_of(out) == ["BOOKX 6", "BOOKX 6:1"], f"head first, no text before it: {refs_of(out)}")
    out, _, _ = run(new, "# Chapter VI\nintro words here\nVer. 1. aa bb", 5, "1-1")
    intro_words = out[0]["start_phrase"]
    check(intro_words == "intro words here", f"the header line is dropped from the intro: {intro_words!r}")
    # normal spillover with a head after it
    nsp = "tail words Ver. 4. Aa bb\n# Chapter VI\nVer. 1. cc dd"
    for meta in (5, 6):
        out, _, _ = run(new, nsp, meta, "4-4")
        check(refs_of(out) == ["BOOKX 5:3", "BOOKX 5:4", "BOOKX 6:1"], f"normal spillover then head, meta {meta}: {refs_of(out)}")
    # spillover (verse 1) without a head in it, head later
    out, _, _ = run(new, "intro words Ver. 1. Aa\n# Chapter II\nVer. 1. bb", 1, "1-1")
    check(refs_of(out) == ["BOOKX 1", "BOOKX 1:1", "BOOKX 2:1"], f"intro, then a later head: {refs_of(out)}")
    # a head in a spillover that ends before verse > 1: kept as before, with a WARNING
    out, errs, warns = run(new, "tail words\n# Chapter VI\nmore words\nVer. 4. aa bb", 6, "4-4")
    check(refs_of(out) == ["BOOKX 6:3", "BOOKX 6:4"] and warns, f"head in a verse>1 spillover keeps the metadata chapter: {refs_of(out)}")
    # head 1 in spillover, meta 1: c0 not known
    out, _, warns = run(new, "tail words\n# Chapter I\nintro words\nVer. 1. aa", 1, "1-1")
    check(refs_of(out) == ["BOOKX 1 FILEPAGE12", "BOOKX 1", "BOOKX 1:1"] and warns, f"head 1 in spillover, meta 1: {refs_of(out)}")
    # mismatch between the metadata and the first head
    out, errs, warns = run(new, body.replace("{H}", "# Chapter VI"), 9, "3-4")
    # round 3: a heading far from the metadata chapter is ignored, as if it were not there
    check(refs_of(out) == ["BOOKX 9:3", "BOOKX 9:4", "BOOKX 9:1", "BOOKX 9:2"] and warns, f"metadata far from the head: {refs_of(out)}")
    # footnotes: a head only inside the footnotes does not count
    fn = "Ver. 3. alpha beta\nVer. 4. gamma delta\n\n[^1]: a note\n# Chapter VI\nCHAP. VI."
    a, _, _ = run(new, fn, 6)
    b, _, _ = run(old, fn, 6)
    check(a == b and refs_of(a) == ["BOOKX 6:3", "BOOKX 6:4"], "a head after the footnote cut is not a head")

    # ---- no head: output identical to OLD (full output)
    plain_pages = [
        "alpha beta gamma delta",
        "Ver. 3. alpha beta gamma Ver. 4. Delta epsilon zeta",
        "intro words here Ver. 4. Delta epsilon zeta Ver. 5. Eta theta",
        "intro words here Ver. 1. Delta epsilon",
        "Ver. 3. see Chapter VI here\nVer. 4. as in CHAP. VI. said",
        "Ver. 3. alpha beta\nthe # Chapter VI end\nVer. 4. gamma\nso **CHAP. VI.** ends",
        "Ver. 3. alpha beta\nVer. 4. gamma delta\n\n[^1]: note words",
        "",
        "Ver. 1. \nVer. 2. eta theta",
    ]
    for i, t in enumerate(plain_pages):
        for meta, vr in ((5, "3-4"), (1, "1-2"), (12, None), ("5", "x"), (5, "")):
            a, ea, _ = run(new, t, meta, vr)
            b, eb, _ = run(old, t, meta, vr)
            check(a == b and len(ea) == len(eb), f"no head, page {i}, meta {meta!r}: identical to OLD")
    # ---- chapter unknown: identical to OLD, even with heads
    unk_pages = [body.replace("{H}", "# Chapter VI"), sp.replace("{H}", "# Chapter VI"), one, nsp,
                 "tail\n# Chapter V\nintro\nVer. 1. aa", "CHAP. II.\nVer. 1. aa"]
    for i, t in enumerate(unk_pages):
        for meta in (None, "?", "five", "", "5.5"):
            a, ea, _ = run(new, t, meta, "1-2")
            b, eb, _ = run(old, t, meta, "1-2")
            check(a == b and len(ea) == len(eb), f"chapter {meta!r} unknown, page {i}: identical to OLD")

    # ================= round 2: KJV chapter lengths (a tiny made-up table) =================
    # BOOKX: chapter -> last verse
    table = {"BOOKX": {1: 30, 2: 25, 3: 24, 4: 26, 5: 32, 6: 22, 7: 24, 8: 22, 9: 29}}
    ns["get_kjv_lengths"] = lambda: table
    lp = ns["label_possible"]
    check(lp(table, "BookX", 5, 32) is True and lp(table, "BOOKX", 5, 33) is False and lp(table, "BOOKX", 10, 1) is False
          and lp(table, "BOOKX", 5, 0) is False and lp(table, "NOSUCH", 1, 1) is None and lp(None, "BOOKX", 1, 1) is None,
          "label_possible: True, False (verse or chapter missing), None (book unknown)")
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "01-BXX.usfm"), "w", encoding="utf-8") as f:
            f.write("\\id BXX\n\\h Bookx\n\\c 1\n\\p\n\\v 1 words\n\\v 2 more words\n\\c 2\n\\v 1 x \\v 2 y \\v 3 z\n")
        with open(os.path.join(td, "readme.txt"), "w", encoding="utf-8") as f:
            f.write("\\c 9\n")
        check(ns["kjv_chapter_lengths"](td) == {"BOOKX": {1: 2, 2: 3}}, "kjv_chapter_lengths parses \\h, \\c, \\v")
    def lab(text, meta, verse="1-1", book="BOOKX"):
        out, errs, warns = run(new, text, meta, verse, book=book)
        return refs_of(out), errs, warns
    # page730 shape: the heading number is wrong (print says 6, text says 5); meta 5, markers only fit reading A
    p730 = "Ver. 30. alpha beta\nVer. 31. gamma delta\n# Chapter 5\nVer. 1. epsilon zeta"
    r, errs, warns = lab(p730, 5)
    check(r == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6:1"] and not errs, f"page730 shape: {r}")
    check(any("conflicts with KJV chapter lengths" in w.getMessage() for w in warns), "page730 shape: WARNING names the conflict")
    r, _, _ = lab(p730.replace("# Chapter 5", "## CHAP. V."), 5)
    check(r == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6:1"], f"page730 shape, CHAP. form: {r}")
    # the same page with the KJV table unavailable keeps round 1 (heading number wins)
    ns["get_kjv_lengths"] = lambda: None
    r, _, _ = lab(p730, 5)
    check(r == ["BOOKX 4:30", "BOOKX 4:31", "BOOKX 5:1"], f"page730 shape without the table is round 1: {r}")
    ns["get_kjv_lengths"] = lambda: table
    # a later heading counts on from the corrected chapter
    p730b = p730 + "\nVer. 2. eta theta\nCHAP. VII.\nVer. 1. iota kappa"
    r, _, warns = lab(p730b, 5)
    check(r == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6:1", "BOOKX 6:2", "BOOKX 7:1"], f"two headings after a switch: {r}")
    # page133 shape: both readings have an impossible label; the marker after the heading belongs to the chapter before
    p133 = "Ver. 30. alpha beta\nVer. 31. gamma delta\n# Chapter VI\nVer. 1. epsilon\nVer. 2. zeta\nVer. 32. eta theta"
    r, errs, warns = lab(p133, 5)
    check(r == ["BOOKX 5:30", "BOOKX 5:31", "BOOKX 6:1", "BOOKX 6:2", "BOOKX 5:32"] and not errs, f"page133 shape: {r}")
    check(any("32" in w.getMessage() and "page12_image1" in w.getMessage() for w in warns),
          "page133 shape: WARNING names page and verse")
    # page604 shape: metadata = heading; the markers only fit reading A (top = meta)
    p604 = "Ver. 23. alpha beta\nVer. 24. gamma delta\n# Chapter VII\nVer. 1. epsilon"
    r, errs, warns = lab(p604, 7)
    check(r == ["BOOKX 7:23", "BOOKX 7:24", "BOOKX 8:1"] and not errs, f"page604 shape: {r}")
    check(any("conflicts with KJV chapter lengths" in w.getMessage() for w in warns), "page604 shape: WARNING names the conflict")
    # both readings fit: round 1's choice stays, no conflict WARNING
    both = "Ver. 3. alpha beta\nVer. 4. gamma delta\n# Chapter VI\nVer. 1. epsilon"
    for meta in (5, 6):
        r, errs, warns = lab(both, meta)
        check(r == ["BOOKX 5:3", "BOOKX 5:4", "BOOKX 6:1"] and not errs
              and not any("conflicts" in w.getMessage() for w in warns), f"both readings fit, meta {meta}: {r}")
    # everything impossible: held, an ERROR each, nothing moves
    r, errs, _ = lab("Ver. 40. alpha\n# Chapter VI\nVer. 50. beta", 5)
    check(r == ["BOOKX 5:40", "BOOKX 6:50"] and len(errs) == 2 and all("impossible label" in e.getMessage() for e in errs),
          f"impossible and nowhere to go: held with an ERROR each: {r}")
    # a page with no heading is never touched
    r, errs, warns = lab("Ver. 40. alpha\nVer. 41. beta", 5, "40-41")
    check(r == ["BOOKX 5:40", "BOOKX 5:41"] and not errs and not warns, "no heading: untouched, no log")
    # the new-book path is never touched
    # (BOOKX's last chapter in the table is 9, so the running chapter 9 makes the heading 1 a new book)
    r, errs, _ = lab(one, 9, "27-28")
    check(r == ["BOOKX 9:27", "BOOKX 9:28", "BOOKX FILEPAGE12:1", "BOOKX FILEPAGE12:2"] and len(errs) == 2,
          f"new-book path unchanged: {r}")
    # book not in the table: no change from round 1, and one WARNING per book name that the guard is off
    r, errs, warns = lab(p730, 5, book="NOSUCH")
    check(r == ["NOSUCH 4:30", "NOSUCH 4:31", "NOSUCH 5:1"] and not errs, f"book unknown: round 1 result: {r}")
    check(len([w for w in warns if "KJV guard is off" in w.getMessage()]) == 1, "book unknown: one WARNING that the guard is off")
    r, errs, warns = lab(p730, 5, book="NOSUCH")
    check(not [w for w in warns if "KJV guard is off" in w.getMessage()], "book unknown: no second WARNING for the same book name")
    r, errs, warns = lab(p730, 5, book="NOSUCH2")
    check(len([w for w in warns if "KJV guard is off" in w.getMessage()]) == 1, "book unknown: a new book name warns again")
    # table unavailable: round 1 behaviour and exactly one ERROR naming the path, however many pages
    stub2 = load_stub(new_src)
    stub2.ns["kjv_usfm_directory"] = lambda: pathlib.Path("/nonexistent_f29_kjv_dir")
    errs_all, refs_all = [], []
    for txt in (p730, p133, p604):
        out, errs, _ = run(stub2, txt, 5)
        errs_all += errs
        refs_all.append(refs_of(out))
    check(len(errs_all) == 1 and "/nonexistent_f29_kjv_dir" in errs_all[0].getMessage(),
          f"table unavailable: one ERROR naming the path ({len(errs_all)})")
    check(refs_all[0] == ["BOOKX 4:30", "BOOKX 4:31", "BOOKX 5:1"], f"table unavailable: round 1 labels {refs_all[0]}")

    # ================= round 3 =================
    def ignored(ws):
        return [w for w in ws if "heading ignored" in w.getMessage()]
    # B1: a misread heading number is not trusted. "VIIL" reads as 55; the page's chapter is 8.
    for use_table in (False, True):
        ns["get_kjv_lengths"] = (lambda: table) if use_table else (lambda: None)
        tag = "with table" if use_table else "no table"
        txt = "Ver. 1. alpha beta\nCHAP. VIIL\nVer. 2. gamma delta"
        out, errs, warns = run(new, txt, 8, "1-2")
        o_old, _, _ = run(old, txt, 8, "1-2")
        check(refs_of(out) == ["BOOKX 8:1", "BOOKX 8:2"] and out == o_old and not errs, f"CHAP. VIIL, meta 8, {tag}: as the old code")
        check(len(ignored(warns)) == 1 and "VIIL" in ignored(warns)[0].getMessage()
              and "page12_image1" in ignored(warns)[0].getMessage() and "55" in ignored(warns)[0].getMessage(),
              f"CHAP. VIIL, {tag}: one WARNING naming page, heading text and number")
    ns["get_kjv_lengths"] = lambda: None
    txt = "Ver. 30. alpha beta\n# Chapter 50\nVer. 31. gamma delta\n# Chapter 22\nVer. 1. epsilon"
    out, errs, warns = run(new, txt, 21, "30-31")
    check(refs_of(out) == ["BOOKX 21:30", "BOOKX 21:31", "BOOKX 22:1"] and not errs and len(ignored(warns)) == 1,
          f"a heading 50 between chapters 21 and 22 is ignored: {refs_of(out)}")
    ns["get_kjv_lengths"] = lambda: table
    txt = "Ver. 20. alpha beta\n# Chapter 50\nVer. 21. gamma delta\n# Chapter VII\nVer. 1. epsilon"
    out, errs, warns = run(new, txt, 6, "20-21")
    check(refs_of(out) == ["BOOKX 6:20", "BOOKX 6:21", "BOOKX 7:1"] and not errs and len(ignored(warns)) == 1,
          f"a heading 50 between chapters 6 and 7 is ignored, with the table: {refs_of(out)}")
    out, errs, warns = run(new, "Ver. 28. alpha beta\n# Chapter 10\nVer. 1. gamma", 9, "28-28")
    check(refs_of(out) == ["BOOKX 9:28", "BOOKX 9:1"] and len(ignored(warns)) == 1,
          f"with the table, a heading for a chapter the book does not have is ignored: {refs_of(out)}")
    ns["get_kjv_lengths"] = lambda: None
    out, errs, warns = run(new, "Ver. 28. alpha beta\n# Chapter 10\nVer. 1. gamma", 9, "28-28")
    check(refs_of(out) == ["BOOKX 9:28", "BOOKX 10:1"] and not ignored(warns), "without the table, chapter 10 next to 9 is trusted")
    # S1: a full-width digit never matches (it used to raise KeyError in chapter_number)
    fw = chr(0xFF16)
    txt = f"Ver. 1. alpha beta\nCHAP. {fw}.\nVer. 2. gamma delta\n# Chapter {fw}\nVer. 3. zeta"
    try:
        check(ns["chapter_heads"](txt) == [], "full-width digit: no heading")
        out, errs, warns = run(new, txt, 5, "1-3")
        o_old, _, _ = run(old, txt, 5, "1-3")
        check(out == o_old and refs_of(out) == ["BOOKX 5:1", "BOOKX 5:2", "BOOKX 5:3"], "full-width digit: the old labels, no raise")
    except Exception as e:  # noqa: BLE001
        check(False, f"full-width digit raised {type(e).__name__}")
    # S3: with the table, a heading 1 is a new book only when the running chapter is the book's last
    ns["get_kjv_lengths"] = lambda: table
    txt = "Ver. 31. alpha beta\nCHAP. I.\nVer. 32. gamma delta"
    out, errs, warns = run(new, txt, 5, "31-32")
    check(refs_of(out) == ["BOOKX 5:31", "BOOKX 5:32"] and not errs and len(ignored(warns)) == 1,
          f"CHAP. II misread as I, running chapter 5 is not the last: ignored: {refs_of(out)}")
    out, errs, warns = run(new, txt, 9, "29-29")
    check(refs_of(out) == ["BOOKX 9:31", "BOOKX FILEPAGE12:32"],
          f"running chapter 9 is the last: the heading 1 is a new book: {refs_of(out)}")
    check(not ignored(warns), "new book at the last chapter: heading kept")
    ns["get_kjv_lengths"] = lambda: None
    out, errs, warns = run(new, txt, 5, "31-32")
    check(refs_of(out) == ["BOOKX 5:31", "BOOKX FILEPAGE12:32"] and not ignored(warns),
          "without the table the heading 1 stays a new book (round 1 behaviour)")
    # round 3b: the metadata is already on the new book, so its chapter (28) does not exist in the 9-chapter BOOKX
    ns["get_kjv_lengths"] = lambda: table
    out, errs, warns = run(new, "# Chapter I\nVer. 1. alpha beta gamma", 28, "1")
    check(refs_of(out) == ["BOOKX 1:1"] and not ignored(warns) and "BOOKX 28:1" not in refs_of(out),
          f"page403 shape (meta chapter beyond the book, heading 1, Ver. 1): possible label, never 28:1: {refs_of(out)}")
    out, errs, warns = run(new, "Ver. 5. aa bb\n# Chapter I\nVer. 1. cc dd", 28, "5-5")
    check(refs_of(out) == ["BOOKX 28:5", "BOOKX FILEPAGE12:1"] and not ignored(warns),
          f"meta chapter beyond the book, heading 1 mid-page: kept, the unplaced form: {refs_of(out)}")
    out, errs, warns = run(new, "Ver. 31. alpha beta\nCHAP. I.\nVer. 32. gamma delta", 8, "31-32")
    check(refs_of(out) == ["BOOKX 8:31", "BOOKX 8:32"] and len(ignored(warns)) == 1,
          f"a misread CHAP. I where the running chapter 8 exists and is not last is still ignored: {refs_of(out)}")
    # S4: a verse range counts its last number
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "01-BXX.usfm"), "w", encoding="utf-8") as f:
            f.write("\\h Bookx\n\\c 1\n\\v 1 words\n\\v 2-3 words\n\\c 2\n\\v 1 x\n\\v 2" + chr(0x2013) + "4 y\n")
        check(ns["kjv_chapter_lengths"](td) == {"BOOKX": {1: 3, 2: 4}}, "kjv_chapter_lengths: a verse range counts its last number")
    # step 3 (an impossible marker takes the chapter before its heading): more cover
    ns["get_kjv_lengths"] = lambda: table
    two_hd = "Ver. 20. aa bb\n# Chapter VII\nVer. 23. cc dd\n# Chapter VIII\nVer. 24. ee ff"
    out, errs, warns = run(new, two_hd, 6, "20-20")
    moved = [w for w in warns if "impossible there; labelled" in w.getMessage()]
    check(refs_of(out) == ["BOOKX 6:20", "BOOKX 7:23", "BOOKX 7:24"] and not errs,
          f"step 3, second heading: the marker takes the chapter before that heading: {refs_of(out)}")
    check(len(moved) == 1 and "24" in moved[0].getMessage() and "page12_image1" in moved[0].getMessage(),
          "step 3, second heading: exactly one move, WARNING names page and verse")
    check(not [w for w in warns if "conflicts" in w.getMessage()], "step 3, second heading: step 2 did not switch (both readings have one impossible label)")
    out, errs, warns = run(new, "Ver. 20. aa bb\n# Chapter VII\nVer. 23. cc dd\nVer. 24. ee ff", 6, "20-20")
    check(refs_of(out) == ["BOOKX 6:20", "BOOKX 7:23", "BOOKX 7:24"] and not [w for w in warns if "impossible there" in w.getMessage()],
          "step 3: a marker that is possible after its heading is not moved")

    if checks != EXPECTED_CHECKS:
        print(f"FAIL: expected {EXPECTED_CHECKS} checks, ran {checks}")
        print(f"checks {checks}, failures {failures + 1}")
        sys.exit(1)
    print(f"checks {checks}, failures {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
