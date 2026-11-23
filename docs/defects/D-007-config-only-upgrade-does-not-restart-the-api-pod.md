# D-007 — a config-only `helm upgrade` does not restart the api pod, so the new config does not take effect

**Status**: fixed on branch `release-0.3.4`, 2026-11-22 (unreleased, not
deployed, no config-only upgrade yet observed -- see *What this fix does NOT solve*).
Originally scheduled for 0.3.4 by ruling (Chris, 2026-11-01): *"0.3.4
adds `checksum/config` to the api deployment so a config-only change restarts
the pod."*
**Found**: 2026-11-01, while predicting the 0.3.3 render diff for the
`GILL_STRUCTURED_ANSWER` flip
(`docs/audits/PROD_FLIP_PREDICTION_structured_answer_laneA_20261101.md`).
**Affects**: every release of this chart to date, including 0.3.2 and 0.3.3.
Not a 0.3.3 regression, and it did **not** block the 0.3.3 ship — 0.3.3 changes
the api image in the same upgrade, which rolls the Deployment and carries the
config with it. The defect is that the flip's landing is a **side effect of an
unrelated change**, not a property of the upgrade.

## What happens

`templates/api-deployment.yaml:58-62` gives the api container its configuration
through `envFrom`:

```yaml
          envFrom:
            - configMapRef:
                name: gya-frontend-config
            - secretRef:
                name: gya-frontend-secrets
```

`envFrom` is resolved **once, at container start**. The deployment carries no
`checksum/config` annotation — `gya-frontend-minio` and `litellm` both do
(render lines 714, 715 and 971); the api deployment does not. So a `helm
upgrade` whose only change is a ConfigMap value produces:

- an **updated** `ConfigMap/gya-frontend-config`,
- an **unchanged** pod template, therefore no new ReplicaSet, no rollout,
- a **still-running container holding the old value**.

Nothing in that state is an error. `helm upgrade --wait` succeeds, the revision
records `deployed`, and every object is exactly what the chart asked for. The
config is live in the cluster and dead in the process.

## Why it is worth an entry rather than a note

**It makes an acceptance check mean less than it appears to.** The natural
witness for the 0.3.3 flip is "is prod on the signed digest?" — and that check
can pass while the flag never landed. If prod's live api image had already
equalled `sha256:2fce1e34…`, the 0.3.3 upgrade would have been config-only, the
`imageID` item would have passed, and `GILL_STRUCTURED_ANSWER` would still have
read `0` inside the container. The release would have been accepted on the
strength of a check that was never about the thing being shipped.

That is the same shape as the standing finding that a gate must be able to see
the failure it is named for, and it is why `evals/accept_0_3_3.py` item 3 reads
the **container's own environment** rather than the ConfigMap or the pod spec:

- the **ConfigMap** says what the cluster holds, not what the process got;
- the **pod spec** has no `GILL_STRUCTURED_ANSWER` entry at all here, because
  the value arrives via `envFrom` (the paired gate run's jsonpath probe, written
  against a gya-test pod whose flag came from `kubectl set env`, returns empty
  on prod);
- the **container environment** is what the process started with, which is the
  question.

**And it makes the two environments differ in a way that is easy to miss.**
gya-test's flag was flipped with `kubectl set env`, which mutates the pod
template and therefore always restarts the pod. Prod's comes from the chart as a
ConfigMap key, which never does on its own. The flag was *measured* under one
delivery mechanism and is *shipped* under another.

## The fix (0.3.4, not decided in detail here)

Add to `templates/api-deployment.yaml`'s pod template annotations:

```yaml
        checksum/config: {{ include (print $.Template.BasePath "/configmap.yaml") . | sha256sum }}
```

Two things the fix has to get right, both of which the existing minio/litellm
annotations already illustrate:

- **The secret needs the same treatment or the gap only half closes.** A
  rotation of `gya-frontend-secrets` has exactly this failure mode, and
  2026-10-18 was a rotation. A `checksum/secret` entry is the sibling, and
  leaving it out would fix the case that just bit and keep the case with teeth.
- **Hashing the rendered template, not the values**, is what makes the
  annotation move when anything the ConfigMap emits moves — including a chart
  change that adds a key nobody edited.

## What this entry does NOT establish

- **Not** that any past deploy actually lost a config change. The 0.3.3 upgrade
  did roll the pod (the image line changed); 0.3.2's did too. This is an
  unexercised failure mode, found by prediction rather than by an incident. The
  entry exists so that the next config-only upgrade is not the one that
  exercises it.
- **Not** that `checksum/config` makes config changes safe. It makes them
  *effective*: a config-only upgrade would then restart the api pod, which is a
  brief interruption where there is currently none. That trade is the reason it
  is a release item and not a hotfix.
- **Not** a claim about `cloudflared`, `postgres` or the `ui` deployment. The
  `ui` deployment reads the same ConfigMap (render lines 930, 932) and so has
  the same shape; it was not examined here and is not covered by this entry's
  evidence.

## Fixed in 0.3.4 — what was decided

Both consumers of the shared ConfigMap and Secret now carry both hashes in
their **pod template** annotations:

```yaml
        checksum/config: {{ include (print $.Template.BasePath "/configmap.yaml") . | sha256sum }}
        checksum/secret: {{ include (print $.Template.BasePath "/secret.yaml") . | sha256sum }}
```

