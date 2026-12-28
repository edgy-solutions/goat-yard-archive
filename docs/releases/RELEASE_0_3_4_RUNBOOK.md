# RELEASE 0.3.4 — the operator runbook

**Lane A1 / session 2102d9d0.** Written 2026-11-29 to Chris's ruling of the same day,
item 3.3:

> *"Write an operator runbook for 0.3.4 in the style of RELEASE_0.3.3.md: exact commands in
> order for gya-test, then the acceptance run, then prod, then the Cloudflare Wrangler step.
> Mark which commands print secrets (live_objects.yaml for drift_hash.py is one); Chris runs
> those and gives you only the resulting hash."*

**Every command in this file is run by Chris.** No agent runs any of them — not the helm
upgrades, not the acceptance gate, not `kubectl`. Deploys stay with Chris, **gya-test
included** (item 3.3). This file is a script for a person, and the places where a result
must come back to Lane A1 are marked **↩ report back**.

`RELEASE_0.3.4.md` remains the release *record* — what is shipped, what was predicted, what
each acceptance item establishes. This file is the *sequence*. Where they disagree about a
command, this file is newer.

---

## The secret-handling rule, before anything else

Standing law, signed 2026-10-18:

> *"Commands that print secret values (`helm get values`, `helm get manifest`,
> `kubectl get secret -o yaml`, env dumps) are operator-only; agents ask Chris for redacted
> output."*

Every command below carries one of three marks. The mark is about **what reaches the
terminal**, not about who is trusted.

| mark | meaning |
|---|---|
| 🔒 **PRINTS SECRETS** | Secret values appear in the output or in a file it writes. Chris runs it, reads it, and passes on **only** the derived value named in the step. Never paste the output anywhere. |
| 🔑 **HANDLES SECRETS** | Reads a secrets file but does not print values. Safe to show the output. |
| ○ **CLEAN** | No secret material. Output can be pasted verbatim. |

There is exactly one 🔒 step in this runbook — **B2**, the drift gate — and it contains
**two** secret-writing commands, not one: the `helm template` that renders `secrets-prod.yaml`
into `rendered.yaml`, and the `kubectl get secret … -o yaml` that writes `live_objects.yaml`.
The ruling named the second; the first puts the same class of material on disk and is marked
the same way. `drift_hash.py`, which *reads* both, is ○ — that is the whole point of it.

Chris reports **the hash and the `SAME`/`DIFFERENT` lines**, nothing else. Not the files, not
an excerpt of them, not a count of their keys.

---

## What 0.3.4 ships

| defect | what it was |
|---|---|
| D-004 / D-005 | `/health/stages` conflated a cold process, a suppression and a fault |
| D-006 | raw provider error text reached the answer |
| D-007 | a config- or secret-only change did not roll the pods that read it |
| **D-008** | **the viewer opened on the page *before* the cited one** |
| D-009 | the citation showed the scan **file** page, not the **printed** page |
| **D-010** | **a verse range (`num 6:4-5`) fell through to semantic retrieval and came back as a refusal about other books** |

**D-008 and D-010 are different defects.** D-008 is the viewer; D-010 is the verse range.
D-010 was *reported* as "D-008" on 29 Nov, and the number was already taken by the viewer
defect shipping in this same release — including a row in this release's own acceptance
table. It was renumbered in `1a3ba08`; the alias is recorded in
`docs/defects/D-010-verse-range-falls-through-to-semantic-retrieval.md`. If a pod log shows
`[D-008]` on a *refusal*, the image predates `1a3ba08` and is the wrong image.

---

# Part A — gya-test

## A0 ○ branch currency, re-run immediately before the upgrade

```sh
git -C ~/git/goatyard-rel034 fetch origin
git -C ~/git/goatyard-rel034 log --oneline release-0.3.4..origin/main
git -C ~/git/goatyard-rel034 log --oneline release-0.3.4..release-0.3.3
```

**Both must print nothing.** A hand check is not a gate — the CI check that fails a
`release-*` branch behind `main` is scope item 2 and is **not built**, so this has to be
re-run now rather than trusted from 27 Nov. `main` moving between then and now is exactly
the 0.3.3 failure mode.

## A1 ○ confirm the chart and the gate agree about the digest

