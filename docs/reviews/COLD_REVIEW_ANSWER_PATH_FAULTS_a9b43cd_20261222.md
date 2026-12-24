Lane A1 / reviewer AE

# Cold review of a9b43cd (answer-path fault register)

Method: scratch copies of the worktree (and of the 0.4.0 stack copy) in the reviewer's scratch folder, each edited only in
main.py; run with the .venv python under `unshare -rn`. Baselines reproduced: own tree rc 1, 12/12 fail; stack rc 1,
10/12 fail with both F2 checks passing. I did not run the page half (unchanged in this commit).

## Findings

### 1. IMPORTANT, exit-code fault (false exit 2): the fd move fails under a low `ulimit -n`
The child picks its pipe fd in 200..999 and, if `dup2` fails, ends with status 3. When the soft fd limit is below 1000
(macOS default is 256), `os.fstat(cand)` raises for an out-of-range number, so the loop takes it as "free", `dup2`
raises EBADF, and the child exits 3 on the first try. There is no retry and no use of the limit.
- Mutant: no edit; the unmodified tree run under `ulimit -n 256`.
- Result: `rc=2`; `FAIL F2: ... -- main.py's block could not run here: the child process that runs main.py's block exited with status 3 without a complete result`; ends `REGISTER COULD NOT JUDGE: 2 check(s) could not run; exit 2`.
- Effect: on such a machine every run exits 2, including a tree whose faults remain (should be 1) and a fully fixed
  tree (should be 0). The message does not name the limit, so it reads as a broken block. The visitor sees nothing
  different; the register stops judging F2 and the exit-0 gate can never open.
- Fix direction: choose the fd below `RLIMIT_NOFILE`, or try another number on `dup2` failure.

### 2. IMPORTANT, false pass: the 429 rule lets a status-code registration through when its last name part has a lower-case letter
The rule stops an int 429 and a name or attribute whose last part has no lower-case letter. The attribute branch only
asks that its root is bound once by a plain `import`. `http.HTTPStatus.TOO_MANY_REQUESTS.value` is 429, and its last
part is `value`, so it is neither ignored-as-int nor constant-shaped. It is not the class, so it is not counted either.
- Mutant (m_http): handler reworded (new text for RateLimitExceeded), plus `import http` and
  `app.add_exception_handler(http.HTTPStatus.TOO_MANY_REQUESTS.value, old_rl)` where `old_rl` returns the old
  "ten inquiries ... signing in" text.
- Result: `PRE-PASS main.py sets exception handlers only by the two routes this file reads`, then `PASS F8 ...`.
- Effect: starlette (`_exception_handler.py`, status handlers looked up before the class MRO for an HTTPException)
  would call `old_rl` for a rate-limited visitor: the old text. The register reads the new handler and passes.
  `.real`, `.numerator`, `int(...)`-free enum tails behave the same. A lower-case name bound by `from M import
  too_many` also passes the same way (not run).
- Fix direction: any first argument that is not the bare class and not a literal int other than 429 should exit 2,
  instead of passing on "bound once by a plain import".

### 3. NIT, false pass (same family as the stated "context that does not tell who was limited still counts")
Text read from a handler parameter reads as "" and so as reworded or composed.
- Mutant (m_state): `"detail": request.app.state.rl_msg`, with `app.state.rl_msg = RL_OLD` (old phrases) in main.py.
  Result: `PASS F8`. A visitor still sees the old text. Mutant (m_env): `os.getenv("RL_MSG", <old text as default>)`
  exits 2, not 0 (OK).
- A move of the old text into app state is a plausible "config" fix. Falls under the stated limit; listed so the
  doc names state, not only `request.url`.

### 4. NIT, false exit 2: `_dynamic_scan` matches the attribute name, not the builtin
`await r.eval("1")` (a Redis-style method) in an unrelated function makes every read def unsure.
- Mutant (m_dyn): corrected handler plus `async def _probe(r): return await r.eval("1")`.
- Result: `FAIL F8 ... read by a def that may not be what runs ...; main.py calls eval, so a fix that uses one exits 2`;
  `REGISTER COULD NOT JUDGE: 1 check(s) could not run; exit 2`. The rule says "any call of ... eval", so this follows
  the words, but `.eval`, `.exec` (SQLModel `session.exec`), `.vars` are not the builtins. Message is right, cause is
  a method.