**Both deployments, not just the api.** This entry named the `ui` deployment as
having the same shape and not being covered by its evidence. It is covered now,
and the reason is stronger than analogy: `frontend/.s2i/bin/run` injects the
`VITE_*` environment into `dist/index.html` with a `sed` **at container start**,
and the placeholder it replaces is gone after the first injection. The ui's
configuration can therefore only change by starting a new container — there is
no in-place path at all. Leaving the ui out would have fixed one of the two
consumers and left the other with the same defect and a sibling's annotation to
imply otherwise.

**The population is derived from the render, not listed.** The suite reads the
one Secret whose name ends in `-secrets`, derives the ConfigMap name from it,
asserts both objects are in the render, and then collects every Deployment whose
containers reference either through `envFrom`. It pins that set at exactly the
api and the ui, so a third deployment that starts reading the shared config
fails the check that already exists rather than being quietly uncovered.

**Separate hashes, each naming what it is computed from.** One combined hash
would roll the pod just as well and could not say which object moved. A
rotation of `gya-frontend-secrets` is the case with teeth — 2026-10-18 was a
rotation — and `checksum/secret` is the half that covers it.

**Hashed over the rendered templates, not over the values.** The hash then moves
for anything that changes what the object emits, including a chart edit that
adds a key nobody touched, and does **not** move for an unrelated value. The
second half is a property worth having: `toYaml .Values | sha256sum` would also
fix the defect, and would make every upgrade a restart and the annotation
useless as a signal of what changed. The suite's control asserts exactly that.

**A digest of the Secret, never its contents.** The annotation is readable by
anyone who can read the Deployment. It says *that* the Secret changed and no
more, and a check renders a marker value into the Secret and asserts neither
annotation contains it in plain or base64 form.

**Born-tests**: nine new checks in `charts/test_image_helper.py` (22 → 31,
`python charts/test_image_helper.py`, already RELEASE_PROCESS step 4 — a second
file would have been a gate somebody has to remember). The file's docstring now
says what it has become; it has held the minio and object-set pins for several
releases and was no longer only about the image helper.

**Mutation run**: `charts/mutate_d007_born_test.py`, 10 mutations, all behaving
as declared — the two dropped annotations, the ui left out, the values-hash, the
copy-paste that hashes the ConfigMap into `checksum/secret`, both hashes over
the Secret, the annotation added to the Deployment's **own** metadata (where it
changes an object, rolls nothing, and reads in a render as though fixed), an
overlay whose consumer set shrinks, the name derivation, and the pinned count.

**One of those mutations found a hole in the checks rather than in the chart.**
Breaking the ConfigMap-name derivation left the suite green: consumers were
matched on *either* ref, so the Secret ref carried a wrong ConfigMap name. Two
things followed — a deployment reading the shared ConfigMap and **not** the
Secret, which is a plausible next change, would have dropped out of every
population without a word; and a name derived and never checked against the
render is a name nobody is reading. `_shared_names()` now asserts both derived
objects exist. The fix is to the check; the mutation was not adjusted to pass.

## What this fix does NOT solve

- **Nothing here has been deployed, and a render cannot witness a rollout.**
  Every check above is over `helm template` output. The claim "a config-only
  upgrade now restarts the pod" is still a claim about Kubernetes behaviour
  given a changed pod template. The 0.3.4 gate run has to do a config-only
  `helm upgrade` against gya-test, watch a new ReplicaSet appear, and read the
  **container's own environment** for the changed value — which is the same
  standard this entry demanded of the 0.3.3 acceptance check.
- **The interruption is unmeasured.** The api runs `replicaCount: 1` with the
  default RollingUpdate, so a new pod surges before the old one is removed
  rather than there being a gap by construction — but the backend's cold start
  is 60–180 s and the startup probe owns a five-minute window, so a config-only
  upgrade is now a **minutes-long** rollout where it was previously instant and
  ineffective. Nothing here measured it, and no PodDisruptionBudget or surge
  tuning was added.
- **It does not make config changes safe, only effective.** Carried forward
  from above: a bad ConfigMap value now reaches a restarted process instead of
  sitting inert in the cluster. That is the point, and it is also a new way for
  an upgrade to break something that used to survive it.
- **Still an unexercised failure mode.** No past deploy is known to have lost a
  config change; the defect was found by prediction. Nothing in this fix turns
  that into evidence, and the gate run above is the first exercise of it.
- **`checksum/secret` is singular while the minio subchart writes
  `checksum/secrets`.** Two spellings for the same idea in one render. Cosmetic,
  not reconciled, and named here so the next reader does not take it for a
  distinction.
- **No claim about cloudflared, postgres, litellm or minio.** They are outside
  the derived population because they read their own objects or none: litellm
  mounts its own ConfigMap and already annotates it, and cloudflared and
  postgres reference neither. That is now checked rather than asserted — the
  population pin fails if any of them starts reading the shared config — but it
  is not a statement that their own config paths are sound.
- **The annotation reveals that the Secret changed** to anyone who can read the
  Deployment. Intended, and stated rather than discovered later.
- **`.s2i/bin/run`'s injection is not otherwise examined.** This fix establishes
  that the ui needs a restart to pick up config. It says nothing about whether
  that script handles an absent or malformed value correctly, and its
  trailing-comma `_valid` workaround is untouched.
