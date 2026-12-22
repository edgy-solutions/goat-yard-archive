# Placeholder credentials in the chart: what they were, and where credentials come from now

Recorded 2026-12-20 (rulings 20f item 3 and 20g).

## The MinIO root password was a placeholder, never the live value

Up to release 0.3.4, `charts/goat-yard-archive/values.yaml` and
`values-frontend.yaml` held a literal `minio.rootUser` and `minio.rootPassword`.
**It was a placeholder. It was never the live value**: the live MinIO secret is
different (Chris, 2026-12-20). There is nothing to rotate. It was removed only so
that it stops being reported. If a scanner or a reader finds it in git history,
this note is the answer: it is a dummy, already known, no action needed.

## Where credentials come from now

The chart has no default credential and reads no credential from a values file.
`templates/credentials-required.yaml` stops the render with a plain message when a
needed Secret is not named, and also when a literal password is put back in values.

| Credential | Read from | Keys | Needed when |
|---|---|---|---|
| MinIO root user and password | the Secret named by `minio.existingSecret` (minio-5.3.0's own option) | `rootUser`, `rootPassword` | `minio.enabled` |
| Postgres password | the Secret named by `postgres.auth.existingSecret` | `postgres.auth.existingSecretPasswordKey`, default `password` | `postgres.enabled` or `api.enabled` |

The Postgres server reads `POSTGRES_PASSWORD` from that Secret. The API reads it
too, and its `DATABASE_URL` is assembled in the container's environment
(`postgresql://<user>:$(POSTGRES_PASSWORD)@<host>:5432/<db>`), so the chart-built
`<release>-secrets` no longer carries a database URL. A Secret is per namespace:
the API's namespace needs its own copy of the Postgres Secret.

## The Postgres placeholder

`postgres.auth.password` in `values.yaml` and `values-backend.yaml`, and
`POSTGRES_PASSWORD` in `docker-compose.yml`, held one shared literal placeholder.
They are removed the same way (compose now refuses to start without
`POSTGRES_PASSWORD` set). Postgres reads `POSTGRES_PASSWORD` only when it first
creates its data directory, so the Secret must hold the password the live database
already has. This note does not say whether that is the placeholder; the operator
knows.

## Looked at and left as they are

- `charts/weaviate-overrides/values-transformers-cpu.yaml`, `backups.s3.envSecrets`:
  the two `AWS_*` values are the **name** of a Secret (`weaviate-backup-s3-creds`),
  not credentials. The commented `kubectl create secret` lines above them use
  angle-bracket placeholders.
- `api.env.OPENROUTER_API_KEY`, `OPENROUTER_API_KEY_ANON`, `LANGFUSE_SECRET_KEY`,
  `api.auth.clerkWebhookSecret`, `litellm.langfuse.secretKey`, the cloudflared
  token: empty by default, filled from the operator's private values overlay.
  These are not placeholders.
- Commented `# OPENROUTER_API_KEY: ...` lines: an ellipsis, not a value.
- minio-5.3.0's own default `users:` list creates a console user with the upstream
  chart's example password. `values-frontend.yaml` overrides it with `users: []`, so
  a production or test frontend install does not create it. An install from
  `values.yaml` alone with MinIO enabled still would. Left alone per the 2026-10-25
  ruling recorded beside it.
- `backend/database.py` falls back to a local development URL when `DATABASE_URL` is
  unset. It is not in the chart, and the chart always sets `DATABASE_URL`.
