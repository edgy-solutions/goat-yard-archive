"""Born-tests for RULING_20261220o item 1: daily search limits divided per copy.

    python charts/test_daily_limits.py

Needs helm, PyYAML and the chart's dependencies (`helm dependency build
charts/goat-yard-archive`). Exit 2 means the checks did not run, which is never
a pass.

Why: the limiter (slowapi) counts in memory, per api process. With two copies
each allowing the whole daily limit, a visitor could get twice the limit, and
each search is a paid hosted-model call. The chart now takes the limits as
site-wide TOTALS (api.dailyLimits) and gives each copy total / replicaCount,
rounded down.

What is asserted, on the RENDER (never on a values file alone):
  - prod (two copies) renders 5/day anonymous and 50/day signed-in;
  - gya-test renders 10/day anonymous (its total is 20, for the acceptance
    gate's 8 searches from one address) and 50/day signed-in;
  - one copy renders the totals unchanged, 10/day and 100/day;
  - for 1..5 copies the copies together never exceed the total, and the share
    is the largest that does not (rounding down, not up, not to a constant);
  - a total smaller than the number of copies FAILS the render, naming which
    limit, rather than giving a copy 0 (which would refuse every search);
  - the ConfigMap keys are exactly the environment names backend/main.py reads
    in the /api/search limit decorators (read with ast from the source, so a
    rename on either side is caught);
  - changing a total changes the api pod's config checksum, so the copies roll
    and pick the new value up (envFrom is read once, at container start).
"""
from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import traceback

try:
    import yaml
except ImportError:  # reported as UNRUN below
    yaml = None

_HERE = os.path.dirname(os.path.abspath(__file__))
_CHART = os.path.join(_HERE, "goat-yard-archive")
_MAIN = os.path.join(os.path.dirname(_HERE), "backend", "main.py")
PROD = ["values-frontend.yaml"]
GYA_TEST = ["values-frontend.yaml", "values-test.yaml"]
CM = "gya-frontend-config"


# The install line names the stored credential Secrets (from #7 on the chart
# refuses to render without them). Stand-in names; before #7 they are unread.
STORED_SECRET_ARGS = ["--set", "minio.existingSecret=test-only-minio-root",
                      "--set", "postgres.auth.existingSecret=test-only-postgres"]


def _helm(values, sets=()):
    cmd = ["helm", "template", "rel", _CHART]
    cmd += STORED_SECRET_ARGS
    for v in values:
        cmd += ["-f", os.path.join(_CHART, v)]
    for s in sets:
        cmd += ["--set", s]
    return subprocess.run(cmd, capture_output=True, text=True)


def _render(values, sets=()):
    p = _helm(values, sets)
    if p.returncode != 0:
        raise AssertionError("helm template failed:\n%s" % p.stderr)
    return [d for d in yaml.safe_load_all(p.stdout) if d]


def _get(docs, kind, name):
    hits = [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name]
    assert len(hits) == 1, "%s/%s rendered %d times" % (kind, name, len(hits))
    return hits[0]


def _limits(docs):
    data = _get(docs, "ConfigMap", CM)["data"]
    return data.get("RATE_LIMIT"), data.get("AUTH_RATE_LIMIT")


def _backend_env_names():
    """{key_func name: (env name, default)} for the limit decorators on search()."""
    tree = ast.parse(open(_MAIN, encoding="utf-8").read())
    fns = [n for n in ast.walk(tree)
           if isinstance(n, ast.AsyncFunctionDef) and n.name == "search"]
    assert len(fns) == 1, "found %d async def search" % len(fns)
    out = {}
    for dec in fns[0].decorator_list:
        if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)
                and dec.func.attr == "limit"):
            continue
        key = [k.value.id for k in dec.keywords if k.arg == "key_func"]
        lam = dec.args[0]
        assert isinstance(lam, ast.Lambda), ("limit is not read at request time",
                                             ast.dump(lam))
        call = lam.body
        assert (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and call.func.attr == "getenv"), ast.dump(call)
        out[key[0]] = (call.args[0].value, call.args[1].value)
    return out


def test_prod_two_copies_halves_both_limits():
    docs = _render(PROD)
    assert _get(docs, "Deployment", "gya-frontend-api")["spec"]["replicas"] == 2
    assert _limits(docs) == ("5/day", "50/day"), _limits(docs)


def test_gya_test_anonymous_total_twenty_gives_ten_per_copy():
    docs = _render(GYA_TEST)
    assert _get(docs, "Deployment", "gya-frontend-api")["spec"]["replicas"] == 2
    assert _limits(docs) == ("10/day", "50/day"), _limits(docs)


def test_one_copy_renders_the_totals():
    docs = _render(PROD, sets=["api.replicaCount=1"])
    assert _limits(docs) == ("10/day", "100/day"), _limits(docs)


def test_copies_together_never_exceed_the_total_and_round_down():
    for copies in range(1, 6):
        docs = _render(PROD, sets=["api.replicaCount=%d" % copies])
        anon, auth = _limits(docs)
        for got, total in ((anon, 10), (auth, 100)):
            share = int(got.split("/")[0])
            assert got.endswith("/day"), got
            assert share * copies <= total, (copies, got, total)
            assert (share + 1) * copies > total, ("not the largest share", copies, got)


def test_total_below_copies_fails_the_render_naming_the_limit():
    p = _helm(PROD, sets=["api.dailyLimits.anonymous=1"])
    assert p.returncode != 0, "rendered a copy with 0 searches a day"
    assert "api.dailyLimits.anonymous" in p.stderr, p.stderr
    p = _helm(PROD, sets=["api.dailyLimits.signedIn=1"])
    assert p.returncode != 0, "rendered a copy with 0 searches a day"
    assert "api.dailyLimits.signedIn" in p.stderr, p.stderr


def test_configmap_keys_are_the_names_the_backend_reads():
    names = _backend_env_names()
    assert names == {"anon_limit_key": ("RATE_LIMIT", "10/day"),
                     "auth_limit_key": ("AUTH_RATE_LIMIT", "100/day")}, names
    data = _get(_render(PROD), "ConfigMap", CM)["data"]
    for env, _default in names.values():
        assert env in data, (env, sorted(data))


def test_changing_a_total_rolls_the_api_copies():
    def checksum(sets):
        dep = _get(_render(PROD, sets=sets), "Deployment", "gya-frontend-api")
        return dep["spec"]["template"]["metadata"]["annotations"]["checksum/config"]
    assert checksum([]) != checksum(["api.dailyLimits.anonymous=8"])


EXPECTED_TEST_COUNT = 7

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
