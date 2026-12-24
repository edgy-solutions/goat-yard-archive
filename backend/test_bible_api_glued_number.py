# Checks that normalize_reference reads a number glued to a book name ("2Sam") as the spaced name ("2 Sam"),
# and changes nothing else. Plain asserts run as a script: exit 0 all pass, 1 a check fails, 2 cannot judge.
#   unshare -rn sh -c "ip link set lo up && .venv/bin/python -B -E -s backend/test_bible_api_glued_number.py"
# The verse map is a made-up empty one: bible_api loads kjv_fast_lookup.json from the working folder and
# would fetch it over the network if it were missing, so an empty one is written in a temp folder first.
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXPECTED_CHECKS = 16
checks = []
failures = []


def check(name, ok, detail=""):
    checks.append(name)
    if not ok:
        failures.append(f"{name} :: {detail}")


def main(workdir):
    os.chdir(workdir)
    with open("kjv_fast_lookup.json", "w") as fh:
        fh.write("{}")
    from backend import bible_api

    n = bible_api.normalize_reference

    # Glued form equals the spaced form.
    for glued, spaced in [("2Sam. xi. 27.", "2 Sam. xi. 27."), ("1Kings ii. 3", "1 Kings ii. 3"),
                          ("1Cor. xv. 3", "1 Cor. xv. 3")]:
        check(f"glued equals spaced: {glued}", n(glued) == n(spaced), f"{n(glued)} vs {n(spaced)}")
    # Pin the spaced results too, so "equal" cannot hold on two wrong answers that happen to agree.
    check("pin 2 Sam. xi. 27.", n("2 Sam. xi. 27.") == ["2SA 11:27"], str(n("2 Sam. xi. 27.")))
    check("pin 1 Kings ii. 3", n("1 Kings ii. 3") == ["1KI 2:3"], str(n("1 Kings ii. 3")))
    check("pin 1 Cor. xv. 3", n("1 Cor. xv. 3") == ["1CO 15:3"], str(n("1 Cor. xv. 3")))
    # Not tested here: a one-chapter book with no chapter ("3 John 4") gives an odd key, spaced or glued.
    # That is a separate fault, found while writing this test.

    # Book codes that worked before keep working (cold review DV-1: a split at the start broke these).
    check("1SA 1:1,2 unchanged", n("1SA 1:1,2") == ["1SA 1:1", "1SA 1:2"], str(n("1SA 1:1,2")))
    check("1co 13:4 unchanged", n("1co 13:4") == ["1CO 13:4"], str(n("1co 13:4")))
    check("2TI 3:16,17 unchanged", n("2TI 3:16,17") == ["2TI 3:16", "2TI 3:17"], str(n("2TI 3:16,17")))
    check("1JN 3:8 unchanged", n("1JN 3:8") == ["1JN 3:8"], str(n("1JN 3:8")))

    # Unchanged from today's output.
    check("Gen. i. 1 unchanged", n("Gen. i. 1") == ["GEN 1:1"], str(n("Gen. i. 1")))
    check("Psal. xxxiii. 6 unchanged", n("Psal. xxxiii. 6") == ["PSA 33:6"], str(n("Psal. xxxiii. 6")))
    check("Heb. ii. 14,15. unchanged", n("Heb. ii. 14,15.") == ["HEB 2:14", "HEB 2:15"],
          str(n("Heb. ii. 14,15.")))
    # No such book: a leading 4 is not split.
    check("4Sam i 1 not split", n("4Sam i 1") == ["4SAM 1:1"], str(n("4Sam i 1")))
    # A glued number that is not at the very start is not split.
    check("Gen 2Sam 1 not split", n("Gen 2Sam 1") == ["GEN 1000:1"], str(n("Gen 2Sam 1")))
    # A leading 0 is not split.
    check("0Sam i 1 not split", n("0Sam i 1") == ["0SAM 1:1"], str(n("0Sam i 1")))


if __name__ == "__main__":
    tmp = tempfile.TemporaryDirectory()
    try:
        main(tmp.name)
    except BaseException as e:
        os.chdir(ROOT)
        print("CANNOT JUDGE:", repr(e))
        sys.exit(2)
    os.chdir(ROOT)
    for f in failures:
        print("FAIL", f)
    if len(checks) != EXPECTED_CHECKS:
        print(f"CANNOT JUDGE: ran {len(checks)} checks, expected {EXPECTED_CHECKS}")
        sys.exit(2)
    print(f"{len(checks) - len(failures)} of {len(checks)} checks pass")
    sys.exit(1 if failures else 0)
