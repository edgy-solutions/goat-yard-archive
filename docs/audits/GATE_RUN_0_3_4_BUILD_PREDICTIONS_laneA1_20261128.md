Lane A1 / session 2102d9d0

# Post-lock section — the 0.3.4 CI build, predicted before it is dispatched

**Date 2026-11-28.** This is a post-lock section in the sense
`GATE_RUN_LOCK_0_3_4_laneA1_20261127.md` requires: it is dated, headed as such, and
written **before the build is dispatched**, so it does not get to look like part of the
original lock's predictions.

**Ruling it serves** (Chris, 2026-11-28, item 3), verbatim:

> *"0.3.4: build through CI and run the gate against gya-test up to the first step that
> needs Chris. No prod, no helm against edge, no secret-printing command."*

This **supersedes** the 2026-11-26 ruling item 5's *"No tag, build or deploy"* on the
build clause only. It does not authorize a tag and it does not authorize a deploy.

---

## 0. What changed about the lock's blocking precondition

The lock's §0 recorded that *"the build workflow triggers only on push to `main` and on
tags — never on a release branch — so nothing has been built from this tree."* That is
measured and still true of the **push** triggers. It was **incomplete**: the workflow also
carries `workflow_dispatch`, so a build from `release-0.3.4` is reachable **without a tag
and without touching `main`**. That is the route taken here.

`release-0.3.4` is now on `origin` at **`32859d34620e73f31fc991b63087348f0f9dfd64`**.
Pushing it triggers nothing by itself — `release-*` matches no push trigger — so the build
below is an explicit dispatch and nothing happened implicitly.

## 1. A side effect, named before it occurs

`build-containers.yml` pushes **two** tags per image:

```
ghcr.io/edgy-solutions/goat-yard-archive/backend:latest
ghcr.io/edgy-solutions/goat-yard-archive/backend:${{ github.ref_name }}
```

So this build **overwrites `:latest` in GHCR**. Measured, not assumed, before dispatching:

| target | how it selects an image | moved by this build? |
|---|---|---|
| production (`values-frontend.yaml`) | **digest-pinned** — `sha256:2fce1e34…`, `sha256:f386254e…`, with the comment *"`:latest` is never a deploy target (ruling 2026-10-18)"* | **No** |
| `gya-test` (`values-test.yaml`) | **`tag: "latest"`** at lines 35 and 46 | **Yes** |

So `:latest` is not an accident to be suppressed — **it is the mechanism by which 0.3.4's
code reaches `gya-test`**, which is the environment item 3 names. I had drafted a change
making `:latest` conditional on the default branch and did not make it: it would have cut
the path the ruling asks me to use. Production is untouched because it resolves by digest.

**What this costs:** `:latest` will no longer denote 0.3.3's artefacts for anything else
that pulls it. Nothing in the charts other than `values-test.yaml` and the un-deployed
`values.yaml` defaults refers to it.

## 2. A hazard this creates for the gate run itself

`gya-test` selects by **tag, not digest**. After `:latest` moves, *which code is in the
pod* is decided by when that pod last pulled, not by the chart. The chart is the
**request**; the pod's running digest is the **realized parameter**, and only the second
one is evidence.

This is why the lock's §0 insists the digest slots be filled **from the running pod**:

> *"An agent filling those from the chart instead of from the pod has recorded the request,
> not the realized parameter. They come from the running pod or they stay blank."*

That stands, and is reinforced: a clean drift gate after this build proves nothing about
0.3.4 unless the **pod's** digest is read and differs from `2fce1e34` / `f386254e`.

## 3. Predictions, registered before the dispatch

- **P-b1** — the dispatch is accepted on ref `release-0.3.4` and a run appears. *Weak; it
  is an API call.*
- **P-b2** — the run **succeeds**, building both images for `linux/amd64,linux/arm64`.
  *Held with low confidence: 0.3.4 added a `.dockerignore` for the api image (`f43be0b`),
  which changes the build context, and no build has ever run against this tree. A failure
  here is a finding about 0.3.4, not an accident.*
- **P-b3** — four tags are published: `backend:latest`, `backend:release-0.3.4`,
  `frontend:latest`, `frontend:release-0.3.4`.
- **P-b4** — the resulting api digest is **not** `sha256:2fce1e34…` and the ui digest is
  **not** `sha256:f386254e…`. If either matches, then either the build did not use this
  tree or the tree's source changes do not reach the image, and both are findings.
- **P-b5** — the digest I can read from GHCR is the **manifest list** digest, which is not
  the same value as a single-platform image digest. Whatever a pod later reports may
  therefore differ in form from what the registry reports here, and I will say which I am
  quoting rather than treating them as one number.