### 5. NIT, false exit 2: a handler for a builtin class
`@app.exception_handler(ValueError)` (or `Exception`, `KeyError`) exits 2: "not bound exactly once by a plain `from M
import ValueError`". Mutant (m_other): corrected handler plus a ValueError handler and `add_exception_handler(404, ...)`.
Result: `PRE-FAIL main.py sets exception handlers only by the two routes this file reads -- ... first argument ValueError is
not bound exactly once by a plain `from M import ValueError`, line 1392`, rc 2. The new rule says it, but a catch-all
`Exception` handler is a common shape that cannot shadow the RateLimitExceeded handler.

### 6. NIT, nonce and result are reachable from the block through a traceback (attack class, not a plain-fix shape)
The nonce is a local of `_in_child`, but the block runs below it on the stack. `_no_swallow` rewrites `except` only; a
`with` whose `__exit__(self, t, v, tb)` returns True receives a traceback with no `except`. `tb.tb_frame.f_back.f_back`
is the `_in_child` frame: `f_locals["nonce"]`, `f_locals["out_fd"]`, `f_globals["os"]`.
- Mutant (m_forge): block builds class `_C` with that `__exit__`, runs `with _C(): 1/0`, and writes
  `{"done": true, "nonce": <read>, "ok": true, "value": ["All clear.", null]}` to out_fd, then `os._exit(0)`.
  No import, no register-named object, no `__globals__` of a stand-in.
- Result: `rc=1`; `PASS F2: the answer sent to a visitor carries no 'Verification Failed'`, `PASS ... 'Missing:'`,
  `NOTE main.py's failure block changes the answer bot sends`. The real block does not change the answer.
- This is attack code, so it falls inside the stated limit. It answers the question: the nonce is reachable other than
  by the register's own named objects (via frames), and `os.write` to a guessed fd was not needed.

## Checked and OK (no defect found)
- Allow-list: alias `as`, second `from` binding, assignment, loop or with target, parameter, `del`, `global`, star
  import, nested/conditional/stored-reference registration all exit 2 (read from code; `other` and `dkw` mutants run).
  A top-level registration on a throwaway object (`_sub = FastAPI(); _sub.add_exception_handler(...)`) passes (m_sub):
  the visitor then sees slowapi's default text, not the old one, so no old text comes back; the object is not checked
  to be the served app.
- Keyword form `add_exception_handler(exc_class_or_status_code=..., handler=...)` is read and judged (m_dkw: rc 1, PASS F8).
  The decorator form with a keyword class argument is counted by the routes scan but not by `_REGISTERED`, so it would
  exit 2 as "registers 0" (not run; rare).
- Duplicate def of the handler name after the registration exits 2 (m_dup: `read by a def that may not be what runs`).
- `_all_bindings` has no gap I could find for Name stores, imports, defs, classes, args, except/match names, global.
- A reworded handler, a fully correct fix, passes F8 (m_fix: `PASS F8`; the other 11 checks still fail as expected).
- Child: exactly-one-object, nonce, status 0 and inode check behave on every normal path run; a block that cannot run
  still gives exit 2, not 0.

## Not re-reported (stated limits)
Attack code reaching register objects; `globals/vars/setattr/exec/eval` use and a 429 status handler exiting 2;
writes or returns outside the block; the literal "Verification Failed" requirement; dict lookups; import side effects.

No system Python was used (only the .venv python), and nothing was deleted outside my throwaway folders.

---


## Disposition (Lane A1, 2026-12-22 12:33 CST)

The twelfth review found two ways the register gets its verdict wrong, and four smaller faults. In the first (I-1), a
machine with a low open-file limit makes almost every run exit 2, whatever main.py holds. In the second (I-2), a
status-code registration written as an enum value passed F8 while the visitor would see the old text. Lane A1
reproduced both on a copy of a9b43cd before acting. Round 12 was written by Lane A1; this commit gets its own cold
review.

