# Endpoint audit — every reference to 192.168.1.179 (E) and 192.168.1.188 (F)

Lane A, 2026-09-20. Prompted by Lane B finding shared-substrate scripts defaulting to endpoint E.
Authority: `C:\Users\cnogr\git\gpu-servers.md` — **E = 192.168.1.179:11434 and F = 192.168.1.188:11434
are CLOSED.** "No other project, agent, test, or ad hoc script may send requests to .179 or .188."

Scope: `goat-yard-archive` working tree, excluding `.git`, `node_modules`, `.venv`,
`__pycache__`, `baml_client` (generated). **19 hits.**

## Verdict first

| class | hits | action |
|---|---|---|
| A. Production / goatyardtest LiteLLM + cluster config — **carved out, leave alone** | 3 | none |
| B. **Script defaults and hardcodes — the defect** | 15 | remove default, require explicit, hard-refuse E/F, born-test |
| C. Inert (commented out) | 1 | delete the line |

**The in-flight ADR-0009 eval does not touch E or F.** Verified by tracing the backend's BAML
calls, not by assumption: `backend/` invokes exactly three BAML functions —
`b.OptimizeSearchQuery` and `b.RepairQuote` (both bound to `LocalRouter`, whose `base_url` is
`env.LITELLM_PROXY_URL`, set explicitly to endpoint D for this run) and `baml.GenerateGillAnswer`
(bound to `GillAnswerLM` → OpenRouter). The clients that hardcode `.188` — `Ollama`, `OllamaGPT` —
are bound only to `ValidateOCRMetadata`, `ValidateMetadataCore`, `ValidateMetadataVerses` and
`NormalizeGillMarkdown`, none of which the backend calls. The before-arm was therefore allowed to
finish rather than being discarded; the after-arm is held until class B is fixed.

---

## Class A — carved out (production / goatyardtest LiteLLM config)

| file:line | content |
|---|---|
| `charts/goat-yard-archive/values.yaml:160-161` | both E and F listed as LiteLLM proxy backends |
| `charts/weaviate-overrides/values-ollama-gpu.yaml:17` | `OLLAMA_API_ENDPOINT: "http://192.168.1.188:11434"` |

These are the deployment's own declaration of what the cluster's LiteLLM/Weaviate talk to. They
are the sanctioned path. **Not touched.**

One flag, not a change: `charts/weaviate-overrides/values-ollama-gpu.yaml` points Weaviate's
vectoriser straight at F rather than through the LiteLLM proxy, so it is a *direct* cluster→F
dependency rather than a proxied one. That is a question about the deployment's topology for
whoever owns it; it is not an ad hoc script and I have not altered it.

## Class B — the defect: 15 places that can reach a closed endpoint without anyone asking

### B1. `OLLAMA_HOST` defaulting to E — six shared-substrate scripts (Lane A's own directory)

| file:line | shape |
|---|---|
| `pipeline/reextract/build_truthset.py:42` | `ap.add_argument("--host", default=os.getenv("OLLAMA_HOST", "192.168.1.179"))` |
| `pipeline/reextract/extract_apparatus.py:180` | same |
| `pipeline/reextract/two_model_corpus.py:21` | same |
| `pipeline/reextract/nikud_audit_run.py:17` | `HOST = os.getenv("OLLAMA_HOST", "192.168.1.179")` |
| `pipeline/reextract/run_vol1.py:23` | same |
| `pipeline/reextract/vol7_run.py:19` | `host = os.getenv("OLLAMA_HOST", "192.168.1.179")` |

This is the worst shape in the list, and worth naming precisely: **the default is invisible at the
call site.** Anyone running `python run_vol1.py` with no arguments, on a clean shell, sends
traffic to a closed production endpoint and sees nothing to suggest otherwise. The failure is
silent, and it is the *convenient* path — which is why it survived.

### B2. Hardcoded F in BAML clients

| file:line | shape |
|---|---|
| `baml_src/main.baml:35` | `client Ollama`, `base_url "http://192.168.1.188:11434/v1"` |
| `baml_src/main.baml:51` | `client OllamaGPT`, same |
| `baml_src/main.baml:37` | commented alternative pointing at E |

**Lane B consumes `baml_src/`.** Changing these client definitions changes generated
`baml_client` for both lanes, so this one is coordinated, not unilateral.

### B3. Hardcoded endpoints in probes and tests

| file:line | shape |
|---|---|
| `evals/e6_entity_lookup_probe/e6b_post_fix_validation.py:24` | `OLLAMA_URL = "http://192.168.1.179:11434/api/embeddings"` |
| `evals/e6_entity_lookup_probe/e6_near_vector_probe.py:30` | same |
| `evals/e7_query_expansion_probe/e7_1_expansion_coverage.py:43` | same |
| `pipeline/scripts/normalize_markdown.py:151` | `api_base = "http://192.168.1.188:11434"` |
| `pipeline/scripts/normalize_markdown.py:1143` | same, as an `argparse` help string advertising it as the default |
| `test/test_litellm_proxy.py:9` | `api_base = "http://192.168.1.179:11434"` |

`normalize_markdown.py:1143` deserves its own mention: the help text *documents* a closed endpoint
as the default, so the CLI actively teaches the wrong thing.

## Class C — inert

| file:line | shape |
|---|---|
| `.env:41` | `#OLLAMA_URL=http://192.168.1.188:11434/api/embeddings` — commented out |

Harmless today; deleted so a future uncomment cannot resurrect it.

---

## The fix

A single guard rather than fifteen edits, because fifteen independent fixes decay independently
and the sixteenth script will not have one:

