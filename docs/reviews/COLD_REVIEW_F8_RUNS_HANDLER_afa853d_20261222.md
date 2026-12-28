# Cold review of afa853d: F8 runs the registered 429 handler

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54. Written Tue Dec 22 19:55 CST 2026.

Ruling 20261222e: "Both get one cold review after the rewrite, not a round per finding." This is that one review of
#40's rewrite. Its findings are recorded and disposed of in one commit; there is no further round.

The reviewer was a fresh agent that had not seen the code written. It was given the code, the ruling and the
runner, not Lane A1's conclusions. It ran every finding offline under `unshare -rn`, on scratch copies, and
left the branch untouched.

## Findings and disposition

| id | severity | finding (confirmed by a run) | disposition |
|---|---|---|---|
| BA-1 | IMPORTANT | The shared text reworded to "10 inquiries per day ... by logging in" passes F8. A signed-in visitor at 100/day is still told the anonymous limit and asked to log in. "ten daily inquiries", "ten a day" and "sign on" pass the same way. | **Stated, not fixed.** F8 tests two phrases, not their sense. Widening the phrase list is the one-hole-at-a-time repair ruling 20261222d asked to stop. A green F8 is accepted only with a reading of the new text. A stricter rule is a decision on the waiting list (`a1-040-f8-lexical`). |
| BA-2 | IMPORTANT | A grpc channel to an outside address at import (grpc's C core, not Python's socket) was not seen; the register exited 1. | **Fixed for the class.** The kernel's packet counters for the run's namespace are read before the imports, around the import of main.py, and at the end. They cover packets sent and packets refused for want of a route, whoever sends them. Any move exits 2. Measured: the reviewer's grpc main.py now exits 2, "kernel counters moved: Ip.OutNoRoutes". |
| BA-3 | IMPORTANT | LANGFUSE_BASEURL, HTTPS_PROXY and OPENAI_API_BASE holding a real-looking address were not refused. | **Fixed for the class.** The environment check is now an allow-list of names. Any other variable must be empty or a `.invalid` URL. Measured: HTTPS_PROXY and LANGFUSE_BASEURL set to a 192.168 address each exit 2, naming only the variable; LANG is allowed. |
| BA-4 | NIT | A fix that calls slowapi's `_inject_headers(resp, request.state.view_rate_limit)` exits 2: the fake request has no `view_rate_limit`. | **Stated.** It is the safe direction. |
| BA-5 | NIT | A single handler registered for HTTPException that routes 429 got the message "registers no 429 handler". That is untrue, though it exits 2. | **Message fixed.** It now reads "registers no handler for RateLimitExceeded or for status 429 ... a handler registered only for a base class is not read". The exit is unchanged. |

What held when the reviewer tried it:
- An honest fix (a signed-in text chosen by `request.state.user_id`) passes F8.
- A Python connect at import, from a thread too, exits 2.
- A key-named variable is refused, and only its name is printed.
- A blank or non-429 signed-in body exits 2.
- A main.py loaded from another tree exits 2.

## After the disposition (measured, `unshare -rn`)

- **This branch:** backend rc 1, 12 checks, 12 fail, F8 a judged fault, 17 preconditions pass. Page: 3 pass, 7 fail.
- **Earlier mutants that should not change:**
  - a reworded handler still passes F8;
  - a key in the environment still exits 2;
  - a Python connection at import still exits 2.

## Does NOT solve

- BA-1 remains: F8 is lexical.
- The disposition's own lines have had no review of their own. Under ruling 20261222e there is no second round. These lines are the kernel-counter guard, the allow-list and the message.
- The page's own copy of the old sentence is not judged by F8 (`a1-040-f8-page-sentence`).
