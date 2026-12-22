"""Offline tests for tools/parity_test_live.py.

Fixtures are built from the REAL renders of both sites (the chart test's
_render_one, with its LIVE and TEST release lists), split by namespace and kind
into kubectl-List JSON files laid out for --from-dir, then given managedFields,
ReplicaSets and Pods with made-up image digests. Nothing here contacts a
cluster: where kubectl is needed, a fake kubectl script on a temporary PATH
stands in. Run under `unshare -rn` so a stray real call has no network.

    python -B tools/test_parity_test_live.py
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import traceback

try:
    import yaml
except ImportError:  # named as a precondition in __main__
    yaml = None

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(_HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _load("parity_test_live", os.path.join(_HERE, "parity_test_live.py"))
CHART = P._load_chart_test()

PLANTED = "PLANTED0123456789ABCDEF0123456789"
T_HELM = "2026-12-01T00:00:00Z"
T_LATER = "2026-12-10T00:00:00Z"
T_EARLIER = "2026-11-01T00:00:00Z"
LIVE_CTX, TEST_CTX = "ctx-live-x", "ctx-test-y"
# --------------------------------------------------------------------------
# fixtures

_RENDERS = {}
_PROBE = {"tunnel_token_rendered": False, "tunnel_ref_rendered": False}


def _shape():
    """"old" (inline Postgres password and tunnel --token) or "secretref" (both from
    stored Secrets), read from values.yaml. Exactly one shape, or the test fails."""
    with open(os.path.join(CHART._CHART, "values.yaml"), encoding="utf-8") as f:
        v = yaml.safe_load(f)
    pg = "existingSecret" in ((v.get("postgres") or {}).get("auth") or {})
    tt = "existingSecret" in ((v.get("cloudflared") or {}).get("tunnelToken") or {})
    assert pg == tt, "mixed shape: postgres.auth.existingSecret=%s tunnelToken.existingSecret=%s" % (pg, tt)
    return "secretref" if pg else "old"


_CM = ["ConfigMap/gya-frontend-config", "ConfigMap/gya-backend-config"]
_OLD_LIVE = {"ConfigMap/gya-frontend-config": "AB", "ConfigMap/gya-backend-config": "AB",
             "Deployment/gya-frontend-cloudflared": "ABN", "Deployment/litellm": "AB",
             "Deployment/gya-backend-postgres": "AB"}
_NEW_LIVE = {"ConfigMap/gya-frontend-config": "AB", "ConfigMap/gya-backend-config": "AB",
             "Deployment/gya-frontend-cloudflared": "N", "Deployment/litellm": "AB",
             "Deployment/gya-backend-postgres": "B"}


def expected_unread(site):
    live = _OLD_LIVE if _shape() == "old" else _NEW_LIVE
    if site == "test":
        return {k: v for k, v in live.items() if "cloudflared" not in k}
    return dict(live)


_CRED = re.compile(r"(PASS|SECRET|TOKEN|KEY|CREDENTIAL)", re.I)


def _is_tunnel(d):
    # Test-local rule, independent of the script's detectors: an object that
    # carries a credential in plain view is dropped here, before anything is
    # stored. Wider than the script needs and never narrower than B.
    if "cloudflared" in json.dumps(d.get("metadata", {})).lower() or "--token" in json.dumps(d):
        return True
    if d.get("kind") == "ConfigMap" and any(_CRED.search(k) for k in d.get("data") or {}):
        return True
    for c in (((d.get("spec") or {}).get("template") or {}).get("spec") or {}).get("containers") or []:
        if any("value" in e and "valueFrom" not in e and _CRED.search(e.get("name", ""))
               for e in c.get("env") or []):
            return True
    return False


def _renders():
    """{site: {namespace: [rendered doc]}} from the committed chart, without the tunnel."""
    if not _RENDERS:
        for site, rel in (("live", CHART.LIVE), ("test", CHART.TEST)):
            by_ns = {}
            for release, ns, values in rel:
                for d in CHART._render_one(release, ns, values):
                    if _is_tunnel(d):
                        dumped = json.dumps(d)
                        if "--token" in dumped:
                            _PROBE["tunnel_token_rendered"] = True
                        if "TUNNEL_TOKEN" in dumped and "secretKeyRef" in dumped and "--token" not in dumped:
                            _PROBE["tunnel_ref_rendered"] = True
                        continue
                    by_ns.setdefault(ns, []).append(d)
            _RENDERS[site] = by_ns
    return _RENDERS


def _site_items(by_ns, plan):
    """{ns: {resource: [item]}} for the objects the script reads, with a helm
    managedFields entry on each."""
    out = {}
    for ns, docs in by_ns.items():
        res = {r: [] for r in P.RESOURCES}
        for d in copy.deepcopy(docs):
            if d["kind"] not in P.COMPARED_KINDS:
                continue
            if d["metadata"]["name"] not in plan.get(ns, {}).get(P.KIND_RES[d["kind"]], []):
                continue
            d["metadata"]["namespace"] = ns
            d["metadata"]["managedFields"] = [
                {"manager": "helm", "operation": "Update", "time": T_HELM, "fieldsType": "FieldsV1"}]
            res[P.KIND_RES[d["kind"]]].append(d)
        out[ns] = res
    return out


def find(site, resource, name):
    for res in site.values():
        for it in res[resource]:
            if it["metadata"]["name"] == name:
                return it
    raise KeyError(name)


def write_fixture(tmp, edit=None, missing=(), forbidden=()):
    """One file per object. missing/forbidden: (site, ns, resource, name) tuples."""
    r = _renders()
    live = _site_items(r["live"], P.read_plan(CHART, "live")[0])
    test = _site_items(r["test"], P.read_plan(CHART, "test")[0])
    if edit:
        edit(live, test)
    for site, items in (("live", live), ("test", test)):
        for ns, res in items.items():
            for resource, lst in res.items():
                d = os.path.join(tmp, site, ns, resource)
                os.makedirs(d, exist_ok=True)
                for it in lst:
                    name = it["metadata"]["name"]
                    if (site, ns, resource, name) in missing:
                        continue
                    if (site, ns, resource, name) in forbidden:
                        open(os.path.join(d, name + ".forbidden"), "w").close()
                        continue
                    with open(os.path.join(d, name + ".json"), "w", encoding="utf-8") as f:
                        json.dump(it, f)
    return tmp


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = P.main(argv)
    return code, out.getvalue(), err.getvalue()


def offline(edit=None, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        write_fixture(tmp, edit, **kw)
        return run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX, "--from-dir", tmp])


_FAKE = """#!%s
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(sys.argv) + "\\n")
mode = os.environ.get("FAKE_MODE", "serve")
ns = a[a.index("-n") + 1]
res, name = a[a.index("get") + 1].split("/", 1)
if mode == "forbid":
    print("PAYLOADLEAK-stdout")
    sys.stderr.write("Error from server (Forbidden): %%s is forbidden: SNTL-ff\\nSECONDLINE-xyz\\n" %% res)
    sys.exit(1)
