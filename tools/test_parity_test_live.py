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
# ConfigMap/gya-frontend-minio is B since detector B reads PW_ASSIGN_RE inside a larger name: the
# minio subchart's add-user script assigns SECRETKEY_TMP="<a file path>" (a path, not a key)
# Deployment/gya-frontend-minio stays readable: its env MINIO_PROMETHEUS_AUTH_TYPE ends in AUTH_TYPE
# (a mode, exempt in CRED_NAME_RE; owner decision round 8), and its checksum/secrets annotation key
# is exempt by META_KEY_EXEMPT. So this map is the pre-round-8 map (no minio Deployment).
_OLD_LIVE = {"ConfigMap/gya-frontend-config": "AB", "ConfigMap/gya-backend-config": "AB",
             "ConfigMap/gya-frontend-minio": "B",
             "Deployment/gya-frontend-cloudflared": "ABN", "Deployment/litellm": "AB",
             "Deployment/gya-backend-postgres": "AB"}
_NEW_LIVE = {"ConfigMap/gya-frontend-config": "AB", "ConfigMap/gya-backend-config": "AB",
             "ConfigMap/gya-frontend-minio": "B",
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
    assert "undeclared=0" in out and "drift=0" in out and "missing=0" in out and "unread=11" in out, out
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
        find(test, "configmaps", "litellm-config").setdefault("data", {})["PLANT_CONF"] = PLANTED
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
        find(live, "configmaps", "litellm-config").setdefault("data", {})["GYA_DEBUG_STAGES"] = "0"
        find(test, "configmaps", "litellm-config").setdefault("data", {})["GYA_DEBUG_STAGES"] = "1"
    code, out, _ = offline(edit)
    cells = line_with(out, ".data.GYA_DEBUG_STAGES").split()
    assert cells[2:] == ["0", "1", "UNDECLARED"], cells
    assert "ConfigMap/litellm-config" in cells[0]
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
    held = {k for k, v in unread.items() if v != "R"}  # a detector holds it unread
    assert role <= uncapped | held, sorted(role - uncapped - held)
    # the role may name an object a detector now holds unread (never requested either way)
    print("  role names objects that a detector holds unread: %s" % sorted(role & held))
    assert uncapped - role == r_rows, sorted(uncapped - role)
    # no committed object is R today: the Postgres Deployment that is not in the
    # role is caught by B (a USER name beside a password name) on both shapes
    assert r_rows == set(), r_rows
    if _shape() == "old":
        assert role - capped == role & held, "on the old shape the role is the read list plus what a detector holds"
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
    t_gone = ("test", "gya-test", "configmaps", "litellm-config")
    code, out, _ = offline(missing={t_gone})
    assert "MISSING:test" in line_with(out, "ConfigMap/litellm-config") and code == 1


def test_o_the_cloudflared_row_is_unread_by_design_and_prints_no_field():
    code, out, err = offline()
    row = line_with(out, "gya-frontend-cloudflared")
    assert "UNREAD-BY-DESIGN" in row and "Deployment/gya-frontend-cloudflared" in row, row
    assert ("letters ABN;" if _shape() == "old" else "letters N;") in row, row
    # one row; the NOTE lines (a declared difference whose object is not read) name an object, not a row.
    # A chart that runs two tunnel copies also renders a cloudflared PodDisruptionBudget: a kind that is
    # not compared, so one NOT-COMPARED-KIND row per site that renders it (0.4.0 rehearsal, R11)
    cf = [l for l in out.splitlines() if not l.startswith("NOTE:") and "cloudflared" in l.lower()]
    assert sum("NOT-COMPARED-KIND" not in l for l in cf) == 1, out
    nc_cf = [k for site in ("live", "test") for k in P.not_compared(CHART, site) if "cloudflared" in k]
    assert sum("NOT-COMPARED-KIND" in l for l in cf) == len(nc_cf), (cf, nc_cf)
    assert all(l.split()[0] in nc_cf for l in cf if "NOT-COMPARED-KIND" in l), (cf, nc_cf)
    assert "unread=11" in out and "undeclared=0" in out and "missing=0" in out and "drift=0" in out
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
        assert len(readable) == 10, readable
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
def scratch_chart(env_name, value_expr, as_ref=False, extra_file=None, values_extra="", values_edit=None):
    """A copy of the chart with one extra inline env entry on the ui Deployment,
    optionally one more template (templates/zz-extra.yaml), more values.yaml text, and
    values_edit (a function on the values.yaml text, to add a key inside an existing map)."""
    saved = CHART._CHART
    with tempfile.TemporaryDirectory() as tmp:
        dst = os.path.join(tmp, "goat-yard-archive")
        shutil.copytree(saved, dst)
        if values_edit:
            vp = os.path.join(dst, "values.yaml")
            with open(vp, encoding="utf-8") as f:
                vt = values_edit(f.read())
            with open(vp, "w", encoding="utf-8") as f:
                f.write(vt)
        with open(os.path.join(dst, "values.yaml"), "a", encoding="utf-8") as f:
            f.write('\nfoo:\n  password: ""\n  conf: ""\n  users:\n    - accessKey: ""\n      note: x\n')
            f.write(values_extra)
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
        if extra_file:
            with open(os.path.join(dst, "templates", "zz-extra.yaml"), "w", encoding="utf-8") as f:
                f.write(extra_file)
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


def _c_doc(extra=None, kind_of_list="containers", pod=None, name="ui"):
    """A Deployment whose one container carries `extra` fields (probes, lifecycle, ...)."""
    c = {"name": name, "image": "i"}
    c.update(extra or {})
    ps = {kind_of_list: [c]}
    ps.update(pod or {})
    return {"kind": "Deployment", "metadata": {"name": "x"}, "spec": {"template": {"spec": ps}}}


def test_ze_b_reads_every_string_of_every_container_and_the_pod_spec():
    P1 = "PLANTED1"
    caught = {
        "readinessProbe exec command -u": (
            _c_doc({"readinessProbe": {"exec": {"command": ["curl", "-u", "admin:" + P1, "http://x"]}}}),
            "containers[ui].readinessProbe.exec.command[1]"),
        "livenessProbe httpHeaders Authorization": (
            _c_doc({"livenessProbe": {"httpGet": {"path": "/", "httpHeaders": [
                {"name": "Authorization", "value": "Basic " + P1}]}}}),
            "containers[ui].livenessProbe.httpGet.httpHeaders[0] (name)"),
        "httpHeaders credential-shaped name": (
            _c_doc({"startupProbe": {"httpGet": {"path": "/", "httpHeaders": [
                {"name": "X-Api-Key", "value": P1}]}}}),
            "containers[ui].startupProbe.httpGet.httpHeaders[0] (name)"),
        "lifecycle preStop -p<secret>": (
            _c_doc({"lifecycle": {"preStop": {"exec": {"command": ["sh", "-c", "mysql -p" + P1]}}}}),
            "containers[ui].lifecycle.preStop.exec.command[2]"),
        "lifecycle --user user:pw (two items)": (
            _c_doc({"lifecycle": {"postStart": {"exec": {"command": ["curl", "--user", "a:" + P1]}}}}),
            "containers[ui].lifecycle.postStart.exec.command[1]"),
        "workingDir": (_c_doc({"workingDir": "/srv password=" + P1}), "containers[ui].workingDir"),
        "flag in another string field": (_c_doc({"terminationMessagePath": "--api-key=" + P1}),
                                         "containers[ui].terminationMessagePath"),
        "env entry's own other field": (
            _c_doc({"env": [{"name": "A", "valueFrom": {"fieldRef": {"fieldPath": "password=" + P1}}}]}),
            "containers[ui].env[A].valueFrom.fieldRef.fieldPath"),
        "ephemeral container args": (
            _c_doc({"args": ["--api-key=" + P1]}, kind_of_list="ephemeralContainers"),
            "ephemeralContainers[ui].args[0]"),
        "ephemeral container probe": (
            _c_doc({"readinessProbe": {"exec": {"command": ["x", "-p" + P1]}}}, kind_of_list="ephemeralContainers"),
            "ephemeralContainers[ui].readinessProbe.exec.command[1]"),
        "init container lifecycle": (
            _c_doc({"lifecycle": {"preStop": {"exec": {"command": ["curl", "-u", "a:" + P1]}}}},
                   kind_of_list="initContainers"),
            "initContainers[ui].lifecycle.preStop.exec.command[1]"),
        "pod spec value shape": (
            _c_doc(pod={"dnsConfig": {"options": [{"name": "x", "value": "password=" + P1}]}}),
            "podSpec.dnsConfig.options[0].value"),
        "pod spec userinfo": (_c_doc(pod={"hostname": "http://u:%s@h/" % P1}), "podSpec.hostname"),
    }
    for label, (doc, want) in caught.items():
        found = P.b_findings(doc)
        assert want in found, "B missed %s (got %s)" % (label, found)
        assert P1 not in json.dumps(found), "a finding printed a value: %s" % label
        assert P.detect_b([doc]) == {"Deployment/x"}, label
    clean = {
        "plain probe": _c_doc({"readinessProbe": {"exec": {"command": ["curl", "-s", "http://x"]},
                                                  "httpGet": {"path": "/", "httpHeaders": [
                                                      {"name": "Accept", "value": "text/html"}]}}}),
        "lone --user": _c_doc({"lifecycle": {"preStop": {"exec": {"command": ["curl", "--user"]}}}}),
        "--user without a colon": _c_doc({"lifecycle": {"preStop": {"exec": {"command": ["x", "--user", "bob"]}}}}),
        "references": _c_doc({"workingDir": "/srv password=$(PW)", "lifecycle": {"preStop": {"exec": {
            "command": ["sh", "-c", "mysql --host=${H}"]}}}}),
        # a bare flag word, no value after it (with a value the F3 line rule fires: "--token abc")
        "pod flag text is value-shape only": _c_doc(pod={"hostname": "--token"}),
        "pod -u pair is value-shape only": _c_doc(pod={"hostAliases": [{"hostnames": ["-u", "a:b"]}]}),
        "secret reference in env": _c_doc({"env": [{"name": "A", "valueFrom": {"secretKeyRef": {"name": "n", "key": "k"}}}]}),
    }
    for label, doc in clean.items():
        assert not P.b_findings(doc), "B fired on a clean shape: %s (%s)" % (label, P.b_findings(doc))
    # the older findings keep their strings
    assert P.b_findings(_env_doc([{"name": "DB_PWD", "value": "x"}])) == ["containers[c].env[DB_PWD] (name)"]
    assert P.b_findings(_env_doc([], ["a", "--api-key=abc"])) == ["containers[c].args[1]"]
    assert P.b_findings(_env_doc([], ["a", "-u", "u:p"])) == ["containers[c].args[1]"]
    assert P.b_findings(_env_doc([], ["a", "--user", "u:p"])) == ["containers[c].args[1]"]


def test_zf_the_password_shape_reads_a_word_inside_a_name_json_quotes_and_user_flags():
    P1 = "PLANTED1"
    hit = ["DB_PASSWORD=" + P1, "MINIO_ROOT_PASSWORD: " + P1, "client_secret: " + P1, "secret_key=" + P1,
           "access_token=" + P1, "AWS_SECRET_ACCESS_KEY=" + P1, "-DdbPassword=" + P1,
           '{"password": "%s"}' % P1, "{'api_key': '%s'}" % P1, 'run DB_PASSWORD="%s" now' % P1]
    for v in hit:
        assert P.PW_ASSIGN_RE.search(v) and P._value_shape(v), "missed: %s" % v.replace(P1, "<v>")
    miss = ["password: $(X)", "PASSWORD=${X}", "token=$TOKEN_VAR", '"password": ""', "password: ''",
            "-p8080", "token: $(cat /f)"]  # AUTH_TYPE=basic is a finding since round 7 (auth word; see test_zt)
    for v in miss:
        assert not P._value_shape(v), "fired on a clean shape: %s" % v
    # --user in one item, and as a pair
    for v in ("--user=a:" + P1, "--user a:" + P1):
        assert P.CRED_SHORT_RE.search(v), v
    assert not P.CRED_SHORT_RE.search("--user=bob") and not P.CRED_SHORT_RE.search("--username")
    # the same shapes through b_findings: ConfigMap value, args, env value
    for v in hit:
        assert P.b_findings({"kind": "ConfigMap", "metadata": {"name": "x"}, "data": {"a.conf": v}}), v
        assert P.b_findings(_env_doc([], ["sh", "-c", v])), v
        assert P.b_findings(_env_doc([{"name": "OPTS", "value": v}])), v
    assert P.b_findings(_env_doc([], ["--user", "a:" + P1]))
    assert P.b_findings(_env_doc([], ["--user=a:" + P1]))
    assert not P.b_findings({"kind": "ConfigMap", "metadata": {"name": "x"}, "data": {"a": "password: $(X)"}})


def _extra_cm(expr):
    return ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: {{ .Release.Name }}-zz-extra\n"
            "data:\n  k: {{ %s | quote }}\n" % expr)


