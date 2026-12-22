"""Born-tests for item 6 and RULING_20261220k: placement of the public-facing parts.

    python charts/test_public_placement.py

Needs helm, PyYAML and the chart's dependencies (`helm dependency build
charts/goat-yard-archive`): the MinIO subchart is part of every values-frontend
render. Exit 2 means the checks did not run, which is never a pass.

What is asserted, on the RENDER (never on a values file alone):
  - prod (values-frontend.yaml) and gya-test (values-frontend.yaml then
    values-test.yaml) run two copies each of the API and the pages, and prod two
    of the tunnel; the copies are required to sit on different nodes AND in
    different power groups, and the anti-affinity selector matches the pods'
    own labels (a selector that matches nothing separates nothing);
  - with two copies a rollout removes the old pod first (maxSurge 0) and a
    PodDisruptionBudget keeps one copy through a drain; with one copy neither
    renders, so a single copy never blocks a drain;
  - the network=dmz restriction is OFF by default and in prod, and turning
    dmz.enabled on adds the selector and the toleration to all three;
  - the API reads its OWN nodeSelector (the template used to read the pages');
  - MinIO keeps its dmz lines (it is held on worker5 by its volume anyway).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import traceback

try:
    import yaml
except ImportError:  # reported as UNRUN below
    yaml = None

_CHART = os.path.join(os.path.dirname(os.path.abspath(__file__)), "goat-yard-archive")
PROD = ["values-frontend.yaml"]
GYA_TEST = ["values-frontend.yaml", "values-test.yaml"]
PUBLIC = ("api", "ui", "cloudflared")
DMZ_TOL = {"key": "network", "operator": "Equal", "value": "dmz", "effect": "NoSchedule"}


# The install line names the stored credential Secrets (from #7 on the chart
# refuses to render without them). Stand-in names; before #7 they are unread.
STORED_SECRET_ARGS = ["--set", "minio.existingSecret=test-only-minio-root",
                      "--set", "postgres.auth.existingSecret=test-only-postgres"]


def _render(values, sets=()):
    cmd = ["helm", "template", "rel", _CHART]
    cmd += STORED_SECRET_ARGS
    for v in values:
        cmd += ["-f", os.path.join(_CHART, v)]
    for s in sets:
        cmd += ["--set", s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise AssertionError("helm template failed:\n%s" % p.stderr)
    return [d for d in yaml.safe_load_all(p.stdout) if d]


def _get(docs, kind, name):
    hits = [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name]
    assert len(hits) == 1, "%s/%s rendered %d times" % (kind, name, len(hits))
    return hits[0]


def _has(docs, kind, name):
    return any(d["kind"] == kind and d["metadata"]["name"] == name for d in docs)


def _required_terms(dep):
    ps = dep["spec"]["template"]["spec"]
    return (ps.get("affinity", {}).get("podAntiAffinity", {})
            .get("requiredDuringSchedulingIgnoredDuringExecution", []))


def _matches(selector_labels, pod_labels):
    return all(pod_labels.get(k) == v for k, v in selector_labels.items())


def _assert_two_copies_spread(docs, name):
    dep = _get(docs, "Deployment", "gya-frontend-" + name)
    assert dep["spec"]["replicas"] == 2, (name, dep["spec"]["replicas"])
    pod_labels = dep["spec"]["template"]["metadata"]["labels"]
    terms = _required_terms(dep)
    keys = sorted(t["topologyKey"] for t in terms)
    assert keys == ["kubernetes.io/hostname", "power-group"], (name, keys)
    for t in terms:
        sel = t["labelSelector"]["matchLabels"]
        assert sel and _matches(sel, pod_labels), (
            "%s: anti-affinity selector %s does not match the pods' labels %s, so it separates nothing"
            % (name, sel, pod_labels))
    ps = dep["spec"]["template"]["spec"]
    assert "preferredDuringSchedulingIgnoredDuringExecution" not in ps["affinity"]["podAntiAffinity"], name
    ru = dep["spec"].get("strategy", {}).get("rollingUpdate")
    assert dep["spec"]["strategy"]["type"] == "RollingUpdate" and ru == {"maxSurge": 0, "maxUnavailable": 1}, (name, dep["spec"].get("strategy"))
    pdb = _get(docs, "PodDisruptionBudget", "gya-frontend-" + name)
    assert pdb["spec"]["minAvailable"] == 1, (name, pdb["spec"])
    assert _matches(pdb["spec"]["selector"]["matchLabels"], pod_labels), (name, pdb["spec"]["selector"])


def _assert_no_dmz(dep):
    ps = dep["spec"]["template"]["spec"]
    assert "network" not in (ps.get("nodeSelector") or {}), (dep["metadata"]["name"], ps.get("nodeSelector"))
    assert DMZ_TOL not in (ps.get("tolerations") or []), (dep["metadata"]["name"], ps.get("tolerations"))


def _assert_dmz(dep):
    ps = dep["spec"]["template"]["spec"]
    assert (ps.get("nodeSelector") or {}).get("network") == "dmz", (dep["metadata"]["name"], ps.get("nodeSelector"))
    assert DMZ_TOL in (ps.get("tolerations") or []), (dep["metadata"]["name"], ps.get("tolerations"))


def test_prod_runs_two_spread_copies_of_api_pages_and_tunnel():
    docs = _render(PROD)
    for name in PUBLIC:
        _assert_two_copies_spread(docs, name)


def test_gya_test_runs_two_spread_copies_of_api_and_pages():
    """gya-test is where this is proven, so it must render the same shape."""
    docs = _render(GYA_TEST)
    for name in ("api", "ui"):
        _assert_two_copies_spread(docs, name)
    assert not _has(docs, "Deployment", "gya-frontend-cloudflared"), "gya-test renders a tunnel"


def test_dmz_restriction_is_off_in_prod_and_gya_test():
    for frame in (PROD, GYA_TEST):
        docs = _render(frame)
        for name in PUBLIC:
            if _has(docs, "Deployment", "gya-frontend-" + name):
                _assert_no_dmz(_get(docs, "Deployment", "gya-frontend-" + name))


def test_dmz_restriction_is_off_by_default():
    """The chart default, not only the prod overlay: a fresh values.yaml render
    with the tunnel on carries no dmz lines either."""
    # From #31 the tunnel needs the name of its stored token Secret.
    docs = _render(["values.yaml"], sets=["cloudflared.enabled=true",
                                          "cloudflared.tunnelToken.existingSecret=test-only-tunnel"])
    deps = [d for d in docs if d["kind"] == "Deployment" and d["metadata"]["name"].endswith(("-api", "-ui", "-cloudflared"))]
    assert len(deps) == 3, [d["metadata"]["name"] for d in deps]
    for d in deps:
        _assert_no_dmz(d)


def test_dmz_enabled_restricts_all_three():
    """The setting is kept for when the DMZ exists; it must still work."""
    docs = _render(PROD, sets=["dmz.enabled=true"])
    for name in PUBLIC:
        _assert_dmz(_get(docs, "Deployment", "gya-frontend-" + name))


def test_dmz_enabled_keeps_a_components_own_selector():
    docs = _render(PROD, sets=["dmz.enabled=true", "api.nodeSelector.disk=ssd"])
    sel = _get(docs, "Deployment", "gya-frontend-api")["spec"]["template"]["spec"]["nodeSelector"]
    assert sel == {"network": "dmz", "disk": "ssd"}, sel


def test_api_reads_its_own_node_selector_not_the_pages():
    docs = _render(PROD, sets=["ui.nodeSelector.only=ui"])
    api = _get(docs, "Deployment", "gya-frontend-api")["spec"]["template"]["spec"]
    ui = _get(docs, "Deployment", "gya-frontend-ui")["spec"]["template"]["spec"]
    assert ui.get("nodeSelector") == {"only": "ui"}, ui.get("nodeSelector")
    assert "nodeSelector" not in api, ("the API took the pages' selector", api.get("nodeSelector"))
    docs = _render(PROD, sets=["api.nodeSelector.only=api"])
    api = _get(docs, "Deployment", "gya-frontend-api")["spec"]["template"]["spec"]
    assert api.get("nodeSelector") == {"only": "api"}, api.get("nodeSelector")


def test_one_copy_renders_no_spread_no_strategy_no_pdb():
    """With one copy, minAvailable 1 would block every drain, and a required
    spread has nothing to separate."""
    docs = _render(PROD, sets=["api.replicaCount=1", "ui.replicaCount=1", "cloudflared.replicaCount=1"])
    for name in PUBLIC:
        dep = _get(docs, "Deployment", "gya-frontend-" + name)
        assert dep["spec"]["replicas"] == 1, name
        assert not _required_terms(dep), name
        assert "strategy" not in dep["spec"], (name, dep["spec"].get("strategy"))
        assert not _has(docs, "PodDisruptionBudget", "gya-frontend-" + name), name


def test_minio_keeps_its_dmz_lines():
    docs = _render(PROD)
    _assert_dmz(_get(docs, "Deployment", "gya-frontend-minio"))


EXPECTED_TEST_COUNT = 9

if __name__ == "__main__":
    if shutil.which("helm") is None:
        print("UNRUN  helm is not on PATH -- these checks did not run")
        sys.exit(2)
    if yaml is None:
        print("UNRUN  PyYAML absent -- these checks did not run")
        sys.exit(2)
    if not os.path.isdir(os.path.join(_CHART, "charts")):
        print("UNRUN  chart dependencies absent -- run `helm dependency build %s`" % _CHART)
        sys.exit(2)
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  expected %d tests, collected %d" % (EXPECTED_TEST_COUNT, len(tests)))
        sys.exit(1)
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("  ok    %s" % name)
        except KeyboardInterrupt:
            raise
        except BaseException:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    print("")
    print("%d/%d passed" % (len(tests) - failed, len(tests)))
    sys.exit(1 if failed else 0)
