"""F40: column order after a mid-page chapter heading.

The vision read sometimes puts the new chapter's first markers before the old chapter's last ones
(old 38 39 / new 1 40 41 42 2). extract_verses_regex now gives a marker after a heading the OLD chapter when it
continues the old chapter's run (old_next = last old marker + 1), the new chapter's run has started, the marker is
not just one skipped marker of the new chapter, and the KJV says the verse exists in the old chapter.

Plain script (no pytest). Does NOT import align_verses (it imports baml_client and calls load_dotenv):
the stand-in object comes from load_stub of test_align_chapter_mid_page_f29.py, loaded with importlib.
BASE = `git show 4074401:pipeline/scripts/align_verses.py` (the F39 fix, before this change).
All page texts here are made up, in plain English words, with a made-up book name and a made-up KJV table.

Run:  .venv/bin/python -B -I pipeline/scripts/test_align_column_order_f40.py
Env:  ALIGN_SRC=<path> tests another copy of align_verses.py (mutant proofs).
"""
import importlib.util
import logging
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_PATH = os.environ.get("ALIGN_SRC") or os.path.join(HERE, "align_verses.py")
BASE_COMMIT = "4074401"
EXPECTED_CHECKS = 45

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
    """Returns (full output, ERROR records, WARNING records)."""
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
    return out, pick(logging.ERROR), pick(logging.WARNING)


def refs_of(out):
    return [v["verse_ref"] for v in out]


def f40(records):
    return [r for r in records if "[F40]" in r.getMessage()]


def page(parts):
    """parts: a list of ints (a verse marker) and strings (a heading line). Made-up words after each marker."""
    lines = []
    for p in parts:
        if isinstance(p, int):
            lines.append(f"Ver. {p}. word{p} and more")
        else:
            lines.append(p)
    return "\n".join(lines)