_CM_IF_ONLY = ("{{- if .Values.foo.password }}\napiVersion: v1\nkind: ConfigMap\nmetadata:\n"
               "  name: {{ .Release.Name }}-zz-extra\ndata:\n  k: v\n{{- end }}\n")


def test_zg_a_sees_a_value_through_a_template_transform_but_not_through_an_if():
    for expr in (".Values.foo.password | b64enc", ".Values.foo.password | sha256sum",
                 ".Values.foo.password | trunc 8", '.Values.foo.password | replace "PARITY" ""'):
        with scratch_chart("FOO_CONF", expr):
            assert _ui_caught() == (True, False), "an env value through: %s" % expr
    with scratch_chart("FOO_CONF", '"x"', extra_file=_extra_cm(".Values.foo.password | b64enc")):
        a, _ = _a_keys(CHART.LIVE)
        assert any(k.endswith("-zz-extra") for k in a), "a ConfigMap value through b64enc"
    with scratch_chart("FOO_CONF", '"x"', extra_file=_extra_cm(".Values.foo.password | sha256sum")):
        a, _ = _a_keys(CHART.LIVE)
        assert any(k.endswith("-zz-extra") for k in a), "a ConfigMap value through sha256sum"
    # truthiness only: the same output for any non-empty value
    with scratch_chart("FOO_CONF", 'ternary "yes" "no" (not (empty .Values.foo.password))'):
        assert _ui_caught() == (False, False), "a value used only in an `if`"
    with scratch_chart("FOO_CONF", '"x"', extra_file=_CM_IF_ONLY):
        a, changed = _a_keys(CHART.LIVE)
        assert not any(k.endswith("-zz-extra") for k in a), "an object that exists under an `if` only"
    # the one exception: a pod-template checksum/ annotation of 64 lowercase hex
    h = "ab12" * 16
    doc = {"kind": "Deployment", "metadata": {"name": "x", "annotations": {"checksum/top": h}},
           "spec": {"template": {"metadata": {"annotations": {
               "checksum/config": h, "checksum/secret": h, "checksum/short": "abc", "checksum/up": h.upper(),
               "other/key": h, "checksum/odd": h + "0"}}, "spec": {}}}}
    ann = P._comparable(doc)["spec"]["template"]["metadata"]["annotations"]
    assert sorted(ann) == ["checksum/odd", "checksum/short", "checksum/up", "other/key"], sorted(ann)
    assert P._comparable(doc)["metadata"]["annotations"] == {"checksum/top": h}, "only the pod template's"
    assert "checksum/config" in doc["spec"]["template"]["metadata"]["annotations"], "input changed"
    # and end to end: the committed chart's checksum/ annotations do not make a deployment unread
    a, changed = _a_keys(CHART.LIVE)
    assert UI not in a and changed == [], (sorted(a), changed)


_SPEC_DROP = (r"STALE:(\S+)",)


def _spec_without(tmp, patterns=_SPEC_DROP):
    """A copy of the committed spec without the entries a plain run reports under
    these status patterns (the cluster entries that are STALE today)."""
    _, out, _ = offline()
    drop = set()
    for rx in patterns:
        drop |= set(re.findall(rx, out))
    spec = yaml.safe_load(open(P.DEFAULT_SPEC, encoding="utf-8"))
    for sect in ("differences", "cluster"):
        spec[sect] = [e for e in spec.get(sect) or [] if e.get("id") not in drop]
    sp = os.path.join(tmp, "spec.yaml")
    with open(sp, "w", encoding="utf-8") as f:
        yaml.safe_dump(spec, f)
    return sp


@contextlib.contextmanager
def patched_plan(edit):
    """read_plan with its result edited: edit(site, (names, unread, changed))."""
    orig = P.read_plan
    P.read_plan = lambda chart, site, role=None: edit(site, orig(chart, site, role))
    try:
        yield
    finally:
        P.read_plan = orig


def _run_with(spec_patterns=_SPEC_DROP, plan_edit=None, fixture_edit=None, **kw):
    """run() on the committed fixtures with a spec that has no STALE entry (and
    optionally no UNCHECKABLE one), so a lone drift, missing object or gap decides the code."""
    with tempfile.TemporaryDirectory() as tmp:
        sp = _spec_without(tmp, spec_patterns)
        fx = os.path.join(tmp, "fx")
        write_fixture(fx, fixture_edit, **kw)
        with patched_plan(plan_edit or (lambda site, plan: plan)):
            return run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                             "--from-dir", fx, "--spec", sp])


def test_zh_drift_and_nothing_else_exits_1():
    code, out, err = _run_with()
    assert code == 3 and "stale=0" in out and "drift=0" in out and "undeclared=0" in out and "missing=0" in out, (code, out)

    def late(live, test):
        find(test, "deployments.apps", "gya-frontend-api")["metadata"]["managedFields"].append(
            {"manager": "kubectl-edit", "operation": "Update", "time": T_LATER})
    code, out, err = _run_with(fixture_edit=late)
    assert "drift=1" in out and "undeclared=0" in out and "missing=0" in out and "stale=0" in out, out
    assert code == 1, "a DRIFT row alone must exit 1, got %s" % code


def test_zi_a_missing_object_and_nothing_else_exits_1():
    gone = ("test", "gya-test", "configmaps", "litellm-config")
    code, out, err = _run_with(missing={gone})
    assert "missing=1" in out and "undeclared=0" in out and "drift=0" in out and "stale=0" in out, out
    assert code == 1, "a MISSING object alone must exit 1, got %s" % code


def _no_unread(site, plan):
    return plan[0], {}, []


@contextlib.contextmanager
def _no_not_compared():
    """not_compared() with nothing in it: the Ingress, PVC and ServiceAccount rows are gaps."""
    orig = P.not_compared
    P.not_compared = lambda chart, site, role=None: []
    try:
        yield
    finally:
        P.not_compared = orig


def test_zj_an_unplaced_list_leaf_and_nothing_else_exits_3():
    patterns = _SPEC_DROP + (r"UNCHECKABLE:(\S+)",)
    with _no_not_compared():
        code, out, err = _run_with(patterns, plan_edit=_no_unread)
    assert code == 0 and "unread=0" in out and "uncheckable=0" in out, (code, out)

    def unplaced(site, plan):
        return plan[0], {}, (["rel:foo.users[0].accessKey" + P.UNPLACED] if site == "live" else [])
    code, out, err = _run_with(patterns, plan_edit=unplaced)
    assert "unread=0" in out and "uncheckable=0" in out and "undeclared=0" in out, out
    assert code == 3, "an unplaced list leaf alone must exit 3, got %s" % code
    assert re.search(r"LEVEL WITH GAPS: 0 unread, 0 uncheckable, 1 list leaves unplaced, 0 leaves", out), out


def test_zk_a_sentinel_render_that_fails_is_a_fault_exit_2():
    class Shim:
        def __getattr__(self, n):
            return getattr(CHART, n)

        def _render_one(self, release, ns, values, sets=()):
            if sets:
                raise AssertionError("helm template failed: PLANTEDMSG")
            return CHART._render_one(release, ns, values)

    saved_load, saved_plan = P._load_chart_test, dict(P._PLAN)
    P._load_chart_test = lambda: Shim()
    P._PLAN.clear()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                                       "--from-dir", tmp])
    finally:
        P._load_chart_test = saved_load
        P._PLAN.clear()
        P._PLAN.update(saved_plan)
    assert code == 2 and "sentinel render" in err, (code, err)
    assert "PLANTEDMSG" not in out + err and "DIFFERENCES" not in out, (out, err)


def test_zl_a_leaf_that_changes_which_objects_render_is_a_gap():
    with scratch_chart("FOO_CONF", '"x"', extra_file=_CM_IF_ONLY):
        a, changed = _a_keys(CHART.LIVE)
    moved = [c for c in changed if not c.endswith(P.UNPLACED)]
    assert any(c.endswith(":foo.password") for c in moved), changed
    patterns = _SPEC_DROP + (r"UNCHECKABLE:(\S+)",)

    def moved_leaf(site, plan):
        return plan[0], {}, (["rel:foo.password"] if site == "test" else [])
    code, out, err = _run_with(patterns, plan_edit=moved_leaf)
    assert "unread=0" in out and "uncheckable=0" in out, out
    assert code == 3, "a leaf that changes what renders must be a gap, got %s" % code
    assert re.search(r"LEVEL WITH GAPS: 0 unread, 0 uncheckable, 0 list leaves unplaced, "
                     r"1 leaves that change which objects render", out), out
    assert "rel:foo.password" not in out, "the leaf path is not printed"


def test_zm_classify_puts_forbidden_first_and_a_missing_namespace_is_a_fault():
    c = P._classify
    assert c('Error from server (NotFound): configmaps "x" not found') == "missing"
    assert c('Error from server (Forbidden): configmaps "NotFoundCfg" is forbidden: cannot get') == "fault"
    assert c('Error from server (Forbidden): configmaps "a" is forbidden (NotFound)') == "fault"
    assert c('Error from server (NotFound): namespaces "gya-test" not found') == "fault"
    assert c("something is NotFound but not in parentheses") == "fault"
    assert c("") == "fault"

    class R:
        returncode, stdout = 1, ""

    def through(stderr):
        R.stderr = stderr
        saved = subprocess.run
        subprocess.run = lambda *a, **k: R()
        try:
            return P.fetch("live", LIVE_CTX, "gya-frontend", "configmaps", "NotFoundCfg")
        finally:
            subprocess.run = saved
    assert through('Error from server (NotFound): configmaps "NotFoundCfg" not found') is None
    for text in ('Error from server (Forbidden): configmaps "NotFoundCfg" is forbidden',
                 'Error from server (NotFound): namespaces "gya-frontend" not found'):
        try:
            through(text)
        except P.ReadFault:
            pass
        else:
            raise AssertionError("not a fault: " + text)


def test_zn_a_row_path_off_the_name_alphabet_is_withheld():
    assert P._safe_path(".data.GOOD_KEY.x/y[0]-z:1") == ".data.GOOD_KEY.x/y[0]-z:1"
    assert P._safe_path("a" * 200) == "a" * 200
    for bad in ("a" * 201, "", "has space", "a=b", "tab\tx", "line\nx", "q\"x", "caf\u00e9", "abc\n", None, 5):
        assert P._safe_path(bad) == "<path withheld>", repr(bad)

    def edit(live, test):
        data = find(test, "configmaps", "litellm-config").setdefault("data", {})
        data["bad key=PLANTEDKEY"] = "v"
        data["GOOD_KEY"] = "v"
    code, out, err = offline(edit)
    assert "<path withheld>" in out and "PLANTEDKEY" not in out + err, out
    assert ".data.GOOD_KEY" in out


def test_zp_b_reads_value_shapes_in_annotations_and_labels():
    P1 = "PLANTED1"
    cm = {"kind": "ConfigMap", "metadata": {"name": "x", "annotations": {
        "example.com/endpoint": "https://admin:" + P1 + "@db.example"}}, "data": {}}
    dep = {"kind": "Deployment", "metadata": {"name": "d"}, "spec": {"template": {
        "metadata": {"annotations": {"x/auth": "Bearer " + P1}}, "spec": {"containers": []}}}}
    lab = {"kind": "Service", "metadata": {"name": "s", "labels": {"note": "password=" + P1}}}
    for doc, want in ((cm, "metadata.annotations.example.com/endpoint"),
                      (dep, "template.metadata.annotations.x/auth"),
                      (lab, "metadata.labels.note")):
        got = P.b_findings(doc)
        assert want in got, (want, got)
        assert not any(P1 in g for g in got), "a finding carries the value"
    # a checksum, a plain label and an app name are not credentials
    quiet = {"kind": "Deployment", "metadata": {"name": "d", "labels": {"app": "ui"}}, "spec": {"template": {
        "metadata": {"annotations": {"checksum/config": "a" * 64}, "labels": {"app": "ui"}},
        "spec": {"containers": []}}}}
    assert P.b_findings(quiet) == [], P.b_findings(quiet)