if mode == "garbage":
    print("{not json PAYLOADLEAK-garbage")
    sys.exit(0)
if mode == "leak":
    sys.stderr.write("error: exec plugin: token=PLANTEDTOKEN123 rejected\\n")
    sys.exit(1)
if mode == "hang":
    import time
    time.sleep(4)
site = "test" if ns == "gya-test" else "live"
base = os.path.join(os.environ["FAKE_DIR"], site, ns, res, name)
if os.path.exists(base + ".forbidden"):
    sys.stderr.write("Error from server (Forbidden): %%s is forbidden: SNTL-ff\\n" %% res)
    sys.exit(1)
if not os.path.exists(base + ".json"):
    sys.stderr.write('Error from server (NotFound): %%s "%%s" not found\\n' %% (res, name))
    sys.exit(1)
sys.stdout.write(open(base + ".json").read())
"""


@contextlib.contextmanager
def fake_kubectl(mode="serve", fixture_dir=None):
    with tempfile.TemporaryDirectory() as tmp:
        bindir = os.path.join(tmp, "bin")
        os.makedirs(bindir)
        k = os.path.join(bindir, "kubectl")
        with open(k, "w", encoding="utf-8") as f:
            f.write(_FAKE % sys.executable)
        os.chmod(k, os.stat(k).st_mode | stat.S_IXUSR)
        log = os.path.join(tmp, "argv.log")
        saved = {k_: os.environ.get(k_) for k_ in ("PATH", "FAKE_LOG", "FAKE_MODE", "FAKE_DIR")}
        os.environ.update(PATH=bindir + os.pathsep + os.environ.get("PATH", ""),
                          FAKE_LOG=log, FAKE_MODE=mode, FAKE_DIR=fixture_dir or "")
        try:
            yield log
        finally:
            for k_, v in saved.items():
                if v is None:
                    os.environ.pop(k_, None)
                else:
                    os.environ[k_] = v


def served_run(mode="serve", edit=None, extra=(), **kw):
    """main() through the real fetch path, against a fake kubectl."""
    with tempfile.TemporaryDirectory() as fx:
        write_fixture(fx, edit, **kw)
        with fake_kubectl(mode, fx) as log:
            res = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX] + list(extra))
            argvs = []
            if os.path.exists(log):
                with open(log, encoding="utf-8") as f:
                    argvs = [json.loads(l) for l in f if l.strip()]
    return res + (argvs,)


def statuses(out):
    sect = out.split("\nRUNNING DIGESTS")[0]
    return sorted(set(re.findall(
        r"(declared:\S+|UNDECLARED|UNCHECKABLE:\S+|STALE:\S+|MISSING:\S+|UNREAD-BY-DESIGN|same-after-normalize:\d+)", sect)))


def line_with(out, text):
    hit = [l for l in out.splitlines() if text in l]
    assert hit, "no output line carries %r" % text
    return hit[0]


# --------------------------------------------------------------------------
# tests

# the spec's entries differ by shape (the stack drops the daily-limit entry and
# renumbers the declared ones), so each shape's own statuses are written out
SHAPE_STATUSES = {"old": ["declared:candidate#8", "declared:candidate#9", "UNCHECKABLE:test-daily-limit"],
                  "secretref": ["declared:address#5", "declared:candidate#10", "declared:candidate#11"]}


def test_a_committed_state_is_level_apart_from_the_cluster_entries():
    """The committed render of both sites, served as a cluster, is level: every
    field difference is declared (the tunnel is not read). The run still exits 1, and only for the
    cluster list: test-minio-memory-request names a path (resources.requests.memory)
    that does not differ in a render, so it is STALE; the two Secret keys and the
    free-text daily limit cannot be checked without Secret access, so they are
    UNCHECKABLE, not passes. Nothing is UNDECLARED and nothing drifts."""
    code, out, err = offline()
    assert err == "", err
    assert code == 1, (code, out)
    got = [s for s in statuses(out) if not s.startswith("same-after-normalize")]
    want = ["UNREAD-BY-DESIGN",
            "UNCHECKABLE:test-secret-extra-langfuse-public-key",
            "UNCHECKABLE:test-secret-extra-slack-bot-token",
            "STALE:test-minio-memory-request"] + SHAPE_STATUSES[_shape()]
    assert got == sorted(want), got
    assert "undeclared=0" in out and "drift=0" in out and "missing=0" in out and "unread=9" in out, out
    # the ConfigMap that holds the declared label and address entries is unread
    # (both detectors fire), so those entries are not checked in this run
    assert "UNREAD-BY-DESIGN" in line_with(out, "ConfigMap/gya-frontend-config")
    assert "same-after-normalize:0" not in line_with(out, "release-instance-label")
    assert "same-after-normalize:0" not in line_with(out, "release-label-minio")


def test_b_a_changed_image_on_test_only_is_undeclared():
    def edit(live, test):
        c = find(test, "deployments.apps", "gya-frontend-minio")["spec"]["template"]["spec"]["containers"][0]
        c["image"] = c["image"] + "-changed"
    code, out, _ = offline(edit)
    assert code == 1
    row = line_with(out, "Deployment/gya-frontend-minio")
    assert "UNDECLARED" in row and "-changed" in row, row
    assert "undeclared=1" in out, out
    # The declared candidate path is matched by object and path, not by value:
    # a different api tag on test stays declared. Pin that, so it is not mistaken for a bug.

    def edit_api(live, test):
        c = find(test, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["containers"][0]
        c["image"] = c["image"] + "-changed"
    _, out2, _ = offline(edit_api)
    assert "undeclared=0" in out2, out2


def test_c_a_later_non_helm_write_is_drift_and_a_status_write_is_not():
    def late(live, test):
        find(test, "deployments.apps", "gya-frontend-api")["metadata"]["managedFields"].append(
            {"manager": "kubectl-edit", "operation": "Update", "time": T_LATER})
    code, out, _ = offline(late)
    assert code == 1 and "drift=1" in out, out
    row = line_with(out, "manager=kubectl-edit")
    assert "site=test" in row and "Deployment/gya-frontend-api" in row and "operation=Update" in row, row

    def status_only(live, test):
        find(test, "deployments.apps", "gya-frontend-api")["metadata"]["managedFields"].append(
            {"manager": "kube-controller-manager", "operation": "Update", "subresource": "status",
             "time": T_LATER})
    _, out2, _ = offline(status_only)
    assert "drift=0" in out2 and "kube-controller-manager" not in out2, out2

    def earlier(live, test):
        find(live, "deployments.apps", "gya-frontend-api")["metadata"]["managedFields"].append(
            {"manager": "kubectl-edit", "operation": "Update", "time": T_EARLIER})
    _, out3, _ = offline(earlier)
    assert "drift=0" in out3, out3

    def never_helm(live, test):
        find(live, "services", "gya-frontend-api")["metadata"]["managedFields"] = [
            {"manager": "kubectl-edit", "operation": "Update", "time": T_EARLIER}]
    _, out4, _ = offline(never_helm)
    assert "drift=1" in out4 and "site=live" in line_with(out4, "manager=kubectl-edit"), out4


def test_d_no_pod_or_replicaset_is_read_and_digests_are_not_reported():
    code, out, err, argvs = served_run()
    assert "running image digests: not read (the role has no pod access, by design)" in out, out
    assert argvs and not any(("pods" in a[a.index("get") + 1] or "replicasets" in a[a.index("get") + 1])
                             for a in argvs), argvs
    assert "imageID" not in out
    assert not [r for r in ("pods", "replicasets") if r in P.RESOURCES]


def test_e_values_off_the_allow_list_are_never_printed():
    def edit(live, test):
        find(test, "configmaps", "gya-frontend-minio").setdefault("data", {})["PLANT_CONF"] = PLANTED
        c = find(test, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["containers"][0]
        c.setdefault("env", []).append({"name": "PLANT_ENV", "value": PLANTED})
    with tempfile.TemporaryDirectory() as tmp:
        write_fixture(tmp, edit)
        planted_files = [os.path.join(dp, f) for dp, _, fs in os.walk(tmp) for f in fs
                         if PLANTED in open(os.path.join(dp, f), encoding="utf-8").read()]
        assert planted_files, "the probe cannot see its own plant: no fixture carries it"
        code, out, err = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                                   "--from-dir", tmp])
    assert code == 1
    assert PLANTED not in out and PLANTED not in err and PLANTED[:12] not in out + err
    assert "(hidden)" in line_with(out, ".data.PLANT_CONF")
    assert "(hidden)" in line_with(out, ".env[PLANT_ENV].value")
    assert "UNDECLARED" in line_with(out, ".data.PLANT_CONF")


def test_f_the_argv_builder_refuses_secrets_cloudflared_and_unknown_resources():
    for bad in ("secrets", "Secret", "secret", "SECRETS", "ingresses", "nodes", "pods",
                "replicasets.apps", ""):
        try:
            P.build_argv("c", "gya-frontend", bad, "x")
        except ValueError:
            continue
        raise AssertionError("build_argv accepted %r" % bad)
    # An allowed resource whose context, namespace or name spells secret in any
    # case: only the argv check catches it, not the allow-list.
    for ctx, ns, name in (("my-secret-ctx", "gya-frontend", "x"), ("c", "Secrets-ns", "x"),
                          ("c", "n", "SECRETname")):
        try:
            P.build_argv(ctx, ns, "configmaps", name)
        except ValueError:
            continue
        raise AssertionError("build_argv accepted %r %r %r" % (ctx, ns, name))
    for ctx, ns, name in (("c", "n", "gya-frontend-cloudflared"), ("c", "n", "CloudFlared-x"),
                          ("cloudflared-ctx", "n", "x")):
        try:
            P.build_argv(ctx, ns, "deployments.apps", name)
        except ValueError:
            continue
        raise AssertionError("build_argv accepted cloudflared in %r %r %r" % (ctx, ns, name))
    try:
        P.build_argv("c", "n", "configmaps", "")
    except ValueError:
        pass
    else:
        raise AssertionError("a read without a name was accepted")
    for r in P.RESOURCES:
        assert "secret" not in " ".join(P.build_argv("c", "n", r, "x")).lower()
    assert not any("secret" in r for r in P.RESOURCES)
    code, out, err, argvs = served_run()
    assert argvs, "the dry listing built no argv"
    assert not any(w in a.lower() for argv in argvs for a in argv for w in ("secret", "cloudflared")), argvs


def test_g_a_kubectl_failure_exits_2_naming_the_resource_not_the_payload():
    code, out, err, _ = served_run("forbid")
    assert code == 2, (code, out, err)
    assert "live/gya-backend/services/" in err and "Forbidden" in err and "exit 1" in err, err
    assert "SNTL-ff" not in out + err, "kubectl's own text was printed"
    assert "SECONDLINE" not in out + err and "PAYLOADLEAK" not in out + err, (out, err)
    assert "DIFFERENCES" not in out, "a fault printed a table"
    code, out, err, _ = served_run("garbage")
    assert code == 2 and "services/" in err and "PAYLOADLEAK" not in out + err, (code, out, err)
    # an empty saved directory is NotFound for every object: MISSING rows, not a fault
    with tempfile.TemporaryDirectory() as tmp:
        code, out, err = run_main(["--live-context", "a", "--test-context", "b", "--from-dir", tmp])
    assert code == 1 and "missing=" in out, (code, out)


def test_h_every_argv_carries_its_context_and_namespace():
    code, out, err, argvs = served_run()
    assert code == 1 and "undeclared=0" in out, (code, out, err)
    want_n = sum(len(v) for site in ("live", "test")
                 for per in P.read_plan(CHART, site)[0].values() for v in per.values())
    assert len(argvs) == want_n and want_n > 10, (len(argvs), want_n)
    for a in argvs:
        assert os.path.basename(a[0]) == "kubectl"
        ns = a[a.index("-n") + 1]
        want = TEST_CTX if ns == "gya-test" else LIVE_CTX
        assert a[a.index("--context") + 1] == want, a
        res, name = a[a.index("get") + 1].split("/", 1)
        assert res in P.RESOURCES and name
        assert "--show-managed-fields" in a and a[a.index("-o") + 1] == "json"
        assert "config" not in a and "use-context" not in a, a
    assert {a[a.index("-n") + 1] for a in argvs} == {"gya-frontend", "gya-backend", "gya-test"}
    # through the fake, the result equals the offline read of the same fixtures
    assert out == offline()[1]


def _rbac_docs():
    path = os.path.join(_HERE, "parity-reader-rbac.yaml")
    text = open(path, encoding="utf-8").read()
    return text, [d for d in yaml.safe_load_all(text) if d]


def test_i_the_rbac_file_is_get_only_by_name_and_names_no_secret():
    text, docs = _rbac_docs()
    roles = [d for d in docs if d["kind"] == "Role"]
    binds = [d for d in docs if d["kind"] == "RoleBinding"]
    assert sorted(r["metadata"]["namespace"] for r in roles) == ["gya-backend", "gya-frontend"]
    assert sorted(b["metadata"]["namespace"] for b in binds) == ["gya-backend", "gya-frontend"]
    assert len(docs) == 4, len(docs)
    resources = set()
    for r in roles:
        assert r["metadata"]["name"] == "gya-parity-reader"
        for rule in r["rules"]:
            assert rule["verbs"] == ["get"], rule
            assert rule.get("resourceNames"), "a rule without resourceNames reads every object: %s" % rule
            resources |= set(rule["resources"])
    assert resources == {"deployments", "configmaps", "services"}, resources
    for b in binds:
        assert b["subjects"] == [{"kind": "User", "name": "gya-parity-reader-REPLACE-ME",
                                  "apiGroup": "rbac.authorization.k8s.io"}], b["subjects"]
        assert b["roleRef"]["name"] == "gya-parity-reader"
    flat = json.dumps(docs).lower()
    for bad in ("secret", '"*"', "pods", "replicasets", "exec", "cloudflared", "list"):
        assert bad not in flat, bad
    assert "2026-12-22a" in text and "decision 5" in text


def test_j_a_flag_key_that_differs_prints_both_values():
    def edit(live, test):
        # the committed ConfigMap that carries this flag is unread, so the flag is
        # planted on a readable one
        find(live, "configmaps", "gya-frontend-minio").setdefault("data", {})["GYA_DEBUG_STAGES"] = "0"
        find(test, "configmaps", "gya-frontend-minio").setdefault("data", {})["GYA_DEBUG_STAGES"] = "1"
    code, out, _ = offline(edit)
    cells = line_with(out, ".data.GYA_DEBUG_STAGES").split()
    assert cells[2:] == ["0", "1", "UNDECLARED"], cells
    assert "ConfigMap/gya-frontend-minio" in cells[0]
    assert code == 1


def test_k_a_spec_that_does_not_load_exits_2():
    with tempfile.TemporaryDirectory() as tmp:
        write_fixture(os.path.join(tmp, "fx"))
        bad = os.path.join(tmp, "bad.yaml")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("key: [unclosed\n")
        code, out, err = run_main(["--live-context", "a", "--test-context", "b",
                                   "--from-dir", os.path.join(tmp, "fx"), "--spec", bad])
    assert code == 2 and "does not load" in err and "unclosed" not in out + err, (code, err)


def test_l_no_read_list_entry_names_cloudflared_or_a_secret_and_no_fixture_holds_a_token():
    assert _renders()
    if _shape() == "old":
        assert _PROBE["tunnel_token_rendered"], \
            "the probe cannot see: the render carries no --token for the exclusion to hide"
    else:
        assert _PROBE["tunnel_ref_rendered"] and not _PROBE["tunnel_token_rendered"], \
            "the probe cannot see: the render must carry a TUNNEL_TOKEN secretKeyRef and no --token"
    for site in ("live", "test"):
        names, unread, _ = P.read_plan(CHART, site)
        flat = [(ns, r, n) for ns, per in names.items() for r, lst in per.items() for n in lst]
        assert len(flat) > 5, flat
        for ns, r, n in flat:
            assert "cloudflared" not in (ns + r + n).lower() and "secret" not in (ns + r + n).lower(), (ns, r, n)
    live_unread = P.read_plan(CHART, "live")[1]
    assert "N" in live_unread.get("Deployment/gya-frontend-cloudflared", ""), live_unread
    assert "Deployment/gya-frontend-cloudflared" not in P.read_plan(CHART, "test")[1]
    with tempfile.TemporaryDirectory() as tmp:
        write_fixture(tmp)
        for dp, _, fs in os.walk(tmp):
            for f in fs:
                assert "cloudflared" not in os.path.join(dp, f).lower(), f
                assert "--token" not in open(os.path.join(dp, f), encoding="utf-8").read(), f


def _plan_from_rbac(docs):
    back = {("apps", "deployments"): "deployments.apps", ("apps", "statefulsets"): "statefulsets.apps",
            ("", "configmaps"): "configmaps", ("", "services"): "services"}
    got = {}
    for d in docs:
        if d["kind"] != "Role":
            continue
        for rule in d["rules"]:
            for g in rule["apiGroups"]:
                for r in rule["resources"]:
                    got.setdefault(d["metadata"]["namespace"], {}).setdefault(back[(g, r)], []).extend(
                        rule["resourceNames"])
    return {ns: {r: sorted(v) for r, v in per.items()} for ns, per in got.items()}


def test_m_the_rbac_names_are_inside_the_render_and_the_difference_is_the_r_rows():
    _, docs = _rbac_docs()
    plan, unread, _ = P.read_plan(CHART, "live")
    role = {"%s/%s" % (P.KIND_OF[r], n) for per in _plan_from_rbac(docs).values()
            for r, lst in per.items() for n in lst}
    capped = {"%s/%s" % (P.KIND_OF[r], n) for per in plan.values() for r, lst in per.items() for n in lst}
    r_rows = {k for k, v in unread.items() if "R" in v}
    uncapped = capped | r_rows
    assert role <= uncapped, sorted(role - uncapped)
    assert uncapped - role == r_rows, sorted(uncapped - role)
    # no committed object is R today: the Postgres Deployment that is not in the
    # role is caught by B (a USER name beside a password name) on both shapes
    assert r_rows == set(), r_rows
    if _shape() == "old":
        assert role == capped, "on the old shape the role and the live read list are equal"
    assert set(plan) == {"gya-frontend", "gya-backend"}


def test_n_notfound_is_missing_and_forbidden_is_a_fault():
    gone = ("live", "gya-frontend", "services", "gya-frontend-ui")
    code, out, err = offline(missing={gone})
    assert code == 1 and err == "", (code, err)
    assert "MISSING:live" in line_with(out, "Service/gya-frontend-ui") and "missing=1" in out, out
    assert "undeclared=0" in out, "a missing object must not also be reported as a one-sided difference"
    code, out, err = offline(forbidden={gone})
    assert code == 2 and "services/gya-frontend-ui" in err and "Forbidden" in err and "DIFFERENCES" not in out, (code, err)
    # the same through kubectl's own error text
    code, out, err, _ = served_run(missing={gone})
    assert code == 1 and "missing=1" in out, (code, out, err)
    code, out, err, _ = served_run(forbidden={gone})
    assert code == 2 and "services/gya-frontend-ui" in err, (code, err)
    t_gone = ("test", "gya-test", "configmaps", "gya-frontend-minio")
    code, out, _ = offline(missing={t_gone})
    assert "MISSING:test" in line_with(out, "ConfigMap/gya-frontend-minio") and code == 1


def test_o_the_cloudflared_row_is_unread_by_design_and_prints_no_field():
    code, out, err = offline()
    row = line_with(out, "gya-frontend-cloudflared")
    assert "UNREAD-BY-DESIGN" in row and "Deployment/gya-frontend-cloudflared" in row, row
    assert ("letters ABN;" if _shape() == "old" else "letters N;") in row, row
    assert sum("cloudflared" in l.lower() for l in out.splitlines()) == 1, out
    assert "unread=9" in out and "undeclared=0" in out and "missing=0" in out and "drift=0" in out
    low = (out + err).lower()
    for bad in ("--token", "image", "args", "command", "tunnel run", "cloudflare/"):
        assert bad not in row.lower(), bad
    assert "--token" not in low and "cloudflare/" not in low
    # it does not move the exit code: the same render without the row exits the same way
    assert code == 1 and "stale=1" in out


# --------------------------------------------------------------------------
# the two detectors

def _plain_docs(releases):
    return [d for r, ns, v in releases for d in CHART._render_one(r, ns, v)
            if d.get("kind") in P.COMPARED_KINDS]


def _a_keys(releases):
    hit, changed = P.detect_a(CHART, releases)
    return set(hit), changed


def test_p_the_unread_set_per_site_and_what_stays_readable():
    for site in ("live", "test"):
        names, unread, changed = P.read_plan(CHART, site)
        assert unread == expected_unread(site), (site, unread)
        assert changed == [], "a sentinel changed which objects render: %s" % changed
        readable = sorted("%s/%s" % (P.KIND_OF[r], n) for per in names.values()
                          for r, lst in per.items() for n in lst)
        assert not set(readable) & set(unread)
        assert len(readable) == 11, readable
        print("  %s unread: %s" % (site, sorted(unread)))
        print("  %s readable: %s" % (site, readable))


def test_q_a_the_sentinel_render_alone_catches_the_unread_set():
    for site, rel in (("live", CHART.LIVE), ("test", CHART.TEST)):
        want = {k for k, v in expected_unread(site).items() if "A" in v}
        a, changed = _a_keys(rel)
        b = P.detect_b(_plain_docs(rel))
        assert a == want, (site, "A", sorted(a))
        # a channel's miss is reported, not hidden
        print("  %s: A-only (A not B): %s; B-only (B not A): %s" % (site, sorted(a - b), sorted(b - a)))


def test_q_b_the_structural_detector_alone_catches_the_unread_set():
    for site, rel in (("live", CHART.LIVE), ("test", CHART.TEST)):
        want = {k for k, v in expected_unread(site).items() if "B" in v}
        b = P.detect_b(_plain_docs(rel))
        assert b == want, (site, "B", sorted(b))


@contextlib.contextmanager
def scratch_chart(env_name, value_expr, as_ref=False):
    """A copy of the chart with one extra inline env entry on the ui Deployment."""
    saved = CHART._CHART
    with tempfile.TemporaryDirectory() as tmp:
        dst = os.path.join(tmp, "goat-yard-archive")
        shutil.copytree(saved, dst)
        with open(os.path.join(dst, "values.yaml"), "a", encoding="utf-8") as f:
            f.write('\nfoo:\n  password: ""\n  conf: ""\n  users:\n    - accessKey: ""\n      note: x\n')
        t = os.path.join(dst, "templates", "frontend-deployment.yaml")
        text = open(t, encoding="utf-8").read()
        anchor = "          imagePullPolicy: {{ .Values.ui.image.pullPolicy }}\n"
        assert text.count(anchor) == 1
        if as_ref:
            env = ("          env:\n            - name: %s\n              valueFrom:\n"
                   "                secretKeyRef:\n                  name: {{ %s | quote }}\n"
                   "                  key: k\n" % (env_name, value_expr))
        else:
            env = "          env:\n            - name: %s\n              value: {{ %s | quote }}\n" % (env_name, value_expr)
        text = text.replace(anchor, anchor + env)
        open(t, "w", encoding="utf-8").write(text)
        CHART._CHART = dst
        try:
            yield
        finally:
            CHART._CHART = saved


UI = "Deployment/gya-frontend-ui"


def _ui_caught():
    a, _ = _a_keys(CHART.LIVE)
    b = P.detect_b(_plain_docs(CHART.LIVE))
    return UI in a, UI in b


def test_r_chart_mutations_split_the_two_detectors():
    assert _ui_caught() == (False, False), "the ui Deployment is unread before any mutation"
    with scratch_chart("FOO_CONF", ".Values.foo.password"):
        assert _ui_caught() == (True, False), "(i) a credential-valued leaf under a plain env name"
    with scratch_chart("X_TOKEN", ".Values.foo.conf"):
        assert _ui_caught() == (False, True), "(ii) a credential env name fed by a plain leaf"
    with scratch_chart("X_TOKEN", ".Values.foo.password"):
        assert _ui_caught() == (True, True), "(iii) both"
    assert _ui_caught() == (False, False)


def test_t_a_secret_reference_is_not_a_credential_but_the_same_leaf_inline_is():
    with scratch_chart("FOO_CONF", ".Values.foo.password", as_ref=True):
        assert _ui_caught() == (False, False), "a credential leaf routed into a secretKeyRef name"
    with scratch_chart("FOO_CONF", ".Values.foo.password"):
        assert _ui_caught() == (True, False), "the same leaf in an inline env value"
        assert P.read_plan(CHART, "live", os.path.join(_HERE, "parity-reader-rbac.yaml"))  # runs under the mutation
    # the five reference fields, stripped; other fields stay
    sent = "PARITYSENTINEL9999"
    doc = {"kind": "Deployment", "metadata": {"name": "x"}, "spec": {"template": {"spec": {
        "imagePullSecrets": [{"name": sent}],
        "volumes": [{"name": "a", "secret": {"secretName": sent}},
                    {"name": "b", "projected": {"sources": [{"secret": {"name": sent}}]}}],
        "containers": [{"name": "c", "image": "i",
                        "env": [{"name": "E", "valueFrom": {"secretKeyRef": {"name": sent, "key": sent}}},
                                {"name": "F", "value": "keep"}],
                        "envFrom": [{"secretRef": {"name": sent}}]}]}}}}
    assert sent in json.dumps(doc)
    out = json.dumps(P.strip_secret_refs(doc))
    assert sent not in out and "keep" in out and '"image": "i"' in out, out
    assert sent in json.dumps(doc), "the input must not be changed"


def test_u_an_object_the_role_does_not_name_is_never_requested():
    with tempfile.TemporaryDirectory() as tmp:
        _, docs = _rbac_docs()
        for d in docs:
            if d["kind"] == "Role":
                for rule in d["rules"]:
                    if rule["resources"] == ["deployments"]:
                        rule["resourceNames"] = [n for n in rule["resourceNames"] if n != "gya-frontend-ui"]
        role = os.path.join(tmp, "role.yaml")
        with open(role, "w", encoding="utf-8") as f:
            yaml.safe_dump_all(docs, f)
        code, out, err, argvs = served_run(extra=["--role", role])
        assert err == "", err
        assert "gya-frontend-ui" in line_with(out, "Deployment/gya-frontend-ui")
        row = line_with(out, "Deployment/gya-frontend-ui")
        assert "UNREAD-BY-DESIGN" in row and "letters R;" in row, row
        assert not any("deployments.apps/gya-frontend-ui" in a for argv in argvs for a in argv), argvs
        assert any("deployments.apps/gya-frontend-api" in a for argv in argvs for a in argv)
        assert "missing=0" in out and "undeclared=0" in out, out


def test_v_a_credential_leaf_inside_a_list_is_set_and_found_by_a():
    tree = {"minio": {"users": [{"accessKey": "", "name": "x", "policy": None}], "secretKeys": ["a", "b"],
                      "tolerations": [{"key": "k", "operator": "Exists"}]},
            "plain": ["z"], "token": ["t"]}
    got = sorted(P.credential_leaves(tree))
    assert got == ["minio.secretKeys[0]", "minio.secretKeys[1]", "minio.users[0].accessKey", "token[0]"], got
    with scratch_chart("FOO_CONF", "(index .Values.foo.users 0).accessKey"):
        a, _ = _a_keys(CHART.LIVE)
        assert UI in a, "a credential-named leaf in a list did not reach the object through A"
    assert UI not in _a_keys(CHART.LIVE)[0]


def _env_doc(env, args=None, init=False, kind="Deployment"):
    c = {"name": "c", "image": "i", "env": env}
    if args is not None:
        c["args"] = args
    return {"kind": kind, "metadata": {"name": "x"},
            "spec": {"template": {"spec": {"initContainers" if init else "containers": [c]}}}}


def test_w_b_reads_names_and_value_shapes_and_prints_paths_only():
    P_ = "PLANTED0123456789"
    caught = {
        "DB_PWD": _env_doc([{"name": "DB_PWD", "value": P_}]),
        "AUTHORIZATION": _env_doc([{"name": "AUTHORIZATION", "value": P_}]),
        "DATABASE_URL userinfo": _env_doc([{"name": "DATABASE_URL", "value": "postgres://u:%s@h/db" % P_}]),
        "user beside a password": _env_doc([{"name": "MINIO_ROOT_USER", "value": P_},
                                            {"name": "MINIO_ROOT_PASSWORD", "valueFrom": {"secretKeyRef": {"name": "n", "key": "k"}}}]),
        "-u user:pw": _env_doc([], ["curl", "-u", "admin:%s" % P_]),
        "-p<secret>": _env_doc([], ["mysql", "-p" + P_]),
        "--header=Authorization": _env_doc([], ["--header=Authorization"]),
        "sh -c curl -u": _env_doc([], ["sh", "-c", "curl -u admin:%s http://h" % P_]),
        "bearer in env value": _env_doc([{"name": "H", "value": "Bearer " + P_}]),
        "DSN name": _env_doc([{"name": "SENTRY_DSN", "value": P_}]),
        "literal starting with lower-case $": _env_doc([{"name": "DATABASE_URL", "value": "postgres://u:$h%s@h/db" % P_}]),
        "password= literal starting with $!": {"kind": "ConfigMap", "metadata": {"name": "x"},
                                               "data": {"run": "password=$!%s\n" % P_}},
        "configmap key": {"kind": "ConfigMap", "metadata": {"name": "x"}, "data": {"db_pwd": P_}},
        "configmap value": {"kind": "ConfigMap", "metadata": {"name": "x"},
                            "data": {"config.yaml": "a: 1\npassword: %s\n" % P_}},
    }
    for label, doc in caught.items():
        found = P.b_findings(doc)
        assert found, "B missed: %s" % label
        assert P_ not in json.dumps(found), "a finding printed a value: %s" % label
    clean = {
        "auth type": _env_doc([{"name": "MINIO_PROMETHEUS_AUTH_TYPE", "value": "public"}]),
        "reference userinfo": _env_doc([{"name": "DATABASE_URL", "value": "postgres://u:$(PGPASSWORD)@h/db"}]),
        "reference userinfo, braces": _env_doc([{"name": "DATABASE_URL", "value": "postgres://u:${PGPASSWORD}@h/db"}]),
        "reference userinfo, bare": _env_doc([{"name": "DATABASE_URL", "value": "postgres://u:$PGPASSWORD@h/db"}]),
        "port flag": _env_doc([], ["serve", "-p8080", "-p", "9"]),
        "a script that reads a file": {"kind": "ConfigMap", "metadata": {"name": "x"},
                                       "data": {"run": "SECRET=$(cat /etc/s/key)\n"}},
        "user alone": _env_doc([{"name": "APP_USER", "value": "x"}]),
    }
    for label, doc in clean.items():
        assert not P.b_findings(doc), "B fired on a clean shape: %s" % label


def test_x_exit_code_separates_level_from_level_with_gaps():
    ec = P.exit_code
    assert ec(0, 0, 0, 0, 0, 0) == 0
    assert ec(0, 0, 0, 0, 3, 0) == 3 and ec(0, 0, 0, 0, 0, 1) == 3
    assert ec(1, 0, 0, 0, 3, 1) == 1 and ec(0, 1, 0, 0, 0, 0) == 1
    assert ec(0, 0, 1, 0, 0, 0) == 1 and ec(0, 0, 0, 1, 5, 5) == 1
    code, out, _ = offline()
    stale = sorted(set(re.findall(r"STALE:(\S+)", out)))
    assert code == 1 and stale, (code, stale)
    spec_path = P.DEFAULT_SPEC
    with tempfile.TemporaryDirectory() as tmp:
        spec = yaml.safe_load(open(spec_path, encoding="utf-8"))
        for sect in ("differences", "cluster"):
            spec[sect] = [e for e in spec.get(sect) or [] if e.get("id") not in stale]
        sp = os.path.join(tmp, "spec.yaml")
        with open(sp, "w", encoding="utf-8") as f:
            yaml.safe_dump(spec, f)
        fx = os.path.join(tmp, "fx")
        write_fixture(fx)
        code, out, _ = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                                 "--from-dir", fx, "--spec", sp])
    assert "stale=0" in out and "undeclared=0" in out and "missing=0" in out and "drift=0" in out, out
    assert code == 3, code
    assert re.search(r"LEVEL WITH GAPS: \d+ unread, \d+ uncheckable, 0 list leaves unplaced", out), out


def test_y_kubectl_text_is_never_echoed():
    code, out, err, _ = served_run("leak")
    assert code == 2, (code, err)
    assert "PLANTEDTOKEN" not in out + err and "token=" not in out + err, err
    assert "exec plugin" not in out + err and "exit 1" in err and "other" in err, err


def test_z_value_shown_matches_whole_path_shapes_only():
    pod = ".spec.template.spec.containers[api]"
    for ok in (pod + ".image", ".spec.replicas", ".spec.type", pod + ".resources.requests.memory",
               pod + ".ports[http].containerPort", ".spec.ports[web].port",
               pod + ".env[APP_ENV].value", ".data.APP_ENV"):
        assert P.value_shown(ok), ok
    for bad in (pod + ".env[X.resources.Y].value", ".spec.selector.matchLabels.type",
                ".spec.template.metadata.labels.app.type", ".metadata.labels.image",
                pod + ".env[DB_PASSWORD].value", pod + ".env[A.image].value", ".data.DB_PASSWORD",
                ".spec.template.spec.containers[a].resources.x.y", pod + ".args[0]",
                ".spec.template.spec.containers[a].env[APP_ENV].valueFrom.x"):
        assert not P.value_shown(bad), bad


def test_za_a_crash_exits_2_naming_type_and_line_and_a_hang_exits_2():
    def bad_time(live, test):
        find(live, "services", "gya-frontend-ui")["metadata"]["managedFields"].append(
            {"manager": "m", "operation": "Update", "time": "garbage-time-PLANTEDVAL"})
    code, out, err = offline(bad_time)
    assert code == 2, (code, err)
    assert "CRASHED: ValueError at line" in err and "PLANTEDVAL" not in out + err, err
    assert P.crash_line(KeyError, None).startswith("CRASHED: KeyError at line ?")
    saved = P.KUBECTL_TIMEOUT
    P.KUBECTL_TIMEOUT = 1
    try:
        code, out, err, _ = served_run("hang")
    finally:
        P.KUBECTL_TIMEOUT = saved
    assert code == 2 and "timed out" in err, (code, err)
    assert "except Exception" in open(P.__file__, encoding="utf-8").read()


def test_zb_drift_prints_a_manager_name_only_if_it_looks_like_one():
    def hostile(live, test):
        mf = find(test, "services", "gya-frontend-ui")["metadata"]["managedFields"]
        mf.append({"manager": "evil\nmanager=helm PLANTEDMGR", "operation": "Update", "time": T_LATER})
        mf.append({"manager": "kubectl-edit", "operation": "Update", "time": T_LATER + "junk-PLANTEDTAIL"})
    code, out, err = offline(hostile)
    assert out.count("manager=<manager name withheld>") == 1, out
    assert "PLANTEDMGR" not in out + err and "PLANTEDTAIL" not in out + err, out
    assert "manager=kubectl-edit" in out and "time=2026-12-10T00:00:00Z" in out, out


def test_zc_a_credential_in_an_init_container_is_found_by_b():
    for doc in (_env_doc([{"name": "DB_PASSWORD", "value": "x"}], init=True),
                _env_doc([], ["--api-key=abc"], init=True),
                _env_doc([{"name": "URL", "value": "http://u:abc@h/"}], init=True)):
        assert P.detect_b([doc]) == {"Deployment/x"}, doc
    assert P.detect_b([_env_doc([{"name": "A", "value": "x"}], init=True)]) == set()


def test_s_no_sentinel_text_reaches_stdout_or_stderr():
    hit, _ = P.detect_a(CHART, CHART.LIVE)
    assert hit, "the probe cannot see: no sentinel reached any object"
    code, out, err = offline()
    assert P.SENTINEL_PREFIX not in out + err, "a sentinel was printed"
    assert "letters AB;" in out or "letters N;" in out


def test_zd_a_list_leaf_whose_sentinel_lands_nowhere_is_a_gap_not_a_pass():
    # the template reads accessKey only while the item's other field is set; helm's
    # --set on users[0].accessKey replaces the list, so that field is gone in the render
    expr = ('ternary (index .Values.foo.users 0).accessKey "none" '
            '(not (empty (index .Values.foo.users 0).note))')
    with scratch_chart("FOO_CONF", expr):
        a, changed = _a_keys(CHART.LIVE)
    hits = [c for c in changed if c.endswith(P.UNPLACED) and "foo.users[0].accessKey" in c]
    assert hits, ("an unplaced list leaf was not reported", changed)
    assert P.exit_code(0, 0, 0, 0, len(hits), 0) == 3


if __name__ == "__main__":
    if yaml is None:
        print("PRECONDITION: PyYAML is not importable; nothing was checked")
        sys.exit(2)
    p = subprocess.run(["helm", "version", "--short"], capture_output=True, text=True)
    if p.returncode != 0:
        print("PRECONDITION: helm is not on PATH; nothing was checked")
        sys.exit(2)
    EXPECTED_TEST_COUNT = 31
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  expected %d tests, collected %d -- a test silently disappeared"
              % (EXPECTED_TEST_COUNT, len(tests)))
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

