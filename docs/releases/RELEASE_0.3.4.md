# RELEASE 0.3.4 — the production deploy

> ## ⚠ SUPERSEDED AS AN OPERATOR DOCUMENT — 2026-11-29
>
> **The runbook to follow is
> [`RELEASE_0_3_4_RUNBOOK.md`](RELEASE_0_3_4_RUNBOOK.md).** This file calls itself "the
> runbook" below; it was, until the images existed. Three of its facts have expired:
>
> | it says | now |
> |---|---|
> | branch `release-0.3.4` at `ee1a415` | `3bb6313` |
> | chart subtree `cccf840f` | `ad82631c` |
> | **Step −1**: "no image anywhere contains this release's code" | **false.** Three builds
> exist; `46305854660` is pinned for gya-test |
>
> **Why it is kept.** It is the pre-registration: it recorded what was predicted about
> this release *before* any image was built, including the Step −1 measurement that
> stopped the release at the paperwork. Deleting it would remove the only evidence that
> those predictions preceded the builds, which is the whole point of registering them.
> Read it as a dated record, not as instructions.
>
> **One row of its acceptance table is also a different defect than the number suggests.**
> Row 5 is `D-008`, the **viewer page offset** (fixed by `be5d916`). The verse-range
> fall-through reported later as "D-008" is registered as **D-010**, because D-008 was
> already taken by this release. Both ship in 0.3.4. See
> [`D-010`](../defects/D-010-verse-range-falls-through-to-semantic-retrieval.md).

`docs/releases/0.3.4.md` is what the release **contains**. This file is what
happens when it is **deployed**, written for whoever runs the upgrade. Same
split as 0.3.2 (`798baa4`) and 0.3.3.

- **Lane A1 / session 2102d9d0**, written 2026-11-27 under the ruling of
  2026-11-26 item 5: *"Finish what is left of 0.3.4 short of a tag … No tag,
  build or deploy."*
- **Branch**: `release-0.3.4` at `ee1a415`.
- **Chart subtree**: `cccf840f6d9622eec614b0d51e628d5a1d70152a`, re-derived from
  the branch today, not copied from 0.3.3.
- **Pre-registration**: [`GATE_RUN_LOCK_0_3_4_laneA1_20261127.md`](../audits/GATE_RUN_LOCK_0_3_4_laneA1_20261127.md).

**Nothing in this file has been executed.** It is the runbook, written before
the fact, which is the order `RELEASE_PROCESS.md` asks for and the order 0.3.3
did not get.

---

## Step −1 — this release cannot be deployed yet, and here is the measurement

`values-frontend.yaml` pins `sha256:2fce1e34…` (api, tag `0.3.2`) and
`sha256:f386254e…` (ui, tag `0.3.0`). Those are 0.3.3's gate-scored artefacts.
Every one of 0.3.4's seven commits changes `backend/` or `frontend/` source, and
the build workflow fires only on push to `main` and on tags — **never on a
release branch**. So no image anywhere contains this release's code.