def test_zq_the_role_names_no_object_the_tool_never_reads():
    _, docs = _rbac_docs()
    role = {"%s/%s" % (P.KIND_OF[r], n) for per in _plan_from_rbac(docs).values()
            for r, names in per.items() for n in names}
    # the role is live's (ruling 20261222a): what it grants, less what the tool reads on live, must be empty
    plan, _, _ = P.read_plan(CHART, "live", os.path.join(_HERE, "parity-reader-rbac.yaml"))
    read = {"%s/%s" % (P.KIND_OF[r], n) for per in plan.values() for r, names in per.items() for n in names}
    assert read, "nothing read: the check below would pass on nothing"
    over = sorted(role - read)
    assert over == [], "the role grants a get the tool never makes: %s" % over


def test_zo_a_site_with_nothing_planned_to_read_is_a_fault_exit_2():
    with tempfile.TemporaryDirectory() as tmp:
        role = os.path.join(tmp, "role.yaml")
        with open(role, "w", encoding="utf-8") as f:
            yaml.safe_dump({"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "ClusterRole",
                            "metadata": {"name": "x"}, "rules": []}, f)
        code, out, err = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                                   "--from-dir", tmp, "--role", role])
    assert code == 2 and "nothing is planned to be read" in err and "DIFFERENCES" not in out, (code, out, err)

    def empty_test(site, plan):
        return ({} if site == "test" else plan[0]), plan[1], plan[2]
    with tempfile.TemporaryDirectory() as tmp:
        with patched_plan(empty_test):
            code, out, err = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                                       "--from-dir", tmp])
    assert code == 2 and "the test site" in err, (code, err)


# --------------------------------------------------------------------------
# round 7 (cold review of 0e77ac3): every value is made up

FK = "FAKEPLANT123"
_DIGEST = "a1b2c3d4" * 8  # 64 hex, made up


def _cm(value, key="a.conf"):
    return {"kind": "ConfigMap", "metadata": {"name": "x"}, "data": {key: value}}


