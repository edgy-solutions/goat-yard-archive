# ADR-0016: Weaviate as Two Independent Copies, Levelled from One Backup

- **Status:** Proposed (design only; nothing here is deployed or rendered)
- **Date:** 2026-12-20
- **Deciders:** Chris Nogradi
- **Asked for in:** ruling 2026-12-20d, item 7

## Context

From Friday 18 December 3:15 pm to Sunday 20 December 9:23 am Central, every search failed. One cause was Weaviate itself: a single StatefulSet pod whose local-path volume is bound to **worker6**. When worker6 failed, the pod could not move, because its data lives on that node's disk.

Item 7 asks four things:

1. Confirm from the code that nothing writes to Weaviate while the site runs.
2. If so, design two independent copies on different nodes, each with its own storage, behind the existing address, both restored from one backup.
   Ruling 20261220h sharpens "different nodes": every pair of copies has one copy in each power group (workers 1–3 are `power-group=a`, workers 4–6 are `power-group=b`), not merely on different nodes.
3. Design an ingest procedure that updates one copy, tests it, then levels the other.
4. Say when Weaviate was last backed up, and where.

### 1. Nothing writes to Weaviate while the site runs

- A search of the non-test Python files in `backend/` found no Weaviate write: no insert, update, delete, batch, schema or collection create or delete, tenant change, or backup create or restore.
- Every call is a read: `fetch_objects`, `hybrid`, `near_vector`, `bm25`, `aggregate`.
- The vector and hybrid queries pass a vector the API made itself (`gill_search.py`), so Weaviate does no vectorizing for the site.
- `backend/corpus_fingerprint.py` is read-only by its own contract. Its `reconcile_plan()` is a dry run.
- Writes happen only through the ingest pipeline (`pipeline/scripts/ingest.py`, `setup_weaviate_schema.py`, `purge_weaviate.py`), which runs outside the cluster.

**So the site's Weaviate is static between ingests.** Two copies cannot drift while the site runs, because nothing in the site changes either one.

### 4. The last backup

- Live Weaviate enables the `backup-s3` module. Its target is the bucket `weaviate-backups` on the site's own MinIO (`gya-frontend-minio`, one pod, local-path on **worker5**).
- On 2026-12-20, listing backups in that backend returned **an empty list. No backup exists there.**
- `MIGRATION_RUNBOOK.md` mentions a "prod_safety_snapshot" made by a Dagster job. It is not in that bucket today.
- **The date of the last backup is unknown. Any copy that exists is somewhere other than the configured backend.** Even a backup there would sit on worker5's single disk.

## Decision (proposed)

### Shape: two releases, not one replicated cluster

Run two separate installs of the upstream Weaviate chart, called `weaviate-a` and `weaviate-b` here. Each install has:

- `replicas: 1`;
- its own volume (local-path, so pinned to its node);
- an explicit node, one in each power group: copy A on a worker in power group **a** (1–3), copy B on a worker in power group **b** (4–6). A node selector on `power-group` alone is not enough, because the local-path volume pins each copy to the one node it first lands on; the node is chosen once, at install, and named;
- the same Weaviate version and the same modules (`backup-s3` only, once item 8 removes `text2vec-transformers`).

Weaviate's own replication (`replicas: 2` in one cluster) is **not** used:

- It is one cluster. A schema or Raft fault reaches both members, and the ruling asks for *independent* copies.
- A two-member Raft cluster loses its majority when one member dies. That is the very failure this is meant to survive.
- Independent copies need nothing between them. The site writes nothing, so there is nothing to replicate.

### The existing address

- The Service the API's `WEAVIATE_URL` (and `WEAVIATE_GRPC_HOST`) names today keeps its name. It becomes a Service owned by the gya chart, not by either Weaviate install.
- It selects the pods of **both** copies by a shared label, for example `gya/weaviate-serving: "true"`, on the HTTP port and the gRPC port 50051.
- Each install keeps its own per-copy Service, used for ingest and testing. Visitors never go through it.
- Each copy's readiness probe (`/v1/.well-known/ready`) removes a copy that is up but not ready.
- Taking a copy out of service means setting that copy's label to `"false"` in its own values and upgrading it.

