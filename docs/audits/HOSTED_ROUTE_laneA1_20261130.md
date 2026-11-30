# The sanctioned hosted route

**Lane A1 / session 2102d9d0.** 2026-11-30. Head `c300976`, pushed to `origin/main`
(`44e4959..c300976`). Tree clean at measurement time (`git status --porcelain` empty).

## The instruction

> Lane A1 / 2102d9d0 — Lane A2's hosted arms are blocked: the shared guard refuses
> openrouter.ai, and main is still 44e4959. Add a sanctioned hosted route to
> pipeline/common/endpoint_guard.py on main: refused by default; allowed only when the caller
> names an approval record and a key-file path outside every repo; the key is read at call
> time and never logged. E and F stay closed. Born-test it, push, and tell Lane A2 the head.

## What was blocking A2, precisely

`openrouter.ai` failed `assert_endpoint_allowed` as **"not an assigned endpoint"**. That is
true, and it is useless: it describes the LAN table correctly and says nothing about whether
a hosted door exists or how to go through one. A2's arms were *blocked* rather than
*redirected*. That diagnosis is why the change is mostly about a message.

## The shape

A fourth table, `HOSTED_ENDPOINTS`, mapping a host to `(id, base URL, approval-record path)`.
Its authority is **different from the other three**: `CLOSED_ENDPOINTS`, `REFUSED_DESTINATIONS`
and `ALLOWED_ENDPOINTS` come from `gpu-servers.md`; this one comes from a committed record in
`docs/approvals/`, a directory this change creates. Hosted ids are words (`OPENROUTER`), never
single letters, so a hosted id cannot be confused with a `gpu-servers.md` id in a config hash
or a run header — the born-test asserts the two id spaces are disjoint and that hosted ids are
at least four characters.

**Two doors.** `assert_endpoint_allowed` remains the LAN door and now carries **refusal 0**: a
hosted name is refused on the name alone, *before resolution*, with a message naming
`hosted_route(...)` and the approval record. The four documented refusals keep their numbers.

**`hosted_route()` checks the destination first** — resolution, the closed pair with its
`gpu-servers.md` citation, the production corpus, then a public-address requirement — and only
then the approval record and the key file. A route that is going to be refused must not cause a
key to be read off disk on the way to the refusal.

## The four clauses, and where each is enforced

| Clause | Mechanism |
|---|---|
| refused by default | allow-list: a provider not in `HOSTED_ENDPOINTS` is refused; both halves of the sanction are required |
| names an approval record | the caller must name **the exact path the table records**, and that file must exist, be non-empty and name the host. A caller cannot self-sanction by writing a file, because the authority is the table |
| key-file path outside every repo | the directory chain above the file is **walked for `.git`**, as a directory (a clone) or as a file (a linked worktree). Not a list of known checkout roots, which would be wrong the day someone clones somewhere new — "outside every repo" is a property of the path |
| read at call time, never logged | `HostedRoute.__slots__` has **no key attribute**, so the absence is structural; `read_key()` re-runs every check on each call; no refusal message in the module may reference the variables that hold a file's contents, asserted over the parse tree |
| E and F stay closed | by the table **and by construction**: a hosted name resolving onto either is refused as a private address even with `CLOSED_ENDPOINTS` emptied |

The key-file shape rules: absolute, no git tree above it, a regular non-empty file under
8 KiB, UTF-8, one bare key — no internal whitespace and no `NAME=value` line.

## Born-test

**29 checks registered, 29 recorded, 0 failing.** The **19 that existed pass unchanged**, which
is the evidence that `pipeline/reextract/`'s imports — `resolve_host`, `host_ip`, `RESERVED`,
`EndpointRefused`, `EndpointMissing` — are untouched. `pipeline/common/test_baml_endpoints.py`:
6 of 6.