```sh
cd ~/git/goatyard-rel034
grep -n 'digest:' charts/goat-yard-archive/values-test.yaml
python -B -c "import importlib.util as u; \
s=u.spec_from_file_location('a','evals/accept_0_3_3.py'); m=u.module_from_spec(s); \
s.loader.exec_module(m); print(m.TEST_API_DIGEST); print(m.TEST_UI_DIGEST)"
python -B evals/test_accept_0_3_3.py | tail -3
```

All four lines must show these two digests, from CI run **46305854660**:

```
api  sha256:8e0a8132910e84fb7386208f5099c656444944ba021e0520da36b2b59bae6148
ui   sha256:ab6f1292ba6c8ddd49b3810d4c4a34eb71d8816cc20a7330a4f7e233d77144bc
```

and the born-test must print **66/66 checks passed, exit 0**.

**Why the second command is not a `grep`.** The gate stores each digest as two adjacent
string literals, so a `grep` on `TEST_API_DIGEST` prints only the first 32 hex characters
and there is nothing to compare against the chart's full 71-character value. Comparing a
prefix by eye and calling it agreement is the failure this step exists to prevent, so the
command reassembles the constants and prints what the gate will actually use.

The born-test holds the two files together in **both** directions, so a half-done pin fails
here rather than in the cluster. If it reports a count other than 66, **stop** — a check
stopped running, and that reads as silence, not as a pass.

## A2 🔑 the gya-test upgrade

Two releases, both in namespace `gya-test`. These are the forms
`pipeline/scripts/deploy_helm.sh` uses, written out because the script also deploys Weaviate
and Postgres and this release changes neither.

```sh
export KUBECONFIG=~/.kube/config
cd ~/git/goatyard-rel034/charts/goat-yard-archive

# attribute the deploy to a tree before changing the cluster
git -C ~/git/goatyard-rel034 rev-parse release-0.3.4:charts/goat-yard-archive

helm upgrade --install gya-backend-test . \
  -f values-backend.yaml \
  --namespace gya-test \
  --wait --timeout 10m

helm upgrade --install gya-frontend-test . \
  -f values-frontend.yaml \
  -f values-test.yaml \
  --namespace gya-test \
  --wait --timeout 10m
```

**Order matters and `values-test.yaml` must come after `values-frontend.yaml`.** The later
`-f` wins; reversing them deploys the prod digests into `gya-test` and the run that follows
would accept the wrong image while reporting PASSes.

**The secrets overlay.** `deploy_helm.sh` adds `-f $CHART_DIR/secrets.yaml` and
`-f $CHART_DIR/secrets-test.yaml` **conditionally, only if present**. Neither is in this
repository — nor is `secrets-prod.yaml`; they are Chris's files and live wherever Chris keeps
them (`~/.gya/secrets-prod.yaml` in the 0.3.3 record). So the line above is written without
them. 🔑 **If gya-test needs an overlay, add `-f <path>/secrets-test.yaml` at the end, after
`values-test.yaml`** — and note that this deploys from the repo chart directory, so a secrets
file placed *inside* `charts/goat-yard-archive/` would be an untracked secret inside the
public repo. The pre-commit hook refuses `secrets*.yaml`, and `.dockerignore` excludes it
from any image, but the safe location is outside the repo with an explicit path.

Unlike prod, gya-test deploys from the **worktree** chart directory, which is what
`deploy_helm.sh` does. That is why the `rev-parse` is printed first: it is the only thing
that ties this rollout to a tree. If the worktree has uncommitted changes under `charts/`,
the sha does **not** describe what is being deployed — **↩ report back** if `git status`
shows any.

**Never `--reuse-values`.** It renders from the *stored* values of the previous revision and
is the form that reverts a rotation. Standing rule from 0.3.2.

**Expect both pods to restart.** D-007 put `checksum/config` **and** `checksum/secret` on
both pod templates. Checksums changed and the pods *not* restarting is a D-007 failure, not
a quiet success — **↩ report back**.

## A3 ○ the acceptance run

**Run this immediately after A2, before anything else talks to the api.**

```sh
cd ~/git/goatyard-rel034
python -B evals/accept_0_3_3.py --env test
```

`--env test` is required and has **no default**. The reason is measured:
`values-frontend.yaml:13-14` sets `nameOverride`/`fullnameOverride: "gya-frontend"`, so the
chart renders **identically named objects** in both namespaces —

```
prod : deployment/gya-frontend-api   app.kubernetes.io/instance=gya-frontend
test : deployment/gya-frontend-api   app.kubernetes.io/instance=gya-frontend-test
```