def main():
    # extract_verses_regex writes debug_missing_verses.txt in the cwd for verse ranges: keep it out of the repo
    scratch = tempfile.TemporaryDirectory(prefix="f40_test_")
    os.chdir(scratch.name)
    t29 = load_f29_module()
    new_src = open(NEW_PATH, encoding="utf-8").read()
    base_src = subprocess.run(
        ["git", "show", f"{BASE_COMMIT}:pipeline/scripts/align_verses.py"],
        cwd=HERE, check=True, capture_output=True, text=True).stdout
    t29.MODULE_NAMES = t29.MODULE_NAMES + ("RAW_CHAPTER_HEAD_RE", "RAW_HEADLIKE_RE", "raw_chapter_heads",
                                           "raw_unparsed_headlike")
    t29.METHODS = t29.METHODS + ("load_raw_read",)
    try:
        new = t29.load_stub(new_src)
        base = t29.load_stub(base_src)
    except AssertionError as e:
        print(f"FAIL: the module functions or methods could not be read: {e}")
        print("checks 0, failures 1")
        sys.exit(1)

    def use_table(table):
        new.ns["get_kjv_lengths"] = (lambda: table)
        base.ns["get_kjv_lengths"] = (lambda: table)

    H7 = "# Chapter 7"
    H8 = "# Chapter 8"

    # ---- a. p946 shape: old chapter 6 has 42 verses, new chapter 7 has 56
    use_table({"BOOKX": {5: 30, 6: 42, 7: 56, 8: 50}})
    out, errs, warns = run(new, page([38, 39, H7, 1, 40, 41, 42, 2]), 6, "38-39")
    want = ["BOOKX 6:38", "BOOKX 6:39", "BOOKX 7:1", "BOOKX 6:40", "BOOKX 6:41", "BOOKX 6:42", "BOOKX 7:2"]
    check(refs_of(out) == want, f"a: p946 shape labels: {refs_of(out)}")
    check(len(f40(warns)) == 3, f"a: three [F40] WARNINGs: {len(f40(warns))}")
    check(f40(warns) and "page12_image1" in f40(warns)[0].getMessage() and "verse 40" in f40(warns)[0].getMessage()
          and "chapter 7" in f40(warns)[0].getMessage() and "chapter 6's run" in f40(warns)[0].getMessage(),
          "a: the [F40] WARNING names the page, verse, new and old chapter")
    check(not errs, "a: no ERROR")
    ob = run(base, page([38, 39, H7, 1, 40, 41, 42, 2]), 6, "38-39")[0]
    check(refs_of(ob) == ["BOOKX 6:38", "BOOKX 6:39", "BOOKX 7:1", "BOOKX 7:40", "BOOKX 7:41", "BOOKX 7:42", "BOOKX 7:2"],
          f"a: the F39 base kept 40 41 42 in the new chapter: {refs_of(ob)}")

    # ---- b. p601 shape: 47 / 1 48 49 50, old 50 verses, new 56
    use_table({"BOOKX": {5: 30, 6: 50, 7: 56, 8: 50}})
    out, errs, warns = run(new, page([47, H7, 1, 48, 49, 50]), 6, "47-47")
    check(refs_of(out) == ["BOOKX 6:47", "BOOKX 7:1", "BOOKX 6:48", "BOOKX 6:49", "BOOKX 6:50"],
          f"b: p601 shape labels: {refs_of(out)}")
    check(len(f40(warns)) == 3, "b: three [F40] WARNINGs")

    # ---- c. p505 shape: 36 / 1 2 3 37 4 5 6, old 37 verses, new 72
    use_table({"BOOKX": {5: 30, 6: 37, 7: 72, 8: 50}})
    out, errs, warns = run(new, page([36, H7, 1, 2, 3, 37, 4, 5, 6]), 6, "36-36")
    check(refs_of(out) == ["BOOKX 6:36", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 7:3", "BOOKX 6:37", "BOOKX 7:4",
                           "BOOKX 7:5", "BOOKX 7:6"], f"c: p505 shape labels: {refs_of(out)}")
    check(len(f40(warns)) == 1, "c: one [F40] WARNING")

    # ---- d. a normal page: 20 / 1 2 3, old chapter 20 verses
    use_table({"BOOKX": {5: 30, 6: 20, 7: 56, 8: 50}})
    pd = page([20, H7, 1, 2, 3])
    out, errs, warns = run(new, pd, 6, "20-20")
    check(refs_of(out) == ["BOOKX 6:20", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 7:3"], f"d: normal page: {refs_of(out)}")
    check(not f40(warns), "d: no [F40] WARNING")
    check(out == run(base, pd, 6, "20-20")[0], "d: identical to the F39 base")

    # ---- e. the old chapter is finished: 19 20 / 1 2 21 -> 21 stays new (impossible in the old chapter)
    pe = page([19, 20, H7, 1, 2, 21])
    out, errs, warns = run(new, pe, 6, "19-20")
    check(refs_of(out) == ["BOOKX 6:19", "BOOKX 6:20", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 7:21"], f"e: labels: {refs_of(out)}")
    check(not f40(warns), "e: no [F40] WARNING")
    check(out == run(base, pe, 6, "19-20")[0], "e: identical to the F39 base")

    # ---- f. one skipped marker: 3 / 1 2 4, old chapter longer -> 4 stays new
    use_table({"BOOKX": {5: 30, 6: 40, 7: 56, 8: 50}})
    pf = page([3, H7, 1, 2, 4])
    out, errs, warns = run(new, pf, 6, "3-3")
    check(refs_of(out) == ["BOOKX 6:3", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 7:4"], f"f: labels: {refs_of(out)}")
    check(not f40(warns), "f: no [F40] WARNING")
    check(out == run(base, pf, 6, "3-3")[0], "f: identical to the F39 base")
    # and the next marker: 3 / 1 2 3 5 is also the new chapter's run with one skipped (5 vs new_next 4)
    pf2 = page([3, H7, 1, 2, 4, 5])
    out, _, warns = run(new, pf2, 6, "3-3")
    check(refs_of(out)[-2:] == ["BOOKX 7:4", "BOOKX 7:5"] and not f40(warns),
          f"f: 3 / 1 2 4 5, the run goes on in the new chapter: {refs_of(out)}")

    # ---- g. old continuation before any new marker: 37 / 38 1 2 -> unchanged from today's labels
    pg = page([37, H7, 38, 1, 2])
    out, errs, warns = run(new, pg, 6, "37-37")
    check(refs_of(out) == ["BOOKX 6:37", "BOOKX 7:38", "BOOKX 7:1", "BOOKX 7:2"], f"g: labels: {refs_of(out)}")
    check(not f40(warns), "g: no [F40] WARNING")
    check(out == run(base, pg, 6, "37-37")[0], "g: identical to the F39 base")

    # ---- h. two headings, column order after the second only
    ph = page([40, H7, 1, 2, 3, H8, 1, 4, 5, 2])
    out, errs, warns = run(new, ph, 6, "40-40")
    check(refs_of(out) == ["BOOKX 6:40", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 7:3", "BOOKX 8:1", "BOOKX 7:4", "BOOKX 7:5",
                           "BOOKX 8:2"],
          f"h: only the second heading's markers change: {refs_of(out)}")
    check(len(f40(warns)) == 2 and all("chapter 8" in w.getMessage() for w in f40(warns)),
          "h: two [F40] WARNINGs, both for the heading of chapter 8")
    ob = run(base, ph, 6, "40-40")[0]
    check(refs_of(ob)[:5] == refs_of(out)[:5] and refs_of(ob)[5:] == ["BOOKX 8:4", "BOOKX 8:5", "BOOKX 8:2"],
          f"h: the base differs only after the second heading: {refs_of(ob)}")

    # ---- j. round 2 (cold review). S1: a real skip in the new chapter that lands on old_next stays new
    use_table({"BOOKX": {5: 30, 6: 42, 7: 56, 8: 50}})
    for label, parts, mv in (("j1 [5|H7|1 6]", [5, H7, 1, 6], "5-5"), ("j2 [4|H7|1 2 5]", [4, H7, 1, 2, 5], "4-4"),
                             ("j3 [5|H7|1 6 7]", [5, H7, 1, 6, 7], "5-5")):
        pj = page(parts)
        out, errs, warns = run(new, pj, 6, mv)
        check(out == run(base, pj, 6, mv)[0] and not f40(warns), f"{label}: labelled as the F39 base does: {refs_of(out)}")
    check(refs_of(run(new, page([5, H7, 1, 6]), 6, "5-5")[0])[-1] == "BOOKX 7:6", "j1: the 6 is chapter 7")
    check(refs_of(run(new, page([4, H7, 1, 2, 5]), 6, "4-4")[0])[-1] == "BOOKX 7:5", "j2: the 5 is chapter 7")

    # ---- k. both branches of the confirmation (old chapter 6 has 42 verses)
    # k1: the run ends on the old chapter's last verse, nothing follows
    out, _, warns = run(new, page([40, H7, 1, 2, 41, 42]), 6, "40-40")
    check(refs_of(out) == ["BOOKX 6:40", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 6:41", "BOOKX 6:42"] and len(f40(warns)) == 2,
          f"k1: run ends on the last old verse: kept: {refs_of(out)}")
    # k2: the run is not at the end of the old chapter, but the next marker is the new chapter's next one
    out, _, warns = run(new, page([36, H7, 1, 2, 3, 37, 4]), 6, "36-36")
    check(refs_of(out) == ["BOOKX 6:36", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 7:3", "BOOKX 6:37", "BOOKX 7:4"]
          and len(f40(warns)) == 1, f"k2: the new chapter resumes after the run: kept: {refs_of(out)}")
    # k3: neither: the next marker is not the new chapter's next one
    pk3 = page([36, H7, 1, 2, 3, 37, 9])
    out, _, warns = run(new, pk3, 6, "36-36")
    check(refs_of(out) == ["BOOKX 6:36", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 7:3", "BOOKX 7:37", "BOOKX 7:9"]
          and not f40(warns) and out == run(base, pk3, 6, "36-36")[0],
          f"k3: not confirmed: the base labels: {refs_of(out)}")

    # ---- l. S2: the last marker before the second heading is itself an old-chapter marker (chapter 6 has 38 verses)
    use_table({"BOOKX": {5: 30, 6: 38, 7: 56, 8: 50}})
    pl = page([37, H7, 1, 2, 38, H8, 1, 39, 2])
    out, _, warns = run(new, pl, 6, "37-37")
    check(refs_of(out) == ["BOOKX 6:37", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 6:38", "BOOKX 8:1", "BOOKX 8:39", "BOOKX 8:2"],
          f"l: 39 after the second heading is not chapter 7: {refs_of(out)}")

    # k4: one skipped marker of the new chapter is never read as the old chapter, even if the next marker resumes
    pk4 = page([3, H7, 1, 2, 4, 3])
    use_table({"BOOKX": {5: 30, 6: 40, 7: 56, 8: 50}})
    out, _, warns = run(new, pk4, 6, "3-3")
    check(out == run(base, pk4, 6, "3-3")[0] and not f40(warns), f"k4: 3 / 1 2 4 3: as the F39 base: {refs_of(out)}")
    use_table({"BOOKX": {5: 30, 6: 42, 7: 56, 8: 50}})

    # ---- m. conditions that no case above isolates (old chapter 6 has 42 verses)
    use_table({"BOOKX": {5: 30, 6: 42, 7: 56, 8: 50}})
    # m1: a jump that is not old_next is never the old chapter, even when the next marker resumes the new run
    pm1 = page([38, 39, H7, 1, 2, 9, 3])
    out, _, warns = run(new, pm1, 6, "38-39")
    check(refs_of(out) == ["BOOKX 6:38", "BOOKX 6:39", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 7:9", "BOOKX 7:3"]
          and not f40(warns), f"m1: a marker that is not old_next stays new: {refs_of(out)}")
    # m2: markers after the next heading belong to that heading's pass only
    pm2 = page([10, H7, 1, 2, H8, 1, 11, 12, 3])
    out, _, warns = run(new, pm2, 6, "10-10")
    check(refs_of(out) == ["BOOKX 6:10", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 8:1", "BOOKX 8:11", "BOOKX 8:12", "BOOKX 8:3"]
          and not f40(warns), f"m2: the first heading's pass stops at the second heading: {refs_of(out)}")
    # m3: a heading with no marker between it and the one before: old_next must not come from further back
    pm3 = page([10, H7, H8, 1, 11, 2])
    out, _, warns = run(new, pm3, 6, "10-10")
    check(out == run(base, pm3, 6, "10-10")[0] and not f40(warns),
          f"m3: two headings in a row: as the F39 base: {refs_of(out)}")

    # ---- n. named limits (check of the fixes, HE 20261224): these pin what the rule does, not what is right
    # n1: a short old chapter (6 has 5 verses): a 5 after "1 2" is taken as old because 5 is its last verse,
    #     although a real 7:5 after a skipped 3 and 4 would read the same
    use_table({"BOOKX": {6: 5, 7: 56}})
    out, _, warns = run(new, page([4, H7, 1, 2, 5]), 6, "4-4")
    check(refs_of(out) == ["BOOKX 6:4", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 6:5"] and len(f40(warns)) == 1,
          f"n1: short old chapter: the last old verse is taken as old: {refs_of(out)}")
    use_table({"BOOKX": {5: 30, 6: 42, 7: 56, 8: 50}})
    # n2: the new chapter resumes right after the run, so the run is confirmed even if it was a real new verse
    out, _, warns = run(new, page([5, H7, 1, 2, 6, 3]), 6, "5-5")
    check(refs_of(out) == ["BOOKX 6:5", "BOOKX 7:1", "BOOKX 7:2", "BOOKX 6:6", "BOOKX 7:3"] and len(f40(warns)) == 1,
          f"n2: confirmed by the next marker: taken as old: {refs_of(out)}")
    # n3: a tail run with no confirming marker that does not reach the old chapter's end stays new (as the base)
    pn3 = page([36, H7, 1, 2, 3, 37, 38])
    out, _, warns = run(new, pn3, 6, "36-36")
    check(out == run(base, pn3, 6, "36-36")[0] and not f40(warns),
          f"n3: unconfirmed tail run: as the F39 base: {refs_of(out)}")

    # ---- i. pages the rule must not touch
    pi_nohead = page([1, 2, 3, 4])
    pi_head = page([38, 39, H7, 1, 40, 41, 42, 2])
    use_table({"BOOKX": {5: 30, 6: 42, 7: 56, 8: 50}})
    check(run(new, pi_nohead, 6, "1-4")[0] == run(base, pi_nohead, 6, "1-4")[0],
          "i: a page with no headings: identical to the F39 base")
    for tbl_label, tbl in (("lengths None", None), ("book not in the table", {"OTHER": {6: 42, 7: 56}})):
        new.ns["get_kjv_lengths"] = (lambda t=tbl: t)
        base.ns["get_kjv_lengths"] = (lambda t=tbl: t)
        o_new, e_new, w_new = run(new, pi_head, 6, "38-39")
        o_base = run(base, pi_head, 6, "38-39")[0]
        check(o_new == o_base and not f40(w_new), f"i: {tbl_label}: identical to the F39 base, no [F40]")
    # the new-book case: a heading numbered 1 (F29 never uses lengths there)
    use_table({"BOOKX": {5: 30, 6: 42, 7: 56, 8: 50}})
    pnb = page([38, 39, "# Chapter 1", 1, 40, 41])
    check(run(new, pnb, 6, "38-39")[0] == run(base, pnb, 6, "38-39")[0], "i: a heading numbered 1: identical to the F39 base")

    if checks != EXPECTED_CHECKS:
        print(f"FAIL: expected {EXPECTED_CHECKS} checks, ran {checks}")
        print(f"checks {checks}, failures {failures + 1}")
        sys.exit(1)
    print(f"checks {checks}, failures {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
