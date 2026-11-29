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
