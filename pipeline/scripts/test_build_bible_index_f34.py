"""F34 test: parse_usfm must not store footnotes, cross-references or heading lines.

Plain script. Synthetic USFM only. Prints PASS/FAIL per check, then
"N checks, M failures"; exit 1 on any failure.
Run: python test_build_bible_index_f34.py   (offline; needs git for the old-version comparison)
"""
import os
import shutil
import subprocess
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_PATH = os.path.join(HERE, "build_bible_index.py")
OLD_REV = "a617c64"
OLD_REL = "pipeline/scripts/build_bible_index.py"

# The module calls load_dotenv() at import: put a no-op stub in first.
_stub = types.ModuleType("dotenv")
_stub.load_dotenv = lambda *a, **k: False
sys.modules["dotenv"] = _stub


def load_from_string(name, source, filename):
    mod = types.ModuleType(name)
    mod.__file__ = filename
    exec(compile(source, filename, "exec"), mod.__dict__)
    return mod


def git_old_source():
    top = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return subprocess.run(["git", "-C", top, "show", f"{OLD_REV}:{OLD_REL}"],
                          capture_output=True, text=True, check=True).stdout


# (check name, verse key, expected new text, must differ from the original parse_usfm)
CASES = [
    ("footnote_at_verse_end", "TST 1:1", "In the light.", True),
    ("footnote_mid_verse", "TST 1:2", "alpha beta gamma.", True),
    ("footnote_adjacent_words_keeps_one_space", "TST 1:3", "alpha beta", True),
    ("two_footnotes_in_one_verse", "TST 1:4", "one two three.", True),
    ("footnote_spanning_line_break", "TST 1:5", "first part end.", True),
    ("heading_between_verses_before", "TST 1:6", "six words.", True),
    ("heading_between_verses_after", "TST 1:7", "seven follows.", False),
    ("heading_indented_by_spaces", "TST 1:8", "eight words.", True),
    ("plain_verse_unchanged", "TST 1:9", "plain text here.", False),
    ("strong_word_unchanged", "TST 1:10", "word and more.", False),
    ("add_and_nd_kept", "TST 1:11", "the added LORD said.", False),
    ("poetry_lines_joined_unchanged", "TST 1:12", "first second line.", False),
    ("cross_reference_removed", "TST 1:13", "a b", True),
    ("sc_tag_is_not_a_heading", "TST 1:14", "small caps", False),
    ("psalm_title_before_verse_1_not_stored", "TST 2:1", "body.", False),
    ("subscription_after_last_verse", "TST 3:1", "Last words.", True),
]
EXPECTED_CHECKS = 1 + 2 * len(CASES)

USFM = (
    "\\id TST test\n"
    "\\c 1\n"
    "\\p\n"
    "\\v 1 In the light.\\f + \\fr 1.1 \\ft a note\\f*\n"
    "\\v 2 alpha \\f + \\fr 1.2 \\ft n\\f* beta gamma.\n"
    "\\v 3 alpha\\f + \\fr 1.3 \\ft n\\f*beta\n"
    "\\v 4 one\\f + \\fr 1.4 \\ft x\\f* two \\f + \\fr 1.4 \\ft y\\f*three.\n"
    "\\v 5 first\\f + \\fr 1.5 \\ft note begins\n"
    "and continues\\f* part end.\n"
    "\\v 6 six words.\n"
    "\\s1 \\tl X ALPHA.\\tl*\n"
    "\\v 7 seven follows.\n"
    "\\v 8 eight words.\n"
    "   \\s1 an indented heading\n"
    "\\v 9 plain text here.\n"
    "\\v 10 \\w word|strong=\"H1\"\\w* and \\w more|strong=\"H2\"\\w*.\n"
    "\\v 11 the \\add added\\add* \\nd LORD\\nd* said.\n"
    "\\v 12 first\n"
    "\\q2 second line.\n"
    "\\v 13 a \\x - \\xo 1:1 \\xt ref\\x* b\n"
    "\\v 14 \\sc small\\sc* caps\n"
    "\\c 2\n"
    "\\d A title of no consequence.\n"
    "\\v 1 body.\n"
    "\\c 3\n"
    "\\v 1 Last words.\n"
    "\\s1 The end, written from nowhere.\n"
)

failures = 0
checks = 0


def check(name, ok, detail=""):
    global failures, checks
    checks += 1
    if ok:
        print(f"PASS {name}")
    else:
        failures += 1
        print(f"FAIL {name} {detail}")


def main():
    new = load_from_string("bbi_new", open(NEW_PATH, encoding="utf-8").read(), NEW_PATH)
    check("dotenv_stub_was_imported",
          sys.modules["dotenv"] is _stub and new.load_dotenv is _stub.load_dotenv)
    old = load_from_string("bbi_old", git_old_source(), f"{OLD_REV}:{OLD_REL}")

    tmp = tempfile.mkdtemp(prefix="f34_usfm_")
    try:
        with open(os.path.join(tmp, "TST.usfm"), "w", encoding="utf-8") as f:
            f.write(USFM)
        got_new = new.parse_usfm(tmp)
        got_old = old.parse_usfm(tmp)
    finally:
        shutil.rmtree(tmp)

    for name, key, expected, differs in CASES:
        n = got_new.get(key)
        o = got_old.get(key)
        check(f"new:{name}", n == expected, f"got {n!r} want {expected!r}")
        if differs:
            check(f"old_differs:{name}", o is not None and o != n, f"old {o!r} new {n!r}")
        else:
            check(f"old_same:{name}", o == n, f"old {o!r} new {n!r}")

    print(f"{checks} checks, {failures} failures")
    if checks != EXPECTED_CHECKS:
        print(f"FAIL check count: ran {checks}, expected {EXPECTED_CHECKS}")
        return 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
