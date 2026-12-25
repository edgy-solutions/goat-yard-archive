"""verse_ref_query born tested. D-010: a verse range must look up.

Run: python test_verse_ref_query.py   (from backend/)

WHERE THE EXPECTATIONS COME FROM
--------------------------------
Two of them are RECORDED READINGS from gya-test on backend digest 2fce1e34,
served 2026-11-29 before any code changed, and they are the only two the bug
report actually constrains:

    "num 6:4"    served NUMBERS 6:4, 1 chunk, verified, [Vol 1, p. 818]
    "num 6:4-5"  served 12 chunks, none from Numbers, refused: true

The first is asserted here as the behaviour that must NOT change. The second is
asserted as the behaviour that must change, and the recorded refusal is what
makes it a regression test rather than a wish.

The cap is not restated here. RANGE_MAX_VERSES is checked against the literal
`limit=12` read out of main.py in THIS run, so the cap and the retrieval budget
it is named after cannot drift apart silently. If that call site changes, this
suite fails and names both numbers.

PROVED BY MUTATION, NOT BY GREEN
--------------------------------
Every guard gets an arm that neutralises it in a copy of the source and asserts
the target case changes outcome. A guard whose mutation still passes is not a
guard; it is a comment. Two of the arms exist because a passing suite is cheap:
MUT-FULLMATCH proves the 2026-06-21 embedded-reference fix is still load-bearing
(neutralise fullmatch and an embedded ref starts hijacking the query again), and
MUT-DASH reproduces the ORIGINAL D-010 failure in a fixture, so this file can
show the defect it closes.

The check count is asserted at the end. A `raise` in a test file aborts the run
and prints a traceback, which reads nothing like "0 failing" but scores the same
in a log nobody opened -- so the number of checks that RAN is itself a check.
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="ascii",
                              errors="replace")

import verse_ref_query as V                                      # noqa: E402
from verse_ref_query import (parse_verse_query, VerseQueryRefused,  # noqa: E402
                             RANGE_MAX_VERSES)

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_PATH = os.path.join(HERE, "verse_ref_query.py")
SRC = io.open(SRC_PATH, encoding="utf-8").read()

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


def served(q):
    """Parse and return the VerseQuery, or None/the refusal kind as a string."""
    try:
        r = parse_verse_query(q)
    except VerseQueryRefused as e:
        return "REFUSED:" + e.kind
    return r


print("1. THE RECORDED READINGS -- what gya-test served on 2fce1e34")
r = served("num 6:4")
check("single verse still resolves to one exact ref",
      isinstance(r, V.VerseQuery) and r.refs == ["NUMBERS 6:4"]
      and r.kind == "verse", repr(r))
r = served("num 6:5")
check("the other single verse from the report resolves",
      isinstance(r, V.VerseQuery) and r.refs == ["NUMBERS 6:5"], repr(r))
r = served("num 6:4-5")
check("THE DEFECT: the range now resolves to both verses in order",
      isinstance(r, V.VerseQuery) and r.refs == ["NUMBERS 6:4", "NUMBERS 6:5"]
      and r.kind == "range", repr(r))

print()
print("2. SEPARATORS -- hyphen or en dash, with or without spaces")
EXPECT = ["NUMBERS 6:4", "NUMBERS 6:5"]
for label, q in [("ascii hyphen", u"num 6:4-5"),
                 ("spaced hyphen", u"num 6:4 - 5"),
                 ("en dash", u"num 6:4–5"),
                 ("spaced en dash", u"num 6:4 – 5"),
                 ("em dash", u"num 6:4—5"),
                 ("unicode hyphen", u"num 6:4‐5"),
                 ("minus sign", u"num 6:4−5"),
                 ("period separator", u"num 6.4-5"),
                 ("full book name", u"Numbers 6:4-5"),
                 ("trailing question mark", u"num 6:4-5?"),
                 ("leading/trailing space", u"  num 6:4-5  ")]:
    r = served(q)
    check("%s -> both verses" % label,
          isinstance(r, V.VerseQuery) and r.refs == EXPECT, repr(r))
r = served(u"1 cor 2:1-3")
check("numbered book with a range",
      isinstance(r, V.VerseQuery)
      and r.refs == ["1 CORINTHIANS 2:1", "1 CORINTHIANS 2:2",
                     "1 CORINTHIANS 2:3"], repr(r))

print()
print("3. THE REFUSALS -- loud, and each one a distinct kind")
for label, q, kind in [("whole chapter", "num 6", "chapter"),
                       ("cross-chapter range", "num 6:27-7:3",
                        "cross_chapter"),
                       ("descending range", "num 6:5-4", "descending")]:
    r = served(q)
    check("%s refuses as %s" % (label, kind), r == "REFUSED:" + kind, repr(r))
try:
    parse_verse_query("num 6")
    check("the chapter refusal carries a reader-facing message", False,
          "it did not refuse at all")
except VerseQueryRefused as e:
    msg = e.message
    check("the chapter refusal names the book, the chapter and a next step",
          "Numbers" in msg and "6" in msg and "6:1-5" in msg, msg)
try:
    parse_verse_query("num 6:27-7:3")
    check("the cross-chapter refusal carries a message", False, "no refusal")
except VerseQueryRefused as e:
    check("the cross-chapter refusal says what to ask instead",
          "separately" in e.message, e.message)
    # prod report B6 fault 1: the old text suggested "Numbers 6:27-27".
    check("the cross-chapter suggestion is not a one-verse range",
          "6:27-27" not in e.message, e.message)
    check("the cross-chapter suggestion names the first chapter's part and "
          "the second chapter's range as a servable query",
          "Numbers 6:27 to the end of chapter 6" in e.message
          and "Numbers 7:1-3." in e.message
          and served("Numbers 7:1-3") != None
          and not str(served("Numbers 7:1-3")).startswith("REFUSED"),
          e.message)
for q, want, label in [
        ("num 6:27-7:1", "then Numbers 7:1.", "a tail of one verse is a verse"),
        ("num 6:27-8:3", "chapter by chapter up to Numbers 8:1-3.",
         "a skipped chapter is not hidden"),
        ("num 7:3-6:27", "Did you mean Numbers 6:27-7:3?",
         "a backwards cross-chapter range is named as backwards")]:
    try:
        parse_verse_query(q)
        check("%s (%s)" % (label, q), False, "no refusal")
    except VerseQueryRefused as e:
        check("%s (%s)" % (label, q),
              want in e.message and e.kind == "cross_chapter", e.message)

print()
print("4. THE CAP, against the retrieval budget it is named after")
main_src = io.open(os.path.join(HERE, "main.py"), encoding="utf-8").read()
lits = re.findall(r"limit=(\d+)", main_src)
check("main.py still states a retrieval limit this cap can be read against",
      len(lits) >= 1, "found no limit= literal in main.py")
budget = int(lits[0]) if lits else -1
check("RANGE_MAX_VERSES == the limit main.py passes to search_gill "
      "(cap %d, budget %d)" % (RANGE_MAX_VERSES, budget),
      RANGE_MAX_VERSES == budget,
      "cap %d but main.py asks Weaviate for %d" % (RANGE_MAX_VERSES, budget))
r = served("num 6:1-%d" % RANGE_MAX_VERSES)
check("a range of exactly the cap is served",
      isinstance(r, V.VerseQuery) and len(r.refs) == RANGE_MAX_VERSES, repr(r))
r = served("num 6:1-%d" % (RANGE_MAX_VERSES + 1))
check("one verse past the cap refuses", r == "REFUSED:too_long", repr(r))
try:
    parse_verse_query("num 6:1-%d" % (RANGE_MAX_VERSES + 1))
except VerseQueryRefused as e:
    check("the too-long refusal names both numbers and a next range",
          str(RANGE_MAX_VERSES + 1) in e.message
          and str(RANGE_MAX_VERSES) in e.message
          and "6:1-%d" % RANGE_MAX_VERSES in e.message, e.message)

print()
print("5. NOT A REFERENCE -- these must stay None, i.e. hybrid retrieval")
for label, q in [
        ("the 2026-06-21 case: an embedded reference inside a question",
         "Why did God have Ishmael circumcised when (according to Genesis "
         "17:19-21) the covenant ran through Isaac?"),
        ("a plain question", "what does Gill say about the Nazarite vow"),
        ("empty", ""),
        ("whitespace", "   "),
        ("a book with no chapter", "numbers"),
        ("an unknown book with a range", "zzz 6:4-5")]:
    r = served(q)
    check("%s -> None" % label, r is None, repr(r))

print()
print("6. ORDERING -- the user's order, and unknown refs are not dropped here")
order = ["NUMBERS 6:4", "NUMBERS 6:5", "NUMBERS 6:6"]
shuffled = ["NUMBERS 6:6", "EXODUS 1:1", "NUMBERS 6:4", "NUMBERS 6:5"]
got = sorted(shuffled, key=lambda rf: V.verse_sort_key(rf, order))
check("retrieved chunks sort into the asked-for verse order",
      got == ["NUMBERS 6:4", "NUMBERS 6:5", "NUMBERS 6:6", "EXODUS 1:1"],
      repr(got))
check("a ref outside the range sorts last but is still present",
      "EXODUS 1:1" in got, repr(got))

print()
print("7. MUTATION ARMS -- each guard neutralised in a copy of the source")


def mutant(find, replace, label):
    """Exec a copy of the module with one guard neutralised."""
    assert SRC.count(find) == 1, \
        "%s: the mutation target is not uniquely locatable in the source" % label
    ns = {"__name__": "verse_ref_query_mutant_" + label}
    exec(compile(SRC.replace(find, replace), "<mutant:%s>" % label, "exec"), ns)
    return ns


def mutant_result(ns, q):
    try:
        r = ns["parse_verse_query"](q)
    except Exception as e:
        return "RAISED:" + getattr(e, "kind", type(e).__name__)
    return r


# MUT-DASH: take the dashes out of the character class and D-010 comes back
# exactly as it was measured -- the range stops being a reference at all.
ns = mutant(u'DASHES = u"-‐‑‒–—―−"',
            u'DASHES = u"§"', "dash")
check("MUT-DASH reproduces the original defect: range -> None (hybrid)",
      mutant_result(ns, "num 6:4-5") is None,
      repr(mutant_result(ns, "num 6:4-5")))
check("MUT-DASH leaves the single verse working, as gya-test showed",
      getattr(mutant_result(ns, "num 6:4"), "refs", None) == ["NUMBERS 6:4"],
      repr(mutant_result(ns, "num 6:4")))

# MUT-FULLMATCH: the 2026-06-21 fix. Neutralised, an embedded reference
# hijacks the query again and starves retrieval to one verse.
ns = mutant("m = _REF_RE.fullmatch(cleaned)", "m = _REF_RE.search(cleaned)",
            "fullmatch")
emb = ("Why did God have Ishmael circumcised when (according to Genesis "
       "17:19-21) the covenant ran through Isaac?")
#
# Two inputs, because the book group now takes up to three words and a lead-in
# like "according to Genesis" is swallowed as a (non-key) book name, which hides
# the mutant on the first sentence. The second STARTS with a reference and
# continues with prose; production fullmatch must return None for both, and the
# arm detects the mutant if EITHER input exposes it.
emb2 = "Genesis 17:19-21 and the covenant with Isaac"
check("MUT-FULLMATCH: embedded reference starts hijacking the query",
      parse_verse_query(emb) is None and parse_verse_query(emb2) is None
      and (mutant_result(ns, emb) is not None
           or mutant_result(ns, emb2) is not None),
      "emb=%r emb2=%r" % (mutant_result(ns, emb), mutant_result(ns, emb2)))

# MUT-CHAPTER: without the refusal, "num 6" returns a VerseQuery for verse
# nothing -- or crashes. Either way it stops being a clear message.
ns = mutant('    if first_verse is None:\n        raise VerseQueryRefused(',
            '    if False:\n        raise VerseQueryRefused(', "chapter")
check("MUT-CHAPTER: the whole-chapter refusal is load-bearing",
      not isinstance(mutant_result(ns, "num 6"), str)
      or not mutant_result(ns, "num 6").startswith("RAISED:chapter"),
      "the mutant still refused as chapter")

# MUT-CROSS: without it, a cross-chapter range silently becomes an
# in-chapter one -- the silent truncation this scope note is about.
ns = mutant("    if second_chapter is not None and int(second_chapter) != chapter:",
            "    if False:", "cross")
r = mutant_result(ns, "num 6:27-7:3")
check("MUT-CROSS: without the guard a cross-chapter range silently truncates",
      not (isinstance(r, str) and r.startswith("RAISED:cross_chapter")),
      repr(r))

# MUT-CROSS-TEXT: the prod-report B6 fault, put back -- the start verse
# passed twice. The suggestion check must see it.
ns = mutant('        last = "%s %d:1-%d" % (book, end_chapter, end_verse)',
            '        last = "%s %d:%d-%d" % (book, chapter, start, start)',
            "crosstext")
try:
    ns["parse_verse_query"]("num 6:27-7:3")
    msg = ""
except Exception as e:
    msg = getattr(e, "message", "")
check("MUT-CROSS-TEXT: the old one-verse suggestion is caught",
      "6:27-27" in msg and "Numbers 7:1-3." not in msg, msg)

# MUT-DESC: a backwards range would produce an empty verse list, which is
# the "empty result from a claimed region" failure, not a message.
ns = mutant("    if end < start:", "    if False:", "desc")
r = mutant_result(ns, "num 6:5-4")
check("MUT-DESC: without the guard a backwards range yields no verses",
      not (isinstance(r, str) and r.startswith("RAISED:descending")), repr(r))

# MUT-CAP: without the cap a 100-verse range is admitted, which is the
# retrieval budget exceeded in silence.
ns = mutant("    if count > RANGE_MAX_VERSES:", "    if False:", "cap")
r = mutant_result(ns, "num 6:1-100")
check("MUT-CAP: without the cap a 100-verse range is admitted",
      getattr(r, "refs", None) is not None and len(r.refs) == 100, repr(r))

print()
print("-" * 70)
EXPECTED_CHECKS = 46
print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d. A suite that silently stops "
          "running checks reports zero failures." % (EXPECTED_CHECKS, checks))
if failures:
    print("failing: %s" % ", ".join(failures))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
