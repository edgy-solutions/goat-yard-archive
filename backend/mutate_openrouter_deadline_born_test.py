"""Mutation check for backend/test_openrouter_deadline.py (ruling 20261220r).

    unshare -rn sh -c 'ip link set lo up && .venv/bin/python -I -B backend/mutate_openrouter_deadline_born_test.py'

Each mutant re-opens one way a model call could outlive the page, or one way
the test could stop seeing it. For each, the NAMED test is run alone in a
fresh interpreter (no shared bytecode: -B and a fresh PYTHONPYCACHEPREFIX).
It is caught if that test raises, or if it is still running PER_TEST_S
seconds later -- a call that outlives the 3 s deadline by that much is the
defect itself. Every file is restored and its sha256 checked afterwards.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PER_TEST_S = 25

M_DSPY_ASYNC = (
    "            pred = answer_deadline.run_bounded(\n"
    "                lambda: self.generate_answer.acall(\n"
    "                    context=formatted_context, question=question,\n"
    "                    available_books=available_books),\n"
    "                \"OpenRouter answer (DSPy)\")\n")
M_DSPY_SYNC = ("            pred = self.generate_answer(context=formatted_context, "
               "question=question, available_books=available_books)\n")
M_RQ_ASYNC = (
    "        from baml_client.async_client import b\n"
    "        result = answer_deadline.run_bounded(\n"
    "            lambda: b.RepairQuote(model_quote=quote_raw, source_text=source_text),\n"
    "            \"RepairQuote (LocalRouter)\")\n")
M_RQ_SYNC = (
    "        from baml_client.sync_client import b\n"
    "        result = b.RepairQuote(model_quote=quote_raw, source_text=source_text)\n")

MUTANTS = [
    ("no cancellation: the call is awaited without wait_for",
     "backend/answer_deadline.py",
     "return await asyncio.wait_for(make_call(), timeout)", "return await make_call()",
     "test_DSPY_answer_on_a_hung_server_ends_at_the_deadline_and_the_connection_is_CLOSED"),
    # Dropping `context=ctx` alone is an EQUIVALENT mutant: begin() runs via
    # call_soon_threadsafe, which already copies the caller's context, and
    # create_task copies that. An empty context is what loses dspy.context.
    ("the task runs in an empty context (dspy.context lost)",
     "backend/answer_deadline.py",
     "create_task(bounded(), context=ctx)", "create_task(bounded(), context=contextvars.Context())",
     "test_after_a_cancelled_call_the_next_search_is_ANSWERED_through_its_own_dspy_context"),
    ("a call starts with under a second left",
     "backend/answer_deadline.py",
     "if timeout < MIN_START_S:", "if timeout < 0:",
     "test_with_under_a_second_left_the_call_is_NOT_STARTED"),
    ("default deadline leaves no margin under the page's 90 s",
     "backend/answer_deadline.py",
     "DEFAULT_DEADLINE_S = 80.0", "DEFAULT_DEADLINE_S = 88.0",
     "test_the_deadline_leaves_a_margin_under_the_PAGE_timeout"),
    ("the deadline error is not a TimeoutError (main's handler misses it)",
     "backend/answer_deadline.py",
     "class AnswerDeadlineExceeded(TimeoutError):", "class AnswerDeadlineExceeded(RuntimeError):",
     "test_the_deadline_error_is_a_TimeoutError_so_mains_handler_catches_it"),
    ("bot: the DSPy OpenRouter call made synchronously again",
     "backend/bot.py", M_DSPY_ASYNC, M_DSPY_SYNC,
     "test_DSPY_answer_on_a_hung_server_ends_at_the_deadline_and_the_connection_is_CLOSED"),
    ("bot: RepairQuote made synchronously again",
     "backend/bot.py", M_RQ_ASYNC, M_RQ_SYNC,
     "test_REPAIRQUOTE_on_a_hung_router_gives_up_at_the_deadline_and_closes"),
    ("structured: the BAML call made synchronously inside the task",
     "backend/structured_answer.py",
     "lambda: baml_async.GenerateGillAnswer(",
     "lambda: __import__('baml_client.sync_client', fromlist=['b']).b.GenerateGillAnswer(",
     "test_STRUCTURED_answer_on_a_hung_server_ends_at_the_deadline_and_the_connection_is_CLOSED"),
    ("main: the bot's wait is a literal 90 s again",
     "backend/main.py",
     "timeout=answer_deadline.server_wait_s(request_started)", "timeout=90.0",
     "test_SOURCE_every_answer_stage_model_call_goes_through_run_bounded"),
    ("main: the deadline is never set for the request",
     "backend/main.py",
     "_deadline_token = answer_deadline.start(request_started)",
     "_deadline_token = None",
     "test_SOURCE_every_answer_stage_model_call_goes_through_run_bounded"),
]

RUN_ONE = (
    "import importlib, sys; sys.path.insert(0, %r); "
    "t = importlib.import_module('backend.test_openrouter_deadline'); "
    "getattr(t, sys.argv[1])()" % ROOT)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def run_named(test):
    env = dict(os.environ, PYTHONPYCACHEPREFIX=tempfile.mkdtemp())
    try:
        r = subprocess.run([sys.executable, "-I", "-B", "-c", RUN_ONE, test],
                           cwd=ROOT, env=env, capture_output=True, text=True,
                           timeout=PER_TEST_S)
        return "raised" if r.returncode != 0 else None
    except subprocess.TimeoutExpired:
        return "still running after %d s" % PER_TEST_S


def main():
    files = sorted({m[1] for m in MUTANTS})
    before = {f: sha(os.path.join(ROOT, f)) for f in files}
    names = {m[4] for m in MUTANTS}
    for t in sorted(names):   # every named test must pass unmutated first
        if run_named(t) is not None:
            print("FAIL  %s does not pass on the unmutated tree" % t)
            return 1
    caught = 0
    for label, rel, old, new, test in MUTANTS:
        path = os.path.join(ROOT, rel)
        with open(path, encoding="utf-8") as f:
            src = f.read()
        if src.count(old) != 1:
            print("FAIL  mutant %r: target occurs %d times" % (label, src.count(old)))
            return 1
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(src.replace(old, new))
            how = run_named(test)
        finally:
            with open(path, "w", encoding="utf-8") as f:
                f.write(src)
        if how:
            caught += 1
            print("caught    %-62s %s (%s)" % (label, test, how))
        else:
            print("SURVIVED  %-62s %s" % (label, test))
    after = {f: sha(os.path.join(ROOT, f)) for f in files}
    if after != before:
        print("FAIL  a file was not restored")
        return 1
    print("")
    print("%d/%d mutants caught by the named test; files restored (sha256 verified)"
          % (caught, len(MUTANTS)))
    return 0 if caught == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
