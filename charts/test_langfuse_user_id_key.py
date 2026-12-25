"""The chart's wiring of the key for anonymous visitors' Langfuse user id (0.4.0).

Run: python test_langfuse_user_id_key.py   (from charts/; offline; needs helm and
`helm dependency build goat-yard-archive` first)

What is checked, on `helm template` output:
- With no existingSecret, the API container has no LANGFUSE_USER_ID_KEY at all, so
  the API sends "anon" and says so at start-up.
- With existingSecret set, the API container reads the key from that Secret and
  key, and the reference is not optional, so a missing Secret stops the pod.
- The chart renders no Secret holding the key, in either state. The chart's own
  Secret object (…-secrets) does not gain the key.
- Only the API container gets it.
The check count is asserted at the end.
"""
import os
import subprocess
import sys

try:
    import yaml
except ImportError:
    print("UNRUN  PyYAML is absent")
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
CHART = os.path.join(HERE, "goat-yard-archive")
EXPECTED_CHECKS = 9
checks, failures = 0, []


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(("   PASS  " if ok else "   FAIL  ") + name + ("" if ok else " -- " + str(detail)[:300]))
    if not ok:
        failures.append(name)


if not os.path.isdir(os.path.join(CHART, "charts")):
    print("UNRUN  chart dependencies absent -- run `helm dependency build %s`" % CHART)
    sys.exit(2)


# The install line names the stored credential Secrets (from #7 on the chart
# refuses to render without them). Stand-in names; before #7 they are unread.
STORED_SECRET_ARGS = ["--set", "minio.existingSecret=test-only-minio-root",
                      "--set", "postgres.auth.existingSecret=test-only-postgres"]


def render(sets=()):
    cmd = ["helm", "template", "rel", CHART, "-f", os.path.join(CHART, "values-test.yaml")]
    cmd += STORED_SECRET_ARGS
    for s in sets:
        cmd += ["--set", s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, [d for d in yaml.safe_load_all(p.stdout) if d] if p.returncode == 0 else [], p.stderr


def containers(docs):
    out = {}
    for d in docs:
        if d.get("kind") == "Deployment":
            for c in d["spec"]["template"]["spec"].get("containers", []):
                out[(d["metadata"]["name"], c["name"])] = c
    return out


def key_envs(docs):
    return {k: [e for e in c.get("env", []) if e.get("name") == "LANGFUSE_USER_ID_KEY"]
            for k, c in containers(docs).items()}


def secrets_holding_key(docs):
    return [d["metadata"]["name"] for d in docs if d.get("kind") == "Secret"
            and "LANGFUSE_USER_ID_KEY" in (d.get("data") or {}) | (d.get("stringData") or {})]


# --- no key set -------------------------------------------------------------------------------
rc, docs, err = render()
check("default renders", rc == 0, err)
envs = key_envs(docs)
check("default: there is an API container to look at (the probe has a target)",
      any(name.endswith("-api") for name, _ in envs), sorted(envs))
check("default: no container gets LANGFUSE_USER_ID_KEY", not any(envs.values()), envs)

# --- key set ----------------------------------------------------------------------------------
rc, docs, err = render(["api.langfuseUserIdKey.existingSecret=gya-langfuse-user-id-key"])
check("existingSecret set renders", rc == 0, err)
envs = key_envs(docs)
api = [v for (name, _), v in envs.items() if name.endswith("-api")]
check("existingSecret set: the API container reads the key", len(api) == 1 and len(api[0]) == 1, envs)
ref = api[0][0].get("valueFrom", {}).get("secretKeyRef", {}) if api and api[0] else {}
check("existingSecret set: from the named Secret and key, not optional",
      ref.get("name") == "gya-langfuse-user-id-key" and ref.get("key") == "LANGFUSE_USER_ID_KEY"
      and ref.get("optional") in (None, False) and "value" not in api[0][0], ref)
check("existingSecret set: no other container gets it",
      sum(len(v) for (name, _), v in envs.items() if not name.endswith("-api")) == 0, envs)
check("no rendered Secret holds the key, in either state",
      not secrets_holding_key(docs) and not secrets_holding_key(render()[1]), secrets_holding_key(docs))

rc, _, err = render(["api.langfuseUserIdKey.existingSecret=gya-langfuse-user-id-key",
                     "api.langfuseUserIdKey.secretKey="])
check("existingSecret set with an empty key name refuses to render", rc != 0 and "secretKey must be set" in err, err)

print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
