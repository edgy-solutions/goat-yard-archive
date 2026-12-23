# Register of answer-path fault F20: a Bible reference whose number is glued to the book ("2Sam. xi. 27.").
#
# Run from the tree root, as a plain script (no pytest):
#   unshare -rn sh -c "ip link set lo up && .venv/bin/python -B -E -s backend/test_answer_path_faults_f20.py"
# The network namespace (unshare -rn) is the real guarantee that nothing leaves the machine. This file
# also records socket, subprocess and process-start audit events; any such event ends the run with exit 2.
#
# Exit codes: 0 every F check passes; 1 one or more F checks fail (fault present) and every PRE passes;
#             2 could not judge (a PRE failed, a wrong check count, an audit event, or a raise).
# The F check asserts the CORRECT behaviour, so it FAILS until its fix lands. A PRE must always pass:
# it shows the page underlines each reference and that the same reference written with a space finds its verse,
# so the check cannot fail, or pass, on nothing.
# Ruling 20261222b: "Each finding gets a failing offline test and a note of what a visitor would see.
# No fixes outside 0.4.0 drafts."
#
# What a visitor would see: a reference such as "2Sam. xi. 27." is underlined as a Bible reference (the page's
# pattern, frontend/src/components/TextWithVerses.tsx GILL_REF_REGEX, allows `[1-3]?\s?` before the book, so no
# space is needed). The hover sends the underlined text to /api/verse/{ref}, that is get_verse_text, and shows
# "Verse text not found": normalize_reference makes the book key "2sam", BOOK_MAP has only the spaced keys
# ("2 sam"), the lookup key becomes "2SAM 11:27", and get_verse_text answers 404.
# Reach, counted with the page's pattern over the markdown of volumes 1 and 7: 12 of the 5,894 underlines in the
# OCR markdown are glued (8 without "2Chron."), and 0 of the 7,076 in the vision-model markdown (0 of 7,161 in its
# _normalized files). The reader's text is cut from the vision-model markdown, so in these two volumes a visitor
# meets the fault only if a model-written answer prints the glued form. How often an answer does that is NOT
# measured. Found by cold reviews BQ-1, BR-2 and BS-3 of the fix PRs for F13, F14 and F15.
#
# Not tested here, and why:
# - "2Chron.": the spaced "2 Chron." already fails on release-0.4.0 (fault F13), so it cannot serve as a control.
#   Once F13 is fixed, the glued form should follow the same rule.
# - A fix on the page (for example, inserting the space before the request) would end the fault for the visitor
#   but leave this check red. The fix is expected in the backend; a page-side fix needs this check replaced.
# - The verse map here is a made-up one holding only the keys below; its texts are placeholders, not the KJV.
import os
import re
import sys
import tempfile
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXPECTED_CHECKS = 1
EXPECTED_PRES = 4
results = {"pre": [], "check": []}
events = []

# (glued reference, spaced control, the keys a working lookup gives). The first eight are the glued underlines of
# the OCR census without "2Chron.", word for word, except "2Tim, i. 19." (volume 7, page 99), whose chapter is
# given as ii here: 2 Timothy 1 has 18 verses. The last six are 1- and 3-prefixed books not in the census.
CASES = [
    ("2Cor. xiii. 4.", "2 Cor. xiii. 4.", ["2CO 13:4"]),
    ("2Cor. x. 3, 4.", "2 Cor. x. 3, 4.", ["2CO 10:3", "2CO 10:4"]),
    ("2Cor. vi. 6.", "2 Cor. vi. 6.", ["2CO 6:6"]),
    ("2Sam. xi. 27.", "2 Sam. xi. 27.", ["2SA 11:27"]),
    ("2Sam. xx. 9.", "2 Sam. xx. 9.", ["2SA 20:9"]),
    ("1Cor. xv. 5.", "1 Cor. xv. 5.", ["1CO 15:5"]),
    ("2Cor. i.21.", "2 Cor. i.21.", ["2CO 1:21"]),
    ("2Tim, ii. 19.", "2 Tim, ii. 19.", ["2TI 2:19"]),
    ("1Sam. i. 1.", "1 Sam. i. 1.", ["1SA 1:1"]),
    ("1Kgs. i. 1.", "1 Kgs. i. 1.", ["1KI 1:1"]),
    ("1John, iii. 8.", "1 John, iii. 8.", ["1JN 3:8"]),
    ("3John i. 2.", "3 John i. 2.", ["3JN 1:2"]),
    ("1Pet. i. 1.", "1 Pet. i. 1.", ["1PE 1:1"]),
    ("1Thess. v. 1.", "1 Thess. v. 1.", ["1TH 5:1"]),
]
MISS = "2Xyz. i. 1."  # a reference no book map can know: the lookup must answer 404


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


