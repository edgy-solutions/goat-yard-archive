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

---

# Addendum: the ruling of 2026-11-30

**Lane A1 / session 2102d9d0.** 2026-11-30. Code at `900f8cb`; this addendum is the commit
after it. Tree clean at measurement time apart from this file.

## The ruling

> 1. I approve adding api.anthropic.com to the sanctioned hosted route in
>    pipeline/common/endpoint_guard.py, named explicitly beside openrouter.ai, under the same
>    conditions: an approval record named by the caller, a key file outside every repo, the
>    key never logged. Lane A2 and Lane B may send approved crops to the Claude API through
>    it. Write the approval record from this message and cite it.
> 2. Key-file refusals: adopt your fix. Name the basename and the parent directory's depth,
>    not the full path.
> 3. Paths: no mechanism. The record says in prose that it covers /v1/messages and
>    /v1/messages/count_tokens. Do not build count-first enforcement; spend is bounded by
>    each lane's locked ceiling and by the limit on the key.
> 4. Push to main and give Lane A2 and Lane B the new head.

## Item 1 - the second provider

`api.anthropic.com`, id `ANTHROPIC`, base `https://api.anthropic.com/v1`, record
[`docs/approvals/2026-11-30-anthropic-hosted-arms-laneA2-laneB.md`](../approvals/2026-11-30-anthropic-hosted-arms-laneA2-laneB.md).
Written from Chris's message, quoted verbatim in the record, with the same provenance line
stating in the file that **Chris did not type it**. The record also says why it exists
separately from the openrouter one: A2 relayed this approval twice and A1 declined twice, so
the record names the author's own message to this lane as its source.

Two conditions, unchanged from the first host: the caller names the exact record path the
table holds, and the key file has no git working tree above it.

## Item 2 - the redaction

The defect was mine, found by **running a refusal** after the route shipped rather than by
reading the code: every refusal in `_read_key_file` interpolated the absolute path. Two
correct rules collide there -- a refusal must be actionable, and the key's path goes in no
file -- and they collide *in practice* because this project redirects command output to logs
as a matter of course, so any run that captured stderr around a failing hosted call was
writing the key's location into a file.

`_path_label()` now carries all **eleven** refusals: basename plus the file's depth, counted
in directories below the filesystem root and excluding a drive letter, so it is a property of
the path's shape rather than of this machine's directory names.

Two things the fix had to cover beyond the eight messages I first found:

- **The containment refusal named a second path**, the git tree's root. Naming the checkout
  plus "the key is inside it" locates the key as well as naming it would, so it reports a
  distance: *"whose root is 1 directory level(s) above it"*.
- **`HostedRoute.__repr__` rendered the full path**, and it is the likelier of the two
  exposures, because nobody writes a repr on purpose -- it arrives through a log line, a
  traceback frame, an assertion dump. The **attribute** still holds the real path, since
  `read_key()` needs it; what is redacted is the rendering.

## Item 3 - no mechanism, recorded as a decision

The guard authorizes a **host** and does not restrict paths under it. The record's sentence
covering `/v1/messages` and `/v1/messages/count_tokens` is prose a reviewer checks against
behaviour. The module docstring records the absence **with its reason**, so the next person to
reach for it knows what they would be building: **token counting is not a dry run** -- the
count endpoint takes the same message body, pictures included -- so a path restriction would
bound **spend**, not egress. Spend is bounded by each lane's locked ceiling and by the limit
on the key, which are the two controls Chris named.

## Born-test

**30 checks registered, 30 recorded, 0 failing.** `test_baml_endpoints.py`: 6 of 6.

One check is new. `t_a_key_file_refusal_never_names_its_directory` drives **all eleven refusal
branches plus the repr and the str -- 13 renderings** -- and asserts three things of each:

1. the key file's directory is absent, under any of its names;
2. the **basename is present** -- a redaction that printed nothing would satisfy (1)
   perfectly and leave an operator unable to tell which file to fix, which is how a safety
   change becomes an unactionable error message;
3. a depth or a distance is reported, so something took the place of what was removed.

**Two existing checks stopped meaning what their names say when the table grew a second row**,
and both are fixed rather than left to pass:

- Refusal 0 at the LAN door was written against a one-row table, where "a hosted host is
  refused here" and "this host is refused here" are the same sentence. It now iterates
  **every** host in the table (10 spellings, 2 hosts) and asserts each message names **its
  own** approval record.
- The population check now names **both** sanctioned hosts explicitly. Every other hosted
  check is derived from the table, so a table that lost a row would still be internally
  consistent, every derived check would pass over the smaller population, and the route Chris
  opened would close **silently** -- refusing with "not sanctioned".

**Eleven mutations, each caught by the check that claims the property**, guard restored
byte-for-byte afterwards with the suite green. The four new ones:

