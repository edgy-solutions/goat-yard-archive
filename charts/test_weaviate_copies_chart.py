"""Chart side of two Weaviate copies (ADR-0016 option 1, 0.4.0).

Run: python test_weaviate_copies_chart.py   (from charts/; offline; needs helm and
`helm dependency build goat-yard-archive` first)

Part 1, the gya chart (always run):
- By default the API ConfigMap carries no WEAVIATE_COPIES, and the four single-copy
  settings are unchanged, so an upgrade with no new values changes nothing there.
- With a list of copies in values, the ConfigMap carries it as JSON that the API's
  own parser accepts, in the same order.
- The prod overlay sets no copies list (copy A does not exist yet).

Part 2, copy A's overlay on the upstream chart (run only when WEAVIATE_CHART names an
unpacked weaviate/weaviate chart; otherwise reported UNRUN and not counted):
- It renders into gya-weaviate-a with live's image tag and a node selector that
  names power group a and a single worker.
The check count is asserted at the end.
"""
import json
import os
import subprocess
import sys
import tempfile

try:
    import yaml
except ImportError:
    print("UNRUN  PyYAML is absent")
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
CHART = os.path.join(HERE, "goat-yard-archive")
sys.path.insert(0, os.path.dirname(HERE))
from backend import weaviate_copies  # noqa: E402

UPSTREAM = os.environ.get("WEAVIATE_CHART", "")
EXPECTED_CHECKS = 6 + (4 if UPSTREAM else 0)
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


def render(chart, values, extra_files=(), namespace=None):
    cmd = ["helm", "template", "rel", chart]
    cmd += STORED_SECRET_ARGS
    for v in list(values) + list(extra_files):
        cmd += ["-f", v]
    if namespace:
        cmd += ["--namespace", namespace]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, [d for d in yaml.safe_load_all(p.stdout) if d] if p.returncode == 0 else [], p.stderr


def api_config(docs):
    for d in docs:
        if d.get("kind") == "ConfigMap" and d["metadata"]["name"].endswith("-config"):
            return d.get("data") or {}
    return None


TEST = os.path.join(CHART, "values-test.yaml")
PROD = os.path.join(CHART, "values-frontend.yaml")

rc, docs, err = render(CHART, [TEST])
cfg = api_config(docs)
check("default: renders, with an API ConfigMap to look at", rc == 0 and cfg is not None, err)
cfg = cfg or {}
check("default: no WEAVIATE_COPIES, and the single-copy settings are still there",
      "WEAVIATE_COPIES" not in cfg and cfg.get("WEAVIATE_URL") == "http://weaviate.gya-test.svc.cluster.local",
      sorted(k for k in cfg if k.startswith("WEAVIATE")))

copies = [{"name": "b", "url": "http://weaviate.gya-test.svc.cluster.local:80",
           "grpc": "weaviate-grpc.gya-test.svc.cluster.local:50051"},
          {"name": "a", "url": "http://weaviate.gya-test-weaviate-a.svc.cluster.local:80",
           "grpc": "weaviate-grpc.gya-test-weaviate-a.svc.cluster.local:50051"}]
with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
    yaml.safe_dump({"api": {"env": {"WEAVIATE_COPIES": copies, "WEAVIATE_COPY_DEADLINE_S": "7"}}}, f)
    overlay = f.name
try:
    rc, docs, err = render(CHART, [TEST], [overlay])
finally:
    os.unlink(overlay)
cfg = api_config(docs) or {}
raw = cfg.get("WEAVIATE_COPIES", "")
check("a list in values renders as WEAVIATE_COPIES", rc == 0 and bool(raw), err or sorted(cfg))
try:
    parsed = weaviate_copies.copies_from_env({"WEAVIATE_COPIES": raw})
    got = [(c.name, c.http_host, c.grpc_host) for c in parsed]
except ValueError as e:
    got = "parser refused: %s" % e
check("the rendered value is accepted by the API's own parser, in order",
      got == [("b", "weaviate.gya-test.svc.cluster.local", "weaviate-grpc.gya-test.svc.cluster.local"),
              ("a", "weaviate.gya-test-weaviate-a.svc.cluster.local", "weaviate-grpc.gya-test-weaviate-a.svc.cluster.local")], got)
check("the per-copy deadline renders", cfg.get("WEAVIATE_COPY_DEADLINE_S") == "7", cfg.get("WEAVIATE_COPY_DEADLINE_S"))

rc, docs, err = render(CHART, [PROD])
cfg = api_config(docs) or {}
check("prod overlay: renders and sets no copies list yet", rc == 0 and "WEAVIATE_COPIES" not in cfg, err)

if UPSTREAM:
    overrides = os.path.join(HERE, "weaviate-overrides")
    rc, docs, err = render(UPSTREAM, [os.path.join(overrides, "values-transformers-cpu.yaml")],
                           [os.path.join(overrides, "values-copy-a.yaml")], namespace="gya-weaviate-a")
    sts = [d for d in docs if d.get("kind") == "StatefulSet"]
    check("copy A: the upstream chart renders one StatefulSet", rc == 0 and len(sts) == 1, err or len(sts))
    pod = sts[0]["spec"]["template"]["spec"] if sts else {}
    images = [c.get("image", "") for c in pod.get("containers", [])]
    check("copy A: runs live's Weaviate version", any(i.endswith(":1.34.0") for i in images), images)
    ns = pod.get("nodeSelector") or {}
    check("copy A: placed in power group a, on one named worker",
          ns.get("power-group") == "a" and bool(ns.get("kubernetes.io/hostname")), ns)
    check("copy A: the worker is still to be chosen (the placeholder stops scheduling)",
          ns.get("kubernetes.io/hostname") == "CHOOSE-A-POWER-GROUP-A-WORKER", ns)
else:
    print("UNRUN  part 2: set WEAVIATE_CHART to an unpacked weaviate/weaviate chart (not counted)")

print("checks run: %d   failures: %d" % (checks, len(failures)))
if checks != EXPECTED_CHECKS:
    print("CHECK COUNT MOVED: expected %d, ran %d." % (EXPECTED_CHECKS, checks))
sys.exit(1 if (failures or checks != EXPECTED_CHECKS) else 0)