def test_zr_the_word_list_login_references_and_linear_time():
    import time
    hit = ["general_settings:\n  master_key: " + FK, "pass: " + FK, "passphrase: " + FK, "auth: " + FK,
           "key: " + FK, "login: u:" + FK, "login=bob:" + FK, '"login": "bob:%s"' % FK,
           '{"accessKey": "%s"}' % FK, '{"privateKey": "%s"}' % FK, "access_key=" + FK,
           "creds: " + FK, "cred=" + FK, "dsn=" + FK, "jwt: " + FK, "salt=" + FK, "cookie: " + FK,
           "signing: " + FK, "monkey: " + FK, "bypass: " + FK, "oauth: " + FK]
    for v in hit:
        assert P.PW_ASSIGN_RE.search(v) and P._value_shape(v), "missed: %s" % v.replace(FK, "<v>")
        assert P.b_findings(_cm(v)) == ["data.a.conf (value shape)"], v.replace(FK, "<v>")
    clean = ["login: bob", "login: $(X)", "key: ", "key: $(K)", "loginx: y"]  # "the password is x" moved: AG-1
    for v in clean:
        assert not P._value_shape(v), "fired on a clean shape: %s" % v.replace(FK, "<v>")
    # 1b: LiteLLM's reference form is a reference only when NAME ends at the end, a space, a quote or a comma
    for v in ("api_key: os.environ/OPENAI_API_KEY", "api_key: os.environ/OPENAI_API_KEY\n",
              '"api_key": "os.environ/OPENAI_API_KEY"', "api_key: os.environ/NAME_2,"):
        assert not P._value_shape(v), "a reference was flagged: %s" % v
    for v in ("api_key: os.environ/OPENAI_API_KEY!x", "api_key: os.environ/OPENAI_API_KEYx",
              "api_key: os.environ/OPENAI_API_KEY.x", "api_key: os.environ/"):
        assert P._value_shape(v), "not a reference but not flagged: %s" % v
    # 1a: linear. A 200 000-character unbroken value, in the shapes that make a search quadratic
    n = 200000
    adversaries = ["a" * n, "key" * (n // 3), "password" * (n // 8), "=a:" * (n // 3), "://" * (n // 3),
                   "sk-" * (n // 3), "login" * (n // 5), "a:b@" * (n // 4), "basic " * (n // 6),
                   "-" * n, "." * n, "@" * n, "k" * (n - 1) + "=",
                   # round 9: the shapes of the new rules (LINE_CRED_RE, _hadoop_pair, redis -a, flags with
                   # a dot, whole-token words, name separators)
                   "password" + " " * n, "key " * (n // 4), "requirepass x\n" * (n // 14), "# password x\n" * (n // 13),
                   "--a." * (n // 4), "<password>" * (n // 10), "x-auth-" * (n // 7), "<name>" * (n // 6),
                   "<name>key</name>" * (n // 16), "redis-cli " * (n // 10), "redis-cli -a " * (n // 13),
                   "pw " * (n // 3), "-a " * (n // 3), "p" * (n - 1) + "w", "\"\"" * (n // 2),
                   "password " + "\"" * n, "password" + ":'" * (n // 2)]
    import signal

    def _too_slow(signum, frame):
        raise AssertionError("a search took over 20 s: it is not linear")
    old = signal.signal(signal.SIGALRM, _too_slow)
    try:
        for s in adversaries:
            # each entry point has its own 1 s (round 9 added entry points: one budget for all of them
            # would be a tighter test than the 0.5 s a quadratic search needs ten times over)
            for call in (lambda: P._value_shape(s), lambda: P.CRED_NAME_RE.search(s),
                         lambda: P.b_findings(_env_doc([{"name": "A", "value": s}], [s, "--" + s + "!"])),
                         lambda: P.b_findings(_env_doc([{"name": s, "value": "x"}], ["redis-cli", "-a", s]))):
                signal.alarm(20)  # a quadratic search is stopped here instead of hanging the run
                t0 = time.perf_counter()
                call()
                dt = time.perf_counter() - t0
                signal.alarm(0)
                assert dt < 1.0, "a %d-character value took %.2f s: %r" % (len(s), dt, s[:12])
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def test_zs_url_userinfo_with_an_empty_user_or_no_password_and_schemeless_userinfo():
    hit = ["redis://:%s@h:6379" % FK, "https://%s@github.com/x" % FK, "postgres://user@host",
           "--db=u:%s@h" % FK, "u:%s@h:5432/db" % FK, "x;u:%s@h" % FK, "a,u:%s@h" % FK,
           "--db=u:" + "p=w==@h", "postgres://u:%s@h/db" % FK]
    for v in hit:
        assert P._value_shape(v), "missed: %s" % v.replace(FK, "<v>")
        assert P.b_findings(_env_doc([{"name": "OPTS", "value": v}])), v.replace(FK, "<v>")
        assert P.b_findings(_env_doc([], ["run", v])), v.replace(FK, "<v>")
    clean = ["x/y:1.2@sha256:" + _DIGEST, "x/y:1.2@sha512:" + _DIGEST * 2, "redis:7@sha256:" + _DIGEST,
             "ghcr.io/o/r/backend@sha256:" + _DIGEST, "postgres://u:$(PGPASSWORD)@h/db",
             "https://$(TOK)@h/x", "https://${TOK}@h", "u:$(PW)@h", "--db=u:$PW@h", "git@github.com:o/r.git",
             "plain"]
    for v in clean:
        assert not P._value_shape(v), "fired on a clean shape: %s" % v
    image = "x/y:1.2@sha256:" + _DIGEST
    assert not P.b_findings(_c_doc({"image": image})), "an image with a digest was flagged"
    assert not P.b_findings(_env_doc([{"name": "IMG", "value": image}]))


def test_zt_basic_tokens_and_known_token_shapes_anywhere_in_a_value():
    hit = ["Basic " + FK, "authorization: x", "BASIC " + "dGVzdDp0" + "ZXN0", "-----BEGIN RSA PRIVATE " + "KEY-----",
           "-----BEGIN PRIVATE " + "KEY-----", "-----BEGIN OPENSSH PRIVATE " + "KEY-----",
           "ghp_" + "A1b2" * 9, "gho_" + "Z" * 36, "AKIA" + "FAKEPLANT" + "1234567", "ASIA" + "FAKEPLANT" + "1234567",
           "sk-" + "FAKE" * 5, "sk-" + "a-b_" * 6, "xoxb-1", "xoxs-1", "glpat-" + "x"]
    for v in hit:
        assert P._value_shape(v), "missed: %s" % v
        assert P.b_findings(_cm("see " + v + " end", key="tls.pem")) == ["data.tls.pem (value shape)"], v
    # "Basic FAKE" and "basic 1234567" are findings since the F3 line rule (cold review of 6e1fac5: a
    # line whose first word is a credential word, then a token); they are pinned in test_zz_...
    clean = ["Basic", "-----BEGIN CERTIFICATE-----", "ghp_" + "A" * 35,
             "AKIA" + "F" * 15, "sk-" + "a" * 19, "xoxz-1", "glpa-x", "sk" + "a" * 30]
    for v in clean:
        assert not P._value_shape(v), "fired on a clean shape: %s" % v
    assert P.AUTH_WORD_RE.search("Basic " + FK) and not P.AUTH_WORD_RE.search("Basic 1234567")


def test_zu_names_args_and_binary_data():
    # 1g: names (env names and ConfigMap data keys)
    for n in ("DB_CREDS", "CRED", "creds", "JWT", "SALT", "SIGNING", "COOKIE", "SIGNING_KEY", "AUTH", "BASIC_AUTH"):
        assert P.CRED_NAME_RE.search(n), n
        assert P.b_findings(_env_doc([{"name": n, "value": "x"}])) == ["containers[c].env[%s] (name)" % n], n
        assert P.b_findings({"kind": "ConfigMap", "metadata": {"name": "x"}, "data": {n: "x"}}) == [
            "data.%s (key)" % n], n
    for n in ("CREDIT_LIMIT", "APP_ENV", "AUTHOR", "SPINDLE", "PINNED", "PINS"):
        assert not P.CRED_NAME_RE.search(n), n
    # cold review of 6e1fac5, F4b: AUTH is any underscore-separated word EXCEPT a name that ends in
    # AUTH_TYPE (owner decision round 8); BEARER and LOGIN anywhere; PIN and OTP only as a whole word
    for n in ("AUTH_TYPE", "MINIO_PROMETHEUS_AUTH_TYPE", "x_auth_type"):
        assert not P.CRED_NAME_RE.search(n), n
        assert not P.b_findings(_env_doc([{"name": n, "value": "x"}])), n
    for n in ("AUTH_TYPE_X", "SECRET_AUTH_TYPE", "AUTH_TYPES", "AUTH_TYPE_", "AUTH_HEADER", "BASIC_AUTH", "X_AUTH_Y", "BEARER", "API_BEARER_X", "LOGIN", "SSH_LOGIN_URL",
              "PIN", "DB_PIN", "PIN_CODE", "OTP", "SMS_OTP", "OTP_SEED"):
        assert P.CRED_NAME_RE.search(n), n
        assert P.b_findings(_env_doc([{"name": n, "value": "x"}])) == ["containers[c].env[%s] (name)" % n], n
    # 1h: a bare -p followed by an item that is not a number and does not start with -
    assert P.b_findings(_env_doc([], ["-p", FK])) == ["containers[c].args[0]"]
    assert P.b_findings(_env_doc([], ["run", "-p", FK])) == ["containers[c].args[1]"]
    assert not P.b_findings(_env_doc([], ["-p", "5432"])), "-p 5432 is a port"
    assert not P.b_findings(_env_doc([], ["-p", "-v"])) and not P.b_findings(_env_doc([], ["x", "-p"]))
    assert P._paired_user(["-p", FK], 0) and not P._paired_user(["-p", "80"], 0)
    for flag in ("--password", "--pass", "--token", "--basic", "--auth"):
        assert P._paired_user([flag, FK], 0), flag
        assert not P._paired_user([flag], 0), flag
        assert P.b_findings(_env_doc([], [flag, FK])), flag
    assert P.CRED_FLAG_RE.search("--basic") and P.CRED_FLAG_RE.search("-basic=x")
    assert P.b_findings(_c_doc({"lifecycle": {"preStop": {"exec": {"command": ["tool", "-p", FK]}}}})) == [
        "containers[ui].lifecycle.preStop.exec.command[1]"]
    # 1i: binaryData cannot be read, so any key is a finding
    cm = {"kind": "ConfigMap", "metadata": {"name": "x"}, "binaryData": {"blob.bin": "AAAA"}}
    assert P.b_findings(cm) == ["binaryData.blob.bin (not readable)"]
    assert P.detect_b([cm]) == {"ConfigMap/x"}
    assert not P.b_findings({"kind": "ConfigMap", "metadata": {"name": "x"}, "binaryData": {}, "data": {"a": "b"}})


def test_zv_the_stated_limits_are_pinned_both_ways():
    # not caught, by statement (docstring "Does NOT see")
    for v in (FK, "abc" + FK + "def", "password=$ECRETNAME", "https://u:$ECRETNAME@h/x", "token: $TOKEN_VAR",
              "the pass" + "phrase\n" + FK, "OTPSEED=" + FK, "PRIVATE " + FK, "set $up" + "w \"" + FK + "\";"):
        # ("Basic short", "the password is x" moved to the overmatch list: LINE_CRED_RE reads them, AG-1)
        assert not P._value_shape(v), "the stated limit moved (now caught): %s" % v.replace(FK, "<v>")
    # overmatch, by statement
    for v in ("monkey: x", "AUTH_TYPE=basic", "postgres://user@host", "basic configuration", "Basic short",
              "the password is " + FK, "my login is bob and the secret is " + FK):
        assert P._value_shape(v), "the stated overmatch is gone: %s" % v
    # the limits are in the docstring
    for phrase in ("prose that", "$ECRETNAME", "os.environ/NAME", "N-1", "N-2", "N-3", "cold review of 0e77ac3"):
        assert phrase in P.__doc__, phrase


def test_zw_a_leaf_names_parents_lists_integers_and_keys_set_cannot_address():
    tree = {"creds": "x", "auth": None, "pwd": "", "dsn": "d", "salt": "s", "jwt": "j", "bearer": "b",
            "cookie": "c", "signing": "g", "passphrase": "p",
            "credentials": {"admin": "a", "nested": {"deep": "d"}, "port": 8080},
            "secrets": {"db": "x"}, "token": {"a": {"b": "y"}},
            "apiTokens": [{"v": "x", "w": "y"}], "plain": {"x": "y", "n": 5, "f": True},
            "secretFlag": True, "password": 12345678, "ratio": 1.5, "keyRatio": 2.5,
            "tolerations": [{"key": "k", "operator": "Exists"}]}
    leaves, odd = P.credential_leaf_info(tree)
    got = {p: i for p, i in leaves}
    want_str = ["creds", "auth", "pwd", "dsn", "salt", "jwt", "bearer", "cookie", "signing", "passphrase",
                "credentials.admin", "credentials.nested.deep", "secrets.db", "token.a.b",
                "apiTokens[0].v", "apiTokens[0].w"]
    for p in want_str:
        assert got.get(p) is False, (p, sorted(got))
    assert got.get("password") is True and got.get("credentials.port") is True, sorted(got)
    assert sorted(got) == sorted(want_str + ["password", "credentials.port"]), sorted(got)
    assert "secretFlag" not in got and "keyRatio" not in got, "a boolean or a float was set"
    assert odd == [] and sorted(P.credential_leaves(tree)) == sorted(got)
    # 2e: a key --set cannot address, under a credential-named path, is reported (once per key)
    tree = {"secrets": {"a,b": "x", "c": "y"}, "tokenMap": {"k=v": {"deep": "x", "deeper": "z"}},
            "x,y": {"password": "z"}, "plain": {"p,q": "y"}, "creds": {"l[0]": 1},
            "tolerations": [{"key,k": "k"}]}
    leaves, odd = P.credential_leaf_info(tree)
    assert odd == ["creds.l[0]", "secrets.a,b", "tokenMap.k=v", "x,y"], odd
    assert sorted(p for p, _ in leaves) == ["secrets.c"], leaves
    with scratch_chart("FOO_CONF", '"x"', values_extra='\nbarcreds:\n  "a,b": x\n  plain: y\n'):
        a, changed = _a_keys(CHART.LIVE)
    odd_hits = [c for c in changed if c.endswith(P.UNADDRESSABLE)]
    # one per release: every release reads the same values.yaml
    assert len(odd_hits) == len(CHART.LIVE) and all("barcreds.a,b" in c for c in odd_hits), changed
    # and it is a gap: exit 3, counted on its own
    patterns = _SPEC_DROP + (r"UNCHECKABLE:(\S+)",)

    def odd_key(site, plan):
        return plan[0], {}, (["rel:barcreds.a,b" + P.UNADDRESSABLE] if site == "live" else [])
    with _no_not_compared():
        code, out, err = _run_with(patterns, plan_edit=odd_key)
    assert code == 3 and re.search(r"0 leaves that change which objects render, 1 keys --set cannot address",
                                   out), (code, out)
    assert "barcreds" not in out, "the key path is not printed"


def test_zx_an_integer_leaf_under_a_credential_name_is_found_by_the_differs_test():
    values = '\nbar:\n  authPin: 12345678\n  authOn: true\n'
    with scratch_chart("FOO_CONF", '"x"', values_extra=values,
                       extra_file=_extra_cm(".Values.bar.authPin")):
        leaves, odd = P.credential_leaf_info(P.merged_values(CHART, CHART.LIVE[0][2]))
        assert ("bar.authPin", True) in leaves and not any(p == "bar.authOn" for p, _ in leaves), leaves
        a, changed = _a_keys(CHART.LIVE)
        assert any(k.endswith("-zz-extra") for k in a), "an integer leaf that reaches an object was not found"
        assert not any("authOn" in c for c in changed), changed
    # cold review of 6e1fac5, F2: a template that does ARITHMETIC on the integer leaf. A string sentinel
    # makes `add` fail the render (a fault), so only a numeric sentinel passes; mutant m06 fails here.
    with scratch_chart("FOO_CONF", '"x"', values_extra=values,
                       extra_file=_extra_cm(".Values.bar.authPin | add 1")):
        a, changed = _a_keys(CHART.LIVE)
        assert any(k.endswith("-zz-extra") for k in a), "arithmetic on an integer leaf was not marked"
    # the two numeric sentinels differ and have one digit count
    s = [str(base + 7) for base in P.INT_SENTINELS]
    assert s[0] != s[1] and len(s[0]) == len(s[1]) and all(x.isdigit() for x in s), s


def test_zy_rendered_kinds_that_are_not_compared_are_rows_and_gaps():
    for site in ("live", "test"):
        nc = P.not_compared(CHART, site)
        kinds = {k.split("/")[0] for k in nc}
        assert {"Ingress", "PersistentVolumeClaim"} <= kinds and "Secret" not in kinds, (site, sorted(kinds))
        assert not kinds & set(P.COMPARED_KINDS), kinds
    code, out, err = offline()
    rows = [l for l in out.splitlines() if "NOT-COMPARED-KIND" in l]
    want = len(P.not_compared(CHART, "live")) + len(P.not_compared(CHART, "test"))
    assert len(rows) == want and want >= 4, (len(rows), want)
    assert any(l.startswith("Ingress/") and "(kind not compared; live)" in l for l in rows), rows
    assert any(l.startswith("PersistentVolumeClaim/") and "(kind not compared; test)" in l for l in rows), rows
    assert "not-compared=%d" % want in out, out
    # a declared difference about an object that is read on neither site is named, once per entry
    notes = [l for l in out.splitlines() if l.startswith("NOTE: declared difference #")]
    assert any("(Ingress/gya-frontend)" in l and l.endswith("is not checked: the object is not read")
               for l in notes), notes
    spec = yaml.safe_load(open(P.DEFAULT_SPEC, encoding="utf-8"))
    for ei, d in enumerate(spec.get("differences") or []):
        if str(d.get("object")).startswith("Secret/"):
            assert any(l.startswith("NOTE: declared difference #%d (Secret/" % ei) for l in notes), (ei, notes)
    # on any chart: one more Secret entry, in a scratch copy of the list, is named once (0.4.0 rehearsal, R11)
    with tempfile.TemporaryDirectory() as tmp:
        spec.setdefault("differences", [])
        spec["differences"] = list(spec["differences"]) + [
            {"object": "Secret/gya-frontend-secrets", "path": ".data.PARITY_PROBE_ADDRESS",
             "kind": "address", "basis": "a scratch entry of this test"}]
        ix = len(spec["differences"]) - 1
        sp = os.path.join(tmp, "spec.yaml")
        with open(sp, "w", encoding="utf-8") as f:
            yaml.safe_dump(spec, f)
        fx = os.path.join(tmp, "fx")
        write_fixture(fx)
        _, out2, _ = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                               "--from-dir", fx, "--spec", sp])
    mine = [l for l in out2.splitlines()
            if l.startswith("NOTE: declared difference #%d (Secret/gya-frontend-secrets)" % ix)]
    assert len(mine) == 1 and mine[0].endswith("is not checked: the object is not read"), (ix, out2)
    # they count toward exit 3 and are named in the LEVEL WITH GAPS line
    patterns = _SPEC_DROP + (r"UNCHECKABLE:(\S+)",)
    code, out, err = _run_with(patterns, plan_edit=_no_unread)
    assert "unread=0" in out and "uncheckable=0" in out and "undeclared=0" in out, out
    assert code == 3, "rendered kinds that are not compared must be a gap, got %s" % code
    assert re.search(r"LEVEL WITH GAPS: 0 unread, 0 uncheckable, 0 list leaves unplaced, 0 leaves that change "
                     r"which objects render, 0 keys --set cannot address, %d objects of kinds not compared" % want,
                     out), out
    assert P.exit_code(0, 0, 0, 0, want, 0) == 3
    with _no_not_compared():
        code, out, err = _run_with(patterns, plan_edit=_no_unread)
    assert code == 0 and "NOT-COMPARED-KIND" not in out, (code, out)


def test_zza_one_word_list_builds_the_flag_rule_and_the_bare_flag_test():
    # cold review of 6e1fac5, F1
    for flag in ("--dsn", "--jwt", "--creds", "--cookie", "--salt", "--bearer", "--signing-key"):
        assert P._paired_user([flag, FK], 0), flag
        assert P.b_findings(_env_doc([], [flag, FK])), flag
        assert P.b_findings(_env_doc([], ["sh", "-c", "run %s %s" % (flag, FK)])), flag
        assert not P._paired_user([flag], 0), flag  # nothing follows: nothing to pair
    for args in (["--port", "8080"], ["--verbose", "x"], ["-v", "x"], ["--", "x"]):
        assert not P.b_findings(_env_doc([], args)), args
    for w in P.CRED_WORDS:  # every word of the one list is a flag word and a bare-flag word
        flag = "--x-" + w.replace(" ", "-")
        assert P.CRED_FLAG_RE.search(flag + "=1") and P._cred_next_item(flag), w
    # -u/--user and -p are exactly as before
    assert P._paired_user(["-u", "a:b"], 0) and not P._paired_user(["-u", "ab"], 0)
    assert P._paired_user(["-p", FK], 0) and not P._paired_user(["-p", "80"], 0)


def test_zzb_a_whitespace_separated_name_and_value_line_is_a_finding():
    # cold review of 6e1fac5, F3
    hit = ["requirepass " + FK, "masterauth " + FK, "password " + FK, '  set $pwd "' + FK + '";',
           'set $password "%s";' % FK, "port 6379\nrequirepass " + FK + "\nbind x", "\tpass\t" + FK]
    for v in hit:
        assert P.LINE_CRED_RE.search(v) and P._value_shape(v), "missed: %s" % v.replace(FK, "<v>")
        assert P.b_findings(_cm(v)) == ["data.a.conf (value shape)"], v.replace(FK, "<v>")
    # round 9 (AG-1): the first-word anchor is gone, so a word later in the line is a finding too;
    # `#` at the start of a line still skips it
    clean = ["requirepass ${REDIS_PW}", "requirepass $(REDIS_PW)", "requirepass $REDIS_PW", "requirepass",
             "requirepass   ", "port 6379", "# a comment about passwords", "x\n# requirepass " + FK,
             "  \t# requirepass " + FK]
    for v in clean:
        assert not P._value_shape(v), "fired on a clean shape: %s" % v.replace(FK, "<v>")
    assert P._value_shape("a requirepass " + FK) and P._value_shape("x\n  a requirepass " + FK)
    # the stated direction of the prose cases: a prose line with a credential word and a token after it
    # is a finding (overmatch)
    assert P._value_shape("passwords are checked")
    assert P._value_shape("Basic FAKE") and P._value_shape("basic 1234567") and P._value_shape("Basic short")
    # a name with no credential word at all is not seen (stated limit)
    assert not P._value_shape('set $up' + 'w "%s";' % FK)
    assert "Does NOT solve (cold review of e33a362, AG-1" in P.__doc__
    assert not hasattr(P, "WS_ASSIGN_RE"), "WS_ASSIGN_RE is replaced by LINE_CRED_RE"


def test_zzc_annotation_and_label_keys_are_name_checked_except_two_exact_strings():
    # cold review of 6e1fac5, F4a; owner decision round 8: always on; two exact exempt keys
    assert set(P.META_KEY_EXEMPT) == {"checksum/secret", "checksum/secrets"}
    obj = {"kind": "ConfigMap", "metadata": {"name": "x", "annotations": {"example.com/db-password": "a"},
                                             "labels": {"example.com/bearer": "b", "app": "ui"}}, "data": {}}
    tmpl = {"kind": "Deployment", "metadata": {"name": "d"}, "spec": {"template": {
        "metadata": {"annotations": {"x/api-token": "a"}, "labels": {"auth": "b", "app": "ui"}},
        "spec": {"containers": []}}}}
    if True:
        assert P.b_findings(obj) == ["metadata.annotations.example.com/db-password (key)",
                                     "metadata.labels.example.com/bearer (key)"], P.b_findings(obj)
        assert P.b_findings(tmpl) == ["template.metadata.annotations.x/api-token (key)",
                                      "template.metadata.labels.auth (key)"], P.b_findings(tmpl)
        quiet = {"kind": "Service", "metadata": {"name": "s", "labels": {"app.kubernetes.io/name": "ui"},
                                                 "annotations": {"helm.sh/chart": "c"}}}
        assert P.b_findings(quiet) == []
        # the real chart, live and test: no annotation/label key finding (the checksum keys are exempt)
        real_keys = 0
        for rel in (CHART.LIVE, CHART.TEST):
            for d in _plain_docs(rel):
                for part in ("annotations", "labels"):
                    real_keys += len((d.get("metadata") or {}).get(part) or {})
                for f in P.b_findings(d):
                    assert not (f.endswith(" (key)") and (".annotations." in f or ".labels." in f)), f
        assert real_keys, "no annotation or label read: the check above would pass on nothing"
        # mutants that must fire: the exemption is exact equality, no case-fold, no prefix, no suffix
        def tm(key, value=_DIGEST):
            return {"kind": "Deployment", "metadata": {"name": "d"}, "spec": {"template": {
                "metadata": {"annotations": {key: value}}, "spec": {"containers": []}}}}
        for key in ("checksum/secret", "checksum/secrets"):
            assert P.b_findings(tm(key)) == [], key
        for key in ("Checksum/secret", "checksum/secret/x", "checksum/secret-token", "x/checksum/secret",
                    "checksum/secretX", "checksum/configmap-secret"):
            assert P.b_findings(tm(key)) == ["template.metadata.annotations.%s (key)" % key], key
        assert "Does NOT solve (cold review of 6e1fac5, F4a" in P.__doc__


def test_zzn_the_checksum_exemption_is_an_annotation_with_64_hex_and_nothing_else():
    # cold review of e33a362, AG-6
    key = "checksum/secret"
    ann = "metadata.annotations.checksum/secret (key)"
    # exempt: a pod template's annotation whose value is exactly 64 lowercase hex (AK-8: not an object's own)
    tm = {"kind": "Deployment", "metadata": {"name": "d"}, "spec": {"template": {
        "metadata": {"annotations": {key: _DIGEST}}, "spec": {"containers": []}}}}
    assert P.b_findings(tm) == []
    # a credential-looking value under that key, on a ConfigMap annotation and on a Service label
    assert P.b_findings({"kind": "ConfigMap", "metadata": {"name": "x", "annotations": {key: FK}}}) == [ann]
    assert P.b_findings({"kind": "Service", "metadata": {"name": "s", "labels": {key: FK}}}) == [
        "metadata.labels.checksum/secret (key)"]
    assert P.b_findings({"kind": "Service", "metadata": {"name": "s", "labels": {key: _DIGEST}}}) == [
        "metadata.labels.checksum/secret (key)"], "a label is never exempt, whatever the value"
    tm["spec"]["template"]["metadata"] = {"labels": {key: _DIGEST}}
    assert P.b_findings(tm) == ["template.metadata.labels.checksum/secret (key)"]
    # the value must fullmatch: 63, 65, upper case, a trailing newline, a non-string
    for bad in (_DIGEST[:63], _DIGEST + "0", _DIGEST.upper(), _DIGEST + "\n", "g" * 64, 7, None):
        obj = {"kind": "ConfigMap", "metadata": {"name": "x", "annotations": {key: bad}}}
        assert P.b_findings(obj) == [ann], repr(bad)
    # cold review of c99ca99, AR-1: the value rule on the pod template, where the exemption applies
    tann = "template.metadata.annotations.checksum/secret (key)"
    for bad in (_DIGEST[:63], _DIGEST + "0", _DIGEST.upper(), _DIGEST + "\n", "g" * 64, 7, None):
        t1 = {"kind": "Deployment", "metadata": {"name": "d"}, "spec": {"template": {
            "metadata": {"annotations": {key: bad}}, "spec": {"containers": []}}}}
        assert P.b_findings(t1) == [tann], repr(bad)
    t2 = {"kind": "StatefulSet", "metadata": {"name": "d"}, "spec": {"template": {
        "metadata": {"annotations": {"checksum/secrets": _DIGEST[:63]}}, "spec": {"containers": []}}}}
    assert P.b_findings(t2) == ["template.metadata.annotations.checksum/secrets (key)"]
    assert "AG-6" in P.__doc__ and "AK-8" in P.__doc__


def test_zzh_the_word_lists_agree_except_for_the_stated_misses():
    # owner decision round 8 (drift guard): a word added to CRED_WORDS must be placed, or this fails
    pw = re.compile(P._PW_WORDS, re.I)
    leaf_miss = {w for w in P.CRED_WORDS if not P.LEAF_RE.search(w)}
    pw_miss = {w for w in P.CRED_WORDS if not pw.search(w)}
    assert leaf_miss == {"basic"}, leaf_miss
    assert pw_miss == {"bearer", "basic"}, pw_miss
    assert len(P.CRED_WORDS) == len(set(P.CRED_WORDS))
    # round 9 (AG-4): hmac is a substring word, placed in both. The whole-token words are in LEAF_RE as
    # whole tokens of a values key (cold review of d7c7dfd, AK-1); they are still not in _PW_WORDS (a
    # stated miss): `pw: V` is read by LINE_CRED_RE, not as a name=value assignment
    assert "hmac" in P.CRED_WORDS and P.LEAF_RE.search("hmac") and pw.search("hmac")
    assert P._WHOLE_WORDS == ("pw", "psk", "pat", "pin", "otp", "totp", "webhook")
    assert not any(w in P.CRED_WORDS for w in P._WHOLE_WORDS)
    assert {w for w in P._WHOLE_WORDS if not P.LEAF_RE.search(w)} == set(), "AK-1: each is a leaf word"
    assert {w for w in P._WHOLE_WORDS if not pw.search(w)} == set(P._WHOLE_WORDS)
    for w in P._WHOLE_WORDS:  # but each one fires in all three places that take it
        assert P.CRED_NAME_RE.search("X_" + w.upper()), w
        assert P.CRED_FLAG_RE.search("--" + w + "=1") and P._cred_next_item("--" + w), w
        assert P.LINE_CRED_RE.search(w + " " + FK), w


def test_zzd_json_escaped_inside_a_string_is_a_password_assignment():
    # cold review of 6e1fac5, F5
    bs = "\\"
    hit = ['{%s"password%s": %s"%s%s"}' % (bs, bs, bs, FK, bs), '{%s"apiKey%s":%s"%s%s"}' % (bs, bs, bs, FK, bs),
           "{%s'token%s'='%s'}" % (bs, bs, FK)]
    for v in hit:
        assert P.PW_ASSIGN_RE.search(v) and P._value_shape(v), "missed: %s" % v.replace(FK, "<v>")
        assert P.b_findings(_cm(v)) == ["data.a.conf (value shape)"], v.replace(FK, "<v>")
    for v in ('{%s"name%s": %s"bob%s"}' % (bs, bs, bs, bs), '{%s"password%s": %s"${PW}%s"}' % (bs, bs, bs, bs)):
        assert not P._value_shape(v), "fired on a clean shape: %s" % v


def test_zze_a_values_key_with_a_backslash_is_a_gap_and_subchart_defaults_are_a_stated_limit():
    # cold review of 6e1fac5, F6
    tree = {"creds": {"a" + "\\" + "b": "x", "c": "y"}, "plain": {"p" + "\\" + "q": "z"}}
    leaves, odd = P.credential_leaf_info(tree)
    assert odd == ["creds.a\\b"], odd
    assert [p for p, _ in leaves] == ["creds.c"], leaves
    doc = " ".join(P.detect_a.__doc__.split())
    assert "subchart's own defaults are not set" in doc and "checked on 6e1fac5" in doc, doc


def test_zzf_a_path_or_value_with_a_credential_shape_is_withheld_from_the_print():
    # cold review of 6e1fac5, F7
    ghp = "ghp_" + "A" * 36
    pw = "data.password:" + FK
    for p in (ghp, "x." + ghp, pw, "AKIA" + "FAKEPLANT" + "1234567"):
        assert P._safe_path(p) == "<path withheld>", p
    for p in ("containers[ui].env[APP_ENV]", ".metadata.labels.app", "Deployment/gya-frontend-ui"):
        assert P._safe_path(p) == p, p
    img = ".spec.template.spec.containers[ui].image"
    assert P.value_shown(img)
    assert P.show(img, True, "repo/i:1") == "repo/i:1"
    for v in ("u:" + FK + "@r/i:1", "https://u:" + FK + "@r/i:1", ghp):
        assert P.show(img, True, v) == "(hidden: credential shape)", v.replace(FK, "<v>")
    assert P.show(img, False, None) == "(absent)"
    assert P.show(".data.DB_PASSWORD", True, "x") == "(hidden)"
    assert P.show(".spec.replicas", True, 3) == "3"


_USE_PG = '(printf "%s-%s" .Values.postgres.auth.user .Values.postgres.auth.database)'


def test_zzg_the_two_exempt_paths_are_exact_and_never_silent():
    # ruling 20261222c
    assert sorted(P.A_EXEMPT_LEAVES) == ["postgres.auth.database", "postgres.auth.user"]
    assert all(isinstance(r, str) and r for r in P.A_EXEMPT_LEAVES.values())
    # (ii) the two exempt leaves, into a Deployment env value: not marked by A
    with scratch_chart("FOO_CONF", _USE_PG):
        assert _ui_caught()[0] is False, "an exempt leaf marked the Deployment"
        # B still reads the object they reach (a plain env name and no shape: not a finding, by itself)
    # (iii) the password leaf: marked. On the stored-Secret shape (0.4.0, #7) the chart refuses to
    # render with that leaf set at all, so the check is the refusal (0.4.0 rehearsal, R11)
    if _shape() == "old":
        with scratch_chart("FOO_CONF", ".Values.postgres.auth.password"):
            assert _ui_caught()[0] is True
    else:
        refused = None
        try:
            with scratch_chart("FOO_CONF", ".Values.postgres.auth.password",
                               values_edit=lambda t: t.replace("\n    user: user\n",
                                                               "\n    user: user\n    password: " + FK + "\n", 1)):
                _ui_caught()
        except AssertionError as e:
            refused = str(e)
        assert refused and "postgres.auth.password is set in values" in refused, refused
    # (iv) a sibling key by another name, same place: marked
    with scratch_chart("FOO_CONF", ".Values.postgres.auth.username",
                       values_edit=lambda t: t.replace("\n    user: user\n", "\n    user: user\n    username: " + FK + "\n", 1)):
        assert _ui_caught()[0] is True, "postgres.auth.username must not be exempt"
    # (v) the same key names under another full path: marked
    with scratch_chart("FOO_CONF", ".Values.other.postgres.auth.user",
                       values_extra="\nother:\n  postgres:\n    auth:\n      user: " + FK + "\n"):
        assert _ui_caught()[0] is True, "other.postgres.auth.user must not be exempt"
    # (vi) cold review of e33a362, AG-7: no case-fold, no escaped-dot spelling, no key beneath the leaf.
    # The leaf paths first (what detect_a compares), then each through a render, so that a case-fold
    # mutant of the exemption in detect_a fails here
    for tree, leaf in (({"Postgres": {"Auth": {"User": FK}}}, "Postgres.Auth.User"),
                       ({"postgres": {"auth": {"USER": FK}}}, "postgres.auth.USER"),
                       ({"postgres.auth.user": FK}, "postgres\\.auth\\.user"),
                       ({"postgres": {"auth": {"user": {"x": FK}}}}, "postgres.auth.user.x")):
        assert [p for p, _ in P.credential_leaf_info(tree)[0]] == [leaf], leaf
        assert leaf not in P.A_EXEMPT_LEAVES, leaf
    with scratch_chart("FOO_CONF", ".Values.Postgres.Auth.User",
                       values_extra="\nPostgres:\n  Auth:\n    User: " + FK + "\n"):
        assert _ui_caught()[0] is True, "Postgres.Auth.User must not be exempt (no case-fold)"
    with scratch_chart("FOO_CONF", ".Values.postgres.auth.USER",
                       values_edit=lambda t: t.replace("\n    user: user\n", "\n    user: user\n    USER: " + FK + "\n", 1)):
        assert _ui_caught()[0] is True, "postgres.auth.USER must not be exempt (no case-fold)"
    with scratch_chart("FOO_CONF", '(index .Values "postgres.auth.user")',
                       values_extra='\n"postgres.auth.user": ' + FK + "\n"):
        assert _ui_caught()[0] is True, "postgres\\.auth\\.user must not be exempt (no dotted-key form)"
    with scratch_chart("FOO_CONF", ".Values.postgres.auth.user.x",
                       values_edit=lambda t: t.replace("\n    user: user\n", "\n    user:\n      x: " + FK + "\n", 1)):
        assert _ui_caught()[0] is True, "postgres.auth.user.x must not be exempt (no prefix match)"
    # the NOTE lines: one per release and exempt path, printed before the results, with the reason
    code, out, err = offline()
    notes = [l for l in out.splitlines() if l.startswith("NOTE: detector A exempts ")]
    want = len(P.A_EXEMPT_LEAVES) * (len(CHART.LIVE) + len(CHART.TEST))
    assert len(notes) == want and want > 0, (len(notes), want)
    for path, reason in P.A_EXEMPT_LEAVES.items():
        assert any((":%s by committed list (ruling 20261222c): %s" % (path, reason)) in l for l in notes), path
    first_result = min(i for i, l in enumerate(out.splitlines()) if l.startswith("DIFFERENCES"))
    assert all(i < first_result for i, l in enumerate(out.splitlines()) if l.startswith("NOTE: detector A")), out


def _finds(v):
    """A ConfigMap value is a finding by shape, and nothing else."""
    return P.b_findings(_cm(v)) == ["data.a.conf (value shape)"] and P._value_shape(v)


def test_zzi_a_credential_word_then_a_token_on_one_line_and_the_hadoop_pair_are_findings():
    # cold review of e33a362, AG-1. Every literal is built from pieces.
    q, pw = "'", "pass" + "word"
    hit = ["CREATE USER app WITH " + pw.upper() + " " + q + FK + q + ";", "ALTER ROLE app " + pw.upper() + " " + q + FK + q,
           'sh -c "echo require' + 'pass ' + FK + ' >> /etc/redis.conf"', "mysqladmin -u root " + pw + " " + FK,
           "sentinel auth-" + "pass mymaster " + FK,  # decided: caught by the rule (token `mymaster` follows the name)
           "export require" + "pass " + FK, "machine h login u " + pw + " " + FK,
           "proxy_set_header X-Api-" + "Key " + FK + ";", "<" + pw + ">" + FK + "</" + pw + ">",
           "<name>fs.s3a.sec" + "ret.key</name>\n    <value>" + FK + "</value>",
           "  <name>fs.s3a.sec" + "ret.key</name><value>\n" + FK + "</value>"]
    for v in hit:
        assert _finds(v), "missed: %s" % v.replace(FK, "<v>")
    for v in hit[-2:]:  # the Hadoop pair is read by its own rule: no line of it has a name and a token
        assert P._hadoop_pair(v) and not P.LINE_CRED_RE.search(v), v.replace(FK, "<v>")
    clean = [pw + ": ${DB_" + pw.upper() + "}", "api_" + "key: os.environ/OPENROUTER_API_" + "KEY", pw + " $(PW)",
             pw + ":", pw + ": " + '""', pw + ": " + q + q, "<" + pw + "></" + pw + ">", pw, pw + " ",
             "# a comment about " + pw + "s", "x\n# require" + "pass " + FK, "    # " + pw + " " + FK,
             "<name>fs.s3a.sec" + "ret.key</name>\n<value>${S3_KEY}</value>",
             "<name>fs.s3a.sec" + "ret.key</name>\n<value></value>", "<name>fs.s3a.sec" + "ret.key</name>",
             "<name>a.b</name>\n<value>" + FK + "</value>", "<value>" + FK + "</value>"]
    for v in clean:
        assert not P._value_shape(v), "fired on a clean shape: %s" % v.replace(FK, "<v>")
    # the rule is the same on a name in the middle of a line, behind a quote and behind a bracket
    for v in ('{"x": 1, "pass' + 'word": "%s"}' % FK, "a(" + "pass" + "word " + FK + ")", "cmd --x " + "tok" + "en=" + FK):
        assert P._value_shape(v), v.replace(FK, "<v>")
    # stated limits, pinned: the value on the next line with no : or =, a name with no credential word
    assert not P._value_shape(pw + "\n  " + FK) and not P._value_shape("set $up" + 'w "' + FK + '";')
    assert P._value_shape(pw + ":\n  " + FK), "PW_ASSIGN_RE reads a `:` then the next line, as before"
    assert "Does NOT solve (cold review of e33a362, AG-1" in P.__doc__


def test_zzj_the_whole_word_rules_take_any_non_alphanumeric_separator():
    # cold review of e33a362, AG-2
    keys = ["example.com/auth", "x-auth", "a.auth", "example.com/basic-auth", "example.com/otp", "example.com/pin",
            "example.com/creds", "x/auth"]
    for k in keys:
        svc = {"kind": "Service", "metadata": {"name": "s", "annotations": {k: "v"}}}
        assert P.b_findings(svc) == ["metadata.annotations.%s (key)" % k], k
    tmpl = {"kind": "Deployment", "metadata": {"name": "d"}, "spec": {"template": {
        "metadata": {"annotations": {"x/auth": "v"}}, "spec": {"containers": []}}}}
    assert P.b_findings(tmpl) == ["template.metadata.annotations.x/auth (key)"]
    for k in ("redis.auth", "app.pin", "app-otp"):
        assert P.b_findings({"kind": "ConfigMap", "metadata": {"name": "x"}, "data": {k: "v"}}) == [
            "data.%s (key)" % k], k
    for h in ("X-Auth", "X-Otp", "X-Pin"):
        got = P.b_findings(_c_doc({"livenessProbe": {"httpGet": {"httpHeaders": [{"name": h, "value": "v"}]}}}))
        assert len(got) == 1 and got[0].endswith("(name)"), (h, got)
    assert P.b_findings(_env_doc([{"name": "SERVICE-AUTH", "value": "v"}])) == ["containers[c].env[SERVICE-AUTH] (name)"]
    for n in ("SPIN", "PINNED", "AUTHOR", "CREDIT", "PATH", "PATTERN", "UPWARD", "x-auth-type", "auth.type",
              "example.com/auth-type", "X.AUTH.TYPE"):
        assert not P.CRED_NAME_RE.search(n), n
        assert not P.b_findings(_env_doc([{"name": n, "value": "v"}])), n
    for n in ("AUTH_TYPE_X", "SECRET_AUTH_TYPE", "AUTH_HEADER", "x-auth-type-x", "auth.type.x", "auth-types"):
        assert P.CRED_NAME_RE.search(n), n


def test_zzk_a_dotted_flag_and_redis_cli_dash_a_are_findings():
    # cold review of e33a362, AG-3
    for flag in ("--spring.datasource.password", "--tls.key", "-tls.key"):
        assert P.b_findings(_env_doc([], [flag, FK])) == ["containers[c].args[0]"], flag
        assert P.b_findings(_env_doc([], ["sh", "-c", "run %s %s" % (flag, FK)])) == ["containers[c].args[2]"], flag
        assert P.b_findings(_env_doc([], [flag + "=" + FK])) == ["containers[c].args[0]"], flag
        assert P._paired_user([flag, FK], 0) and P._cred_next_item(flag), flag
    assert not P.b_findings(_env_doc([], ["--web.config.file", "/etc/x.yml", "--storage.tsdb.path", "/data"]))
    # redis-cli -a: an item with the basename redis-cli in the list, then -a, then the credential
    for args, at in ((["redis-cli", "-a", FK, "ping"], 1), (["/usr/bin/redis-cli", "-h", "x", "-a", FK], 3),
                     (["-h", "x", "-a", FK, "redis-cli"], 2)):
        assert P.b_findings(_env_doc([], args)) == ["containers[c].args[%d]" % at], args
    assert P.b_findings(_c_doc({"lifecycle": {"preStop": {"exec": {"command": ["redis-cli", "-a", FK]}}}})) == [
        "containers[ui].lifecycle.preStop.exec.command[1]"]
    for args in (["-a", FK], ["tar", "-a", FK], ["redis-cli", "-a"], ["redis-cli", "-a", "$(PW)"],
                 ["redis-cli", "-a", "${PW}"], ["my-redis-cli", "-a", FK], ["redis-cli", "ping", "-h", "x"]):
        assert not P.b_findings(_env_doc([], args)), args
    # one string: redis-cli, later ` -a `, then a token that is not a reference, on one line
    for v in ("redis-cli -h x -a " + FK + " ping", "redis-cli ping -a " + FK, "sh -c 'redis-cli -a \"" + FK + "\"'",
              "echo x\nredis-cli -a " + FK):
        assert P._value_shape(v), v.replace(FK, "<v>")
    for v in ("redis-cli -h x ping", "tar -a x", "redis-cli -a $REDIS_PW", 'redis-cli -a "${PW}"', "-a " + FK,
              "redis-cli ping\ntar -a " + FK, "redis-cli -a"):
        assert not P._value_shape(v), v.replace(FK, "<v>")


def test_zzl_abbreviations_are_names_flags_and_line_words_only_as_whole_tokens():
    # cold review of e33a362, AG-4
    url = "https://hooks.example.com/services/T0/B0/" + FK
    for n, val in (("PW", FK), ("GITHUB_PAT", FK), ("HMAC", FK), ("TOTP_SEED", FK), ("WEBHOOK_URL", url), ("DB_PSK", FK),
                   ("x.hmac-key", FK)):
        assert P.b_findings(_env_doc([{"name": n, "value": val}])) == ["containers[c].env[%s] (name)" % n], n
    for flag in ("--pw", "--psk", "--pat", "-pw"):
        assert P.b_findings(_env_doc([], [flag, FK])) == ["containers[c].args[0]"], flag
        assert P.b_findings(_env_doc([], [flag + "=" + FK])) == ["containers[c].args[0]"], flag
        assert P.b_findings(_env_doc([], ["run " + flag + " " + FK])), flag
    for n in ("PATH", "PATTERN", "UPWARD", "SPIN", "PINNED", "SPAT", "TYPEWRITER"):
        assert not P.b_findings(_env_doc([{"name": n, "value": "v"}])), n
    assert not P.b_findings(_env_doc([], ["--path", "/x", "--pattern", "y", "--upward", "z"]))
    # in a line: a whole-token word, then a token
    for v in ("pw " + FK, "export PW=" + FK, "psk: " + FK, "set $pw \"" + FK + "\";"):
        assert P._value_shape(v), v.replace(FK, "<v>")
    for v in ("path /x", "pattern y", "upward z", "PATH=/usr/bin"):
        assert not P._value_shape(v), v
    # stated limits, pinned: the word glued to another, and PRIVATE with no other word
    for n in ("OTPSEED", "PINCODE", "PRIVATE"):
        assert not P.CRED_NAME_RE.search(n), n
        assert not P.b_findings(_env_doc([{"name": n, "value": FK}])), n
    for phrase in ("AG-4", "OTPSEED", "PINCODE", "PRIVATE"):
        assert phrase in P.__doc__, phrase


def test_zzm_a_manager_name_with_a_credential_shape_is_withheld():
    # cold review of e33a362, AG-5
    ghp = "ghp_" + "A" * 36
    assert P._safe_word("kubectl-edit") == "kubectl-edit" and P._safe_word("helm") == "helm"
    for w in (ghp, "x" + ghp, "AKIA" + "FAKEPLANT" + "1234567", "pass" + "word:" + FK, "tok" + "en:" + FK,
              "evil\nmanager", None, 7):
        assert P._safe_word(w) == "<manager name withheld>", repr(w)[:20]

    def hostile(live, test):
        mf = find(test, "services", "gya-frontend-ui")["metadata"]["managedFields"]
        mf.append({"manager": ghp, "operation": "Update", "time": T_LATER})
    code, out, err = offline(hostile)
    assert ghp not in out + err and "manager=<manager name withheld>" in out, out


def test_zzo_ordinary_config_lines_with_a_credential_word_are_findings_never_read():
    # cold review of e33a362, AG-8: the stated overmatch, the safe direction
    for v in ('proxy_cache_' + 'key "$scheme$host$request_uri";', "auth_basic off;",
              "ssl_session_ticket_" + "key /etc/x/ticket.key;"):
        assert _finds(v), v
        assert P.detect_b([_cm(v)]) == {"ConfigMap/x"}, v
    # the same lines with a reference value, or none, are clean
    for v in ("auth_basic", "proxy_cache_" + "key ${KEY}"):
        assert not P._value_shape(v), v
    import inspect
    src = inspect.getsource(P)
    for line in ("proxy_cache_key \"$scheme$host$request_uri\";", "auth_basic off;",
                 "ssl_session_ticket_key /etc/x/ticket.key;"):
        assert line in src, "the overmatch is stated next to LINE_CRED_RE: %s" % line


def _timed(fn, *args, limit=1.0):
    import time
    t0 = time.perf_counter()
    fn(*args)
    dt = time.perf_counter() - t0
    assert dt < limit, "%s took %.2f s on %d characters" % (getattr(fn, "__name__", "call"), dt, len(args[0]))
    return dt


def test_zzp_a_values_key_with_a_whole_token_word_is_a_leaf_of_a():
    # cold review of d7c7dfd, AK-1
    yes = ["webhook", "slackWebhook", "webhook_url", "webhookURL", "pw", "adminPw", "pin", "adminPin", "otp",
           "otpSeed", "psk", "wifi-psk", "pat", "gitPat", "totp",
           "webhooks", "slackWebhooks", "PINS", "otps", "gitPats"]  # plurals: Lane A1, round 10
    # cold review of c99ca99, AR-3: a capitals word ends before a digit or a Capitalized word
    yes += ["PINCode", "OTPCode", "TOTPSeed", "PWHash", "WEBHOOKUrl", "PW2", "PIN1", "WEBHOOK1"]
    no = ["spindle", "pinned", "spinDown", "path", "pattern", "patch", "upward", "output", "topology",
          "imagePullPolicy", "capacity", "spins", "paths", "patches", "outputs", "topologys"]
    # cold review of c99ca99, AR-2: the left guard (?<![A-Z]) of a capitals word is what keeps SPIN and UPPIN
    # out; ADMINPIN is the glued, no-case-change limit already stated. AR-3: no end before a capital that
    # goes on (WEBHOOKURL, PATCH, PATHS, PINNED, PINE), and PINs is a capitals word with a lower-case plural
    # (a stated limit)
    no += ["SPIN", "UPPIN", "ADMINPIN", "ADMINPINCODE", "WEBHOOKURL", "PATCH", "PATHS", "PINNED", "PINE", "PINs"]
    tree = {"alerting": {k: "" for k in yes}, "plain": {k: "" for k in no}}
    got = {p for p, _ in P.credential_leaf_info(tree)[0]}
    assert got == {"alerting." + k for k in yes}, sorted({"alerting." + k for k in yes} ^ got)
    # a whole word on the key of a map or a list reaches every leaf beneath it
    assert [p for p, _ in P.credential_leaf_info({"adminPin": {"x": "v"}, "wifi": [{"psk": "v"}]})[0]] == [
        "adminPin.x", "wifi[0].psk"]
    # stated limits, pinned: a glued name with no case change is not a token
    glued = {"alerting": {k: "" for k in ("adminpin", "webhookurl", "ADMINPINCODE", "WEBHOOKURL")}}
    assert P.credential_leaf_info(glued)[0] == []
    for phrase in ("adminpin", "AK-1"):
        assert phrase in P.__doc__ and phrase in open(P.__file__, encoding="utf-8").read(), phrase
    assert "PINs" in open(P.__file__, encoding="utf-8").read() and "AR-3" in open(P.__file__, encoding="utf-8").read()
    # end to end: .Values.alerting.webhook reaches a ConfigMap under a neutral key; A marks it, B cannot
    cm = ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: {{ .Release.Name }}-zz-extra\n"
          "data:\n  alert.yaml: |\n    slack_api_url: {{ .Values.alerting.webhook | quote }}\n")
    with scratch_chart("FOO_CONF", '"x"', extra_file=cm, values_extra='\nalerting:\n  webhook: ""\n'):
        a, _ = _a_keys(CHART.LIVE)
        assert any(k.endswith("-zz-extra") for k in a), "the ConfigMap is unread by A"
        b = P.detect_b(_plain_docs(CHART.LIVE))
        assert not any(k.endswith("-zz-extra") for k in b), "B alone cannot see it: the name is neutral"
    # and the same value shape in the render (a URL, built from pieces) is not a finding by name or shape
    url = "https://hooks.example.invalid/services/T0/B0/" + FK
    assert not P._value_shape("slack_api_url: " + url) and not P._value_shape("ALERT_URL=" + url)


def test_zzq_redis_cli_dash_a_across_a_continuation_and_the_other_command_names():
    # cold review of d7c7dfd, AK-2
    for v in ("redis-cli \\\n -a " + FK, "redis-cli \\\n  -h h \\\n  -a " + FK, "redis-cli \\\r\n -a " + FK,
              "echo start\nredis-cli -h h \\\n  -a " + FK + " ping"):
        assert P._value_shape(v), v.replace(FK, "<v>")
        assert P._redis_cli_a(v), v.replace(FK, "<v>")
    for name in ("valkey-cli", "keydb-cli", "redis-benchmark"):
        assert P._redis_cli_a(name + " -a " + FK) and P._value_shape(name + " -h h -a " + FK), name
        assert P._redis_cli_a(name + " \\\n -a " + FK), name
        assert P.b_findings(_env_doc([], [name, "-a", FK])) == ["containers[c].args[1]"], name
        assert not P._redis_cli_a(name + " -a $(X)") and not P._redis_cli_a(name + " -a ${X}"), name
    for v in ("redis-cli -a $(X)", "redis-cli -a ${X}", "redis-cli \\\n -a $(X)", "redis-cli \\\n -a ${X}",
              "redis-cli \\\r\n -a ${X}", "redis-cli \\\n -h h", "tar \\\n -a " + FK, "redis-cli ping\ntar -a " + FK):
        assert not P._value_shape(v), v.replace(FK, "<v>")
    # linear: 80 000 characters of continuations and of names
    for s in ("redis-cli \\\n" * 6666, "redis-cli \\\r\n" * 5714, "\\\n" * 40000, "redis-cli -a " * 6153,
              "valkey-cli " * 7272, "redis-benchmark \\\n -a " * 3636):
        _timed(P._redis_cli_a, s)
        _timed(P._value_shape, s)


def test_zzr_a_reference_with_a_default_carries_a_literal():
    # cold review of d7c7dfd, AK-3
    lit = ["password=${X:-" + FK + "}", "password=${X-" + FK + "}", "password=${X:=" + FK + "}",
           "password=${X=" + FK + "}", "password=${X:+" + FK + "}", "password: ${DB_PASS:-" + FK + "}",
           "password=${X:-$Y}"]  # the last: overmatch accepted
    ref = ["password=${X}", "password=${X:-}", "password=${X-}", "password=${X:=}", "password=${X=}",
           "password=${X:?missing}", "password=${X?missing}", "password=$(X)", "password=$X_PW", "password=${#X}"]
    for v in lit:
        assert _finds(v), "a default was read as a reference: %s" % v.replace(FK, "<v>")
        assert P.b_findings(_env_doc([{"name": "A", "value": v}])) == ["containers[c].env[A] (value shape)"], v
        assert P.b_findings(_env_doc([], ["--set", v])) == ["containers[c].args[1]"], v
    for v in ref:
        assert not P._value_shape(v), "a reference was read as a literal: %s" % v
        assert not P.b_findings(_env_doc([{"name": "A", "value": v}])), v
        assert not P.b_findings(_env_doc([], ["--set", v])), v
    # the default is a literal wherever _REF is used: a URL password, redis -a
    assert P._value_shape("postgres://u:${X:-" + FK + "}@h/db") and not P._value_shape("postgres://u:${X}@h/db")
    assert P._redis_cli_a("redis-cli -a ${X:-" + FK + "}") and not P._redis_cli_a("redis-cli -a ${X:-}")
    # the capitals rule is kept: $NAME in capitals is a reference, $name is not
    assert not P._value_shape("password=$ECRETNAME") and P._value_shape("password=$lower" + FK)
    # cold review of c99ca99, AR-4: a positional or special parameter has a default too
    pos = ["redis-cli -a ${1:-" + FK + "} ping", "password=${1:-" + FK + "}", "password=${@:-" + FK + "}",
           "password=${10:-" + FK + "}", "password=${*:=" + FK + "}"]
    for v in pos:
        assert P._value_shape(v) and P._NOT_REF_RE.match(v[v.index("${"):]), v.replace(FK, "<v>")
    assert P._redis_cli_a(pos[0]) and not P._redis_cli_a("redis-cli -a ${1} ping")
    for v in ("password=${1}", "password=${1:-}", "password=${@}", "password=${@:1}", "password=${#}",
              "redis-cli -a ${1:-} ping", "redis-cli -a ${@} ping"):
        assert not P._value_shape(v), v
    # Lane A1, round 11: the other special parameters are read as references (a stated limit)
    for v in ("password=${?:-" + FK + "}", "password=${$:-" + FK + "}", "password=${!:-" + FK + "}",
              "password=${-:-" + FK + "}"):
        assert not P._value_shape(v), v.replace(FK, "<v>")
    assert "`${?:-w}`, `${$:-w}`" in open(P.__file__, encoding="utf-8").read()
    # linear: 80 000 characters
    for s in ("password=${X:-" * 6153, "password=${" * 7272, "password=${A" * 6666, "${X:" * 16000, "${A-" * 20000,
              "password " + "${X:-" * 16000, "password=${1:-" * 6153, "password=${" + "1" * 80000, "${@:" * 20000,
              "password=${10" * 6153):
        _timed(P._value_shape, s)
        _timed(P.PW_ASSIGN_RE.search, s)


def test_zzs_the_line_rule_guards_and_separators_each_have_a_test_and_two_mutants_are_equivalent():
    # cold review of d7c7dfd, AK-4: four mutants of LINE_CRED_RE survived the suite
    # (?<!"") and (?<!''): a doubled quote, then a token that follows it, is an empty value
    for v in ('{"password": ""}', 'password = "";', "password: '';", "password = '';", '"password": "",'):
        assert not P.LINE_CRED_RE.search(v), "an empty value is a finding: %s" % v
        assert not P._value_shape(v), v
    for v in ('password = "x";', "password: 'x';", '"password": "x",'):  # same shapes, not empty: findings
        assert P.LINE_CRED_RE.search(v), v
    # the separator class holds ( and ,
    assert P.LINE_CRED_RE.search("password(" + FK + ")") and P.LINE_CRED_RE.search("password," + FK)
    assert P.LINE_CRED_RE.search("password (" + FK + ")") and P.LINE_CRED_RE.search("password, " + FK)
    # the two equivalent mutants are stated beside what they touch
    src = open(P.__file__, encoding="utf-8").read()
    assert src.count("EQUIVALENT MUTANT") == 2, "both equivalent mutants are stated"
    # equivalent, shown: with no `.` in CRED_FLAG_RE's name class every dotted flag is still found
    no_dot = re.compile(P.CRED_FLAG_RE.pattern.replace("[\\w.-]", "[\\w-]"), re.I)
    saved = P.CRED_FLAG_RE
    P.CRED_FLAG_RE = no_dot
    try:
        for flag in ("--spring.datasource.password", "--tls.key", "-tls.key"):
            for args in ([flag, FK], [flag + "=" + FK]):
                assert P.b_findings(_env_doc([], args)) == ["containers[c].args[0]"], args
    finally:
        P.CRED_FLAG_RE = saved
    # equivalent, shown: _value_shape already contains TOKEN_SHAPE_RE
    for v in ("-----BEGIN RSA PRIVATE KEY-----", "gh" + "p_" + "A" * 36, "xox" + "b-"):
        assert P.TOKEN_SHAPE_RE.search(v) and P._value_shape(v), v
        assert P._safe_word(v) == "<manager name withheld>", v


def test_zzt_volume_free_form_keys_and_claim_template_metadata_are_name_checked():
    # cold review of d7c7dfd, AK-5
    pw = "pass" + "word"

    def dep(vols, kind="Deployment"):
        return {"kind": kind, "metadata": {"name": "x"}, "spec": {"template": {"spec": {"volumes": vols}}}}
    got = P.b_findings(dep([{"name": "a", "csi": {"driver": "d", "volumeAttributes": {pw: FK, "size": "1"}}},
                            {"name": "b", "flexVolume": {"driver": "d", "options": {"api-" + "key": "v", "mode": "x"}}}]))
    assert got == ["podSpec.volumes[0].csi.volumeAttributes.%s (key)" % pw,
                   "podSpec.volumes[1].flexVolume.options.api-key (key)"], got
    assert P.b_findings(dep([{"name": "a", "csi": {"volumeAttributes": {pw: FK}}}], "StatefulSet")) == [
        "podSpec.volumes[0].csi.volumeAttributes.%s (key)" % pw]
    for vols in ([{"name": "a", "csi": {"volumeAttributes": {"size": "1"}}}], [{"name": "a", "csi": {}}],
                 [{"name": "a", "emptyDir": {}}], [{"name": "a", "csi": {"volumeAttributes": None}}],
                 [{"name": "a", "hostPath": {"path": "/x", pw: FK}}]):  # other fields: shape only (stated)
        assert P.b_findings(dep(vols)) == [], vols
    url = "https://u:" + FK + "@h/x"

    def sts(md):
        return {"kind": "StatefulSet", "metadata": {"name": "s"}, "spec": {"template": {"spec": {}},
                                                                          "volumeClaimTemplates": [{"metadata": md}]}}
    base = "volumeClaimTemplates[0].metadata."
    got = P.b_findings(sts({"annotations": {"example.com/db-" + pw: "a", "x/url": url, "ok": "1"},
                            "labels": {"example.com/bearer": "b", "app": "x"}}))
    assert got == [base + "annotations.x/url", base + "annotations.example.com/db-%s (key)" % pw,
                   base + "labels.example.com/bearer (key)"], got
    # no META_KEY_EXEMPT here, whatever the value
    for part in ("annotations", "labels"):
        assert P.b_findings(sts({part: {"checksum/secret": _DIGEST}})) == [base + part + ".checksum/secret (key)"], part
    assert P.b_findings(sts({"annotations": {"a": "b"}, "labels": {"app": "x"}})) == []
    assert P.b_findings({"kind": "Deployment", "metadata": {"name": "d"}, "spec": {
        "template": {"spec": {}}, "volumeClaimTemplates": [{"metadata": {"annotations": {"x/url": url}}}]}}) == []
    assert "volumeClaimTemplates" in P.b_findings.__doc__ and "volumeAttributes" in P.b_findings.__doc__


def test_zzu_a_manager_name_with_a_trailing_newline_is_withheld():
    # cold review of d7c7dfd, AK-6
    for bad in ("abc\n", "abc\n\n", "a\nb", "\n"):
        assert P._safe_word(bad) == "<manager name withheld>", repr(bad)
    assert P._safe_word("kubectl-client-side-apply") == "kubectl-client-side-apply" and P._safe_word("helm") == "helm"
    assert P._safe_word("x" * 65) == "<manager name withheld>" and P._safe_word("") == "<manager name withheld>"


def test_zzv_the_hadoop_pair_reads_past_an_element_between_name_and_value():
    # cold review of d7c7dfd, AK-7
    nm = "<name>fs.s3a.sec" + "ret.key</name>"
    hit = [nm + "\n<description>x</description>\n<value>" + FK + "</value>",
           nm + "\n<!-- a comment -->\n<value>" + FK + "</value>",
           nm + "\n\n\n   \n<value>" + FK + "</value>",
           nm + "<description>a</description><!-- b --><description>c</description><value>" + FK + "</value>",
           nm + "\n<value>" + FK + "</value>", nm + "<value>\n" + FK + "</value>",  # the old forms
           "<property>" + nm + "<description>d</description><value>" + FK + "</value></property>"]
    # cold review of c99ca99, AR-5: a value before its name, and tags with whitespace or attributes
    vf = "<value>" + FK + "</value>"
    hit += ["<property>" + vf + nm + "</property>", vf + "\n<description>d</description>\n" + nm,
            '<property><value a="b">' + FK + "</value>" + nm + "</property>",
            "<name >fs.s3a.sec" + "ret.key</name><value >" + FK + "</value>",
            '<name a="b">fs.s3a.sec' + 'ret.key</name>\n<value a="b" c>' + FK + "</value>",
            "<value\n>" + FK + "</value>" + nm]
    for v in hit:
        assert P._hadoop_pair(v) and P._value_shape(v), v.replace(FK, "<v>")
    clean = [nm + "\n<description>x</description>\n<value></value>", nm + "\n<!-- c -->\n<value>${S3_KEY}</value>",
             nm + "<description>x</description><value>$(X)</value>", nm, nm + "<description>x</description>",
             "<name>a.b</name><description>x</description><value>" + FK + "</value>",
             # the value of the NEXT property is not this name's
             "<property>" + nm + "</property><property><name>a.b</name><value>" + FK + "</value></property>",
             "<property>" + nm + "<description>x</description></property>\n<value>" + FK + "</value>",
             nm + "<name>a.b</name><value>" + FK + "</value>",
             # AR-5, value first: a </property> between, a reference or empty value, a name that is no credential,
             # a credential name in an element other than <name>
             "<property>" + vf + "</property><property>" + nm + "</property>", vf + "</property>" + nm,
             "<value>${S3_KEY}</value>" + nm, "<value></value>" + nm, vf + "<name>a.b</name>",
             vf + "<title>fs.s3a.sec" + "ret.key</title>", "<title>fs.s3a.sec" + "ret.key</title>" + vf]
    for v in clean:
        assert not P._hadoop_pair(v) and not P._value_shape(v), v.replace(FK, "<v>")
    # the second of two names is paired with the value that follows it
    assert P._hadoop_pair(nm + "<name>x</name>" + nm + "<description>d</description><value>" + FK + "</value>")
    # Lane A1, round 11: overmatch, stated: with no <property> wrapper, a value is paired with the credential
    # name that follows it although another name came before the value
    assert P._hadoop_pair("<name>a.b</name><value>" + FK + "</value>" + nm)
    assert "`<name>a</name><value>L</value><name>CRED</name>`" in open(P.__file__, encoding="utf-8").read()
    # linear: 80 000 characters of adversarial input, each under 1 s
    n = 80000
    adv = [("<name>password</name>" * (n // 21)), "<property><name>" * (n // 16), "<name>password" * (n // 14),
           "<name>password</name><description>" * (n // 34), "<name>" + "a" * n, "<name>password</name>" + " " * n,
           "<name>" + "password" * (n // 8), "<name>password</name><!--" * (n // 25)]
    for s in adv:
        _timed(P._hadoop_pair, s)
        _timed(P._value_shape, s)
    # cold review of c99ca99, AR-5: 320 000 characters of value tags and of unclosed tags, each under 1 s
    n = 320000
    for s in ("<value>x</value>" * (n // 16), "<name " * (n // 6), "<value " * (n // 7)):
        assert len(s) <= n + 16
        _timed(P._hadoop_pair, s)
        _timed(P._value_shape, s)
    assert "AR-5" in open(P.__file__, encoding="utf-8").read()


def test_zzw_the_checksum_exemption_holds_on_a_pod_template_only():
    # cold review of d7c7dfd, AK-8 (owner decision)
    key = "checksum/secret"
    for k in (key, "checksum/secrets"):
        assert P.b_findings({"kind": "ConfigMap", "metadata": {"name": "x", "annotations": {k: _DIGEST}}}) == [
            "metadata.annotations.%s (key)" % k], "a ConfigMap's own annotation is not exempt"
        assert P.b_findings({"kind": "Service", "metadata": {"name": "x", "annotations": {k: _DIGEST}}}) == [
            "metadata.annotations.%s (key)" % k]
        for kind in ("Deployment", "StatefulSet"):
            own = {"kind": kind, "metadata": {"name": "d", "annotations": {k: _DIGEST}},
                   "spec": {"template": {"spec": {"containers": []}}}}
            assert P.b_findings(own) == ["metadata.annotations.%s (key)" % k], kind
            tmpl = {"kind": kind, "metadata": {"name": "d"}, "spec": {"template": {
                "metadata": {"annotations": {k: _DIGEST}}, "spec": {"containers": []}}}}
            assert P.b_findings(tmpl) == [], "a pod template's annotation stays exempt (%s)" % kind
    # the text states what the exemption cannot do
    for text in (P.__doc__, P.b_findings.__doc__):
        assert "cannot tell a sha256 from a raw 64-hex key" in text
    assert "AK-8" in open(P.__file__, encoding="utf-8").read()
    # cold review of c99ca99: the round is named, and AR-6 (other positional credential flags) is stated
    assert "cold review of c99ca99, AR-1 to AR-6" in P.__doc__
    assert "ldapsearch -w" in P.__doc__ and "AR-6" in P.__doc__


if __name__ == "__main__":
    if yaml is None:
        print("PRECONDITION: PyYAML is not importable; nothing was checked")
        sys.exit(2)
    p = subprocess.run(["helm", "version", "--short"], capture_output=True, text=True)
    if p.returncode != 0:
        print("PRECONDITION: helm is not on PATH; nothing was checked")
        sys.exit(2)
    EXPECTED_TEST_COUNT = 75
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