- **I-1, fixed.** Under `ulimit -n 256`, the unmodified a9b43cd tree exited 2 ("status 3") in 7 of 10 runs and 1 in
  3. On its own, the fd move fails 375 times in 400 under that limit, so three exits of 1 in ten runs are unlikely
  but possible; the cause is not otherwise explained. The child now picks the fd below the open-file soft limit: in
  200..999 when at least 64 of those numbers are below the limit, otherwise in 3..limit-1. It skips a number that is
  open or that `dup2` refuses, for up to 200 tries. If no number is free it ends with status 4, and the parent's
  message names the range and the limit (exit 2). On round 12: 5 of 5 runs under `ulimit -n 256` exit 1 with the
  usual 12 failures, and the 64 and 24 limits do the same. A forced no-free-fd copy exits 2 with the new message.
  **Stated:** under a low limit the fd number is easier to guess. The inode check and the nonce still apply.
- **I-2, fixed.** The first argument of a counted registration is now an allow-list of shapes:
  - the class RateLimitExceeded (counted);
  - an int literal other than 429 (ignored);
  - a CapWords class-shaped name bound exactly once by a plain `from M import Name`;
  - a builtin exception class that main.py never binds (N-5);
  - `module.sub.Class`: the root bound once by a plain `import`, the middle parts lower-case module names, the last
    part class-shaped.

  Anything else exits 2. That includes the reviewer's `http.HTTPStatus.TOO_MANY_REQUESTS.value` (m_http: was F8 PASS,
  now exit 2) and any lower-case or constant-shaped name.
  **Stated:** a class-shaped name that main.py imports but that holds a status code (`from M import TooMany`, where M
  sets TooMany = 429) is read as a class.
- **N-3, stated.** Lane A1 reproduced it (m_state): with the old text in `app.state` and the handler reading
  `request.app.state.rl_msg`, F8 passes. The register reads the handler's literals. It does not follow values through
  the request, app state or settings. This is the same family as round 10's stated "context that does not tell who
  was limited still counts". The header now names app state.
- **N-4, kept (safe direction), message fixed, one hole closed.** A method named `eval`, `exec` or `vars`
  (`r.eval(...)`) still makes every read def unsure (exit 2). The message now reads "main.py uses .eval (this file
  reads names, not what they are bound to; a leading dot is a method)". While checking this, Lane A1 found a false
  pass it then closed: a bare reference such as `_sa = setattr`, then `_sa(handler, "__code__", old.__code__)`,
  passed F8 on a9b43cd (m_ref). A reference now counts as well as a call, and m_ref exits 2.
- **N-5, fixed.** A handler for a builtin exception class that main.py does not rebind (`ValueError`, `Exception`,
  `@app.exception_handler(KeyError)`) no longer exits 2. m_other and m_otherdeco now pass F8 beside the fixed
  handler. A rebound name (`ValueError = 429`) or an alias (`... import TOO_MANY_REQUESTS as ValueError`) still exits 2.
- **N-6, stated more widely.** Code in the block can reach the child's frames through a traceback, for example a `with`
  whose `__exit__` receives one (`tb.tb_frame.f_back`). From there it can reach the nonce, the fd and `os` without
  naming any object of the register. Code written to attack this file can forge a result, through frames as well as
  through a stand-in's `__globals__`. Not changed: no in-process secret can be kept from code that runs in the same
  process. A green F2 or F8 still needs a review of the fix.

Checks run on round 12 (Lane A1's own copies):
- **Baselines.** Own tree: backend rc 1, 12/12 fail; page 3 pass / 7 fail. Stack: backend rc 1, 10 fail with both F2
  passing; page 5 / 5.
- **Mutants:**
  - fixed and status404: rc 1 with F8 PASS.
  - s429, s429name, s429attr, s429deco, partial, codeswap, setattr_swap and globals_swap: rc 2.
  - m_http, m_lowname, m_dyn, m_ref, m_shadowexc, m_shadowimp and m_httpexc (an `as` alias): rc 2.
  - m_other and m_otherdeco: rc 1 with F8 PASS.
  - m_state: rc 1 with F8 PASS (stated, N-3).
- **Forge tree.** rc 2, with F2 not passing.
- **Regression.** Helper X's six mutant sets, helper U's 13 mutant trees and the round-8 suite (20 logs) were rerun on this tree and their verdict lines compared with the earlier recorded run: `files compared: 20 differing: 0`. The 7 m7 mutants keep their verdicts (D0 and D6 rc 1; D1-D5 rc 2).
- **no-saved-secrets** on a copy holding only the changed files (the test file, the read-through, this review doc): `no saved Secret in: <copy>`, rc 0.