| Mutation | Caught by |
|---|---|
| one key-file refusal reverts to the full path | `t_a_key_file_refusal_never_names_its_directory` |
| the repr reverts to the full key path | `t_a_key_file_refusal_never_names_its_directory` |
| `_path_label` returns the path it was given | `t_a_key_file_refusal_never_names_its_directory` |
| the `api.anthropic.com` row is deleted from the table | `t_the_hosted_table_is_populated` |

The last of those is the one worth naming: deleting the row has to be caught by the
**population** check, because the route merely going quiet is exactly the failure mode -- a
closed route refuses with "not sanctioned", which reads as correct.

Plus the seven from the route itself, unchanged. **One of those seven had a drifted anchor** --
it pointed at a line that now calls `_path_label` -- and the sweep printed it as `NOT APPLIED`
rather than counting it. That is the whole reason the script reports that state: a mutation
whose anchor has drifted does not fail, it quietly stops testing, and "7 of 7" over six
applied mutations is the failure this file exists to prevent.

## A third instance of the reserved-name rule

`_path_label` bound `text`, which in this module means the contents of a file. It held a
**path**, so nothing was at risk -- but the local is renamed rather than exempted, because the
rule is only worth having if the third function to want the name renames too. The rule has now
been right about the category three times and wrong about the danger three times, which is
what a cheap structural check should feel like. The protecting half is unchanged: the raise
scan covers every raise in the module, readers included.

## What this does NOT solve

- **Neither route is open.** No key file exists, so every call still refuses at the key-file
  check. The key path is Chris's to supply at call time. I have not read, created or printed
  any key.
- **It does not sanction a third provider**, nor a subdomain of either sanctioned host -- a
  table of hosts is not a table of suffixes, and the born-test probes that unconditionally.
- **It does not check that a crop is approved.** That is settled in each lane's own records,
  by Chris, by looking. An unapproved crop sent through a sanctioned host is still an
  unapproved send, and the record says so.
- **It is not a budget** and does not raise either lane's ceiling.
- **The approval record's own absolute path is still named in full** by the record-missing
  refusal. That is a checkout path, not a key path, and the ruling is about key-file refusals;
  it is recorded here rather than changed quietly.
- **No run happened.** Nothing was measured about any model, no endpoint was addressed, and
  nothing has been called through either hosted route.

## Correction, and who sends where

**A fact I asserted was stale, and Lane B corrected it.** In telling Lane B the new head I
said its four control crops on sheet `3ac8580c8853b9f5` remain unapproved. They were approved
on **2026-11-29**. I have verified the record rather than taking the correction on relay:
`reextract_vol1/audits/APPROVAL_controls4_3ac8580c8853b9f5.json` in dr-voluminous,
`self_sha16 fe5fcae68913b0d5`, `by "Chris Nogradi"`, `read_from "pixels, on the contact sheet,
before any text beside them was relied on"`, naming the four crop sha16s and carrying his
words including *"The $0.145 is approved."*

The failure was mine and it is a kind worth naming: I carried a note forward that was true
when it was written and did not re-derive it before using it. It also lived in a tree I was
not looking at -- Lane B's records are untracked in dr-voluminous -- and **absence from a repo
tree is not absence**. The principle I attached the wrong fact to still holds exactly as
stated: a sanctioned host authorizes a destination, not a payload, and the guard cannot check
which crops are approved.

**Who sends where.** Lane B reports that both arms of its draw go through `openrouter.ai` and
neither through `api.anthropic.com`, and that its spend there is authorized by Chris directly
rather than by the openrouter record, which names Lane A2's hosted arms as its purpose. That
is consistent with how the records are built -- the purpose sentence in an approval record is
intent, not a mechanism, and the guard does not enforce which lane calls it -- and it is
recorded here because a reader seeing Lane B traffic to a host whose record names A2 should
not have to guess. **I have not verified Chris's authorization of Lane B's spend**; this line
is Lane B's statement, attributed, not a finding of mine.

**What that costs the spend bound.** Lane B also discloses a defect in its own disclosure
gate: that approval binds three scopes -- `approves_attempts [1]`, `licenses.run` naming the
draw registered in `PREDICTIONS_localizer45_bf942e009e51c71e.json`, and `what_was_approved`
naming *"attempt 1, ceiling $0.72"* -- and the gate checks only the attempt number, the one
field that has not moved. The lock is twice superseded and the registered ceiling is now
$1.13. That gate is Lane B's to fix and it is reporting it to Chris with the run.

The part that is mine: Chris's ruling makes **"each lane's locked ceiling"** one of the two
things that bound spend in place of a path mechanism, and I wrote that into the anthropic
approval record as the reason the absence of a mechanism costs nothing. It still is the
reason -- but a ceiling is a registered parameter in another lane's records, it can move, and
`endpoint_guard.py` can see neither it nor the limit on the key. The record now says so in
the spend bullet rather than stating the bound flat. A bound named in one file and enforced
in another is worth only the second file.
