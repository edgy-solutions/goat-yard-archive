"""F37 / F36: a page where one book ends and the next begins; an empty vision read.

F37: markers that stand before a new book's first chapter heading ("CHAP. I." after the first marker)
are held (unknown book/chapter, FILEPAGE form) with an ERROR, not labelled with the metadata chapter.
Markers after that heading take the page's book only when a title line for the page's book (all capitals,
the book name as a whole word) stands between the last earlier marker and the heading.
F36: load_markdown logs an ERROR when the file it returns is empty or whitespace only.

Plain script (no pytest). Does NOT import align_verses (it imports baml_client and calls load_dotenv).
Method sources are read with ast and compiled into one namespace, called on a stand-in object.
OLD = `git show cfa6160:pipeline/scripts/align_verses.py` (before this change). All page texts are made up,
in plain English words, with made-up book names.

Run:  .venv/bin/python -B -I pipeline/scripts/test_align_book_change_f37.py
Env:  ALIGN_SRC=<path> tests another copy of align_verses.py (mutant proofs).
"""
import ast
import logging
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import textwrap
import typing

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_PATH = os.environ.get("ALIGN_SRC") or os.path.join(HERE, "align_verses.py")
OLD_COMMIT = "cfa6160"
METHODS = ("extract_verses_regex", "_create_verse_chunk", "load_markdown")
MODULE_NAMES = ("CHAPTER_HEAD_RE", "chapter_number", "chapter_heads", "page_start_chapter", "chapter_at",
                "_KJV_CACHE", "kjv_usfm_directory", "kjv_chapter_lengths", "get_kjv_lengths", "label_possible",
                "kjv_guard_book", "trusted_heads")
EXPECTED_CHECKS = 70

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


def load_stub(src):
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
    ns["get_kjv_lengths"] = lambda: None  # never read the machine's Bible files
    return stub


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


def capture(fn):
    cap = Capture()
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    try:
        result = fn()
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
    return result, [r for r in cap.records if r.levelno == logging.ERROR]


def run(stub, text, chapter, book="BOOKY", verse="1-3", page="page794_image1"):
    md = {"book_name": book, "chapter": chapter, "verse": verse}
    out, errors = capture(lambda: stub.extract_verses_regex(text, md, page))
    return [v["verse_ref"] for v in out], errors


def page(title_lines, first=("32", "33", "34"), second=("1", "2", "3")):
    parts = [f"Ver. {n}. word{n} alpha beta" for n in first]
    parts += title_lines
    parts += ["CHAP. I."]
    parts += [f"Ver. {n}. text{n} gamma delta" for n in second]
    return "\n".join(parts)


def held(n, book="BOOKY", pg="FILEPAGE794"):
    return f"{book} {pg}:{n}"