`pipeline/common/endpoint_guard.py` — `resolve_ollama_endpoint(explicit=None)`:

1. takes the endpoint from an explicit argument, else `OLLAMA_HOST`/`OLLAMA_BASE_URL`;
2. **no default** — absent endpoint raises, naming the env var and the allowed endpoints;
3. **hard-refuses** any host resolving to `192.168.1.179` or `192.168.1.188`, raising with the
   `gpu-servers.md` citation, regardless of how it was supplied — explicit argument included, so
   the refusal cannot be argued past on the command line.

Point 3 is the load-bearing one. Requiring an explicit endpoint only fixes the *accident*; the
hard refusal is what makes the closed endpoints unreachable from this repo whether or not someone
meant it. A guard that only fires on the default would still let `--host 192.168.1.179` through.

Born-tests cover: absent → raises; E → refuses; F → refuses; E/F passed explicitly → still
refuses; `http://192.168.1.179:11434/v1` in URL form → refuses (the check is on the resolved host,
not on string equality with a bare IP); D → passes.

---

## Addendum 2026-11-14 — Class D: references that exist in order to REFUSE

Lane A1 / session 2102d9d0.

This document's title claims **every** reference to `.179` and `.188`. Commit `ecffddc` added four
files under `pipeline/eval/` that name both addresses, so between `1b8a54a` and this commit the
claim was false. The rows below close that gap.

These are a different class from A, B and C. A class-B hit is a path that can *reach* a closed
endpoint without anyone asking. A class-D hit names the address **so that it can be refused**, and
removing it would delete the guard. Both are "a reference to .179"; only one is a defect. The
distinction has to be in the document, because a future sweep that greps for the address and
"fixes" every hit would disarm the refusal — and a disarmed refusal looks exactly like a clean file.

| file:line | shape | class |
|---|---|---|
| `pipeline/eval/systemone_client.py:89` | `FORBIDDEN_HOSTS = ("192.168.1.179", "192.168.1.188")` | D — the refusal table itself |
| `pipeline/eval/systemone_client.py:91` | `FORBIDDEN_HOSTS += ("192.168.1.52",)` | D — production corpus, D-002 |
| `pipeline/eval/systemone_client.py:274-277` | the refusal message, quoting `gpu-servers.md`'s reservation of E/F and `.52` | D — cites its authority |
| `pipeline/eval/systemone_client.py:795-797` | born-test cases: E, F and the prod corpus must each raise `EndpointRefused` | D — proves the guard live |
| `pipeline/eval/rubric_chat.py:875` | the same three hosts, asserted refused through the chat client | D — the other client, same axis |

**No class-B hit was added.** There is no default endpoint anywhere in these four files: every
client takes the endpoint as a required positional argument and `_check_endpoint` runs before any
network call. That is the Lane B finding this audit exists for, applied at construction time rather
than fixed afterwards.

### `.100` and `.198` — the retired-ID rows

Ruling 2026-11-14 item 1: **endpoint IDs are never reused.** The letter "B" has named three
machines — the 7900 XTX in a Thunderbolt enclosure on `ai1` (retired 2026-11-13), the Windows VM on
`landinator` at `.100` (retired 2026-11-14), and LXC 116 at `.198` (current, **B3**). A result stored
under the bare letter cannot say which machine produced it, and the pilot's own trace file held two
rows from the retired host that were field-identical to live rows but for their timestamp.

| file:line | shape | class |
|---|---|---|
| `pipeline/eval/systemone_client.py:98-105` | `RETIRED_HOSTS["192.168.1.100"]`, with the reason and the pointer to B3 | D — a retired host is refused, not merely unused |
| `pipeline/eval/systemone_client.py:119` | `ROUTE_CRASHERS["192.168.1.100:11434"]` — a crash verdict belongs to the machine it was measured on | D — keyed by hostport, never by label |
| `pipeline/eval/systemone_client.py:798-800` | born-tests: `.100` refused with no scheme, with its real port, and on **any** port | D — proves the refusal is host-scoped |
| `pipeline/eval/rubric_chat.py:1061` | the same `.100` refusal through the chat client | D — one rule, both axes |
| `pipeline/eval/systemone_client.py:180` | `ROUTE_CRASHERS["192.168.1.198:11434"]` — this host's own measured refusals | current endpoint |
| `pipeline/eval/systemone_client.py:212` | `ENDPOINT_IDS["192.168.1.198:11434"] = "B3"` | current endpoint, under its own id |
| `pipeline/eval/probe_order_chat.py:90`, `pipeline/eval/probe_four_models.py:119` | `ENDPOINT = "http://192.168.1.198:11434"`, explicit, no default | current endpoint |
| `pipeline/eval/systemone_client.py:4` | docstring: the 400-token truncation was measured on `.100` | historical, correctly attributed |

`.52` is the production corpus and appears **only** in the refusal table and its born test. The test
corpus (`192.168.1.54:80`, gRPC `192.168.1.53:50051`) is not referenced by this harness at all.

### What this addendum does NOT establish

- It audits the four files commit `ecffddc` added. It is **not** a re-sweep of the repository, so
  class-B hits added elsewhere since `1b8a54a` are not covered here.
- Class D is a claim about *intent*, read off the code. The born tests are what make it a fact: each
  listed refusal is exercised, and the suite asserts its own check count, so a refusal that stopped
  firing cannot pass as a silent skip.
- The `.198` rows describe the endpoint as configured today. `gpu-servers.md` is the authority for
  what that machine is; this file only records where its address appears.
