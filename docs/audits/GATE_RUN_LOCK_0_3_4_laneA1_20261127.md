# Pre-registration lock — the 0.3.4 gate run

- **Lane A1 / session 2102d9d0**
- **Written**: 2026-11-27, **before the gate run**, and before any build exists
  to run it against. That is the point of the file.
- **Ruling it serves** (Chris, 2026-11-26, item 5): *"Finish what is left of
  0.3.4 short of a tag: gate-run lock, runbook with the Cloudflare step, release
  notes. No tag, build or deploy."*
- **Branch**: `release-0.3.4` at `ee1a415`. Chart subtree
  `cccf840f6d9622eec614b0d51e628d5a1d70152a`.
- **Target when it runs**: production `gya-frontend` is the operator's; nothing
  in this lock is run by an agent against `192.168.1.52`, which is hard-refused.

This file is the lock. Anything decided after the gate run starts goes in a
separate section headed as such, dated, and does not get to look like a
prediction.

---

## 0. The blocking precondition, measured not assumed

**No image in existence contains 0.3.4's code.** This is the first thing the
lock says because it decides what a gate run would mean today.

`charts/goat-yard-archive/values-frontend.yaml` pins:

```
api  sha256:2fce1e3467d5f53e4f0700cdd51530db86cc85c8ef7231f091c6e69509b11433  tag "0.3.2"
ui   sha256:f386254ee465b77ceee57b3f11ad8f1742e8f6d671e1fa71452aa819c1996da4  tag "0.3.0"
```

Those are the 0.3.3-era, gate-scored artefacts. All seven of 0.3.4's commits
change `backend/` or `frontend/` source. The build workflow triggers only on
push to `main` and on tags — never on a release branch — so **nothing has been
built from this tree.**

Therefore, registered now so it cannot be read the convenient way later:

> **A gate run executed against the current pins scores 0.3.3's code, not
> 0.3.4's.** A clean drift gate on those digests says the cluster matches the
> render; it says nothing whatever about any D-004…D-009 fix. Any acceptance
> that cites a 0.3.4 behaviour must name the digest it observed, and that digest
> must be one built from `release-0.3.4`.

The ruling forbids a build, so this lock registers the run and stops there. The
digest fields below are **empty slots to be filled by the run**, not values.

```
api digest observed on the pod : ________________  (must not be 2fce1e34)
ui  digest observed on the pod : ________________  (must not be f386254e)
built from commit              : ________________
```

An agent filling those from the chart instead of from the pod has recorded the
request, not the realized parameter. They come from the running pod or they stay
blank.

---

## 1. What is being decided

Two separable questions, and the lock keeps them separate because they have
different evidence:

**Q1 — did the upgrade land what the render says?** The standing drift gate
(`~/.gya/drift_hash.py`, rendered against live, per key), as defined
authoritatively in `RELEASE_0.3.2.md` § *The pre-upgrade rule from here on*. It
is value-free by construction: each value is hashed under a random per-run salt
that is never printed, so only object names, key names, value lengths and
`SAME`/`DIFFERENT` leave the script. That is what makes it runnable at all under
the standing rule that **commands printing secret values are operator-only**.

**Q2 — do the six defect fixes behave in the cluster as they do on the bench?**
Each of D-004…D-009 is `fixed on branch release-0.3.4 (unreleased, not
deployed)`. On-bench suites prove the code; they do not prove the deployed
article. A bench pass and a cluster pass are two claims.

Q1 and Q2 do not substitute for one another. A clean drift gate is not evidence
about a fix, and a working fix is not evidence that nothing else drifted.

## 2. What ran on the bench, here, today — and what refused

Measured on `release-0.3.4` at `ee1a415`, 2026-11-27, this machine. These are
the numbers the gate run inherits, not predictions:

| suite | result |
|---|---|
| `charts/test_image_helper.py` | **31/31, exit 0**, no UNRUN |
| `.githooks/test_pre_commit_hook.py` | **26/26, exit 0** |
| `test_build_context.py` | **15/15, exit 0** |
| `check_api_build_context.py` | **exit 3, REFUSED** |

The refusal is the honest one and is recorded as a refusal, not a gap in the
tally: no docker daemon is reachable here, and the checker prints *"the api
build context was NOT read. This is not a pass."* It is the acceptance's
builder-derived witness for scope item 1 and **it remains unrun**. The gate run
must execute it on a host with a daemon and read **exit 0**; exit 3 is not a
pass and must not be recorded as one.

`UNRUN` with exit 2 on the chart suite would have meant a precondition was
absent and nothing was checked. It did not occur: 31 checks were compared.

## 3. The evidential population, named before looking

**Q1**: every object and key in the drift gate's own compared set, as the gate
defines it — not a subset chosen after a reading, and nothing added or
whitelisted for this release. From `RELEASE_0.3.2.md`, the gate's known blind
spots are carried forward unchanged and restated in §6.

**Q2**: the acceptance clauses already written in each defect file and in
`docs/releases/0.3.4.md`. No clause is added, dropped or reworded after the run
begins. A class assigned because of the effect under test manufactures a yes.

## 4. Predictions, registered before the run

Wrong predictions are recorded as falsified and not reinterpreted.

- **P-g34-1** — The drift gate reports **zero unintended reverts** on its
  compared keys, and its intended-change set still reports the deliberate
  changes as "unintended" because the set is hardcoded. The exit code is read
  **by the printed direction of each difference**, never alone.