## 4. Where I expect to stop

Item 3 says *"up to the first step that needs Chris."* I expect that to be the
`gya-test` deploy itself:

- `helm upgrade` against `gya-test` needs the cluster, and the standing ruling makes
  **`helm get values` / `helm get manifest` / `kubectl get secret -o yaml` operator-only**.
  I will not run them.
- Reading the **pod's** realized digest needs cluster access. If I cannot reach the
  cluster without a secret-printing command, the digest slots **stay blank** and I report
  that rather than filling them from the chart.
- No command here addresses `192.168.1.52`, which is hard-refused.

---

# 5. Results, and a correction that reverses §1 and §2

**Dated 2026-11-28, written after the build completed.** Everything above this line was
registered before the dispatch and is left exactly as written, including the part of it
that turned out to be wrong. The wrong text is not edited out; it is corrected here.

## 5.1 The build

| | |
|---|---|
| run | `46226059982`, `workflow_dispatch` on `release-0.3.4` |
| head | `a963915a3d2911e6b982509ce274c74cd12b13c8` |
| conclusion | **success**, 04:43:42Z -> 04:50:14Z (2026-11-29 UTC) |

- **P-b1 holds.** The dispatch was accepted on a ref that matches no push trigger.
- **P-b2 holds.** Both images built for `linux/amd64` and `linux/arm64`. The
  `.dockerignore` added by `f43be0b` did not break the api build context. This was the
  prediction I held with low confidence; it survived.
- **P-b3 holds.** Exactly four tags were pushed: `backend:latest`,
  `backend:release-0.3.4`, `frontend:latest`, `frontend:release-0.3.4`.
- **P-b4 holds.** backend manifest list
  **`sha256:13ca9975433187844ab287f5e02bf95d1a1b530bf9cfdcfec25853a48008c2b8`**;
  frontend manifest list
  **`sha256:c76e3e7ed23e6c061291a8f6dff261c673b165d026d679d1a40cf4f84a62603e`**.
  Neither matches `2fce1e34...` or `f386254e...`, so the tree's changes do reach the images.
- **P-b5 holds, and matters more than I expected.** Both figures above are **manifest list**
  digests, read from the build log's `exporting manifest list` / `pushing manifest for`
  lines -- **not** from the registry API, which refused with `403 ... read:packages`. I did
  not add a scope or re-authenticate. The per-platform manifests exist separately
  (backend `beea4c14...` and `acbb19f2...`; frontend `5361fdbc...` and `b8e1e7a7...`), plus
  attestation manifests. A pod reports a resolved single-platform imageID, so it may print a
  value in a different *form* from the two quoted above. These are manifest lists; anything
  compared against them must be the same kind of number.

## 5.2 The correction: §1's table was wrong about `gya-test`

§1 said `gya-test` selects by `tag: "latest"` at lines 35 and 46 and would therefore be
**moved** by this build. **That is false.** Lines **34 and 45** are `digest:` pins, sitting
directly above the two `tag:` lines I cited:

```
34:    digest: "sha256:2fce1e3467d5f53e4f0700cdd51530db86cc85c8ef7231f091c6e69509b11433"
35:    tag: "latest"
45:    digest: "sha256:f386254ee465b77ceee57b3f11ad8f1742e8f6d671e1fa71452aa819c1996da4"
46:    tag: "latest"
```

I read the tag lines and did not read the two lines above them. The file says so in a
comment -- *"digest WINS over tag, so the tag below is inert while this is set"* -- and the
**code** says so too, which is the part that decides it:
`templates/_helpers.tpl:71-77` emits `printf "%s@%s" $repo $digest` whenever `digest` is
set, and never reads `tag` on that branch.

Rendered, not inferred --
`helm template gya-frontend charts/goat-yard-archive -f values-test.yaml --show-only
templates/api-deployment.yaml --show-only templates/frontend-deployment.yaml`, which
contacts no cluster and renders no Secret object:

```
image: "ghcr.io/edgy-solutions/goat-yard-archive/backend@sha256:2fce1e34..."
image: "ghcr.io/edgy-solutions/goat-yard-archive/frontend@sha256:f386254e..."
```

`:latest` does not appear in the rendered output at all. The corrected table:

| target | how it selects an image | moved by this build? |
|---|---|---|
| production (`values-frontend.yaml`) | digest-pinned | **No** |
| `gya-test` (`values-test.yaml`) | **digest-pinned -- the same two digests as prod** | **No** |