**Checked 2026-12-21: the upstream chart cannot run two copies in one namespace.** The shape above does not work as written.

What was checked:

- The upstream chart `weaviate/weaviate` 17.9.1 (appVersion 1.41.3) was fetched with `helm dependency build` and rendered with helm 3.22.2. It was rendered twice into one namespace, as releases `weaviate-a` and `weaviate-b`, with `service.name` and `grpcService.name` overridden.
- Only the three Service names follow values. The other names are fixed in the templates, so both releases render the same `StatefulSet/weaviate`, `ConfigMap/weaviate-config` and `Secret/weaviate-cluster-api-basic-auth`. A PodDisruptionBudget, when enabled, is also always `weaviate`. helm would refuse the second install, because those objects belong to the first release.
- Every selector is fixed to `app: weaviate`: the StatefulSet, the HTTP, gRPC and headless Services, and the PDB. The chart has no value that adds a pod label. So a shared label such as `gya/weaviate-serving` cannot be set through values.
- The live install (release `weaviate` in gya-backend) and the test site's (release `weaviate` in gya-test) show the same pattern: StatefulSet `weaviate`, Services `weaviate` (80 → 8080) and `weaviate-grpc` (50051), all selecting only `app: weaviate`.
- **A hazard this exposes:** any second Weaviate pod in gya-backend, however it is installed, carries `app: weaviate`. The live `weaviate` and `weaviate-grpc` Services would send visitors to it at once, before it is levelled. A second copy must never be started in gya-backend under this chart.
- The live install's chart version is not recorded in the repo. `pipeline/scripts/deploy_helm.sh` installs `weaviate/weaviate` with no `--version`, and the objects carry no `helm.sh/chart` label. Any re-run of that script installs whatever chart is newest at the time (17.9.1 today, whose default Weaviate is 1.41.3; live runs 1.34.0). Reading the version needs `helm list`, which is the operator's.

The options this leaves:

1. **Two namespaces, and the API knows both addresses.** Recommended.
   - Copy B is today's install, unchanged: release `weaviate` in gya-backend, on worker6 in power group b.
   - Copy A is a new install of the same chart version and Weaviate image, in its own namespace (for example `gya-weaviate-a`), on a named node in power group a.
   - Both copies are stock upstream installs, with no rename and no rewrite.
   - The API takes an ordered list of copies in place of one `WEAVIATE_URL` / `WEAVIATE_GRPC_HOST` (backend/gill_search.py). It uses the first copy. On a connection failure or timeout it retries once on the next, and logs the switch.
   - "In service" means "in that list", a value in the gya chart. Taking a copy out is a gya-frontend upgrade, not a Weaviate upgrade.
   - Failover is decided by the API's own timeout, not by the node-monitor grace period, so it can be faster than the 40–50 s above.
   - Cost: a backend change with its own tests, and a config rollout for every swap.
   - The live install is not touched until its own levelling step.
2. **The gya chart renders the Weaviate StatefulSet itself.**
   - Labels and names are then ours, and the shared-Service design above works as written.
   - Cost: we own the Weaviate manifest. Every Weaviate upgrade becomes a hand port of upstream's template changes. The live install must also move from the upstream release to ours, which is a reinstall of the serving copy.
3. **Upstream installs plus a helm post-renderer** that renames objects and adds the label. Not recommended: every install and upgrade would depend on a rewrite step that `helm template` does not show.

Which option to take is Chris's decision. Until then, no chart for the second copy is written.

### What a node failure looks like with two copies

- The health check that matters is the control plane's, not one run on the node.
- A failed node stops reporting. After the node-monitor grace period (about 40–50 s by default), its pods are marked not ready, and the shared Service drops that copy.
- Until then, requests routed to the dead copy fail.
- **gRPC connections are long-lived.** kube-proxy spreads *connections*, not requests, so each API process stays on one copy for the life of its connection.
- When that copy dies, the API must reconnect and retry once to reach the other copy. The same principle is item 5's for LiteLLM.
- Whether the Weaviate v4 client reconnects by itself is **not verified**. It is the first thing the drill on the test site checks.

