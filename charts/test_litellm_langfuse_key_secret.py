"""The chart reads LiteLLM's Langfuse secret key from a stored Secret (0.4.0).

Run: python test_litellm_langfuse_key_secret.py   (from charts/; offline; needs helm
and `helm dependency build goat-yard-archive` first)

What is checked, on `helm template` output:
- With no Secret named (values-test.yaml), LiteLLM renders with no
  LANGFUSE_SECRET_KEY at all, rather than an empty literal.
- With a Secret named, the LiteLLM container reads LANGFUSE_SECRET_KEY from that
  Secret and key; the reference is not optional; no env entry whose name says
  SECRET carries a literal value. A Secret name and key name found nowhere in
  the chart are used as given.
- With a Secret named and an empty key name, the chart refuses to render.
- A `litellm.langfuse.secretKey` value is refused, with LiteLLM on and off, and
  the refusal does not echo the value. A value that is not truthy (0) is refused too.
- The prod overlays (values-frontend.yaml, values-backend.yaml) render.
- The chart renders no Secret holding the key, in any state.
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
EXPECTED_CHECKS = 15
# A made-up marker, not a key: the refusal must not repeat what was passed.
PROBE_VALUE = "probe-not-a-key-41c9"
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


# The install line names the stored credential Secrets (the chart refuses to
# render without them). Stand-in names.
STORED_SECRET_ARGS = ["--set", "minio.existingSecret=test-only-minio-root",
                      "--set", "postgres.auth.existingSecret=test-only-postgres"]


def render(values="values-test.yaml", sets=()):
    cmd = ["helm", "template", "rel", CHART, "-f", os.path.join(CHART, values)]
    cmd += STORED_SECRET_ARGS
    for s in sets:
        cmd += ["--set", s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    docs = [d for d in yaml.safe_load_all(p.stdout) if d] if p.returncode == 0 else []
    return p.returncode, docs, p.stderr


def litellm_containers(docs):
    return [c for d in docs if d.get("kind") == "Deployment"
            and d["metadata"]["name"] == "litellm"
            for c in d["spec"]["template"]["spec"].get("containers", [])]


def key_env(c):
    return [e for e in c.get("env", []) if e.get("name") == "LANGFUSE_SECRET_KEY"]


def secrets_holding_key(docs):
    hits = []
    for d in docs:
        if d.get("kind") != "Secret":
            continue
        payload = (d.get("data") or {}) | (d.get("stringData") or {})
        if any(k.upper() == "LANGFUSE_SECRET_KEY" for k in payload):
            hits.append(d["metadata"]["name"])
    return hits


NAMED = ["litellm.langfuse.secretKeyFrom.existingSecret=gya-litellm-langfuse"]

# --- no Secret named --------------------------------------------------------------------------
rc, docs_off, err = render()
check("no Secret named: renders", rc == 0, err)
lc = litellm_containers(docs_off)
check("no Secret named: one LiteLLM container (the probe has a target)", len(lc) == 1, lc)
check("no Secret named: LANGFUSE_SECRET_KEY is absent, not an empty literal",
      len(lc) == 1 and not key_env(lc[0]), lc and key_env(lc[0]))

# --- Secret named -----------------------------------------------------------------------------
rc, docs_on, err = render(sets=NAMED)
check("Secret named: renders", rc == 0, err)
lc = litellm_containers(docs_on)
c = lc[0] if len(lc) == 1 else {}
env = key_env(c)
ref = env[0].get("valueFrom", {}).get("secretKeyRef", {}) if len(env) == 1 else {}
check("LANGFUSE_SECRET_KEY comes from the named Secret and key, not optional",
      ref.get("name") == "gya-litellm-langfuse" and ref.get("key") == "LANGFUSE_SECRET_KEY"
      and ref.get("optional") in (None, False), env)
check("no env entry whose name says SECRET carries a literal value",
      bool(c) and not any("SECRET" in e.get("name", "").upper() and "value" in e
                          for e in c.get("env", [])), c.get("env"))
# A Secret name and key name that occur nowhere in the chart: a template that
# hard-codes either one fails here.
rc, docs_odd, err = render(sets=["litellm.langfuse.secretKeyFrom.existingSecret=probe-secret-name-5e1",
                                 "litellm.langfuse.secretKeyFrom.secretKey=PROBE_KEY_NAME_5E1"])
lc = litellm_containers(docs_odd)
env = key_env(lc[0]) if len(lc) == 1 else []
ref = env[0].get("valueFrom", {}).get("secretKeyRef", {}) if len(env) == 1 else {}
check("a non-default Secret name and key name are used as given",
      rc == 0 and ref.get("name") == "probe-secret-name-5e1" and ref.get("key") == "PROBE_KEY_NAME_5E1",
      err or env)

# --- refusals ---------------------------------------------------------------------------------
rc, _, err = render(sets=NAMED + ["litellm.langfuse.secretKeyFrom.secretKey="])
check("Secret named, empty key name: refuses",
      rc != 0 and "litellm.langfuse.secretKeyFrom.secretKey must be set" in err, err)
rc, _, err = render(sets=["litellm.langfuse.secretKey=" + PROBE_VALUE])
check("a litellm.langfuse.secretKey value is refused, with the reason",
      rc != 0 and "litellm.langfuse.secretKey is no longer read" in err, err)
check("the refusal does not echo the value passed", PROBE_VALUE not in err, "value echoed")
rc, _, err = render(sets=["litellm.enabled=false", "litellm.langfuse.secretKey=" + PROBE_VALUE])
check("the value is refused with LiteLLM off too, without echo",
      rc != 0 and "litellm.langfuse.secretKey is no longer read" in err
      and PROBE_VALUE not in err, err)
rc, _, err = render(sets=["litellm.langfuse.secretKey=0"])
check("a value that is not truthy (0) is refused too",
      rc != 0 and "litellm.langfuse.secretKey is no longer read" in err, err)

# --- prod overlays ----------------------------------------------------------------------------
rc_f, docs_f, err_f = render(values="values-frontend.yaml")
check("values-frontend.yaml renders", rc_f == 0, err_f)
rc_b, docs_b, err_b = render(values="values-backend.yaml")
check("values-backend.yaml renders", rc_b == 0, err_b)

check("no rendered Secret holds the key, in any state",
      not (secrets_holding_key(docs_off) + secrets_holding_key(docs_on)
           + secrets_holding_key(docs_f) + secrets_holding_key(docs_b)),
      secrets_holding_key(docs_on) + secrets_holding_key(docs_f))

print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