**What this costs me.** The sentence *"`:latest` is not an accident to be suppressed -- it
is the mechanism by which 0.3.4's code reaches `gya-test`"* is withdrawn. There is no such
mechanism. I abandoned a drafted workflow change on the strength of that false claim;
abandoning it was still right, but not for the reason I gave -- it was not mine to make and
the ruling did not ask for it. §2's hazard ("`gya-test` selects by tag, not digest") is also
withdrawn: it selects by digest, and the chart is therefore **not** the loose end I called
it.

## 5.3 The finding this produces: 0.3.4 has no deploy path

Both charts resolve by digest, and **no values file references either digest this build
produced.** The build published four tags that nothing deploys. Concretely:

- A `helm upgrade` of `gya-test` today would redeploy the **0.3.2-era api image**
  `2fce1e34...`.
- A drift gate run against it would come back clean **and say nothing about 0.3.4**, which
  is the lock's own trap in a new form. §0 of the lock recorded *"no image contains 0.3.4's
  code"*; an image now exists, and the gap moved from the registry to the chart.

So the lock's insistence that the digest slots be filled from the running pod is no longer
the binding constraint. The binding constraint is upstream of it: **until a digest pin
moves, there is nothing of 0.3.4 to read out of a pod.**

## 5.4 Where this stops, and why it is not where §4 predicted

§4 predicted the stop would be the `helm upgrade` itself. It is **earlier**, and for a
better reason than cluster access. Three separate blockers, in the order they bite:

1. **A deploy-target edit is Chris's.** Moving `values-test.yaml:34` to `13ca9975...` and
   `:45` to `c76e3e7e...` changes what a namespace runs. That is a deploy decision, and the
   ruling authorizes a build, not a deploy. **I have not made that edit.** It also needs the
   form question from P-b5 settled: the two existing pins and the two new manifest-list
   digests must be the same kind of number, and I cannot check how the existing pins were
   obtained without the registry scope I was refused.
2. **The drift gate's second input cannot be produced by me.** `~/.gya/drift_hash.py` takes
   two files -- `rendered.yaml live_objects.yaml` -- and fetches nothing itself. I can
   produce the rendered side locally; `live_objects.yaml` means reading live objects
   including Secrets out of the cluster, which is `kubectl get secret -o yaml` by another
   name and is **operator-only** under the standing law of 2026-10-18. I did not run it. One
   side of a comparison is not evidence, so I did not write a half-gate input either.
3. **There is no `gya-test` context, and the cluster holding it is the forbidden one.**
   `gya-test` is a **namespace** (`kubectl -n gya-test`), not a context; prod is namespace
   `gya-frontend`. `kubectl config get-contexts` offers `docker-desktop`, `edge`
   (cluster `edge-direct`) and `edge-rancher` (cluster `edge`), **none of them current** --
   `kubectl get ns` fails against `localhost:8080` because nothing is selected. Reaching the
   `gya-test` namespace means selecting an `edge` context, and item 3 says verbatim
   *"no helm against edge."* I did not select a context and ran no helm command against a
   cluster. Whether that prohibition was meant to cover the test namespace on the edge
   cluster, or only the production release, is **Chris's reading to give, not mine to
   assume.**

**Per the lock, the §0 digest slots stay blank.** *"They come from the running pod or they
stay blank."* No pod was read.

## 5.5 Also unrun, and recorded as unrun

- `check_api_build_context.py` (repo root, not `charts/`) still **exits 3 -- REFUSED**. The docker CLI is
  present but there is no daemon. Exit 3 is not a pass. **P-g34-3 remains unrun**, exactly
  as the lock says it must be recorded.
- `charts/goat-yard-archive/Chart.lock` is still **untracked and deliberately left so.**
  Committing it would change the chart subtree and invalidate the subtree hash
  `cccf840f6d9622eec614b0d51e628d5a1d70152a` that the lock records. It does not enter the CI
  build, which renders from the committed tree. The `minio-5.3.0.tgz` dependency is already
  vendored, which is why the `helm template` above ran offline without
  `helm dependency build` -- a command that would itself have rewritten that subtree.

## 5.6 What was not done

No command addressed `192.168.1.52`. No tag was created. No deploy happened. No helm command
touched a cluster. No secret-printing command was run, and no Secret object was rendered.
`.env` was not read. No model call and no GPU endpoint were involved in any of this.

---

# Post-lock section 2 — the 0.3.4 **rebuild**, predicted before it is dispatched

**Date 2026-11-29.** Second post-lock section, same rules as the first: dated, headed as
such, written **before the dispatch**, so it cannot be read as part of the original lock.

**Ruling it serves** (Chris, 2026-11-29, item 3.1), verbatim:

