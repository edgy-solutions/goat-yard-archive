# What the parity tool reads: the fixed field list

`tools/parity_test_live.py` compares the running test site with the running live site.
It reads only the fields on this list, and a value is shown only when it obeys its field's rule.
Ruling 20261222e: "the fixed, reviewed field list, each field with a rule for what its value may be;
nothing outside the list is fetched for printing or writing." The tool's tests check that the tool's
own table and this page say the same thing.

## How the fields are fetched

There is one fixed kubectl template per kind, and it prints only the fields below.
It is a go-template, not a jsonpath, because a go-template can quote every value with `%q`.
jsonpath prints a value unquoted, so a value holding a line break could forge another field's line.
A second call per object reads `.metadata.managedFields` as JSON. That records which fields exist and
who set them, and no values (see "Structure" below).

A value that breaks its rule is never shown, and the run ends with exit 3, naming the field and the rule.
A name (a container, env, data key or label key) that breaks the name rule is handled the same way:
the name and the value at that path are both withheld, and the pair is counted once.

## The rules

| Rule | A value may be |
|---|---|
| INT(lo,hi) | decimal digits only, no sign, between lo and hi |
| QTY | a Kubernetes quantity: digits, an optional decimal part, an optional suffix from m k M G T P E Ki Mi Gi Ti Pi Ei; at most 16 characters |
| IMAGE | an image reference: an optional registry from {ghcr.io, quay.io, docker.io} (none means Docker Hub; a first path part holding a dot is read as a registry, as Docker reads it, so `other.example/x` breaks the rule), path parts of lower-case letters, digits and single `.` `_` `-` separators, an optional tag of up to 128 letters, digits, `.` `_` `-` (not starting with `.` or `-`), an optional `@sha256:` and 64 hex digits |
| PROTO | one of TCP, UDP, SCTP |
| SVCTYPE | one of ClusterIP, NodePort, LoadBalancer |
| PORTNAME | 1–15 lower-case letters, digits and `-`, not starting or ending with `-` |
| LABEL | a Kubernetes label value: up to 63 letters, digits, `.` `_` `-`, starting and ending with a letter or digit, or empty |
| FLAG | empty, or one of 0 1 true false yes no on off (any case) |
| ENVNAME | one of production, development, staging, test |
| INADDR | `http://` or `https://`, then an in-cluster host (below), an optional `:` port 1–65535, an optional path of letters, digits and `/` `.` `_` `-`; no user name or password, no `?` query, no `#` fragment |
| INHOST | an in-cluster host alone: one DNS label (`litellm-service`), or DNS labels ending in `.svc` or `.svc.cluster.local`, or a 192.168.x.y address |
| SECONDS | 1–4 digits, optionally `.` and 1–3 digits |

A name (container name, env name, ConfigMap key, label key, list-item key) is shown when it is
1–128 characters of letters, digits and `.` `_` `/` `-`. Otherwise the whole path is withheld and the run
ends with exit 3.

## The fields

**Deployment and StatefulSet** (every one the plan reads):

| Field | Rule |
|---|---|
| `.spec.replicas` | INT(0,100) |
| `.metadata.labels.<key>`, `.spec.selector.matchLabels.<key>`, `.spec.template.metadata.labels.<key>` | LABEL |
| `containers[<name>].image`, `initContainers[<name>].image` | IMAGE |
| `containers[<name>].resources.{requests,limits}.{cpu,memory,ephemeral-storage}` (and the same for initContainers) | QTY |
| `containers[<name>].ports[<containerPort>/<protocol>].containerPort` | INT(1,65535) |
| `containers[<name>].ports[<containerPort>/<protocol>].protocol` | PROTO |
| `containers[<name>].ports[<containerPort>/<protocol>].name` | PORTNAME |
| `containers[<name>].env[<NAME>].value`, only for a NAME in the ConfigMap key list below | that key's rule |
| StatefulSet `.spec.volumeClaimTemplates[<name>].spec.resources.requests.storage` | QTY |