def page_pattern():
    """The page's GILL_REF_REGEX, read from its source. JavaScript and Python agree on every construct it uses."""
    path = os.path.join(ROOT, "frontend", "src", "components", "TextWithVerses.tsx")
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    books = re.search(r'const BOOKS = "([^"]+)";', src)
    lit = re.search(r"const GILL_REF_REGEX = new RegExp\(`([^`]+)`, 'g'\);", src)
    if not books or not lit:
        return None
    return re.compile(lit.group(1).replace("${BOOKS}", books.group(1)).replace("\\\\", "\\"))


def lookup(bible_api, ref):
    """What the hover receives: the JSON body, or the status of the HTTP error get_verse_text raises."""
    from fastapi import HTTPException
    try:
        return ("ok", bible_api.get_verse_text(ref))
    except HTTPException as e:
        return ("http", e.status_code)


def main(workdir):
    # bible_api loads kjv_fast_lookup.json from the working folder, and fetches it over the network when it
    # is missing. An empty map in a throwaway folder keeps the import offline.
    os.chdir(workdir)
    with open("kjv_fast_lookup.json", "w") as fh:
        fh.write("{}")
    from backend import bible_api

    pat = page_pattern()
    texts = [t for g, s, _k in CASES for t in (g, s)]
    whole = []
    if pat is not None:
        for t in texts:
            m = pat.search("see " + t + " and")
            if not m or m.group(0) != t:
                whole.append("%r -> %r" % (t, m.group(0) if m else None))
    pre("F20 the page's pattern is found and underlines every reference here whole",
        pat is not None and not whole, "pattern not found" if pat is None else "; ".join(whole))

    # A made-up verse map holding only the wanted keys; get_verse_text reads the module's BIBLE_MAP when called.
    bible_api.BIBLE_MAP = {k: "placeholder text of " + k for _g, _s, keys in CASES for k in keys}

    wrong = []
    for _g, spaced, keys in CASES:
        want = ("ok", {"ref": keys[0] + ("..." if len(keys) > 1 else ""),
                       "text": " ".join("placeholder text of " + k for k in keys)})
        got = lookup(bible_api, spaced)
        if got != want:
            wrong.append("%s -> %r" % (spaced, got))
    pre("F20 control: every spaced reference finds its verse through get_verse_text", not wrong, "; ".join(wrong))
    got = lookup(bible_api, MISS)
    pre("F20 control: a reference no map knows answers 404", got == ("http", 404), got)
    # The ten books of CASES are in the shipped BOOK_MAP under their spaced keys (the glued keys are absent today).
    spaced_keys = ["2 cor", "2 sam", "1 cor", "2 tim", "1 sam", "1 kgs", "1 john", "3 john", "1 pet", "1 thess"]
    pre("F20 control: BOOK_MAP holds the spaced keys", all(k in bible_api.BOOK_MAP for k in spaced_keys),
        [k for k in spaced_keys if k not in bible_api.BOOK_MAP])

    bad = []
    for glued, spaced, _keys in CASES:
        g, s = lookup(bible_api, glued), lookup(bible_api, spaced)
        if g != s:
            bad.append("%s -> %r" % (glued, g))
    check("F20 a reference with its number glued to the book finds the same verse as the spaced one",
          not bad, "; ".join(bad))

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
    tmp = tempfile.TemporaryDirectory()
    try:
        code = main(tmp.name)
    except BaseException:
        traceback.print_exc()
        print("unexpected exception; not judged")
        code = 2
    os.chdir(ROOT)
    tmp.cleanup()
    sys.exit(code)
