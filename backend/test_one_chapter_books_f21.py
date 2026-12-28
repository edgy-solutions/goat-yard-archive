"""F21: a verse of a one-chapter book cited without its chapter ("Jude 3") is served as chapter 1.

Run: python test_one_chapter_books_f21.py   (from backend/, offline; it reads no network and no data file)

Before the fix, parse_verse_query read "Jude 3" as chapter 3 with no verse, and refused it as a whole chapter.
The answer box then told the visitor to "Ask for a verse (Jude 3:1)", which does not exist. The register check
is backend/test_answer_path_faults_f21.py on branch laneA1/answer-path-faults-040-20261222 (PR #40).

What this file proves:
- every name in ONE_CHAPTER_BOOKS is a book the parser's map gives, and the set is exactly the five books;
- each of the five, under every alias the map has for it, is served as chapter 1 when written "<book> 3";
- "Jude 1" is still refused as a whole chapter, with advice ("Jude 1:1") that names a real verse;
- nothing else changed: for every alias in the map and several query shapes, the result equals the result of
  the same source with the new clause taken out, except exactly the one-chapter, no-verse, chapter > 1 cases;
- each part of the new clause is load-bearing, by mutation of a copy of the source.

The check count is asserted at the end: a raise aborts the run, and the number of checks that ran is a check.
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import verse_ref_query as V                                      # noqa: E402
from bible_mapping import BIBLE_BOOK_MAP                         # noqa: E402

SRC = io.open(os.path.join(HERE, "verse_ref_query.py"), encoding="utf-8").read()
CLAUSE = ('    if first_verse is None and chapter > 1 and book in ONE_CHAPTER_BOOKS:\n'
          '        ref = "%s 1:%d" % (book, chapter)\n'
          '        return VerseQuery(book, 1, [chapter], [ref], "verse")\n')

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


def module_from(src, label):
    ns = {"__name__": "verse_ref_query_" + label}
    exec(compile(src, "<%s>" % label, "exec"), ns)
    return ns


def outcome(parse, refused_cls, q):
    """A comparable outcome: None, ("refused", kind, message) or ("served", book, chapter, verses, refs, kind)."""
    try:
        r = parse(q)
    except refused_cls as e:
        return ("refused", e.kind, e.message)
    if r is None:
        return None
    return ("served", r.book, r.chapter, list(r.verses), list(r.refs), r.kind)


def real(q):
    return outcome(V.parse_verse_query, V.VerseQueryRefused, q)


print("1. The set")
check("the new clause is in the source exactly once", SRC.count(CLAUSE) == 1, SRC.count(CLAUSE))
values = set(BIBLE_BOOK_MAP.values())
check("every ONE_CHAPTER_BOOKS name is a book the map gives",
      all(b in values for b in V.ONE_CHAPTER_BOOKS), sorted(set(V.ONE_CHAPTER_BOOKS) - values))
check("ONE_CHAPTER_BOOKS is exactly the five one-chapter books",
      V.ONE_CHAPTER_BOOKS == frozenset(["OBADIAH", "PHILEMON", "2 JOHN", "3 JOHN", "JUDE"]),
      sorted(V.ONE_CHAPTER_BOOKS))

print("2. The fault's cases")
for q, book, verse in [("Obadiah 4", "OBADIAH", 4), ("Philemon 7", "PHILEMON", 7), ("2 John 5", "2 JOHN", 5),
                       ("3 John 4", "3 JOHN", 4), ("Jude 3", "JUDE", 3)]:
    want = ("served", book, 1, [verse], ["%s 1:%d" % (book, verse)], "verse")
    check("%r is served as %s 1:%d" % (q, book, verse), real(q) == want, real(q))

aliases = sorted(k for k, v in BIBLE_BOOK_MAP.items() if v in V.ONE_CHAPTER_BOOKS)
bad = []
for a in aliases:
    got = real(a + " 3")
    if got != ("served", BIBLE_BOOK_MAP[a], 1, [3], ["%s 1:3" % BIBLE_BOOK_MAP[a]], "verse"):
        bad.append("%r -> %r" % (a + " 3", got))
served_aliases = [a for a in aliases if real(a + " 3") is not None]
check("every alias of the five books is served as chapter 1 verse 3", not bad, "; ".join(bad))
# Every alias, not one per book (cold review EH-2): an alias that stopped parsing would fail the check above.
check("the loop above covered every one of the five books",
      set(BIBLE_BOOK_MAP[a] for a in aliases) == set(V.ONE_CHAPTER_BOOKS) and served_aliases == aliases,
      (sorted(set(BIBLE_BOOK_MAP[a] for a in aliases)), served_aliases))

print("3. What stays as it was")
r = real("Jude 1")
check("'Jude 1' is still refused as a whole chapter", r is not None and r[:2] == ("refused", "chapter"), r)
check("its advice names Jude 1:1, a real verse", r is not None and r[0] == "refused" and "Jude 1:1" in r[2], r)
r = real("John 3")
check("'John 3' (21 chapters) is still refused as a whole chapter",
      r is not None and r[:2] == ("refused", "chapter"), r)
r = real("1 John 3")
check("'1 John 3' (5 chapters) is still refused as a whole chapter",
      r is not None and r[:2] == ("refused", "chapter"), r)
check("'Jude 1:3' is served as before",
      real("Jude 1:3") == ("served", "JUDE", 1, [3], ["JUDE 1:3"], "verse"), real("Jude 1:3"))

old = module_from(SRC.replace(CLAUSE, ""), "without_clause")
shapes = ["%s 1", "%s 3", "%s 12", "%s 3:4", "%s 1:3-5", "%s 3-5", "%s 2:1-3:2", "%s 5:4-2"]
diff = []
changed = 0
for k in sorted(BIBLE_BOOK_MAP):
    for sh in shapes:
        q = sh % k
        a = real(q)
        b = outcome(old["parse_verse_query"], old["VerseQueryRefused"], q)
        expected_change = (BIBLE_BOOK_MAP[k] in V.ONE_CHAPTER_BOOKS and sh in ("%s 3", "%s 12")
                           and b is not None)
        if expected_change:
            changed += 1
            if a == b:
                diff.append("%r unchanged" % q)
        elif a != b:
            diff.append("%r: %r was %r" % (q, a, b))
check("over every alias and %d shapes, only the one-chapter no-verse cases change" % len(shapes),
      not diff, "; ".join(diff[:6]))
check("the comparison above changed something (it is not comparing two copies of the new code)",
      changed == 2 * len(served_aliases), (changed, len(served_aliases)))

print("4. Mutation arms, each on a copy of the source")
m = module_from(SRC.replace("    if first_verse is None and chapter > 1 and book in ONE_CHAPTER_BOOKS:\n",
                            "    if first_verse is None and book in ONE_CHAPTER_BOOKS:\n"), "no_chapter_gt_1")
r = outcome(m["parse_verse_query"], m["VerseQueryRefused"], "Jude 1")
check("MUT-GT1: without 'chapter > 1', 'Jude 1' stops being refused as a chapter",
      not (r is not None and r[:2] == ("refused", "chapter")), r)
m = module_from(SRC.replace('ONE_CHAPTER_BOOKS = frozenset(["OBADIAH", "PHILEMON", "2 JOHN", "3 JOHN", "JUDE"])',
                            'ONE_CHAPTER_BOOKS = frozenset(["OBADIAH", "PHILEMON", "2 JOHN", "3 JOHN", "JUDE",'
                            ' "JOHN"])'), "john_added")
r = outcome(m["parse_verse_query"], m["VerseQueryRefused"], "John 3")
check("MUT-SET: a book with many chapters added to the set would serve 'John 3' as John 1:3",
      r == ("served", "JOHN", 1, [3], ["JOHN 1:3"], "verse"), r)
m = module_from(SRC.replace('        ref = "%s 1:%d" % (book, chapter)\n        return VerseQuery(book, 1,',
                            '        ref = "%s %d:1" % (book, chapter)\n        return VerseQuery(book, 1,'),
                "wrong_ref")
r = outcome(m["parse_verse_query"], m["VerseQueryRefused"], "Jude 3")
check("MUT-REF: a ref built the wrong way round is seen", r != real("Jude 3"), r)

print()
print("-" * 70)
EXPECTED_CHECKS = 20
print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d." % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