So with two copies, a node loss costs tens of seconds of failed searches instead of days. It does not cost zero.

### Levelling from one backup

The two copies are made identical by restoring both from **one** backup, not by ingesting twice. Identity is then **checked, not assumed**:

- `corpus_fingerprint.py` covers object counts, an order-independent content hash and a vector digest, all read-only.
- Each copy is fingerprinted, and `compare()` must report identical before a copy is put in service.

### Ingest procedure: update one, test it, level the other

Before starting:

- Both copies are in service, and their fingerprints match.
- The last backup's id is written down. Backup ids are named by date and ingestion SHA.

Steps:

1. **Take B out.** Set B's serving label to false and upgrade B. Only A serves visitors.
2. **Ingest into B** through B's own Service address, never the shared one.
3. **Test B.**
   - Fingerprint B, including the body-content hash that must not change across apparatus-only ingests.
   - Run the search check (`/api/health/search` logic) and the eval questions against an API pointed at B.
   - Chris reads the actual answers. If B fails, restore B from the last backup. A never changed, and visitors never saw B.
4. **Swap.** Put B in, then take A out, in that order and within the same minute. In the seconds both serve, two visitors can get results from different corpora. The other order would leave no copy serving.
5. **Back up B** to the backup backend: this is *the* backup for this corpus state.
6. **Level A from that backup.** A Weaviate restore needs the target classes absent, so A's classes are deleted first, while A is out of service.
   - **This is destructive on A.** It runs only when Chris has authorised that specific run.
   - A restore onto a node with a different name may need the restore request's node mapping. Verify that on the test site.
7. **Check A.** Fingerprint A; `compare(A, B)` must report identical. Then put A back in.

Before the first run, step 0: **take a backup of today's live Weaviate and copy it off worker5.** Today there is none.

### Placement and the backup's own single point

- The backup bucket sits on MinIO's single disk on worker5, in power group b. The backup needs a second home off that node, and outside power group b, or off site. Which home is Chris's choice.
- Which node in each group carries A and B depends on which nodes are allowed to run site parts. That question is open with Chris. Today's only copy is on worker6, in group b; the new copy goes in group a.
- Each copy needs its own 32Gi volume and the memory of today's single copy. Node capacity was not checked: this lane's service account cannot list nodes.

### The test site first

- The test site runs Weaviate 1.38.1; live runs 1.34.0. The modules differ too.
- A drill passed on the test site proves less than it seems until the test site runs live's version and modules.
- So the first pull request aligns the test site's Weaviate with live. Then this design is built and drilled there: kill one copy's node, measure failed searches and seconds to recovery, run one full ingest procedure.

## Consequences

- A Weaviate node loss stops being a site outage. Visitors see tens of seconds of failures (measured in the drill) instead of days.
- Ingest becomes a procedure with a test step before visitors see the new corpus, and a rollback that never touches the serving copy.
- Storage and memory for Weaviate double.
- Ingest takes longer: one ingest, one backup, one restore and two fingerprints.

## What this does NOT solve

- **It is a design, not a change.** No chart is changed. The upstream chart has been rendered (see "Checked 2026-12-21"), and that render overturned the one-namespace shape. Option 1 or 2 must itself be rendered, and option 1's API change tested, before any pull request changes the chart.
- **The live chart version is unknown to this ADR.** A second copy must use the same chart version and the same Weaviate image as live. Until `helm list` names that version, "the same chart" cannot be checked.
- **Failover is not instant.** Node-monitor grace plus per-connection gRPC pinning means failed searches for tens of seconds. That number comes from the drill, not from here.
- **Client reconnect is unverified.** If the Weaviate client does not reconnect by itself, the API needs a retry on a broken connection before two copies help at all.
- **The swap window.** During step 4, for seconds, two visitors can see results from different corpora.
- **The backup is still on one disk** until a second home is chosen.
- **Other single points remain.** LiteLLM (item 5), the API and the pages (item 6), MinIO and Postgres are still single copies, each pinned to one disk. This ADR covers Weaviate only.
- **No backup exists today.** Until step 0 is done, a lost worker6 disk loses the only copy of the corpus. Rebuilding it would mean a full re-ingest.