— and only the instance label tells them apart. A forgotten flag would spend
**production's** request budget and print a sheet of PASSes about the wrong cluster.

The run prints its resolved frame first. **Read that line before reading any result:**

```
ACCEPTANCE RUN -- env=test namespace=gya-test instance=gya-frontend-test
```

### Why this must be the first thing to query the api

The limiter is `slowapi` with **no storage backend configured**, so the counter is
**in-process**, keyed on the caller's IP, at `RATE_LIMIT` = **10/day**. The api runs
**one** replica. Two consequences:

> **With two api copies** (gya PR #15): each copy counts on its own. The chart gives
> each copy `api.dailyLimits` / `api.replicaCount`; gya-test sets the anonymous total
> to 20, so each test copy allows **10**, as below. "Restart the api pod" then means
> restart **both** api pods.

- The upgrade in A2 restarted the pod, so the counter is **fresh**. Starting here gives the
  gate the whole budget.
- The gate spends **8 of 10** (item 4 one, item 5 five, item 5b two; `/health/stages` is not
  a search). **A second full run on the same pod the same day will 429 part-way through
  item 5.** If one is needed, restart the api pod first — that resets the counter, because
  the count lives only in that process.

A 429 is **NOT OBSERVABLE** — a run-level abort. It is never spliced into a pass.

### Reading the result

Exit codes, which are the verdict and not a summary of it:

| exit | meaning |
|---|---|
| **0** | every item passed |
| **1** | at least one **FAIL** |
| **2** | no FAIL, but something was **NOT OBSERVABLE** — say which side was silent |
| **3** | **REFUSED** — the run did not happen. The digests are not pinned, or the frame is unknown. Not a failure of the release |

**↩ report back: the whole stdout of this run.** It prints no secret values. Lane A1 scores
it against the predictions in
`docs/audits/GATE_RUN_0_3_4_BUILD_PREDICTIONS_laneA1_20261128.md`.

### The items, and which defect each one is about

| # | item | observes |
|---|---|---|
| 1-2 | api and ui `imageID` | the digest **actually serving**, read from the pod, never from the chart |
| 3 | D-007 | the process started with the config value, read from the container's own environment |
| 4 | D-004 / D-005 | `/health/stages`; a cold process must not read as a fault, and suppression must not read as a fault. Requests a debug capture and **asserts the 403** |
| 5 | D-006 | a provoked provider failure returns no raw error string in the answer |
| **5b** | **D-010** | `num 6:4-5` returns Gill on **both** verses, **in order**, each with its own citation; and `num 6` **refuses by name** (`unsupported_query: "chapter"`) rather than silently |
| 6 | D-009 | the **printed** page reaches the citation |

**Item 5b has never run against a live cluster.** It has run against fixtures, including the
defect exactly as measured on 29 Nov. **This is its first real run**, and it is the only
evidence that the deployed backend contains D-010's fix — because a digest identifies an
*artefact*, not a *source tree* (see *Rollback*, below). Treat a 5b failure as the most
informative result this runbook can produce.

**D-008 — the viewer opening on the cited page — is not in this gate.** It is a UI
behaviour, checked by hand in A4.

## A4 ○ the two checks a gate cannot make

The gate reads the api. These two need eyes on the page.

1. **D-008.** Open any citation from the evidence panel. The viewer must open on **the cited
   page**, not the one before it, and the badge must say what it counts.
2. **D-009.** Gill vol. 1 p. 106 must read as **18** in the evidence panel, the viewer badge,
   the gallery label *and* the `alt` text. `printed_page = file_page − 88`, and the printed
   number is the citable one — a reader who opens vol. 1 at p. 106 does not find
   Genesis 2:15.

**↩ report back: pass or fail on each, in a sentence.**

## A5 — stop here

**Nothing else is needed from Lane A1 on this release until A3 and A4 have been reported**
(ruling item 3.4). Part B does not begin on a clean gya-test run alone; it begins when Chris
decides it does.

---

# Part B — production

Do not start Part B until Part A has passed and Chris has decided to proceed.

## B0 ○ branch currency, again

Re-run **A0**. Not a formality: Part A may have taken an hour, and `main` can move.

## B1 ○ what prod is about to receive

```sh
grep -n 'digest:' charts/goat-yard-archive/values-frontend.yaml
```

**0.3.4 does not repin prod in the same commit as gya-test.** If these are still the 0.3.3
digests, the prod pin commit has not been made yet, and **Part B cannot run**. Ask Lane A1
for it rather than editing the file at the keyboard — the gate's `API_DIGEST`/`UI_DIGEST`
are asserted against this file, and an edit here without the matching gate constant fails
the born-test at A1.

## B1.5 🔑 build the chart copy, from the committed tip

Prod deploys from a **pinned copy** of the committed chart, not from the worktree. Form
taken verbatim from `RELEASE_0.3.3.md` § 0, with the sha updated for this release.

```sh
rm -rf  ~/.gya/chart-0.3.4
mkdir -p ~/.gya/chart-0.3.4
git -C ~/git/goatyard-rel034 rev-parse release-0.3.4:charts/goat-yard-archive
# must print ad82631cb44c00deb18c44af15cae18eccbf4f10
git -C ~/git/goatyard-rel034 archive release-0.3.4:charts/goat-yard-archive \
  | tar -x -C ~/.gya/chart-0.3.4
helm dependency update ~/.gya/chart-0.3.4
```

**The sha named is the chart SUBTREE, not a commit.** Naming a commit would make this file
stale the moment it was written — this runbook is itself a commit. The subtree sha is stable
under every later commit that does not touch `charts/`. **If `rev-parse` prints anything
else, the chart changed after this runbook was written and the runbook is no longer
describing the deploy.**

**And one such change is already expected.** This sha was taken at the gya-test pin
commit (`3bb6313`), which deliberately did **not** touch `values-frontend.yaml`. The prod
pin commit B1 asks for *will* touch it, and `charts/` is therefore *exactly* the tree the
subtree sha covers — so `rev-parse` will print something else the moment prod is pinned,
and that is the pin landing, not drift. **Part B is not runnable until this line has been
updated by the same commit that pins prod**, and the check above is what forces that
rather than leaving the two to disagree quietly.

`git archive` rather than `cp -r`, deliberately: the copy is then **exactly the committed
chart tree** with no local file in it. The worktree's `Chart.lock` is untracked — the
committed chart has none — so a `cp -r` would mix committed templates with local artefacts
and the copy would not be attributable to a sha.

`dependency update`, not `build`: with no committed `Chart.lock` there is nothing to build
from. It resolves `minio 5.3.0`, an **exact** version in `Chart.yaml` rather than a range.
0.3.3 recorded the lock digest
`sha256:198ab6469d49282c0bc624fcda64b7935795545d7d246f2f6c78ee92ce66375d`; **if the new
`Chart.lock` shows a different digest, stop** — the upstream tgz moved under a fixed version
number, which is a change to what you are deploying that nothing in this repo asked for.

Then confirm the copy is the commit it claims to be:

```sh
git -C ~/git/goatyard-rel034 show \
  release-0.3.4:charts/goat-yard-archive/values-frontend.yaml \
  | diff - ~/.gya/chart-0.3.4/values-frontend.yaml
```

Empty output is the pass. The pipe into plain `diff` is deliberate: **`git diff --no-index`
with a `<( … )` argument does not run in Git Bash on Windows** (Chris, measured 2026-11-15).
This check exists because `~/.gya/chart-0.3.2/values-frontend.yaml` was once edited in place
after the copy was made. **Nothing in `~/.gya/chart-0.3.4` gets edited by hand.**

## B2 🔒 the drift gate — **PRINTS SECRETS**

**Run the drift gate before every prod `helm upgrade` of this release.** Authoritative
definition: `RELEASE_0.3.2.md` § *The pre-upgrade rule from here on*. Rendered against
**LIVE** — never against `helm get manifest`, whose two sides both derive from helm's
*stored* values and which is therefore structurally blind to out-of-band cluster change,
exactly what the 2026-10-18 rotation was.

```sh
cd ~/.gya

# 🔒 PRINTS SECRETS -- writes rendered secret values to rendered.yaml
helm template gya-frontend ~/.gya/chart-0.3.4 -n gya-frontend \
  -f ~/.gya/chart-0.3.4/values-frontend.yaml \
  -f ~/.gya/secrets-prod.yaml \
  > rendered.yaml

# 🔒 PRINTS SECRETS -- writes live secret values to live_objects.yaml
kubectl --context edge -n gya-frontend get \
  secret/gya-frontend-secrets \
  secret/gya-frontend-minio \
  configmap/gya-frontend-config \
  deploy/gya-frontend-api \
  deploy/gya-frontend-cloudflared \
  deploy/gya-frontend-minio \
  deploy/gya-frontend-ui \
  -o yaml > live_objects.yaml

# ○ CLEAN -- value-free by construction, see below. Its OUTPUT is reportable.
/c/Users/cnogr/AppData/Local/Programs/Python/Python311/python.exe \
  ~/.gya/drift_hash.py rendered.yaml live_objects.yaml
```

Then remove both captures; neither should outlive the check.

**`--context edge` is not optional and is not the default.** Without the right context
selected the `get` either fails or, worse, answers from another cluster and the gate compares
prod's render against something else entirely (Chris, 2026-11-15).

**`deploy/gya-frontend-ui` is in the capture on purpose.** `drift_hash.py`'s `EXPECTED` list
names five objects and the ui deployment is not one of them, so the gate compares it only if
the capture contains it. Capturing more than `EXPECTED` is safe — the completeness check only
asserts the `EXPECTED` five are present on both sides. Without that line, an image change on
the ui deployment is invisible to the gate: the probe would miss and report no drift on a key
it never looked at.

`drift_hash.py` itself is **value-free by construction**: every value is hashed under a
random per-run salt that is never printed, so only object names, key names, value **lengths**
and `SAME`/`DIFFERENT` leave the script. That is what makes its *output* reportable while its
*two inputs* are not. `drift_hash.py` and `secrets-prod.yaml` are Chris's files, kept outside
this repository; no agent reads either.

**Read the result by the printed direction of each difference, not by the exit code.** The
intended-change set is hardcoded, so a deliberate change reports as an unintended revert.

**Any `DIFFERENT` outside the intended set stops the upgrade.**

**↩ report back: the hash and the SAME/DIFFERENT lines only.** Not the file. Not an excerpt
of the file.

## B3 🔑 the prod upgrade

```sh
export KUBECONFIG=~/.kube/config

helm upgrade gya-frontend ~/.gya/chart-0.3.4 -n gya-frontend \
  -f ~/.gya/chart-0.3.4/values-frontend.yaml \
  -f ~/.gya/secrets-prod.yaml \
  --wait --timeout 10m
```

Deployed from the **pinned copy built in B1.5**, not from the worktree, and with the same two
`-f` files the drift gate rendered in B2 — so the thing that was gated is the thing that
ships. 🔑 handles `secrets-prod.yaml` but prints no values.

**Never `--reuse-values`.** It renders from the *stored* values of the previous revision and
is the form that reverts a rotation. The overlay is passed explicitly for exactly that
reason. Standing rule from 0.3.2, not a 0.3.4 preference.

**Expect both pods to restart**, per D-007. Checksums changed and pods not restarting is a
D-007 failure — **↩ report back**.

## B4 ○ prod acceptance

```sh
cd ~/git/goatyard-rel034
python -B evals/accept_0_3_3.py --env prod
```

Header must read:

```
ACCEPTANCE RUN -- env=prod namespace=gya-frontend instance=gya-frontend
```

Same budget arithmetic as A3 — 8 of 10, on a counter the B3 restart has just reset. Same
exit codes. Then repeat **A4** against the public site.

**↩ report back: the whole stdout.**

---

# Part C — the public UI, a separate deploy outside the cluster

**This part exists because 0.3.3 was accepted without it, and 0.3.1 and 0.3.2 before it.**
The chart's ui digest rolling **does not change the page the public reaches**, because that
page is not served by the cluster. It is a Cloudflare Worker.

## C1 ○ build the bundle the Worker will serve

```sh
cd ~/git/goatyard-rel034/frontend
npm ci
npm run build
```

## C2 🔑 deploy from the repo root, where `wrangler.jsonc` lives

```sh
cd ~/git/goatyard-rel034        # NOT frontend/ -- wrangler.jsonc is at the root
npx wrangler deploy
```

Worker name: **`goat-yard-archive`**. The Cloudflare credentials are the operator's, held
outside this repository; `wrangler` is **not version-pinned**, so note the version it reports
— **↩ report back** — because an unpinned deploy tool is an unrecorded input.

## C3 ○ the acceptance item: read the public page's build identifier

```sh
# what the public is actually being served
curl -s https://<the public host>/ | grep -oE '/assets/index-[A-Za-z0-9_-]+\.js'

# what this release tree builds
ls frontend/dist/assets/index-*.js
```

**The two must name the same hash.** This is the only item that distinguishes "the Worker was
deployed" from "the Worker still serves the previous bundle", and it is the item the three
previous releases skipped.

**↩ report back: both strings.**

---

## Rollback

**Pin the old digest. Never rebuild.**

This is not a stylistic preference, it is measured. `release-0.3.4` was built **three
times** from a frontend tree in which **not one byte changed**, and produced three
different frontend images: `c76e3e7e` → `9e41f4bb` → `ab6f1292`. The per-platform **image**
manifests moved each time, not just the index wrapping them, so it is layer content.
Two floating inputs in the build definition explain it — `frontend/Dockerfile:2` is
`FROM registry.access.redhat.com/ubi9/nodejs-22`, a tag Red Hat rebuilds, and the base
image's native s2i assemble resolves the npm tree over the network. The api shares the
first (`python:3.12-slim`), though `uv.lock` pins its Python tree. Full measurement:
`docs/audits/GATE_RUN_0_3_4_BUILD_PREDICTIONS_laneA1_20261128.md` §§ 11, 20.

> ### This is EXPECTED. Do not investigate it.
>
> **Ruled closed by Chris, 2026-11-29.** A frontend digest that differs from the one you
> last saw, over a tree that did not change, is **normal here and is not evidence of
> anything** — not of drift, not of a bad build, not of someone editing the tree. No
> further work is to be done on reproducibility, and nothing in this release pins the base
> images.
>
> **What to compare instead, when you want to know whether a build carries a change:**
>
> 1. **The backend digest.** All of 0.3.4's behaviour lives in `backend/`. It floats too
>    (one base image), so a *changed* backend digest proves nothing either — but it is the
>    digest the chart pins and the one worth reading.
> 2. **The acceptance run — the only thing that actually answers it.** Item 5b asks the
>    running pod for `num 6:4-5` and checks it serves `NUMBERS 6:4` then `NUMBERS 6:5` in
>    order. That is behaviour, not provenance, and no digest comparison can substitute for
>    it.
>
> *Note, 2026-11-29: an earlier draft of this paragraph said "all four per-platform
> manifests moved". That was wrong — the workflow builds two platforms, so each image has
> two image manifests plus two attestations, and the four digests I had listed were two
> frontend plus two backend. The conclusion is unchanged: the frontend's own two moved.*

**So a digest identifies an artefact, not a source tree, and rebuilding 0.3.3 would not
reproduce 0.3.3.** To roll back:

```sh
helm rollback gya-frontend <previous-revision> -n gya-frontend --wait --timeout 10m
helm history gya-frontend -n gya-frontend          # confirm which revision is live
```

If a values edit is used instead of `helm rollback`, write the **0.3.3 digests** in
explicitly — `sha256:2fce1e34…` (api) and `sha256:f386254e…` (ui) — and do not substitute a
tag. `:latest` and `:release-0.3.4` have both been repointed by every build and are not
stable identifiers.

---

## What this runbook does NOT solve

- **It does not make the gate a CI gate.** `accept_0_3_3.py` is invoked by nothing — a grep
  for callers finds only prose in docs and comments. It runs when a person runs it. Part A
  passing is a fact about one run, not a property of the branch.
- **It does not verify the image contains the fix.** Nothing in a digest ties the running
  image to a commit, for the reason under *Rollback*. Item 5b is the only evidence, and it is
  behavioural.
- **The 🔒 mark covers the commands written here.** It is not a complete catalogue of
  secret-printing commands — `helm get manifest`, `kubectl get secret -o yaml` and env dumps
  are the standing examples and none of them appears in this runbook.
- **`wrangler` is unpinned**, so Part C's tooling is an unrecorded input. Noting the version
  is a mitigation, not a fix.
- **Part C's public host is written as `<the public host>`** because this file is in a public
  repository and the runbook does not need to name it to be followed.
- **It does not cover the Weaviate or Postgres releases.** `deploy_helm.sh` deploys both to
  `gya-test`; 0.3.4 changes neither, and A2 deliberately omits them.
- **D-010's refused kinds are still refusals.** A cross-chapter range (`num 6:27-7:3`) and a
  whole chapter (`num 6`) return no commentary. They now refuse **by name**, which is a
  different thing from being supported, and `range_verses_without_commentary` is populated in
  the api but read by **no frontend yet** — so a range with a gap in the corpus is honest in
  the API and invisible in the UI.
- **Part A passing does not authorise Part B.** Only Chris does.