A `helm upgrade` run today would roll the chart changes (D-007's checksums) onto
**0.3.3's application code** and report success. The pods would be healthy. None
of D-004, D-005, D-006, D-008 or D-009 would be present, and the acceptance
below would read as a flat set of absences with no cause attached.

**So: build first, re-pin, then start at Step 0.** The ruling forbids the build,
so this runbook stops at the paperwork and the build is Chris's call.

```
api digest built from release-0.3.4 : ________________   (must not be 2fce1e34)
ui  digest built from release-0.3.4 : ________________   (must not be f386254e)
```

Fill those from the build run, re-pin `values-frontend.yaml` by **digest**, and
re-run the chart suite — `test_values_frontend_is_still_pinned_by_digest` and
its ui twin are in the 31 and will catch a tag-only re-pin.

## Step 0 — the branch-currency check, already run

`RELEASE_PROCESS.md` Step 0.1 is the condition 0.3.3 skipped. Run by hand on
2026-11-27, both empty:

```sh
git -C ~/git/goatyard-rel034 log --oneline release-0.3.4..main              # 0 commits
git -C ~/git/goatyard-rel034 log --oneline release-0.3.4..release-0.3.3     # 0 commits
```

**A hand check is not a gate.** The CI check that fails a `release-*` branch
behind `main` is scope item 2 and is not built, so this must be re-run
immediately before the upgrade — `main` can move between now and then, and that
is exactly the 0.3.3 failure mode.

Step 0.3, the chart suite on the merged tree, also run on 2026-11-27:
**31/31, exit 0, no UNRUN.**

## Step 1 — the drift gate, before the upgrade

**Run the drift gate before every prod `helm upgrade` of this release.**
`~/.gya/drift_hash.py`, rendered against live, per key. Authoritative definition:
`RELEASE_0.3.2.md` § *The pre-upgrade rule from here on*.

The gate is value-free by construction — each value hashed under a random
per-run salt that is never printed, so only object names, key names, value
lengths and `SAME`/`DIFFERENT` leave the script. That is what makes it runnable
under the standing rule that **commands printing secret values are
operator-only**. `drift_hash.py` and `secrets-prod.yaml` are Chris's; no agent
runs this step and no agent reads either file.

Read the result **by the printed direction of each difference**, not by the exit
code. The intended-change set is hardcoded, so a deliberate change reports as an
unintended revert. Predictions for this run are registered in the lock, §4.

**Any `DIFFERENT` outside the intended set stops the upgrade.**

## Step 2 — the upgrade

```sh
helm upgrade gya-frontend <chart-0.3.4> -n gya-frontend \
  -f values-frontend.yaml -f secrets-prod.yaml --wait --timeout 10m
```

**Never add `--reuse-values` to this release's upgrade.** It renders from the
*stored* values of the previous revision and is the form that reverts a
rotation. The overlay is passed explicitly for exactly that reason; this is a
standing rule from 0.3.2, not a 0.3.4 preference.

**Expect both pods to restart.** D-007 put `checksum/config` **and
`checksum/secret`** on the pod template of both the api and the frontend
deployment, so a config-only or secret-only change now rolls the pods that read
it. That is the fix working. A deploy where the checksums changed and the pods
did *not* restart is a failure of D-007, not a quiet success — record it.

## Step 3 — acceptance in the cluster

Per the lock §5, each item gets **observed in cluster**, **not observable** (say
which side was silent), or **failed**. There is no fourth verdict, and a bench
suite does not pass an item by inheritance.

| # | what to observe | how |
|---|---|---|
| 1 | the digest actually serving | api and ui digest read **from the pod**, not from the chart |
| 2 | D-004 / D-005 — `/health/stages` | one value per outcome; a cold process must not read as a fault, and suppression must not read as a fault |
| 3 | D-006 — no provider error text | a provoked provider failure returns no raw error string in the answer |
| 4 | D-009 — printed pages | the evidence panel, viewer badge, gallery label and `alt` text all show the **printed** page; vol 1 p. 106 reads as **18** |
| 5 | D-008 — the viewer opens on the cited page | and the badge says what it counts |
| 6 | scope item 1 — build context | `python check_api_build_context.py` on a host with a docker daemon, **exit 0**; exit 3 is REFUSED and is not a pass |
| 7 | step 5 — the public bundle | below |

Item 4 is the one a reader can check in a glance and the one most likely to be
read as cosmetic. It is not: the file page was never citable — a reader who opens
Gill vol. 1 at p. 106 does not find Genesis 2:15.

## Step 4 — the public UI is a SEPARATE deploy, by hand, outside the cluster

**This step exists because 0.3.3 was accepted without it, and 0.3.1 and 0.3.2
before it.** The chart's ui digest rolling does not change the page the public
reaches, because that page is not served by the cluster.

The public site is a **Cloudflare Workers** project named `goat-yard-archive`.
Its config is `wrangler.jsonc` **at the repo root** — not in `frontend/` — and it
serves `/` from the `frontend/dist` build baked into the bundle, forwarding only
`/api/*` and `/scans/*` to `origin.goatyardarchive.org`. **No CI workflow
deploys it**: neither `build-containers.yml` nor `eval.yml` mentions wrangler,
pages or workers. Every deploy it has ever had was a hand-run command.

**0.3.4 is the first release where skipping this step loses user-visible work.**
D-008 and D-009 are *frontend* changes — the printed page numbers and the viewer
focus. A 0.3.4 backend deploy with a stale Worker ships none of what a user
would notice. The 0.3.3 redeploy rides here too (scope item 6); it was hygiene
then, and it is the delivery path now.

```sh
# 1. build the bundle the Worker will serve
cd ~/git/goatyard-rel034/frontend
npm ci                      # package-lock.json IS tracked; use ci, not install
npm run build               # tsc && vite build -> frontend/dist (gitignored)

# 2. deploy from the REPO ROOT, where wrangler.jsonc lives
cd ~/git/goatyard-rel034
npx wrangler deploy
```

**Cloudflare credentials are the operator's. Nothing in this repo holds them and
no agent runs step 2.**

**`wrangler` is not pinned.** There is no root `package.json`, so `npx wrangler`
resolves whatever is current that day, and `wrangler.jsonc`'s own `$schema`
points at `node_modules/wrangler/`, which is never installed. **Record the
wrangler and node versions the deploy printed.** Pinning it is scope item 6 and
is not built.

### The acceptance item: read the public page's build identifier

The deployed bundle is identified by the content-hashed entry script the served
`index.html` references, `/assets/index-<hash>.js`. Vite derives that hash from
content, and `frontend/package-lock.json` is tracked, so a local
`npm ci && npm run build` of the release tree reproduces it.

```sh
# what the public is being served
curl -s https://goatyardarchive.org/ | grep -o 'assets/index-[A-Za-z0-9_-]*\.js'

# what the release tree builds
ls ~/git/goatyard-rel034/frontend/dist/assets/index-*.js
```

**Each command must print exactly one string. A `grep` that matches nothing
prints nothing and exits 1, and a check that reads nothing has not passed —
record it as NOT OBSERVABLE and say which side was silent.** The entry name is
vite's default and is not asserted anywhere; if a config change renames it, the
grep misses and must abstain rather than agree with an empty counterpart.

Record **both strings either way**, with the node and wrangler versions beside
them: the hash is reproducible across a lockfile, not across a toolchain, so a
mismatch is a question — *which tree, which toolchain?* — and not by itself a
verdict.

Per the lock's **P-g34-5**, the expected reading *before* this step runs is a
**mismatch**. A match before any deploy would mean the hash is not identifying
what it is believed to identify, and that finding outranks the deploy.

## Rollback

The previous revision's pins are the 0.3.3 artefacts named in Step −1, and they
are referenced **by digest**, so a rollback target is an immutable artefact
rather than a moving tag. `:latest` is never a deploy target and no acceptance
may cite it — standing from 0.3.2.

A rollback of the cluster does **not** roll back the Worker. The public bundle
is a separate deploy with its own history; rolling the chart back while the
Worker serves 0.3.4's frontend leaves the two halves mismatched, which is the
same split that made 0.3.3's acceptance wrong, in the other direction. Decide
both or neither.

---

## What this runbook does NOT solve

- **Nothing in it has run.** Every number here is either measured on the bench
  today (Step 0, the chart suite) or an empty slot. The deploy itself,
  the drift gate and both acceptance halves are unexecuted.
- **No image contains 0.3.4.** Step −1 is a blocker, not a caveat. Until a build
  exists, every cluster-side row in Step 3 is unobservable in principle.
- **Nothing enforces any of this.** These are commands a human can skip, which
  is exactly how 0.3.3 happened. Scope item 2 (CI fails a `release-*` branch
  behind `main`) is not built; the Step 0 check above is a hand check.
- **Step 1 compares rendered against live on its compared keys only.**
  `strategy` is still uncompared — the one 0.3.3 fault that produced no gate line
  at all. Scope item 3 asks for it and this release does not change
  `drift_hash.py`, which is Chris's.
- **Step 4 is not automated and the Worker has no CI.** A release can still ship
  a backend and leave the public page months old. Nothing fails when it happens;
  only this file notices, and only if someone reads it.
- **The ui build context is unprotected.** `frontend/.dockerignore` does not
  exist, so `frontend/node_modules` and `frontend/dist` are in the ui build
  context on any machine that has built the frontend.
- **D-003 remains open** (retry bound declared, not observed), scheduled for
  0.3.3 and not carried here. It is not in this acceptance and must not be
  reported as passing because nothing tested it.
- **The acceptance is per-outcome, not per-request.** Observing D-004's
  `/health/stages` once says the shape is right; it is not a statement about
  every subsequent cold start.
