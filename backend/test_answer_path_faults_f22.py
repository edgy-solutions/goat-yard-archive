# Register of answer-path fault F22: a quote cited by a GROUP of labels ("[A_S01, B_S02]") or a RANGE
# ("[A_S01-S03]") is never checked against the passages it cites, and an answer cited only by groups is
# marked refused.
#
# Run from the tree root, as a plain script (no pytest):
#   unshare -rn sh -c "ip link set lo up && .venv/bin/python -B -E -s backend/test_answer_path_faults_f22.py"
# The network namespace (unshare -rn) is the real guarantee that nothing leaves the machine. This file
# also records socket, subprocess and process-start audit events; any such event ends the run with exit 2.
# LITELLM_PROXY_URL is left unset. bot._try_repair_quote_llm (the model-repair path) is replaced by a stub
# that counts its calls and returns None, and is restored in a finally; no test reaches a model.
#
# Exit codes: 0 every F check passes; 1 one or more F checks fail (fault present) and every PRE passes;
#             2 could not judge (a PRE failed, a wrong check count, an audit event, or a raise).
# The F checks assert the CORRECT behaviour, so they FAIL until the fix lands. A PRE must always pass: it
# shows that the same invented quote with one label is caught, that a real quote with one label passes, and
# that main.py's reader finds one label, so a check cannot fail, or pass, on nothing.
# Ruling 20261222b: "Each finding gets a failing offline test and a note of what a visitor would see.
# No fixes outside 0.4.0 drafts."
#
# What a visitor would see: backend/bot.py QUOTE_WITH_CITE_RE and _ANY_CITE_RE read one label only
# ("[BOOK_1_2_S03]"). When the model cites a quote by a group or a range, _repair_quotes_in_answer records
# no failure for it, main.py sets verified = not quote_failures, and an INVENTED quote shows with its passage
# links and the "Verified Source" badge. main.py's _SID_IN_ANSWER_RE is also one label only, so an answer cited
# only by groups is taken for a refusal. The page (frontend/src/answerFootnotes.ts CITATION_PART, App.tsx,
# visibleText.ts) and evals/run_eval.py (BRACKET_RE, RANGE_RE, _expand_range) already treat groups and ranges
# as citations.
# Checks: F22a (group and range: invented quote, bare group), F22b (main.py's reader: group-only and range-only
# answers), F22c (an invented quote after a padded bracket "[ ZORBA_1_1_S01 ]" is checked: the same reader
# shape, white space just inside the brackets, which QUOTE_WITH_CITE_RE did not allow).
# Reach unconfirmed: no stored answer seen with a grouped citation.
#
# Made-up book names and English text only. A group is "[ZORBA_1_1_S01, ZORBA_1_2_S01]", a range is
# "[ZORBA_1_1_S01-S02]" (labels of one invented book, in the shapes run_eval.py reads).
#
# The audit hook is armed after `from backend import bot`: that import itself tries the network (litellm's price
# map, the Bible API index) and fails inside the namespace; those import-time attempts are counted, not judged.
#
# Not tested here, and why:
# - A group or range whose labels are lower case, reversed (S03-S01), or very large: that is the fix's
#   fail-safe (an "unreadable_citation" failure), which has no base behaviour to register.
# - Which label of a group is credited with a Gill quote when the quote is in only one chunk's text. The check
#   asks only that an invented quote fails and that a bare group is not silently taken as quoted.
# - The page itself (pills, footnotes) and the refusal wording; the repair-by-model path (stubbed).
# - A reasoning text with groups (main.py's partial-match pills): the same reader family, not registered.
import ast
import os
import re
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXPECTED_CHECKS = 6
EXPECTED_PRES = 3
results = {"pre": [], "check": []}
events = []
llm_calls = []

SID1 = "[ZORBA_1_1_S01]"
SID2 = "[ZORBA_1_2_S01]"
SID3 = "[ZORBA_1_1_S02]"
GILL_ONE = ("The tower of the ancient watchers stood upon a hill of white stone, and the keepers of the "
            "gate kept the lamps burning through every night.")
GILL_TWO = ("The harvest of the valley was gathered before the first frost, and the elders of the "
            "village divided the grain among the households.")
KJV = "And the lamp was set in the temple."
REAL_QUOTE = "the keepers of the gate kept the lamps burning through every night"
INVENTED = "A river of silver ran beneath the mountain of glass in the kingdom of nowhere"


armed = [False]  # importing backend.bot itself tries the network (litellm, bible_api) and fails inside unshare -rn
import_events = []


def _hook(event, args):
    if not armed[0]:
        if event.startswith("socket.") or event.startswith("subprocess."):
            import_events.append(event)
        return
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


def chunks():
    return {
        SID1: {"gill": GILL_ONE, "kjv": KJV},
        SID3: {"gill": GILL_ONE, "kjv": KJV},
        SID2: {"gill": GILL_TWO, "kjv": KJV},
    }