Ten checks are new. The first of them asserts the **population** before anything is tested
against it (the table is non-empty and still holds `openrouter.ai`), because every other hosted
check is keyed on that host and an emptied table would make them all pass on nothing.

**Seven mutations of the guard, each caught by the check that claims the property**, and the
guard restored byte-for-byte afterwards with the suite green again:

| Mutation | Caught by |
|---|---|
| the `NAME=value` refusal deleted | `t_the_key_file_must_be_shaped_like_a_key` |
| the git-working-tree containment check deleted | `t_the_key_file_must_be_outside_every_git_working_tree` |
| the public-address requirement deleted | `t_e_and_f_stay_closed_through_the_hosted_door` |
| `HostedRoute` gains a `__dict__` | `t_the_key_is_read_at_call_time_and_is_not_stored` |
| a key-file refusal interpolates the key | `t_no_raise_in_the_guard_names_the_variables_holding_a_file` |
| refusal 0 removed from the LAN door | `t_a_hosted_host_is_refused_through_the_lan_door` |
| the approval record's content not checked | `t_the_hosted_route_is_refused_by_default` |

Two checks are proved by **mutation rather than by example**, so exactly one thing differs
between the pass and the refusal: `.git` appears above a key file that passed a moment earlier
(and the route built *before* that mutation also refuses, because `read_key()` re-checks); and
`CLOSED_ENDPOINTS` is emptied to show E is still refused without the table's help.

## Two defects of my own, both found by writing the test, not the code

1. **A one-line `.env` would have passed the shape check.** The whitespace rule catches a
   multi-line dump, but `OPENROUTER_API_KEY=<key>\n` strips to a value with no internal
   whitespace, so it would have been sent as the credential with the variable name attached.
   `_ENV_ASSIGNMENT` refuses that form, and its message names the false refusal a narrow
   pattern can cause.

2. **"Never logged" is only checkable if `key` means one thing.** The structural check fired on
   `endpoint_for_id`, which held an **endpoint id** in a local named `key` and interpolated it
   into a refusal. That was not a leak — an id is not a secret — but it was the end of the check
   being mechanical, because the alternative is an exemption list, and the next function to
   borrow the name would pass by inheriting the exemption rather than by being safe. So: the
   local is renamed, the three names are **reserved in the module docstring**, and the test now
   also asserts that no function which reads no file binds them.

   That second assertion immediately caught a **second** instance, `_assert_approval_record`
   binding `text` — a legitimate holder, since it reads a file. Membership in "may hold a
   file's contents" is therefore **derived** from whether the function calls `open()`, not
   listed: a two-name list would be satisfied by the third reader adding itself to it.
   A further assertion that `_read_key_file` is in the derived set then caught my predicate
   matching only a bare `open` and missing `io.open`, which had derived an **empty** reader set.

   The protecting half is unchanged by all of this: the raise scan covers **every** raise in
   the module, readers included.

## What this does NOT solve

- **It does not open the route.** No key file exists, so every call still refuses at the
  key-file check. The key path is Chris's to supply. I have not read, created or printed any
  key; `OPENROUTER_API_KEY` has only ever been checked by name.
- **It does not sanction another provider**, E, F, `192.168.1.52`, a key inside any checkout,
  or any amount of spend. A ceiling is priced by a registered parameter elsewhere.
- **It asserts nothing about the provider** — reachability, models, billing, or what a key is
  good for. The born-test makes no network call; that is itself asserted.
- **It cannot tell who wrote the approval record.** Anything in the working tree is writable by
  whatever is running. The guard against a self-written approval is review of a committed file
  in `docs/approvals/`, which is why the record carries a provenance line stating in the file
  itself that **Chris did not type it** — A1 transcribed it from his message, quoted verbatim.
- **It does not enforce which lane calls it.** A caller's `purpose` string is a label, not a
  credential. The record names A2's hosted arms as the intent, not as a mechanism.
- **No run happened.** Nothing was measured about any model, and no endpoint was addressed.
