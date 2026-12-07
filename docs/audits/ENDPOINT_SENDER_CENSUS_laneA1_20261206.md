# Sender census, `pipeline/reextract/` — Lane A1 / session 2102d9d0

Date: 2026-12-06. Head at measurement: `6c72cba`, tree clean (`git status --porcelain` empty).
Guard at measurement: `pipeline/common/endpoint_guard.py`, blob `728e70513bcee532e505121b5e283ec7352e4f58`,
sha256 `8316a81808c3b0f86d03ccdaeca355c083e771d41e3f40d69281abd9169724d1`, its own 33 checks green.
Not one byte of the guard was touched by the commit this report accompanies.

## Why this file exists

`docs/audits/ENDPOINT_AUDIT_laneA_20260920.md` classified the scripts that **hold an address**.
Removing the last six of those defaults left that population empty, and an empty population is
also what a scan over nothing returns. So the question had to be re-asked in a form that still
has an answer: not "who holds an address" but **"who can put bytes on a network to a model"**.

That re-asking is where the new material is. It is not a tidier version of the old census; it
found five senders the old frame could not see, because none of them holds an address.

## Method

`ast` over every `.py` in `pipeline/reextract/` (68 files), collecting top-level imports and
intersecting with `{httpx, requests, urllib, urllib3, aiohttp, socket, openai, ollama,
baml_client}`. Imports, not call expressions: a file that imports a client library can send,
whether or not today's code path does.

This set is deliberately **not** the same as the `forbidden` set inside
`t_no_network_call_and_no_model_call_in_this_file`, which also forbids `subprocess`. That check
asks "does this suite shell out"; this census asks "can this script reach a model". A pipeline
script calling `subprocess` for `git rev-parse` is not a sender. Two questions, two populations.

## Result: 11 senders in three classes

| Class | n | Property that keeps it honest |
|---|---|---|
| Entry points (`THIRTEEN`) | 13 | obtains an address, and must do it through `require_bare_host` |
| Send layers (`SEND_LAYERS`) | 4 | takes `host` as a **parameter**; must hold no address and read no env |
| Hosted, unrouted (`HOSTED_UNROUTED`) | 1 | posts to a hosted provider without the guard's hosted route |

18 declared names; **11** of them import a client library directly, measured not estimated:
6 of the 13 entry points (`build3_run`, `extract_apparatus`, `model_bakeoff`, `overnight_run`,
`per_note_run`, `router_run`), the 4 send layers, and the 1 hosted case. The other 7 entry
points reach a send layer through a neighbour — e.g. `two_model_flag` imports `transcribe` from
`extract_apparatus`, so its traffic leaves through that file's one `httpx.post`. Nothing in the
directory imports a client library and falls outside the three classes.

### Send layers — `column_probe.py`, `hebrew_recrop.py`, `per_note_extract.py`, `script_probe.py`

Each builds `http://{host}:11434/api/generate` from a **function parameter**. They are where the
POST happens, but they do not decide where it goes; their callers are in `THIRTEEN` and have
already been through the guard. The property asserted on them is therefore negative — no address
literal, no `OLLAMA_HOST` read, no endpoint `getenv` default, no default value for the `host`
parameter — because there is nothing for them to do correctly, only something they must not
start doing. The moment one grows `os.getenv("OLLAMA_HOST", ...)` it has become an entry point
without the refusals, and `t_a_send_layer_obtains_no_address_of_its_own` goes red.

### Hosted, unrouted — `escalation_tier.py`

**This is the finding.** `escalation_tier.py:55` and `:86` POST to
`https://openrouter.ai/api/v1/chat/completions` directly. `openrouter.ai` is a sanctioned hosted
endpoint under Chris's ruling of 2026-11-30, but sanctioned **through the guard's hosted route**:
refused by default, allowed only when the caller names an approval record and a key-file path
outside every repo, with the key read at call time and never logged. This file is not on that
path.

It is pinned in the born-test and **not fixed**. Rerouting a hosted call means naming an approval
record, and that is a deliberate change under the 2026-11-30 ruling — not a line in a commit
about removing `.179` defaults. Recorded here in prose and in executable form so that a reader of
either census is not told the directory is clean when it is not.

**Open for Chris:** which approval record should `escalation_tier.py` name, and is rerouting it
Lane A1's to do?

## What the old frame would have reported

"No script in `pipeline/reextract/` holds an address." True, and it was true the moment the six
defaults came out. It would have said nothing about five files that can send, or about one that
reaches a hosted provider outside the sanctioned route. The scan was not wrong; its population
was.

## What this census does NOT establish

- **It is an import-graph fact, not a call-graph fact.** A file that imports `httpx` may have no
  live send path today. The census over-includes, which is the safe direction for a population
  pin, and it is not evidence that any particular send happens.
- **It does not cover other directories.** `pipeline/reextract/` only. `pipeline/scripts/` and the
  Dagster assets were not scanned here.
- **It does not check what the send layers' callers pass them.** It checks that the layers cannot
  obtain an address themselves. That a caller passes a *guard-approved* address is established
  separately, by the entry-point checks calling `main()` on all six former-E scripts.
- **It says nothing about `.52`.** The production corpus was not addressed, scanned for, or
  reached by any command in this work.
- **Port 11434 only.** Every send layer here builds `:11434`, so endpoint **D** (`:11435`) is not
  reachable from this directory at all. `endpoint_label` returns `C` for `192.168.1.213` for
  exactly that reason, and the suite asserts `ENDPOINTS_BY_ID["D"]` ends `:11435` so that fact
  stays visible rather than looking like an oversight.
