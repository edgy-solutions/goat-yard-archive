# -*- coding: utf-8 -*-
u"""Born-test: an arm no route registers is REFUSED by route_of, never sent somewhere else.

    uv run --frozen --extra pipeline python -X utf8 test_localizer45_route.py

THE GAP THIS EXISTS FOR.  `route_of` used to send `ANTHROPIC_ARM` to the Messages API and
EVERYTHING ELSE to OpenRouter.  A tier lock naming claude-sonnet-5-5 and claude-haiku-5-5 on the
Anthropic route would have had both arms silently re-routed to another vendor.

WHAT IS ASSERTED, and what is not:
  (1) Every arm of the lock in force routes, and to the wire that lock registers (Messages for the
      Opus arm, chat for the qwen arm).  This is the ADMIT direction: a refusal test alone would
      pass on a route_of that refused everything.
  (2) Arms no set registers raise UnknownArmError and return no route: the two tier arms not yet
      registered, the superseded OpenRouter spelling of Opus, a :batch variant, a typo, an empty
      string.
  (3) urls_by_arm, the function every URL comes from, refuses the same way in both modes.
  (4) The two sets are disjoint.
  It does NOT assert anything about a paid run, the tier lock, or --lock/--arms.

THE COUNT IS ASSERTED.  A raise outside `check` aborts this file; the final count must equal
EXPECTED or the file exits non-zero, so a check that stopped running is a failure, not a pass.
"""
import sys

import localizer45_run as L

EXPECTED = 14
N = 0
FAILS = []


def check(name, cond, detail=""):
    global N
    N += 1
    print("%s  %s%s" % ("ok  " if cond else "FAIL", name, ("  -- " + detail) if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def refused(fn):
    try:
        got = fn()
    except L.UnknownArmError as e:
        return True, str(e)[:160]
    return False, "returned %r" % (got,)


def route(arm):
    """route_of, with a refusal turned into None so an admit check FAILS by name instead of aborting."""
    try:
        return L.route_of(arm)
    except L.UnknownArmError:
        return None


# (1) admit
_o, _q = route(L.ANTHROPIC_ARM), route("qwen/qwen3.7-plus")
check("opus arm routes to the Messages wire",
      _o is not None and _o["wire"] == "messages" and _o["host"] == L.ANTHROPIC_HOST, repr(_o))
check("qwen arm routes to the chat wire on OpenRouter",
      _q is not None and _q["wire"] == "chat" and _q["host"] == L.OPENROUTER_HOST, repr(_q))
check("the registered sets are exactly the two arms of lock 07f354144286024d",
      sorted(L.MESSAGES_ARMS | L.CHAT_ARMS) == ["claude-opus-5-5", "qwen/qwen3.7-plus"],
      repr(sorted(L.MESSAGES_ARMS | L.CHAT_ARMS)))

# (2) refuse
for arm, why in (("claude-sonnet-5-5", "a tier arm not yet registered"),
                 ("claude-haiku-5-5", "a tier arm not yet registered"),
                 ("anthropic/claude-opus-5.5", "the superseded OpenRouter spelling of Opus"),
                 ("qwen/qwen3.7-plus:batch", "a :batch variant"),
                 ("qwen/qwen-3.7-plus", "a one-character typo"),
                 ("", "an empty name")):
    ok, det = refused(lambda: L.route_of(arm))
    check("route_of refuses %r (%s)" % (arm, why), ok, det)

# (3) the URL source refuses in both modes
for mode in ("send", "stub"):
    ok, det = refused(lambda: L.urls_by_arm([L.ANTHROPIC_ARM, "claude-sonnet-5-5"], mode,
                                            "http://stub.invalid:1/v1/chat/completions"))
    check("urls_by_arm(%s) refuses an unregistered arm" % mode, ok, det)
_ok, _u = refused(lambda: L.urls_by_arm([L.ANTHROPIC_ARM, "qwen/qwen3.7-plus"], "send", None))
check("urls_by_arm(send) admits the registered pair",
      (not _ok) and sorted(L.urls_by_arm([L.ANTHROPIC_ARM, "qwen/qwen3.7-plus"], "send", None).values())
      == sorted([L.ANTHROPIC_URL, L.H.URL]), _u)

# (4) disjoint, and the error type is not an AssertionError a gate handler could swallow
check("the two route sets are disjoint", not (L.MESSAGES_ARMS & L.CHAT_ARMS))
check("UnknownArmError is not an AssertionError", not issubclass(L.UnknownArmError, AssertionError))

print("")
if N != EXPECTED:
    print("CHECK COUNT %d != %d" % (N, EXPECTED))
    sys.exit(1)
if FAILS:
    print("FAIL: %d of %d" % (len(FAILS), N))
    sys.exit(1)
print("%d checks, all ok" % N)