def msgs(errors, tag):
    return [r.getMessage() for r in errors if tag in r.getMessage()]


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
    old = load_stub(old_src)

    after = [held(n, pg="FILEPAGE794") for n in (1, 2, 3)]
    pre_held = [held(n) for n in (32, 33, 34)]
    pre_old = [f"BOOKY 1:{n}" for n in (32, 33, 34)]
    new_labels = [f"BOOKY 1:{n}" for n in (1, 2, 3)]

    # ---- a. the p794-like page
    text = page(["BOOKY."])
    refs, errs = run(new, text, 1)
    check(refs == pre_held + new_labels, f"a: 32-34 held, 1-3 labelled BOOKY 1:n: {refs}")
    f37 = msgs(errs, "[F37]")
    check(len(f37) == 3, f"a: three [F37] ERRORs: {len(f37)}")
    check(all(("page794_image1" in m and "BOOKY" in m and "new book" in m) for m in f37), "a: each [F37] names page, book, new book")
    check([any(f" {n} " in m or f"marker {n}" in m for m in f37) for n in (32, 33, 34)] == [True] * 3,
          "a: the [F37] messages name verses 32, 33, 34")
    check(not msgs(errs, "[F29]"), "a: no [F29] ERROR (the markers after the heading are labelled)")
    refs_old, _ = run(old, text, 1)
    check(refs_old == pre_old + after, f"a: cfa6160 gave the wrong book to 32-34 and held 1-3: {refs_old}")
    for form in ("## BOOKY.", "**BOOKY.**", "  BOOKY:  ", "THE BOOK OF BOOKY"):
        refs, errs = run(new, page([form]), 1)
        check(refs == pre_held + new_labels, f"a: title form {form!r} counts: {refs}")

    # ---- a2. the title line stands AFTER the heading
    head3 = "\n".join(f"Ver. {n}. word{n} alpha beta" for n in (32, 33, 34))
    tail3 = "\n".join(f"Ver. {n}. text{n} gamma delta" for n in (1, 2, 3))
    text_a2 = f"{head3}\nCHAP. I.\nBOOKY.\n{tail3}"
    refs, errs = run(new, text_a2, 1)
    # F38 20261224: the introduction after the heading is its own chunk
    check(refs == pre_held + ["BOOKY 1"] + new_labels, f"a2: title after the heading: the labels of a with the BOOKY 1 introduction chunk: {refs}")
    check(not msgs(errs, "[F29]") and len(msgs(errs, "[F37]")) == 3, "a2: three [F37] ERRORs, no [F29] ERROR")
    text_a2b = f"{head3}\n# Chapter I\nTHE FIRST BOOK OF BOOKY, CALLED BOOKY.\nan introduction in words\n{tail3}"
    refs, errs = run(new, text_a2b, 1)
    # F38 20261224: the introduction after the heading is its own chunk
    check(refs == pre_held + ["BOOKY 1"] + new_labels, f"a2: long title line, then an introduction, then the markers: the labels of a with the BOOKY 1 introduction chunk: {refs}")
    # a title line only after the first marker that follows the heading does not count
    text_a3 = f"{head3}\nCHAP. I.\nVer. 1. text1 gamma delta\nBOOKY.\nVer. 2. text2 gamma\nVer. 3. text3 gamma"
    refs, errs = run(new, text_a3, 1)
    check(refs == pre_held + after, f"a3: title line after the first marker following the heading does not count: {refs}")
    check(len(msgs(errs, "[F29]")) == 3, "a3: the three markers after the heading keep the [F29] ERROR")

    # ---- b. no title line
    text_b = page([])
    refs, errs = run(new, text_b, 1)
    check(refs == pre_held + after, f"b: no title line: 32-34 held, 1-3 held: {refs}")
    check(len(msgs(errs, "[F37]")) == 3 and len(msgs(errs, "[F29]")) == 3, "b: three [F37] and three [F29] ERRORs")
    refs_old, _ = run(old, text_b, 1)
    check(refs[3:] == refs_old[3:], "b: labels after the heading equal cfa6160's")

    # ---- c. a title naming another book
    text_c = page(["BOOKZ."])
    refs, errs = run(new, text_c, 1)
    check(refs == pre_held + after, f"c: title for another book: 1-3 held: {refs}")
    refs_old, _ = run(old, text_c, 1)
    check(refs[3:] == refs_old[3:], "c: labels after the heading equal cfa6160's")
    refs, _ = run(new, page(["BOOKYS."]), 1)
    check(refs[3:] == after, f"c: BOOKYS is not the whole word BOOKY: {refs[3:]}")

    # ---- d. lower-case / mixed-case mention only
    for line in ("the book of Booky", "Booky.", "THE BOOK OF Booky", "BOOKY and the other things said"):
        text_d = page([line])
        refs, errs = run(new, text_d, 1)
        check(refs == pre_held + after, f"d: {line!r} is not a title line: {refs}")
        refs_old, _ = run(old, text_d, 1)
        check(refs[3:] == refs_old[3:], f"d: {line!r}: labels after the heading equal cfa6160's")

    # ---- e. metadata names the old book, chapter 27
    text_e = page(["BOOKY."])
    refs, errs = run(new, text_e, 27, book="BOOKX", verse="32-34")
    want_e = [f"BOOKX 27:{n}" for n in (32, 33, 34)] + [held(n, "BOOKX") for n in (1, 2, 3)]
    check(refs == want_e, f"e: old book labelled as before, 1-3 held: {refs}")
    check(not msgs(errs, "[F37]"), "e: no [F37] ERROR (the chapter is in force)")
    refs_old, _ = run(old, text_e, 27, book="BOOKX", verse="32-34")
    check(refs == refs_old, f"e: identical to cfa6160: {refs_old}")

    # ---- f. heading at the top, before any marker
    text_f = "CHAP. I.\nVer. 1. aa bb cc\nVer. 2. dd ee ff\nVer. 3. gg hh ii"
    refs, errs = run(new, text_f, 1)
    refs_old, _ = run(old, text_f, 1)
    check(refs == ["BOOKY 1:1", "BOOKY 1:2", "BOOKY 1:3"] and not errs, f"f: heading at the top: {refs}")
    check(refs == refs_old, f"f: identical to cfa6160: {refs_old}")
    text_f2 = "BOOKY.\n" + text_f
    refs, errs = run(new, text_f2, 1)
    refs_old, _ = run(old, text_f2, 1)
    check(refs == refs_old and not errs, f"f: a title line above a top heading changes nothing: {refs}")

    # ---- g. load_markdown: empty file, whitespace file, non-empty file; all three paths
    base = os.environ.get("F37_TMP")
    with tempfile.TemporaryDirectory(dir=base) as td:
        pg = "page794_image1"
        contents = [("empty", ""), ("whitespace", " \n\t \n"), ("non-empty", "Ver. 1. aa bb\n")]
        layouts = [("normalized", "qwen_x", f"{pg}_normalized.md"),
                   ("raw in vision dir", "qwen_x", f"{pg}.md"),
                   ("main dir", "", f"{pg}.md")]
        for lname, sub, fname in layouts:
            for cname, content in contents:
                d = pathlib.Path(td) / f"{lname.replace(' ', '_')}_{cname}"
                (d / sub if sub else d).mkdir(parents=True)
                with open((d / sub if sub else d) / fname, "w", encoding="utf-8", newline="") as f:
                    f.write(content)
                new.extracted_dir = d
                got, errs = capture(lambda: new.load_markdown(pg))
                f36 = msgs(errs, "[F36]")
                want_n = 0 if cname == "non-empty" else 1
                check(got == content, f"g: {lname}, {cname}: content returned unchanged")
                check(len(f36) == want_n, f"g: {lname}, {cname}: {want_n} [F36] ERROR(s), got {len(f36)}")
                if want_n:
                    check(bool(f36) and pg in f36[0] and fname in f36[0], f"g: {lname}, {cname}: [F36] names the page and the path")

    # ---- h. GX review 20261224: metadata names the old book; running heads; "THE END OF"
    old27 = [f"BOOKY 27:{n}" for n in (32, 33, 34)]
    for form in ("THE END OF BOOKY.", "BOOKY.", "THE BOOK OF BOOKY"):
        text_h = page([form])
        refs, errs = run(new, text_h, 27)
        check(refs == old27 + after, f"h: metadata chapter 27, title {form!r}: 32-34 BOOKY 27:n, 1-3 held: {refs}")
        check(len(msgs(errs, "[F29]")) == 3 and not msgs(errs, "[F37]"), f"h: metadata 27, {form!r}: three [F29], no [F37]")
        refs_old, _ = run(old, text_h, 27)
        check(refs == refs_old, f"h: metadata 27, {form!r}: labels equal cfa6160's")
    for form in ("706 BOOKY. CH.I. V", "THE END OF BOOKY."):
        refs, errs = run(new, page([form]), 1)
        check(refs == pre_held + after, f"h: metadata 1, only {form!r}: 1-3 held: {refs}")

    if checks != EXPECTED_CHECKS:
        print(f"FAIL: expected {EXPECTED_CHECKS} checks, ran {checks}")
        print(f"checks {checks}, failures {failures + 1}")
        sys.exit(1)
    print(f"checks {checks}, failures {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