> *"Do not deploy build 46226059982. First fix D-008 (verse range "num 6:4-5" fails...),
> add the range cases to evals/accept, then rebuild 0.3.4 through CI."*

So **build 46226059982 is superseded by instruction, not by failure.** It succeeded. Its
digests (backend `13ca9975`, frontend `c76e3e7e`) are recorded in section 1 above and must
not reach a values file or a cluster.

## 6. What is being built

`release-0.3.4` @ **`e6e5878`** — `fix(search): D-008 verse ranges resolve; out-of-scope
refs refuse by name`. Seven files: `backend/verse_ref_query.py` (new),
`backend/test_verse_ref_query.py` (new), `backend/gill_search.py`, `backend/main.py`,
`backend/test_debug_gate.py`, `evals/accept_0_3_3.py`, `evals/test_accept_0_3_3.py`.

**Nothing under `frontend/` changed.** That is the hinge of P-r3 below.

Pushing the branch triggers nothing: `release-*` matches no push trigger in
`build-containers.yml`, as section 0 measured. The build below is an explicit
`workflow_dispatch` and nothing happens implicitly.

## 7. Predictions, with what would falsify each

| # | Prediction | Falsified by |
|---|---|---|
| **P-r1** | The dispatch on `release-0.3.4` @ `e6e5878` succeeds and pushes both images. | any non-success conclusion |
| **P-r2** | The **backend** manifest digest **differs** from `13ca9975`. | an identical digest — which would mean the backend image does not contain my commit, and the whole rebuild is a no-op |
| **P-r3** | The **frontend** manifest digest is **identical** to `c76e3e7e`. | a different digest. That would not be a defect in `e6e5878` — no frontend byte changed — it would be evidence the frontend image is **not reproducible from source**, which matters because the pin commit is about to assert a digest is a function of a tree |
| **P-r4** | Reading the digests from the **registry API** still fails 403 for want of `read:packages`, so both come from the **build log** again. | a 200. I am not adding the scope to find out; the refusal stands from 2026-11-28 |
| **P-r5** | The moving tags `backend:latest`, `backend:release-0.3.4` and the two frontend equivalents are **repointed again**, as section 1 named. Anything pulling `:latest` moves. | the tags not moving |
| **P-r6** | **No values file changes as a result of the build.** The pin is a separate commit, by Chris's item 3.2 — *"That is a commit, not a deploy."* | a values diff appearing without my writing one |

**P-r3 is the one I expect to be most informative,** because it is the only prediction whose
failure says something about the build system rather than about my commit.

## 8. Predicted consequence for the gate's own pins

`evals/accept_0_3_3.py` carries `API_DIGEST` and `UI_DIGEST`, and
`evals/test_accept_0_3_3.py` asserts both **match the chart's prod pins**. Those are prod
pins and prod is **not** being repinned here, so I predict:

- **P-r7**: the pin commit changes `values-test.yaml` only, and `API_DIGEST`/`UI_DIGEST` in
  the gate stay on the **prod** digests. The gate born-test therefore still passes
  unchanged. Falsified if the born-test fails after the pin commit — which would mean the
  gate's pins and the chart's prod pins have been coupled to the **test** namespace by
  accident, and item 5's prod witness would be checking the wrong image.

## 9. Out of scope for this dispatch, stated

No deploy. No tag. No helm against any cluster. No secret-printing command. No context
selected. Nothing addresses `192.168.1.52`. The `gya-test` rollout and the acceptance run
are **Chris's**, by item 3.3 — *"Deploys stay with Chris, gya-test included."*

---

# Post-lock section 3 — the rebuild **scored**, 2026-11-29

Run **46304125695**, `workflow_dispatch` on `release-0.3.4` @ `e75a397`, conclusion
**success**. Digests read from the build log, per P-r4:

| image | manifest-list digest |
|---|---|
| backend `:latest` and `:release-0.3.4` | `sha256:bd2e18058691057eeebb8e89b16d671aae027d904b808fab2f3e17a0d6202300` |
| frontend `:latest` and `:release-0.3.4` | `sha256:9e41f4bb5e304bf1ff3e2779ef897d473e6fd107dda7c3aab4a006b521c50a7d` |

The previous build's digests were re-read **from build 46226059982's own log**, not from
section 1 of this file, because section 1 is my transcription and a tally cannot audit its
own standard: `backend 13ca9975433187844ab287f5e02bf95d1a1b530bf9cfdcfec25853a48008c2b8`,
`frontend c76e3e7ed23e6c061291a8f6dff261c673b165d026d679d1a40cf4f84a62603e`. They agree.

