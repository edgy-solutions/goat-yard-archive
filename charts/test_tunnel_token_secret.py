"""The chart reads the Cloudflare tunnel token from a stored Secret (0.4.0).

Run: python test_tunnel_token_secret.py   (from charts/; offline; needs helm and
`helm dependency build goat-yard-archive` first)

What is checked, on `helm template` output:
- With the tunnel off (values-test.yaml), no cloudflared Deployment renders.
- With it on and a Secret named, the cloudflared container reads TUNNEL_TOKEN from
  that Secret and key; the reference is not optional; no `--token` reaches its args
  and no env entry carries a literal value.
- With it on and no Secret named, the chart refuses to render, and says why.
- A `cloudflared.token` value is refused, and the refusal does not echo the value.
- The prod overlay (values-frontend.yaml) renders and names a Secret.
- The chart renders no Secret holding the token, in any state.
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
EXPECTED_CHECKS = 14
# A made-up marker, not a token: the refusal must not repeat what was passed.
PROBE_VALUE = "probe-not-a-token-7f3a"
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


def render(values="values-test.yaml", sets=()):
    cmd = ["helm", "template", "rel", CHART, "-f", os.path.join(CHART, values)]
    cmd += STORED_SECRET_ARGS
    for s in sets:
        cmd += ["--set", s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    docs = [d for d in yaml.safe_load_all(p.stdout) if d] if p.returncode == 0 else []
    return p.returncode, docs, p.stderr


def tunnel_containers(docs):
    return [c for d in docs if d.get("kind") == "Deployment"
            and d["metadata"]["name"].endswith("-cloudflared")
            for c in d["spec"]["template"]["spec"].get("containers", [])]


def secrets_holding_token(docs):
    hits = []
    for d in docs:
        if d.get("kind") != "Secret":
            continue
        payload = (d.get("data") or {}) | (d.get("stringData") or {})
        if any("TUNNEL" in k.upper() or k.lower() == "token" for k in payload):
            hits.append(d["metadata"]["name"])
    return hits


ON = ["cloudflared.enabled=true"]
NAMED = ON + ["cloudflared.tunnelToken.existingSecret=gya-cloudflared-tunnel"]

# --- tunnel off -------------------------------------------------------------------------------
rc, docs_off, err = render()
check("tunnel off: renders", rc == 0, err)
check("tunnel off: no cloudflared Deployment", not tunnel_containers(docs_off))

# --- tunnel on, Secret named ------------------------------------------------------------------
rc, docs_on, err = render(sets=NAMED)
check("tunnel on + Secret named: renders", rc == 0, err)
tc = tunnel_containers(docs_on)
check("tunnel on + Secret named: one cloudflared container (the probe has a target)", len(tc) == 1, tc)
c = tc[0] if tc else {}
env = [e for e in c.get("env", []) if e.get("name") == "TUNNEL_TOKEN"]
ref = env[0].get("valueFrom", {}).get("secretKeyRef", {}) if len(env) == 1 else {}
check("TUNNEL_TOKEN comes from the named Secret and key, not optional",
      ref.get("name") == "gya-cloudflared-tunnel" and ref.get("key") == "TUNNEL_TOKEN"
      and ref.get("optional") in (None, False), env)
check("no env entry in the tunnel container carries a literal value",
      bool(c) and not any("value" in e for e in c.get("env", [])), c.get("env"))
args = c.get("args", [])
check("args still run the tunnel, with no --token",
      args[:3] == ["tunnel", "--no-autoupdate", "run"] and not any("token" in a.lower() for a in args), args)

# --- refusals ---------------------------------------------------------------------------------
rc, _, err = render(sets=ON)
check("tunnel on, no Secret named: refuses, naming the setting",
      rc != 0 and "cloudflared.tunnelToken.existingSecret must name the Secret" in err, err)
rc, _, err = render(sets=NAMED + ["cloudflared.tunnelToken.secretKey="])
check("tunnel on, empty key name: refuses", rc != 0 and "secretKey must be set" in err, err)
rc, _, err = render(sets=NAMED + ["cloudflared.token=" + PROBE_VALUE])
check("a cloudflared.token value is refused, with the reason",
      rc != 0 and "cloudflared.token is no longer read" in err, err)
check("the refusal does not echo the value passed", PROBE_VALUE not in err, "value echoed")

# --- prod overlay -----------------------------------------------------------------------------
rc, docs_prod, err = render(values="values-frontend.yaml")
check("values-frontend.yaml renders", rc == 0, err)
pc = tunnel_containers(docs_prod)
pref = [e.get("valueFrom", {}).get("secretKeyRef", {}) for c2 in pc for e in c2.get("env", [])
        if e.get("name") == "TUNNEL_TOKEN"]
check("values-frontend.yaml: the tunnel reads its token from a named Secret",
      len(pc) == 1 and len(pref) == 1 and bool(pref[0].get("name")), pref)

check("no rendered Secret holds the token, in any state",
      not (secrets_holding_token(docs_off) + secrets_holding_token(docs_on) + secrets_holding_token(docs_prod)),
      secrets_holding_token(docs_on) + secrets_holding_token(docs_prod))

print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
