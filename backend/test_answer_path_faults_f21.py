# Register of answer-path fault F21: a search for a verse of a one-chapter book written without its chapter
# ("Jude 3") is refused with advice that names a verse that does not exist ("Jude 3:1").
#
# Run from the tree root, as a plain script (no pytest):
#   unshare -rn sh -c "ip link set lo up && .venv/bin/python -B -E -s backend/test_answer_path_faults_f21.py"
# The network namespace (unshare -rn) is the real guarantee that nothing leaves the machine. This file
# also records socket, subprocess and process-start audit events; any such event ends the run with exit 2.
#
# Exit codes: 0 every F check passes; 1 one or more F checks fail (fault present) and every PRE passes;
#             2 could not judge (a PRE failed, a wrong check count, an audit event, or a raise).
# The F check asserts the CORRECT behaviour, so it FAILS until its fix lands. A PRE must always pass:
# it shows the same verse written with its chapter is served, and that a whole chapter of a book with more than
# one chapter is still refused, so the check cannot fail, or pass, on nothing.
# Ruling 20261222b: "Each finding gets a failing offline test and a note of what a visitor would see.
# No fixes outside 0.4.0 drafts."
#
# What a visitor would see: Obadiah, Philemon, 2 John, 3 John and Jude have one chapter, and a verse of one of
# them is usually cited without it ("Jude 3"). Typed in the search box, backend/verse_ref_query.py
# parse_verse_query reads "Jude 3" as book Jude, chapter 3, no verse, and refuses it as a whole chapter. The
# answer box then shows: "A whole chapter is not supported yet: Jude 3. Ask for a verse (Jude 3:1) or a range
# inside the chapter (Jude 3:1-5)." Jude has no chapter 3, so the advice leads to a verse that does not exist.
# Reach: how often visitors type such a search is NOT measured (no search log is read: ruling 20t).
#
# Either correct behaviour ends the fault, and the check accepts either: the search is served as chapter 1
# ("JUDE 1:3"), or it is refused with advice that names chapter 1 ("Jude 1:3") and not the missing chapter.
# Which one 0.4.0 should do is the fix's choice, not this check's.
#
# Not tested here, and why:
# - "Jude 1": as a search it is ambiguous (the whole book, or verse 1), so it is left out.
# - The hover on the reader's page: the page's pattern (TextWithVerses.tsx GILL_REF_REGEX) underlines a reference
#   only when it has a chapter, a "." or ":" and a verse, so "Jude 3" in Gill's text gets no underline and
#   no hover at all. That is a missing link, not wrong text, and backend/bible_api.py normalize_reference is
#   never sent it. normalize_reference does give odd keys for it ("3 0:4"; "Jude 3" -> " 500:3"), which end
#   in a 404; this check does not cover them.
# - A code with its chapter glued on ("1SA1:1") is not read as a reference, and goes to ordinary search. That
#   gives no wrong answer, so it is not registered.
# - A chapter a one-chapter book does not have, with a verse ("Jude 3:4", "Jude 3:4-5"), or "Jude 3-5": these are
#   served or go to ordinary search with no check of the chapter. A fix for F21 may leave them as they are.
# - Found by the note in #88's test (backend/test_bible_api_glued_number.py on branch
#   laneA1/fix-f20-glued-book-number-040-20261224, not in this tree: "a one-chapter book with no chapter
#   ('3 John 4') gives an odd key"). Cold review EG.
import os
import re
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXPECTED_CHECKS = 1
EXPECTED_PRES = 2
results = {"pre": [], "check": []}
events = []

# (search as typed, book as the parser names it, verse). One case per one-chapter book; each verse exists.
CASES = [
    ("Obadiah 4", "OBADIAH", 4),
    ("Philemon 7", "PHILEMON", 7),
    ("2 John 5", "2 JOHN", 5),
    ("3 John 4", "3 JOHN", 4),
    ("Jude 3", "JUDE", 3),
]
MANY_CHAPTERS = "John 3"  # a whole chapter of a book with 21 chapters: must stay refused


def _hook(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto", "socket.bind",
                 "subprocess.Popen",
                 "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork"):
        events.append(event + " " + repr(args)[:120])


sys.addaudithook(_hook)


def _report(kind, name, ok, detail):
    word = ("PRE-" if kind == "pre" else "") + ("PASS" if ok else "FAIL")
    print(word + " " + name + ("" if ok else " :: " + str(detail)))
    results[kind].append((name, bool(ok)))


def pre(name, ok, detail=""):
    _report("pre", name, ok, detail)


def check(name, ok, detail=""):
    _report("check", name, ok, detail)


def parse(vq, text):
    """("served", refs), ("refused", kind, message) or ("none",)."""
    try:
        r = vq.parse_verse_query(text)
    except vq.VerseQueryRefused as e:
        return ("refused", e.kind, e.message)
    if r is None:
        return ("none",)
    return ("served", list(r.refs))


def main():
    from backend import verse_ref_query as vq

    wrong = []
    for _typed, book, verse in CASES:
        with_chapter = "%s 1:%d" % (book.title(), verse)
        got = parse(vq, with_chapter)
        if got != ("served", ["%s 1:%d" % (book, verse)]):
            wrong.append("%s -> %r" % (with_chapter, got))
    pre("F21 control: each verse written with chapter 1 is served", not wrong, "; ".join(wrong))

    got = parse(vq, MANY_CHAPTERS)
    pre("F21 control: a whole chapter of a book with many chapters is still refused as a chapter",
        got[0] == "refused" and got[1] == "chapter", got)

    bad = []
    for typed, book, verse in CASES:
        got = parse(vq, typed)
        served_right = got == ("served", ["%s 1:%d" % (book, verse)])
        # The advice is compared without case, so "JUDE 1:3" counts as naming chapter 1 (cold review EG-3).
        said = got[2].lower() if got[0] == "refused" else ""
        # A boundary after the verse, so "Jude 1:30" does not count as "Jude 1:3".
        names_one = re.search(r"(?<![\w])%s 1:%d(?!\d)" % (re.escape(book.lower()), verse), said)
        names_missing = re.search(r"(?<![\w])%s %d:" % (re.escape(book.lower()), verse), said)
        refused_right = got[0] == "refused" and bool(names_one) and not names_missing
        if not (served_right or refused_right):
            bad.append("%s -> %r" % (typed, got))
    check("F21 a verse of a one-chapter book without its chapter is served as chapter 1, or refused with advice "
          "that names chapter 1", not bad, "; ".join(bad))

    if len(results["check"]) != EXPECTED_CHECKS or len(results["pre"]) != EXPECTED_PRES:
        print("wrong count: %d checks (expected %d), %d pres (expected %d)" % (
            len(results["check"]), EXPECTED_CHECKS, len(results["pre"]), EXPECTED_PRES))
        return 2
    if not all(ok for _, ok in results["pre"]):
        print("a PRE failed; not judged")
        return 2
    if events:
        print("audit events during the run: " + "; ".join(events))
        return 2
    return 0 if all(ok for _, ok in results["check"]) else 1


if __name__ == "__main__":
    try:
        code = main()
    except BaseException:
        traceback.print_exc()
        print("unexpected exception; not judged")
        code = 2
    sys.exit(code)