`containers[...]` is short for `.spec.template.spec.containers[...]`. An env entry that takes its value
from a Secret or ConfigMap (`valueFrom`) has no `.value`, and only its name is seen.

**ConfigMap**: `.data.<KEY>`, only for these keys, in any ConfigMap the plan reads:

| Key | Rule |
|---|---|
| APP_ENV, LANGFUSE_TRACING_ENVIRONMENT | ENVNAME |
| GYA_DEBUG_STAGES, GILL_STRUCTURED_ANSWER | FLAG |
| WEAVIATE_URL, MINIO_HTTP_ENDPOINT, LITELLM_PROXY_URL | INADDR |
| WEAVIATE_GRPC_HOST | INHOST |
| WEAVIATE_PORT, WEAVIATE_GRPC_PORT | INT(1,65535) |
| LITELLM_EMBED_CONNECT_TIMEOUT_S, LITELLM_EMBED_READ_TIMEOUT_S | SECONDS |
| `.metadata.labels.<key>` | LABEL |

These keys are read for their presence only and their values never: LANGFUSE_BASE_URL,
LANGFUSE_PUBLIC_KEY, CLERK_ISSUER, VITE_CLERK_PUBLISHABLE_KEY, and every key of every other ConfigMap
(LiteLLM's config.yaml, MinIO's scripts). DATABASE_URL is declared on the Secret, and Secrets are never read.
The daily-limit key joins this list, with its own rule, when #15 renders it.

**Service**:

| Field | Rule |
|---|---|
| `.spec.type` | SVCTYPE |
| `.metadata.labels.<key>`, `.spec.selector.<key>` | LABEL |
| `.spec.ports[<port>/<protocol>].port` | INT(1,65535) |
| `.spec.ports[<port>/<protocol>].targetPort` | INT(1,65535) or PORTNAME |
| `.spec.ports[<port>/<protocol>].protocol` | PROTO |
| `.spec.ports[<port>/<protocol>].name` | PORTNAME |

`.spec.clusterIP` and `nodePort` are set by the server and are not on the list.

## Structure (everything else)

From `.metadata.managedFields`, the tool takes the set of every field path (key names only, never values)
except: any path under `.metadata` other than `.metadata.labels` and `.metadata.annotations`; any path under
`.status`; and the server-set paths it already drops
(`.spec.clusterIP(s)`, the pod template's annotations and creationTimestamp, and the defaulted Service fields).
Annotation keys are read as structure only, never values, exactly like labels. Top-level fields such as a
ConfigMap's `immutable` are kept.
A list item is named by its merge key: an env name, a container name, `<port>/<protocol>`, or a mount path.
A list item keyed by anything else (for example a `hostAliases` item keyed by ip), and a member of a
set-valued list, is named `(member D)`, where D is 12 hex digits of an HMAC keyed with a per-run salt.
The same member on both sites gets the same name within one run; no value is shown, and the digests differ
from run to run.
A path present on one site and not the other is a difference.
The managers, operations and times of non-helm writes after helm's last write are the DRIFT rows, as today.

## What this gives up (also at the top of the tool's own help text)

1. **A changed value outside the list is not seen.** Examples: an args string, a probe path, ConfigMap text
   that is not on the list. Only a field that was added or removed is seen.
2. **kubectl still holds whole objects.** kubectl, the process, receives each whole object in memory on this
   machine. Only the template's fields leave it, and nothing else is printed or written. The tool already
   does this today for every object it reads.

Also stated: a list item's merge key (an env name, a container name, a port/protocol, a mount path) is shown,
as it is today. A list item keyed by anything but those four kinds is named by a per-run digest.
An image tag is shown if it fits the reference grammar, whatever its letters.
An INADDR host and a LABEL value that obey their rule are shown in full, whatever their letters, as an image
tag is.
An image from a registry not on the list is withheld on both sites, so a tag difference there cannot be read.
A declared difference is matched by path only, so any value at that path passes (it is listed as declared).
An object that repeats one listed field (a duplicate env name or port) is a read fault, exit 2, and is not
compared.