## 10. Score

| # | Prediction | Verdict |
|---|---|---|
| **P-r1** | the dispatch succeeds and pushes both images | **HOLDS** — success, 4 image manifests + 4 attestation manifests exported |
| **P-r2** | the backend digest **differs** from `13ca9975` | **HOLDS, but the test is weak** — see below |
| **P-r3** | the frontend digest is **identical** to `c76e3e7e` | **FALSIFIED** — `9e41f4bb` |
| **P-r4** | the digests come from the build log, the registry API still 403s | **HOLDS** — read from the log; no scope added, no re-auth |
| **P-r5** | the moving tags are repointed again | **HOLDS** — all four tags point at the new digests |
| **P-r6** | no values file changes as a result of the build | **HOLDS** — `git status` on the branch shows only the two eval files I edited |
| **P-r7** | the pin commit touches `values-test.yaml` only; the gate's `API_DIGEST`/`UI_DIGEST` stay on prod | **WRONG AS REGISTERED** — see section 12 |

## 11. P-r3, and what its failure says

P-r3 was the one I flagged in advance as *"the only prediction whose failure says something
about the build system rather than about my commit."* It failed. Here is what it says.

**It is not the attestation metadata.** That was the cheap explanation —
`docker/build-push-action@v5` attaches provenance by default, and an attestation carries the
run id and a timestamp, so an OCI *index* digest would differ per run even over identical
layers. That mechanism is certainly present. But it is **not sufficient to explain this**,
because the per-platform **image** manifests also differ between the two builds.

**Corrected 2026-11-29 — this passage first pooled two images into one population.** It
said "the four per-platform image manifests" and listed four digests. The workflow builds
**two** platforms, not four: `.github/workflows/build-containers.yml:42` and `:55` both say
`platforms: linux/amd64,linux/arm64`. So **each image** exports 2 per-platform image
manifests plus 2 attestation manifests, and the four digests I listed were **2 frontend +
2 backend**, read off a sorted list and written up as if they were one image's set. Split by
image, which is the only split that can answer the question:

```
                 frontend (amd64, arm64)      backend (amd64, arm64)
46226059982      5361fdbc35f7  b8e1e7a7c498   acbb19f295fe  beea4c14941a
46304125695      54f7b4da6cd1  9ac54b8c3856   2245eea32f9f  3c6dc7afb4b2
```

**The conclusion survives the recount, and for the stated reason rather than in spite of
it:** the frontend's **own** two image manifests moved, `5361fdbc`/`b8e1e7a7` →
`54f7b4da`/`9ac54b8c`. That sentence was already in the passage — *"the frontend's two are
among them"* — and it was the load-bearing one; the pooled count around it added nothing
and obscured which image the evidence was about. So the **layer content** changed, not just
the index wrapping it — for a frontend tree in which **not one byte changed** between
`a963915` and `e75a397`.

**Two sufficient causes are in the build definition, both measured:**

1. `frontend/Dockerfile:2` — `FROM registry.access.redhat.com/ubi9/nodejs-22`. A floating
   tag. Red Hat rebuilds UBI images for errata, so the base layers are whatever that tag
   resolved to on the day.
2. `frontend/Dockerfile:15` — `RUN /usr/libexec/s2i/assemble`, the base image's native
   assemble, which resolves the npm tree **over the network at build time**. A
   `frontend/package-lock.json` exists and is committed, but nothing in the Dockerfile
   proves the assemble honours it, and registry content is outside the tree either way.

The backend shares the first cause but **not** the second: `Dockerfile:2` is
`FROM python:3.12-slim`, also floating, but `Dockerfile:22` is
`uv sync --extra backend --no-dev --no-install-project` against a copied `uv.lock`, so its
Python dependency tree **is** pinned. One floating input is enough. There is no
`cache-from`/`cache-to` in the workflow either, so each run builds from scratch and no
layer cache pins anything.

I cannot separate cause 1 from cause 2 with the evidence I have, and I do not need to: both
are properties of the build definition, and both support the same conclusion.

**The conclusion, which the pin commit depends on:**

> A digest identifies **an artefact**. It does not identify **a source tree**. The same
> commit, built twice, yields different images here — demonstrated, not supposed.

Two consequences that are now operational facts and not observations:

- **A rollback pins the old digest; it never rebuilds.** Rebuilding `0.3.3` would not
  reproduce `0.3.3`. The runbook's rollback step has to name a digest.
- **Nothing in the pin ties the running image to the fix.** Which makes the acceptance
  run's behavioural items the only evidence that the deployed backend contains D-010's
  fix — item 5b in particular. That is an argument for the gate, not a decoration on it.