- **P-g34-2** — `deploymentUpdate.type` / `strategy` is **still uncompared**.
  Scope item 3 asks for it; `drift_hash.py` is Chris's and this release changes
  nothing in it. So the one 0.3.3 fault that produced no gate line at all would
  still produce none. **If the gate run reports a `strategy` line, this
  prediction is falsified and the gate was changed by someone — find out who and
  when before reading anything else in the run.**
- **P-g34-3** — `check_api_build_context.py` returns **exit 0** on a host with a
  daemon, and the api build context contains **no `docs/` path**.
- **P-g34-4** — The api image digest built from `release-0.3.4` **differs** from
  `2fce1e34`. A `.dockerignore` changes the build context, so a digest change is
  expected; this is registered because "the digest did not move" would be the
  more alarming reading and must not be absorbed as a non-event.
- **P-g34-5** — The public Cloudflare bundle hash **does not match** the release
  tree's build before step 5 is run. 0.3.1, 0.3.2 and 0.3.3 each shipped past a
  stale Worker. The expected reading is a mismatch; a match before any deploy
  would mean the hash is not identifying what it is believed to identify.
- **P-g34-6** — Rule 3 of the pre-commit hook takes its **absent-module** branch
  on this branch: a committer gets a notice naming the module and naming
  `dr-voluminous` as where the tree is measured, and the commit proceeds. It is
  a notice today and a wall when Lane B's `hebrew_span_ceiling.py` merges.

## 5. Decision rule

- **Q1 clean** = every compared key `SAME` except the intended changes, each
  read by its printed direction, with the api and ui digests observed **on the
  pod** and recorded. Clean is clean **on the compared set** — that phrase goes
  in the result, every time.
- **Q2** is per defect, and each gets one of three verdicts: **observed in
  cluster**, **not observable** (with which side was silent), or **failed**.
  There is no fourth. A defect whose cluster check could not run is *not
  observable*, never a pass by inheritance from the bench suite.
- **Any `DIFFERENT` on a key outside the intended set stops the upgrade** and is
  reported before anything else is read. The 0.3.3 cycle is the precedent: the
  gate saw one of three faults, the object count caught a second, and the third
  was invisible.

## 6. What this gate run cannot establish

Carried forward from `RELEASE_0.3.2.md` unchanged, because the gate is unchanged:

- **Deployment-level fields are uncompared.** `strategy` is the live example.
- **The intended-change set is hardcoded** (`image[api]`, `GYA_DEBUG_STAGES`),
  so a deliberate fix reports as an unintended revert and must be read by
  direction. Deliberately not whitelisted: a gate that learns each release's
  exceptions stops being a gate.
- **`crossref_env.py` flattens envFrom keys across objects**, so it answers
  "does any captured source carry this key with this value", not "does *this
  container's* source carry it".
- **Value-free means value-blind.** `SAME` is a statement about a salted hash
  and a length. Two different secrets of equal length are not distinguished by
  this gate, and it was never built to.
- **Nothing in this lock is automated.** `RELEASE_PROCESS.md`'s own residual
  applies: these are commands a human can skip, which is how 0.3.3 happened. The
  CI check that fails a `release-*` branch behind `main` is scope item 2 and is
  **not built** — I verified the Step 0 condition by hand for this branch
  (`release-0.3.4..main` empty, `release-0.3.4..release-0.3.3` empty, both 0
  commits) and a hand check is not a gate.
- **The ui build context is unprotected.** `frontend/.dockerignore` does not
  exist; the ui builds with `context: frontend`, so the root file never reaches
  it. Named in scope item 1, asserted by a test, not fixed.
- **D-003 (retry bound declared, not observed) remains open**, scheduled for
  0.3.3 and not carried. It is not in this release's acceptance and must not be
  reported as passing because nothing tested it.

## 7. What a signature on this lock licenses

Registering predictions and a decision rule before the run, so that the result
is readable rather than negotiable. It licenses **no build, no tag and no
deploy** — the ruling forbids all three, and §0 says why a run today would
measure the wrong code anyway.

The next action this lock permits is a **build from `release-0.3.4`**, on
Chris's word, after which the digest slots in §0 can be filled and the gate run
can mean what it says.

---

## Post-lock observation — 2026-11-27, before any gate run

**P-g34-6 observed, here, on this machine.** It fired on the commit of this
lock (`9aa7a67`, `release-0.3.4`). Rule 3 of `.githooks/pre-commit` took its
absent-module branch and printed, verbatim:

```
# NOTE: pipeline/reextract/hebrew_span_ceiling.py is absent, so the Hebrew span
#       ratchet did NOT run for this commit. The whole tree is measured again on
#       the dr-voluminous side before every push.
```

The commit proceeded, exit 0. The notice names the module and names
`dr-voluminous` as where the tree is measured, which is what P-g34-6 claims.

Three limits on what that observes, so it is not read as more than it is:

- **This is the bench, not the cluster.** It is an observation about the hook on
  this tree at this commit. It is not the gate run, and the gate run's own
  reading of P-g34-6 is still to be taken.
- **It is the absent-module branch**, which is the notice. The wall is the
  present-module branch, and that branch has never run here because Lane B's
  `hebrew_span_ceiling.py` has not merged. A notice working is not evidence the
  wall works.
- **A hook that passes because its input is missing has checked nothing.** The
  Hebrew span ratchet did not run for `9aa7a67`. That is the designed behaviour
  and it is still an unchecked commit, which is exactly why the notice names the
  other side's measurement rather than staying silent.

No other prediction in §4 has been observed. §0's digest slots are still empty.
