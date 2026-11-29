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