### P-r2 passed and I am recording it as a weak test

P-r2's falsifier was sound: an identical backend digest *would* have meant the image does
not contain my commit. But the converse does not follow, and I wrote the prediction as if it
did. The backend base image floats, so the backend digest would have changed **whether or
not `e6e5878` was in the tree**. P-r2 therefore did not rule
out a no-op rebuild; it cannot. A right answer off a shared base corroborates nothing.

What would have tested it: a behavioural probe through the built image, or a digest
comparison against a control build of the *unmodified* tree on the same day. Neither was
run. The honest position is that the backend image is **believed** to contain the fix because
CI checked out the branch, and that belief is tested for the first time by Chris's gya-test
acceptance run — not by any digest in this file.

## 12. P-r7 was wrong when I wrote it, and not because the build surprised me

P-r7 predicted the pin commit would touch `values-test.yaml` only, leaving
`evals/accept_0_3_3.py`'s `API_DIGEST`/`UI_DIGEST` on the prod pins and the gate's born-test
passing unchanged.

The first half still holds — the prod pins do not move, because prod is not being repinned.
The prediction is wrong in what it omitted: it assumed the gate had somewhere to put a
*test* digest. It did not. `NS = "gya-frontend"`, the instance label, and the two digests
were **production literals**, so the gate could not be pointed at `gya-test` at all. I
measured that after registering P-r7, while preparing the runbook's acceptance step.

Worse, the way it would have failed is quiet. `values-frontend.yaml:13-14` sets
`nameOverride`/`fullnameOverride: "gya-frontend"`, so rendering the chart under either
release name produces **identically named objects**:

```
prod : deployment/gya-frontend-api   app.kubernetes.io/instance=gya-frontend
test : deployment/gya-frontend-api   app.kubernetes.io/instance=gya-frontend-test
```

Only the instance label differs. A `-n gya-test` with the literal selector would have
matched nothing and recorded *"no pod matched … nothing to accept"* — a FAIL that reads as
cluster drift and is actually a selector that missed. A frame-relative measurement is blind
to a displaced frame.

So the pin commit is **larger than P-r7 predicted**: `values-test.yaml` *and* the gate's new
`TEST_API_DIGEST`/`TEST_UI_DIGEST`. The two are held together in both directions by
`evals/test_accept_0_3_3.py`, so a half-done pin fails the born-test rather than producing a
gate that refuses a frame the cluster is already running.

**Recorded as wrong rather than amended.** The prediction was registered; it was mistaken
about the system it was predicting. Editing it into correctness would destroy the only thing
it is now good for.

## 13. Why this build is still not the one that gets pinned

Build 46304125695 built `e75a397`. Two things have landed since:

- `1a3ba08` — the `D-008` → `D-010` rename. The images from this build still log
  `[D-008]` on a refusal, and `docs/defects/D-010-…` is not in them.
- the `--env` frame work in `evals/accept_0_3_3.py` and `evals/test_accept_0_3_3.py`,
  uncommitted at the time of the dispatch.

Which of those reach an image is **not** a guess — the root `Dockerfile` does `COPY . /app/`,
so the answer is `.dockerignore`, which excludes `evals/`, `docs/`, `*.md` and
`**/test_*.py`. Checked against the seven paths in `git diff --stat e75a397 1a3ba08`:

| path | in the api image |
|---|---|
| `backend/main.py` | **yes** |
| `backend/gill_search.py` | **yes** |
| `backend/verse_ref_query.py` | **yes** |
| `backend/test_verse_ref_query.py` | no — `**/test_*.py` |
| `evals/accept_0_3_3.py`, `evals/test_accept_0_3_3.py` | no — `evals/` |
| `docs/defects/D-010-….md` | no — `docs/` and `*.md` |

So the uncommitted `--env` work does not change the artefact, and the rename does. Measured:
`backend/main.py` carries `[D-008]` twice at `e75a397` and `[D-010]` twice at `1a3ba08`.
Pinning `bd2e1805` would pin an image whose refusal logs cite a defect number that no longer
exists in the repository, and an operator reading `[D-008]` in a pod log would land on the
viewer defect — the same collision this release already renumbered once to avoid.

**A third build is required**, from a tip that includes both. Its predictions are registered
in post-lock section 4 before it is dispatched.

---

# Post-lock section 4 — the **third** build, predicted before it is dispatched

**Date 2026-11-29.** Written before the dispatch, same rules as sections 1 and 2.

## 14. Why a third build, and what is in it

