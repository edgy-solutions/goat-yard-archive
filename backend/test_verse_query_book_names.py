"""Multi-word and numbered book names in a bare verse reference.

Run: python test_verse_query_book_names.py   (from backend/, offline; it reads no network and no data file)

Before the fix the book group of the reference regex was one word, so "Song of Solomon 2:1" and
"Song of Songs 2:1" fell silently to general search although the map has keys for both, and
"I John 3:16", "First John 3:16", "1st John 3:16" did the same. This file checks, on the real module:
- multi-word names, numbered-prefix spellings, the two visitor aliases and one pair of straight
  double quotes give the expected refs;
- an unknown multi-word lead-in ("what does Genesis 1:1 mean", "the book of Ruth 1:1") is still None;
- "is 1:1" still gives what it gave on b2a9377 (ISAIAH 1:1), and "i 1:1" / "first 1:1" stay None;
- the aliases live in verse_ref_query.py, not in bible_mapping.py.

The check count is asserted at the end, and each case is guarded so that a raise is a failed check
and not an aborted run.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import verse_ref_query as V                                      # noqa: E402
from bible_mapping import BIBLE_BOOK_MAP                         # noqa: E402

checks = 0
failures = []


def check(name, ok, detail=""):
    global checks
    checks += 1
    if ok:
        print("   PASS  %s" % name)
    else:
        print("   FAIL  %s -- %s" % (name, detail))
        failures.append(name)


def refs(q):
    """The refs list, "None", or "refused:<kind>"; a raise of any other kind is reported as text."""
    try:
        r = V.parse_verse_query(q)
    except V.VerseQueryRefused as e:
        return "refused:" + e.kind
    except Exception as e:                                       # a raise must fail the check, not the run
        return "RAISED %r" % (e,)
    return None if r is None else r.refs


CASES = [
    ("Song of Solomon 2:1", ["SONG OF SOLOMON 2:1"]),
    ("Song of Songs 2:1", ["SONG OF SOLOMON 2:1"]),
    ("song  of  solomon 2:1", ["SONG OF SOLOMON 2:1"]),
    ("Canticles 2:1", ["SONG OF SOLOMON 2:1"]),
    ("Revelations 1:1", ["REVELATION 1:1"]),
    ("I John 3:16", ["1 JOHN 3:16"]),
    ("II Kings 2:1", ["2 KINGS 2:1"]),
    ("III John 4", ["3 JOHN 1:4"]),
    ("First John 3:16", ["1 JOHN 3:16"]),
    ("Second Kings 2:1", ["2 KINGS 2:1"]),
    ("1st John 3:16", ["1 JOHN 3:16"]),
    ("2nd Peter 1:1", ["2 PETER 1:1"]),
    ('"Genesis 1:1"', ["GENESIS 1:1"]),
    ('"Genesis 1:1"?', ["GENESIS 1:1"]),
    ("Song of Solomon 2:1-3", ["SONG OF SOLOMON 2:1", "SONG OF SOLOMON 2:2", "SONG OF SOLOMON 2:3"]),
    ("what does Genesis 1:1 mean", None),
    ("Genesis 1:1 what does it mean", None),
    ("the book of Ruth 1:1", None),
    ("is 1:1", ["ISAIAH 1:1"]),          # what b2a9377 gave: "is" is a map key for Isaiah
    ("i 1:1", None),
    ("first 1:1", None),
    ("Song 2:1", ["SONG OF SOLOMON 2:1"]),   # unchanged: "song" is already a map key
    ("John 3:16", ["JOHN 3:16"]),
]

for q, want in CASES:
    got = refs(q)
    check("%r -> %r" % (q, want), got == want, got)

check("Song of Solomon 2 is refused as a whole chapter (as any chapter-only reference)",
      refs("Song of Solomon 2") == "refused:chapter", refs("Song of Solomon 2"))
check("I Samuel 3:4-3:2 is a recognised book, and the backwards range is refused",
      str(refs("I Samuel 3:4-3:2")).startswith("refused:"), refs("I Samuel 3:4-3:2"))
check("the aliases are in verse_ref_query.py and not in bible_mapping.py",
      V.QUERY_BOOK_ALIASES == {"canticles": "song of solomon", "revelations": "revelation"}
      and "canticles" not in BIBLE_BOOK_MAP and "revelations" not in BIBLE_BOOK_MAP)
check("both alias targets are keys of the map",
      all(t in BIBLE_BOOK_MAP for t in V.QUERY_BOOK_ALIASES.values()))
check("an unquoted unmatched quote is not stripped: '\"Genesis 1:1' is None",
      refs('"Genesis 1:1') is None, refs('"Genesis 1:1'))

print()
print("-" * 70)
EXPECTED_CHECKS = len(CASES) + 5
print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d." % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
