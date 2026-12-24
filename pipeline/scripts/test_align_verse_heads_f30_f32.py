"""F30 / F31 / F32: verse heads in extract_verses_regex (synthetic English text only).

F30 grouped or mis-pointed heads at a line start; F31 footnote definition blocks removed in place
(not cut at the first one); F32 a mid-line "Ver. N." counts only before an upper-case letter.

Plain script (no pytest). Loads the method the way the F29 test does (its load_stub).
Run:  .venv/bin/python -B -I pipeline/scripts/test_align_verse_heads_f30_f32.py
Env:  ALIGN_SRC=<path> tests another copy of align_verses.py (mutant proofs).
      Mutants m1..m4 are built in memory and written to a scratch folder with --mutants <dir>.
"""
import importlib.util
import logging
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
F29 = os.path.join(HERE, "test_align_chapter_mid_page_f29.py")
NEW_PATH = os.environ.get("ALIGN_SRC") or os.path.join(HERE, "align_verses.py")
EXPECTED_CHECKS = 52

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


def load_f29():
    spec = importlib.util.spec_from_file_location("t29", F29)
    t = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(t)
    return t


def mutants(src):
    """m1 no group heads; m2 old footnote cut; m3 mid-line heads always count; m4 lookahead ignores group heads."""
    subs = {
        "m1": ("for gm in group_re.finditer(s):", "for gm in []:"),
        "m2": ("text = _drop_footnote_blocks(text)",
               "import re as _r\n        _fm = _r.search(r'\\n\\s*\\[\\^\\d+\\]:', text)\n"
               "        text = text[:_fm.start()] if _fm else text"),
        "m3": ("if _line_start(s, pm.start()) or _upper_follows(s, pm.end()):", "if True:"),
        "m4": ("h.content = s[h.cstart:(found[i + 1].s if i + 1 < len(found) else len(s))]",
               "h.content = s[h.cstart:min([x for x in plain_starts if x > h.s] or [len(s)])]"),
        # GU: x6 cut at the last block, x7 no-heads page keeps text after a block, x15 head test ignores groups
        "x6": ("kept = kept[:min(tail_cuts)]", "kept = kept[:max(tail_cuts)]"),
        "x7": ("(heads_at[-1] if heads_at else -1)", "(heads_at[-1] if heads_at else 10 ** 9)"),
        "x15": ("return bool(gm) and _upper_follows(line, gm.end(), need_space=True)", "return False"),
        # one per GO4 fix: y1a bold at a line start, y1b a run of * before the next word, y2 index 0, y3 chapter line
        "y1a": ("strip(' \\t\\ufeff*_') == ''", "strip(' \\t\\ufeff') == ''"),
        "y1b": ("re.compile(r'\\s[\\s*_]*(\\S)' if need_space else r'[\\s*_]*(\\S)')",
                "re.compile(r'\\s+[*_]?(\\S)' if need_space else r'\\s*[*_]?(\\S)')"),
        "y2": ("if i > 0:  # a definition", "if True:  # a definition"),
        "y3": ("\n                           and not CHAPTER_HEAD_RE.match(lines[i]))", ")"),
    }
    out = {}
    for k, (a, b) in subs.items():
        assert src.count(a) == 1, f"mutant {k}: anchor found {src.count(a)} times"
        out[k] = src.replace(a, b)
    return out


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--mutants":
        src = open(NEW_PATH, encoding="utf-8").read()
        for k, v in mutants(src).items():
            with open(os.path.join(sys.argv[2], f"align_{k}.py"), "w", encoding="utf-8") as f:
                f.write(v)
        print("mutants written")
        return
    t = load_f29()
    new = t.load_stub(open(NEW_PATH, encoding="utf-8").read())
    new.ns["get_kjv_lengths"] = lambda: None
    old_src = subprocess.run(["git", "show", f"{t.OLD_COMMIT}:pipeline/scripts/align_verses.py"],
                             cwd=HERE, check=True, capture_output=True, text=True).stdout
    old = t.load_stub(old_src, need_module=False)

    def go(stub, text):
        out, errs, warns = t.run(stub, text, "3", verse="1")
        # records hold the first and last 15 words (bodies here are shorter, so start_phrase is the text)
        return {v["verse_ref"]: v["start_phrase"] + " | " + v["end_phrase"] for v in out}, warns

    def body(d, ref):
        return next((v for k, v in d.items() if k == f"BOOKX 3:{ref}"), None)

    # sample record shape
    probe, _ = go(new, "Ver. 1. Alpha one.\nVer. 2. Beta two.")
    check(set(probe) == {"BOOKX 3:1", "BOOKX 3:2"}, "baseline: plain heads label 1 and 2")
    check(all(isinstance(v, str) and v for v in probe.values()), "baseline: record text is read")

    # F30 forms
    forms = [("Ver. 14,15. And", "14"), ("Ver. 30, 31. *And", "30"), ("Ver. 5, 6, 7. Reuben", "5"),
             ("Ver. 12—14. *The", "12"), ("Ver. 28-34. The", "28"), ("Ver. 13–34. And", "13"),
             ("Ver. 43: And", "43"), ("Ver. 5 Then", "5"), ("﻿Ver. 9,10. _And", "9"),
             ("  Ver. 20-22. Then", "20")]
    for head, first in forms:
        txt = "Ver. 1. First text here.\nVer. 2. Second text here.\n" + head + " grouped body words.\nMore body.\n"
        n, _ = go(new, txt)
        o, _ = go(old, txt)
        check(f"BOOKX 3:{first}" in n and "grouped body" in n[f"BOOKX 3:{first}"]
              and "grouped body" not in n["BOOKX 3:2"], f"F30 form {head!r}: own record labelled {first}")
        check("grouped body" in o["BOOKX 3:2"], f"F30 form {head!r}: OLD kept it under verse 2")
    # lookahead: a plain head after a group head ends the group's text
    n, _ = go(new, "Ver. 1. a\nVer. 14,15. And group body.\nVer. 16. Plain after.\n")
    check("Plain after" not in n.get("BOOKX 3:14", "Plain after") and "Plain after" in n.get("BOOKX 3:16", ""), "group text stops at the next head")
    # INFO log names page and group
    cap = t.Capture()
    root = logging.getLogger()
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    new.extract_verses_regex("Ver. 1. a\nVer. 30, 31. *And b\n", {"book_name": "BOOKX", "chapter": "3"}, "page12_image1")
    root.removeHandler(cap)
    check(any(r.levelno == logging.INFO and "30,31" in r.getMessage() and "page12_image1" in r.getMessage()
              for r in cap.records), "F30: INFO names the page and the whole group")
    # decreasing group
    n, w = go(new, "Ver. 1. a\nVer. 2. b\nVer. 15,14. And decreasing body.\n")
    check(any("15,14" in x.getMessage() for x in w), "decreasing group: WARNING")
    check("BOOKX 3:15" not in n and "decreasing body" in n["BOOKX 3:2"], "decreasing group: left as text")
    # lower-case after a group form is not a head
    n, _ = go(new, "Ver. 1. a\nVer. 14,15. and lower body.\n")
    check("BOOKX 3:14" not in n, "group form before a lower-case word is not a head")
    # a group form mid-line is not a head
    n, _ = go(new, "Ver. 1. a see Ver. 14,15. And more.\n")
    check("BOOKX 3:14" not in n, "group form not at a line start is not a head")

    # F31 page-94 shape
    p94 = ("Ver. 7. Seven text.\n[^1]: note one\ncontinues here\n\nVer. 8. Eight text.\n[^2]: note two\n\n"
           "Ver. 9. Nine text.\nVer. 10. Ten text.\n[^3]: note three\nmore\n\nVer. 11. Eleven text.\n")
    n, _ = go(new, p94)
    o, _ = go(old, p94)
    check(all(f"BOOKX 3:{v}" in n for v in (7, 8, 9, 10, 11)), "page-94 shape: verses 7-11 all present")
    check("note" not in " ".join(n.values()) and "continues" not in " ".join(n.values()),
          "page-94 shape: definition blocks removed")
    check("BOOKX 3:8" not in o, "page-94 shape: OLD lost verses 8 on")
    n8 = n.get("BOOKX 3:8", "")
    check(n8 == "Eight text. | Eight text.", "page-94 shape: text before a block is kept intact")
    # definition block ended by a head line without a blank line
    n, _ = go(new, "Ver. 1. One text.\n[^1]: note\nVer. 2. Two text.\n")
    check(set(n) == {"BOOKX 3:1", "BOOKX 3:2"} and "note" not in n["BOOKX 3:1"], "block ended by a Ver. head line")
    # text after the block kept
    n, _ = go(new, "Ver. 1. One text.\n[^1]: note\n\nAfter the note.\nVer. 2. Two text.\n")
    check("After the note" in n["BOOKX 3:1"] and "BOOKX 3:2" in n, "text after a block is kept when a head follows")
    n, _ = go(new, "Ver. 1. One text.\n[^1]: note\n\nLoose tail.\n")
    o, _ = go(old, "Ver. 1. One text.\n[^1]: note\n\nLoose tail.\n")
    check(n == o and "Loose" not in n["BOOKX 3:1"], "loose text after the last block, no head after it: dropped as OLD did")
    # usual footnotes at the end: identical to old
    usual = "Ver. 1. One text [^1].\nVer. 2. Two text.\n\n[^1]: note a\nmore a\n\n[^2]: note b\n"
    n, _ = go(new, usual)
    o, _ = go(old, usual)
    check(n == o, "footnotes at the end: identical to OLD")
    usual2 = "Spill text.\nVer. 4. Four.\n[^1]: note a\n"
    n, _ = go(new, usual2)
    o, _ = go(old, usual2)
    check(n == o, "footnotes at the end, with spillover: identical to OLD")

    # F32
    xref = "Ver. 1. First text which agrees with Ver. 29. for though more words.\nVer. 2. Second.\n"
    n, _ = go(new, xref)
    o, _ = go(old, xref)
    check(set(n) == {"BOOKX 3:1", "BOOKX 3:2"} and "Ver. 29." in n["BOOKX 3:1"] and "though more" in n["BOOKX 3:1"],
          "cross-reference stays inside its verse")
    check("BOOKX 3:29" in o, "cross-reference: OLD made a verse 29")
    real = "Ver. 1. First text runs on Ver. 2. *Second text here.\nVer. 3. Third.\n"
    n, _ = go(new, real)
    check({"BOOKX 3:1", "BOOKX 3:2", "BOOKX 3:3"} == set(n) and n["BOOKX 3:1"] == "First text runs on | First text runs on",
          "mid-line head before * and an upper-case letter is a head")
    real2 = "Ver. 1. First runs on Ver. 2. Second text.\n"
    n, _ = go(new, real2)
    check("BOOKX 3:2" in n, "mid-line head before an upper-case letter is a head")
    # line start plain heads unchanged, even before lower case
    n, _ = go(new, "Ver. 1. one\nVer. 2. lower case start\n")
    check("BOOKX 3:2" in n, "line-start plain head before lower case unchanged")
    n, _ = go(new, "Ver. 1. one\n   Ver. 2. lower case start\n")
    check("BOOKX 3:2" in n, "indented line-start plain head unchanged")

    # GU finding 1: a bold head is a head again, as the old pattern took it
    n, _ = go(new, "Ver. 1. One text.\n**Ver. 2.** Two text.\n")
    check({"BOOKX 3:1", "BOOKX 3:2"} == set(n), "bold head at a line start is a head")
    n, _ = go(new, "Ver. 1. One text.\n**Ver. 2, 3.** Two text.\n")
    check({"BOOKX 3:1", "BOOKX 3:2"} == set(n), "bold group head at a line start is a head (label 2)")
    n, _ = go(new, "Ver. 1. One text runs on **Ver. 2.** Two text.\n")
    check({"BOOKX 3:1", "BOOKX 3:2"} == set(n), "bold head in the middle of a line is a head")
    n, _ = go(new, "Ver. 1. One text.\n**Ver. 2.** lower text.\n")
    check({"BOOKX 3:1", "BOOKX 3:2"} == set(n), "bold head at a line start before lower case is a head (as OLD)")
    # GU finding 2: a definition on the first line does not empty the page
    n, _ = go(new, "[^1]: note\n\nBody one.")
    check(list(n) == ["BOOKX 3:1"] and "Body one." in n["BOOKX 3:1"] and "note" not in n["BOOKX 3:1"],
          "definition at the very start: removed, the text after it is kept")
    # GU finding 3: a block ends at a chapter heading line
    n, _ = go(new, "Ver. 1. One text.\n[^1]: a\n# Chapter IV\nVer. 1. Two text.\n")
    check({"BOOKX 3:1", "BOOKX 4:1"} == set(n), "block ends at a chapter heading line, which F29 then sees")
    # GU surviving mutants x6, x7, x15
    n, _ = go(new, "Ver. 1. One.\n[^1]: a\n\nLoose one.\n[^2]: b\n\nLoose two.\n")
    check("Loose" not in n["BOOKX 3:1"], "two blocks after the last head: cut at the first, not the last")
    n, _ = go(new, "Body\n\n[^1]: n\n\nloose tail")
    check(list(n) == ["BOOKX 3:1"] and n["BOOKX 3:1"] == "Body | Body", "page with no heads: body kept, tail after the block dropped")
    n, _ = go(new, "Ver. 1. One.\n[^1]: a\nVer. 2, 3. And two body.\n")
    check({"BOOKX 3:1", "BOOKX 3:2"} == set(n) and "two body" in n["BOOKX 3:2"],
          "a block directly followed by a group head does not swallow it")

    print(f"checks {checks}, failures {failures}")
    if checks != EXPECTED_CHECKS:
        print(f"FAIL: expected {EXPECTED_CHECKS} checks")
        sys.exit(1)
    sys.exit(1 if failures else 0)


main()