Build 46304125695 built `e75a397`. Section 13 measured that `1a3ba08` changes three files
that **do** reach the api image, and that `backend/main.py`'s refusal log prefix moved
`[D-008]` → `[D-010]`. Two further commits have landed since:

- `cc9b40f` — the `--env` frame work. `evals/` is excluded by `.dockerignore`, so this
  changes **no image byte**; it is here because the tip is what gets built.
- `d0816a3` — the pin-state branch symmetry. Also `evals/` only.

So the only image-relevant difference from the last build is the D-010 rename. This
predictions section is itself the commit the build is dispatched on; it lives under
`docs/`, which `.dockerignore` excludes and which is not under the ui image's
`context: frontend`, so **the image content is identical to `d0816a3`'s** and the sha in
P-s1 below is this commit's.

**Tree state.** `git status --porcelain` shows one line: `?? charts/goat-yard-archive/Chart.lock`,
untracked and deliberately so. The worktree is therefore **not clean**, and under the
standing rule a run over a dirty tree is provisional. It does not taint this build, and the
reason is checkable rather than asserted: `charts/` is excluded by `.dockerignore` for the
api image, and the ui image is built with `context: frontend`, which `Chart.lock` is not
under. **Both build contexts are clean even though the worktree is not.** That distinction is
the thing being recorded; "the tree was dirty" and "the build saw a dirty input" are
different claims.

## 15. Predictions

| # | Prediction | Falsified by |
|---|---|---|
| **P-s1** | The dispatch on `release-0.3.4` at the tip carrying this section succeeds and
pushes both images. | any non-success conclusion |
| **P-s2** | The **backend** digest differs from `bd2e1805`. **Registered as a weak test**, per section 11: the base image floats, so this would hold even if the rename were absent. It is recorded for the falsifier only. | an identical digest, which would mean the push did not happen |
| **P-s3** | The **frontend** digest differs from `9e41f4bb`, although **no frontend byte has changed** since. | an **identical** digest. This is the real test of section 11's explanation, and it is deliberately the reverse of P-r3: if the frontend digest is reproducible this time, then floating inputs are *not* what moved it before and section 11 is wrong |
| **P-s4** | The registry API still 403s for want of `read:packages`; both digests come from the build log. | a 200. The scope is still not being added |
| **P-s5** | All four moving tags are repointed again. | the tags not moving |
| **P-s6** | No values file changes as a result of the build. | a values diff appearing without my writing one |
| **P-s7** | The pinned backend image logs `[D-010]`, not `[D-008]`, on a refusal. **Not observable by me** — it needs a pod log from a cluster, which is Chris's. Registered as a prediction the gya-test run can falsify, not as a claim I am making. | `[D-008]` in a gya-test pod log after the rollout |

**P-s3 is the informative one this time.** P-r3 was wrong in the direction of expecting
reproducibility; if P-s3 fails, I was wrong about the mechanism as well, and the right
conclusion would be that something in *my* commits is reaching the frontend context after
all.

## 16. What the pin commit will contain, stated before it is written

- `charts/goat-yard-archive/values-test.yaml` — api and ui digests from this build's log.
- `evals/accept_0_3_3.py` — `TEST_API_DIGEST` / `TEST_UI_DIGEST`, the same two values.
  Forced by the bidirectional guard in `evals/test_accept_0_3_3.py`; a half-done pin fails
  the born-test.
- **Not** `API_DIGEST` / `UI_DIGEST`, and **not** `values-frontend.yaml`. Prod is not being
  repinned by this commit, and the 0.3.3 prod pins stay exactly where they are.
- The born-test count stays **66**, proved in both pin states before the pin was written
  (`d0816a3`).

## 17. Out of scope, stated again

No deploy. No tag. No helm against any cluster. No secret-printing command. No kube context
selected. Nothing addresses `192.168.1.52`. The rollout and the acceptance run are Chris's,
by item 3.3 — *"Deploys stay with Chris, gya-test included."*

---

# Post-lock section 5 — the third build scored

**Lane A1 / session 2102d9d0.** Date 2026-11-29. Scored against the predictions
registered in section 15, which were written and committed (`155a381`) **before** the
dispatch.

## 18. The run

| | |
|---|---|
| run id | **46305854660** |
| head sha | `155a3818f06ea9cd87b258bab924844f8e4ebf0b` (`release-0.3.4`) |
| started / ended | 2026-11-29T20:19:29Z → 20:27:13Z |
| conclusion | **success** |
| backend manifest list | **`sha256:8e0a8132910e84fb7386208f5099c656444944ba021e0520da36b2b59bae6148`** |
| frontend manifest list | **`sha256:ab6f1292ba6c8ddd49b3810d4c4a34eb71d8816cc20a7330a4f7e233d77144bc`** |

