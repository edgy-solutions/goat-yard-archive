"""F47 (g): scripture_marks ignores a letter note mark [^a] in a quote, as it ignores a digit mark.

Run (no network):  .venv/bin/python -B -I backend/test_f47_scripture_marks_letters.py
Invented English text only. The check count is asserted.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scripture_marks as sm  # noqa: E402

EXPECTED_CHECKS = 8
checks = 0
failures = 0


def check(ok, label):
    global checks, failures
    checks += 1
    if not ok:
        failures += 1
    print(("PASS " if ok else "FAIL ") + label)


KJV = "the quick brown fox jumped over the lazy dog beside the river"
PLAIN = "the quick brown fox jumped over the lazy dog beside the river"

check(sm.fold(sm.sentence_body(PLAIN.replace("fox", "fox[^1]"))) == sm.fold(sm.sentence_body(PLAIN)), "digit mark ignored (as before)")
check(sm.fold(sm.sentence_body(PLAIN.replace("fox", "fox[^a]"))) == sm.fold(sm.sentence_body(PLAIN)), "g: [^a] ignored")
check(sm.fold(sm.sentence_body(PLAIN.replace("fox", "fox[^z]"))) == sm.fold(sm.sentence_body(PLAIN)), "g: [^z] ignored")
check(sm.is_scripture(PLAIN.replace("fox", "fox[^a]"), KJV) is True, "g: a quote with [^a] still matches the verse")
check(sm.is_scripture(PLAIN.replace("fox", "fox[^1]"), KJV) is True, "digit mark quote still matches")
# not marks: j, v, upper case, two letters stay in the text, so the folded text differs
check(all(sm.fold(sm.sentence_body(PLAIN.replace("fox", "fox" + odd))) != sm.fold(sm.sentence_body(PLAIN)) for odd in ("[^j]", "[^v]")),
      "f: [^j] and [^v] are not marks")
check(all(sm.fold(sm.sentence_body(PLAIN.replace("fox", "fox" + odd))) != sm.fold(sm.sentence_body(PLAIN)) for odd in ("[^A]", "[^ab]")),
      "f: [^A] and [^ab] are not marks")
check(sm._FOOTNOTE_MARK_RE.sub("", "x[^a]y[^b]z") == "xyz", "g: both letter marks removed")

print(f"checks {checks}, failures {failures}")
if checks != EXPECTED_CHECKS:
    print(f"FAIL check count {checks}, want {EXPECTED_CHECKS}")
    sys.exit(1)
sys.exit(1 if failures else 0)
