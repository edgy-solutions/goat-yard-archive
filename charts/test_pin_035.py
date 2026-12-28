"""Born-tests for the 0.3.5 pin PR's chart properties (RULING_20261220x items 1 and 3).

    python -B charts/test_pin_035.py

Shells out to `helm template` (no cluster is contacted). Needs the chart's
dependencies built (`helm dependency build charts/goat-yard-archive`).

1. Production keeps the structured-answer flag at the value the live API
   process runs with. Witnessed 2026-12-20 21:31 CST: the live ConfigMap holds
   "1", and the running pod's own log shows the structured branch taken
   ("[structured] mode=" lines, printed only inside it). Ruling 20x: 0.3.5 must
   not change how visitors' answers are made.
2. LiteLLM rolls surge-first with a readiness probe on its own readiness route.
3. SEARCH_CHECK_CACHE_S: production renders "240" and gya-test "1" (RULING_20261220y item 3).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
_CHART = os.path.join(_HERE, "goat-yard-archive")
EXPECTED_TEST_COUNT = 6
LIVE_STRUCTURED_FLAG = "1"


def _docs(values):
    p = subprocess.run(["helm", "template", "gya-frontend", _CHART, "-f", os.path.join(_CHART, values)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise AssertionError("helm template failed:\n" + p.stderr)
    import yaml
    return [d for d in yaml.safe_load_all(p.stdout) if d]


def _find(docs, kind, name):
    hits = [d for d in docs if d.get("kind") == kind and d["metadata"]["name"] == name]
    assert len(hits) == 1, (kind, name, len(hits))
    return hits[0]


def _api_config(docs):
    hits = [d for d in docs if d.get("kind") == "ConfigMap" and d["metadata"]["name"].endswith("-config")
            and "GILL_STRUCTURED_ANSWER" in (d.get("data") or {})]
    assert len(hits) == 1, len(hits)
    return hits[0]["data"]


PROD = None
TEST = None


def _load():
    global PROD, TEST
    if PROD is None:
        PROD = _docs("values-frontend.yaml")
        TEST = _docs("values-test.yaml")


def test_prod_structured_flag_equals_live():
    _load()
    assert _api_config(PROD)["GILL_STRUCTURED_ANSWER"] == LIVE_STRUCTURED_FLAG


def _litellm_checks(docs):
    dep = _find(docs, "Deployment", "litellm")
    spec = dep["spec"]
    assert spec["replicas"] == 1
    assert spec["strategy"] == {"type": "RollingUpdate",
                                "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}}, spec.get("strategy")
    c = [x for x in spec["template"]["spec"]["containers"] if x["name"] == "litellm"]
    assert len(c) == 1
    rp = c[0].get("readinessProbe")
    assert rp is not None, "no readiness probe"
    assert rp["httpGet"] == {"path": "/health/readiness", "port": 4000}, rp
    assert c[0]["ports"][0]["containerPort"] == 4000
    assert rp["periodSeconds"] <= 5 and rp["failureThreshold"] >= 2


def test_prod_litellm_probe_and_surge_first():
    _load()
    _litellm_checks(PROD)


def test_test_litellm_probe_and_surge_first():
    _load()
    _litellm_checks(TEST)


def test_probe_can_be_switched_off():
    p = subprocess.run(["helm", "template", "gya-frontend", _CHART, "-f", os.path.join(_CHART, "values-frontend.yaml"),
                        "--set", "litellm.readinessProbe.enabled=false"], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    import yaml
    dep = [d for d in yaml.safe_load_all(p.stdout) if d and d.get("kind") == "Deployment"
           and d["metadata"]["name"] == "litellm"][0]
    assert "readinessProbe" not in dep["spec"]["template"]["spec"]["containers"][0]


def test_search_check_cache_prod_240_test_1():
    _load()
    assert _api_config(PROD)["SEARCH_CHECK_CACHE_S"] == "240"
    assert _api_config(TEST)["SEARCH_CHECK_CACHE_S"] == "1"


def test_api_deployment_reads_the_config_it_checks():
    # Precondition for the two ConfigMap tests: the API takes its env from that ConfigMap.
    _load()
    for docs in (PROD, TEST):
        api = [d for d in docs if d.get("kind") == "Deployment" and d["metadata"]["name"].endswith("-api")]
        assert len(api) == 1
        refs = [e.get("configMapRef", {}).get("name") for e in api[0]["spec"]["template"]["spec"]["containers"][0]["envFrom"]]
        cfg = [d["metadata"]["name"] for d in docs if d.get("kind") == "ConfigMap"
               and "GILL_STRUCTURED_ANSWER" in (d.get("data") or {})]
        assert cfg[0] in refs, (cfg, refs)


if __name__ == "__main__":
    if shutil.which("helm") is None:
        print("UNRUN  helm is not on PATH -- these checks did not run")
        sys.exit(2)
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("expected %d tests, found %d" % (EXPECTED_TEST_COUNT, len(tests)))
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