def run_bot(bot, answer):
    """(failures, repairs) of _repair_quotes_in_answer, with the model-repair path stubbed."""
    saved = bot._try_repair_quote_llm
    bot._try_repair_quote_llm = lambda quote_raw, source_text: (llm_calls.append(quote_raw[:20]) or None)
    try:
        _repaired, repairs, failures = bot._repair_quotes_in_answer(answer, chunks())
    finally:
        bot._try_repair_quote_llm = saved
    return failures, repairs


def reasons(failures):
    return sorted((f.get("reason", ""), f.get("sentence_id", "")) for f in failures)


def has_reason(failures, reason):
    return any(f.get("reason") == reason for f in failures)


def _ev(node, env):
    """Evaluate the one shape main.py builds its regex from: string constants, names of such, "+", re.compile."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, int)):
        return node.value
    if isinstance(node, ast.Name) and node.id in env:
        return _ev(env[node.id], env)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _ev(node.left, env) + _ev(node.right, env)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "compile"
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "re"):
        return re.compile(*[_ev(a, env) for a in node.args])
    raise ValueError("unrecognised shape: " + ast.dump(node)[:100])


def main_reader():
    """The compiled regex main.py uses in `answer_sids = X.findall(`; None if the shape is not found."""
    with open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    name = None
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "answer_sids" and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "findall"
                and isinstance(node.value.func.value, ast.Name)):
            name = node.value.func.value.id
            break
    if name is None:
        return None
    env = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            env[node.targets[0].id] = node.value
    if name not in env:
        return None
    return _ev(env[name], env)


def main():
    from backend import bot
    armed[0] = True  # from here every socket, subprocess or process-start event ends the run with exit 2

    # PRE: one label, an invented quote, is caught.
    failures, _ = run_bot(bot, 'Gill writes "%s." %s' % (INVENTED, SID1))
    pre("F22 control: an invented quote cited by one label records quote_not_verbatim",
        has_reason(failures, "quote_not_verbatim"), reasons(failures))

    # PRE: one label, a verbatim quote, passes.
    failures, repairs = run_bot(bot, 'Gill writes "%s." %s' % (REAL_QUOTE, SID1))
    pre("F22 control: a verbatim Gill quote cited by one label records no failure",
        not failures and not repairs, reasons(failures))

    # PRE: main.py's reader finds one label.
    reader = main_reader()
    if reader is None:
        print("main.py: the shape `answer_sids = X.findall(` was not found; not judged")
        return 2
    one = reader.findall("Gill writes of the tower %s." % SID1)
    pre("F22 control: main.py's reader finds a single label", len(one) == 1, one)

    # F22a: an invented quote cited by a group, and by a range, each records quote_not_verbatim.
    group = "[ZORBA_1_1_S01, ZORBA_1_2_S01]"
    failures, _ = run_bot(bot, 'Gill writes "%s." %s' % (INVENTED, group))
    check("F22a an invented quote cited by a group records quote_not_verbatim",
          has_reason(failures, "quote_not_verbatim"), reasons(failures))

    rng = "[ZORBA_1_1_S01-S02]"
    failures, _ = run_bot(bot, 'Gill writes "%s." %s' % (INVENTED, rng))
    check("F22a an invented quote cited by a range records quote_not_verbatim",
          has_reason(failures, "quote_not_verbatim"), reasons(failures))

    # F22a: a group with no Gill quote attached gives no_gill_quote_for_citation, as a bare single label does.
    failures, _ = run_bot(bot, "Gill speaks of the tower and of the harvest %s." % group)
    got = {f.get("sentence_id") for f in failures if f.get("reason") == "no_gill_quote_for_citation"}
    check("F22a a bare group gives no_gill_quote_for_citation for each of its labels",
          {SID1, SID2} <= got, reasons(failures))

    # F22b: an answer cited only by a group, or only by a range, is not refused.
    got_group = reader.findall("Gill writes of the tower and the harvest %s." % group)
    check("F22b main.py's reader finds the citation of a group-only answer (not refused)",
          len(got_group) > 0, got_group)
    got_range = reader.findall("Gill writes of the tower %s." % rng)
    check("F22b main.py's reader finds the citation of a range-only answer (not refused)",
          len(got_range) > 0, got_range)

    # F22c: an invented quote after a padded bracket is checked (a real quote cited the plain way comes first).
    failures, _ = run_bot(bot, 'Gill: "%s" %s. And "%s" [ ZORBA_1_1_S01 ].' % (REAL_QUOTE, SID1, INVENTED))
    check("F22c an invented quote after a padded bracket is checked (records quote_not_verbatim)",
          has_reason(failures, "quote_not_verbatim"), reasons(failures))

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
    n_pass = sum(1 for _, ok in results["pre"] + results["check"] if ok)
    n_fail = sum(1 for _, ok in results["pre"] + results["check"] if not ok)
    print("%d pass-lines, %d fail-lines (model-repair stub called %d times)" % (n_pass, n_fail, len(llm_calls)))
    return 0 if all(ok for _, ok in results["check"]) else 1


if __name__ == "__main__":
    try:
        code = main()
    except BaseException:
        traceback.print_exc()
        print("unexpected exception; not judged")
        code = 2
    sys.exit(code)
