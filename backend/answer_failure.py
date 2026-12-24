"""User-facing text for a failure in the answer-generation path (D-006).

Before this module, the generation except block in backend/main.py
interpolated the exception into the `answer` field and returned it at
HTTP 200:

    answer = f"Error generating answer: {e}"

so a reader was shown a third-party provider's exception class and its
upstream message, dressed as the commentary's answer -- and no monitor built
on non-2xx responses counted it, because the status was 200. The observed
instance was a revoked API key whose message was `User not found.`, which
carried no secret; but that branch is reached by EVERY non-assertion exception
in generation, so the population is wider than auth failures, and an arbitrary
exception from an HTTP client can carry request URLs, model and account
identifiers, and in some client libraries fragments of the request.
See docs/defects/D-006-provider-error-text-returned-as-the-answer.md.

THE RULE THIS MODULE ENFORCES is not "sanitize the exception before showing
it". It is that the user-facing text on this path is drawn from a CLOSED SET
of fixed sentences that contain no interpolation site at all. The difference
matters: a list of provider error signatures is a DENYLIST, and the defect
entry names its weakness directly -- the next provider's phrasing is not on
it. A closed set cannot emit text that is not written in this file, whatever
the provider says. (evals/accept_0_3_3.py keeps such a denylist on purpose,
for a different job: catching the string as emitted by deployments that
predate this fix.)

THE DIAGNOSTIC IS NOT DISCARDED. It goes to the operator channels -- the
request log, `stages_capture` when debug is enabled, and stage_health's
bucketed reason. Fixing the leak without that would convert a loud failure
into a silent one, which is the trade D-004 and D-005 are about, and would be
a worse defect than the one being fixed.

WHAT THIS MODULE DOES NOT DECIDE: the HTTP status code. A 200 with a refusal
is defensible where a 200 with a provider exception is not, and changing the
code may affect clients, so it stays 200 here and remains an open decision
rather than a cleanup done in passing.
"""
from typing import Optional

# The failure kinds this path can produce (KIND_TIMEOUT, below, is the third).
#
# Every one of them is a member of stage_health.ANSWER_DEGRADED_REASONS.
# They are spelled here rather than imported so this module stays importable
# on its own, and backend/test_d006_no_provider_error_in_answer.py asserts the
# membership -- so a rename on either side fails a test instead of silently
# becoming "other" inside stage_health's _allow() allowlist.
KIND_ASSERTION = "assertion_failed"
KIND_GENERATION = "generation_error"

# The user-facing sentences. No format placeholders, no interpolation, no
# exception text, ever.
#
# TEXT_ASSERTION is kept BYTE-IDENTICAL to the sentence the 0.3.3 assertion
# branch emitted ahead of its "\nError: {e}" tail. The only thing a user sees
# change on that branch is the removal of the diagnostic, and the string that
# evals/accept_0_3_3.py already watches for keeps matching.
TEXT_ASSERTION = "Generated answer could not be verified against sources."

TEXT_GENERATION = (
    "The answer could not be generated for this question. Nothing from the "
    "commentary is shown, rather than an answer that could not be checked.")

# The answer deadline stopped generation (read-through 18, F5). Not produced by
# classify(): main.py sets it in its asyncio.TimeoutError branch. The sentence
# is byte-identical to the one that branch used to hold inline. The kind is
# stage_health's existing "llm_timeout" reason, so /health/stages counts a
# timeout as a known degradation and not as an unclassified signal.
KIND_TIMEOUT = "llm_timeout"
TEXT_TIMEOUT = "The learned Doctor's quill moves slowly, and the ink has dried before a response could be penned. Please try again."

USER_TEXTS = frozenset({TEXT_ASSERTION, TEXT_GENERATION, TEXT_TIMEOUT})

_TEXT_FOR_KIND = {
    KIND_ASSERTION: TEXT_ASSERTION,
    KIND_GENERATION: TEXT_GENERATION,
    KIND_TIMEOUT: TEXT_TIMEOUT,
}

# Import-time guard. A future edit that reintroduces an interpolation site in
# one of these sentences fails at import rather than at a user's request. It
# catches a literal template left in the source -- an f-string would already
# have been evaluated by the time this runs, which is why the born-test also
# reads this file as text and asserts no f-string prefix on these assignments.
for _t in USER_TEXTS:
    assert "{" not in _t and "}" not in _t, (
        "D-006: a user-facing answer-failure sentence has a brace in it, which "
        "means someone has started building a template: %r" % _t)
    assert "%s" not in _t and "%r" not in _t and "%d" not in _t, (
        "D-006: a user-facing answer-failure sentence has a percent "
        "placeholder in it: %r" % _t)

# Cap on the operator diagnostic. Long provider tracebacks are truncated so a
# single failure cannot dominate a log line or a debug payload.
OPERATOR_DETAIL_MAX = 2000


def classify(exc: BaseException) -> str:
    """Exception -> one of the two kinds above.

    The predicate is preserved verbatim from the 0.3.3 block this replaces:
    BAML's assertion errors do not subclass AssertionError, so the class name
    is checked as well. Which branch an exception takes decides only which
    fixed sentence the user sees and which bucket the operator channel gets;
    neither branch can emit the exception.
    """
    if "Assert" in type(exc).__name__ or isinstance(exc, AssertionError):
        return KIND_ASSERTION
    return KIND_GENERATION


def user_text(kind: Optional[str]) -> str:
    """Kind -> the fixed sentence shown to the user.

    An unrecognised or missing kind returns the generation sentence. This
    function sits ON the path that handles failures: raising a KeyError here
    would replace a handled failure with an unhandled one, which is how a leak
    becomes a 500 instead of becoming a refusal.
    """
    return _TEXT_FOR_KIND.get(kind, TEXT_GENERATION)


def operator_detail(exc: BaseException) -> str:
    """Exception -> the diagnostic string, for OPERATOR channels ONLY.

    The return value of this function is the thing D-006 is about. It may go
    to the request log, to `stages_capture` (which is gated twice on debug),
    and to nothing else. It must never reach a response body, a user-visible
    label, or any field of SearchResponse.

    Never raises: a provider exception whose own __str__ throws must not take
    down the handler that is already handling a failure.
    """
    try:
        detail = "%s: %s" % (type(exc).__name__, exc)
    except Exception:
        try:
            detail = "%s: <str() on the exception raised>" % type(exc).__name__
        except Exception:
            detail = "<unprintable exception>"
    if len(detail) > OPERATOR_DETAIL_MAX:
        detail = detail[:OPERATOR_DETAIL_MAX] + " ...[truncated]"
    return detail