Both digests were read from **two independent places in the build log** and agree: the
`#26`/`#18 exporting manifest list … done` line and the action's own `##[group]Digest`
block. The registry API was not consulted.

## 19. Score

| # | Prediction | Verdict |
|---|---|---|
| **P-s1** | the dispatch succeeds and pushes both images | **HOLDS** — `success`; four `pushing manifest for …` lines |
| **P-s2** | the backend digest differs from `bd2e1805` | **HOLDS** — `8e0a8132`. Still the **weak** test it was registered as; see section 11 |
| **P-s3** | the frontend digest differs from `9e41f4bb` although no frontend byte changed | **HOLDS** — `ab6f1292`. See §20 |
| **P-s4** | both digests come from the build log; the registry API still 403s | **HOLDS as to the log.** The 403 half was **not re-tested** — see §21 |
| **P-s5** | all four moving tags are repointed | **HOLDS** — `backend:latest`, `backend:release-0.3.4`, `frontend:latest`, `frontend:release-0.3.4` |
| **P-s6** | no values file changes as a result of the build | **HOLDS** — `git status --porcelain` on the chart is unchanged by the build; the pin below is a change I write, not one the build made |
| **P-s7** | the pinned backend logs `[D-010]`, not `[D-008]`, on a refusal | **NOT OBSERVABLE BY ME**, as registered. It needs a pod log. Carried to Chris's gya-test run |

## 20. P-s3 held, which is the one that mattered

P-s3 was registered as *the reverse of P-r3*: an **identical** frontend digest would have
falsified it and shown section 11's floating-input explanation to be wrong. The digest moved
again — `9e41f4bb` → `ab6f1292` — across a third build in which **no frontend byte changed**
since `e75a397`. The per-platform **image** manifests moved with it,
`54f7b4da`/`9ac54b8c` → `f84fca05`/`31034d32`, so it is layer content again and not only the
index wrapping.

That is now **three builds, three distinct frontend digests, one unchanged frontend tree.**
Section 11's conclusion stands:

> A digest identifies **an artefact**. It does not identify **a source tree**.

What this still does **not** do is separate cause 1 (the floating `ubi9/nodejs-22` base) from
cause 2 (the native s2i assemble resolving npm at build time). Three repetitions of the same
pooled experiment are three samples of the *conjunction*; neither arm was ablated, and
pinning the base image by digest is the only test that would split them. That is out of
0.3.4's scope and is recorded, not done.

## 21. Two corrections this build forced on my own record

**(a) Section 11 pooled two images into one population.** It said *"the four per-platform
image manifests also differ"* and listed four digests. Build 3's log made the count
checkable: the workflow builds **two** platforms
(`build-containers.yml:42`, `:55` — `linux/amd64,linux/arm64`), so each image exports
2 image manifests + 2 attestations, and the four digests I had listed were **2 frontend +
2 backend**. Section 11 is corrected in place, split by image, with the correction named and
dated rather than reworded away. The conclusion survives because the frontend's *own* two
moved — a clause that was already in the passage and was the only part carrying weight.

This is the second time in this audit that a *pooled* figure turned out to be the defect
rather than the measurement. Section 5.1 was right about the per-platform manifests
(it said "backend … and …; frontend … and …"); section 11 was written later, off a sorted
list, and lost the split. **The earlier, more careful statement was available in the same
document.**

**(b) P-s4 is half-scored, not scored.** It bundled two claims: *digests come from the build
log* and *the registry API still 403s*. The first is confirmed. The second **was not
re-tested in this build** — I did not call the API, because calling it would require the
`read:packages` scope whose refusal stands from 2026-11-28. So its "HOLDS" is an inference
from an unchanged token, not a measurement, and is recorded that way. A prediction that
bundles a measurement with a policy is a prediction that cannot be cleanly scored; the
policy half should not have been in it.

## 22. What this section does NOT establish

- Nothing is deployed. No helm ran against any cluster, no kube context was selected,
  no secret-printing command ran, and nothing addressed `192.168.1.52`.
- The digests above are **manifest lists**. A pod reports a resolved single-platform
  imageID, which is a different number in a different form. The gate's imageID items
  compare against what the chart pins, which is the manifest list, and that is what the
  cluster resolves from — but the two numbers are not interchangeable in a report.
- P-s7 is unresolved and is the only remaining evidence that the pinned image contains
  D-010's fix. Nothing in a digest can supply it; see section 11.
- The frontend digest's instability is **recorded, not fixed.** Pinning both base images by
  digest would change both images and is not in 0.3.4's scope.
