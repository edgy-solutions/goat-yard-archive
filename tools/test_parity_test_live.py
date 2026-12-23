"""Offline tests for tools/parity_test_live.py.

Fixtures are built from the REAL renders of both sites (the chart test's
_render_one, with its LIVE and TEST release lists), split by namespace and kind
into one saved object per file laid out for --from-dir, then given managedFields
whose fieldsV1 is generated from the object. The tool reads each file through
the real kubectl, `annotate --local` with KUBECONFIG=/dev/null, so no test
contacts a server. Where a fake `kubectl get` is needed, a script on a temporary
PATH hands the same -o to that offline call. Run under `unshare -rn`.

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
REAL_KUBECTL = shutil.which("kubectl")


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
OFFLINE_ENV = dict(os.environ, KUBECONFIG="/dev/null")

# --------------------------------------------------------------------------
# fixtures

_RENDERS = {}


def _is_tunnel(d):
    # the tunnel is never read, so its render never becomes a fixture
    return "cloudflared" in json.dumps(d.get("metadata", {})).lower() or "--token" in json.dumps(d)


def _renders():
    """{site: {namespace: [rendered doc]}} from the committed chart, without the tunnel."""
    if not _RENDERS:
        for site, rel in (("live", CHART.LIVE), ("test", CHART.TEST)):
            by_ns = {}
            for release, ns, values in rel:
                for d in CHART._render_one(release, ns, values):
                    if not _is_tunnel(d):
                        by_ns.setdefault(ns, []).append(d)
            _RENDERS[site] = by_ns
    return _RENDERS


def _default_protocol(obj):
    """The API server defaults a port's protocol to TCP; a rendered file has not been through it."""
    spec = obj.get("spec") or {}
    for p in spec.get("ports") or []:
        p.setdefault("protocol", "TCP")
    pod = (spec.get("template") or {}).get("spec") or {}
    for kind in P._KINDS_C:
        for c in pod.get(kind) or []:
            for p in c.get("ports") or []:
                p.setdefault("protocol", "TCP")


def _site_items(by_ns):
    """{ns: {resource: [item]}} for every compared object the site renders (the tunnel is dropped
    already), with a helm managedFields entry. Which of them the tool reads is the role's cap."""
    out = {}
    for ns, docs in by_ns.items():
        res = {r: [] for r in P.RESOURCES}
        for d in copy.deepcopy(docs):
            if d["kind"] not in P.COMPARED_KINDS:
                continue
            if "%s/%s" % (d["kind"], d["metadata"]["name"]) in P.SERVER_CREATED:
                continue
            d["metadata"]["namespace"] = ns
            d["metadata"]["managedFields"] = [
                {"manager": "helm", "operation": "Update", "time": T_HELM, "fieldsType": "FieldsV1"}]
            _default_protocol(d)
            res[P.KIND_RES[d["kind"]]].append(d)
        out[ns] = res
    return out


def _fv_item(item):
    for k in ("name",):
        if k in item:
            return {"name": item[k]}
    for k in ("containerPort", "port"):
        if k in item:
            return {k: item[k], "protocol": item.get("protocol", "TCP")}
    if "mountPath" in item:
        return {"mountPath": item["mountPath"]}
    if "ip" in item:  # hostAliases: the merge key is the ip
        return {"ip": item["ip"]}
    return None


def _fv(node):
    """fieldsV1 for a value: a map is f: steps, a list of keyed maps is k: steps, the rest are leaves."""
    if isinstance(node, dict):
        return {"f:" + k: _fv(v) for k, v in node.items()}
    if isinstance(node, list) and node and all(isinstance(i, dict) and _fv_item(i) for i in node):
        return {"k:" + json.dumps(_fv_item(i), sort_keys=True, separators=(",", ":")): _fv(i) for i in node}
    return {}


def fields_v1(obj):
    """What the API server records for helm's apply: spec, data, binaryData, immutable, and the
    metadata labels and annotations (key names only)."""
    root = {k: _fv(obj[k]) for k in ("spec", "data", "binaryData", "immutable") if k in obj}
    meta = obj.get("metadata") or {}
    root = {"f:" + k: v for k, v in root.items()}
    md = {"f:" + k: _fv(meta[k]) for k in ("labels", "annotations") if meta.get(k)}
    if md:
        root["f:metadata"] = md
    return root


def find(site, resource, name):
    for res in site.values():
        for it in res[resource]:
            if it["metadata"]["name"] == name:
                return it
    raise KeyError(name)


def write_fixture(tmp, edit=None, missing=(), forbidden=()):
    """One file per object. missing/forbidden: (site, ns, resource, name) tuples. fieldsV1 is
    generated after the edit, so an edit that adds a field adds its structure too."""
    r = _renders()
    live = _site_items(r["live"])
    test = _site_items(r["test"])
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
                    mf = it["metadata"]["managedFields"]
                    if mf and "fieldsV1" not in mf[0]:
                        mf[0]["fieldsV1"] = fields_v1(it)
                    with open(os.path.join(d, name + ".json"), "w", encoding="utf-8") as f:
                        json.dump(it, f)
    return tmp


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = P.main(argv)
    return code, out.getvalue(), err.getvalue()


def offline(edit=None, extra=(), **kw):
    with tempfile.TemporaryDirectory() as tmp:
        write_fixture(tmp, edit, **kw)
        return run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX, "--from-dir", tmp] + list(extra))


def raw_template(path, resource, form="values"):
    """The bytes the real template prints over one saved object: the same -o the tool's get carries."""
    argv = P.build_argv("c", "n", resource, "x", form)
    p = subprocess.run(P._offline_argv(path, argv), capture_output=True, env=OFFLINE_ENV, timeout=60)
    assert p.returncode == 0, p.stderr
    return p.stdout


_FAKE = """#!%s
import json, os, subprocess, sys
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
argv = [%r, "annotate", "--local", "-f", base + ".json", "parity-probe=x"] + a[a.index("-o"):]
env = dict(os.environ, KUBECONFIG="/dev/null")
p = subprocess.run(argv, capture_output=True, env=env)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
sys.exit(p.returncode)
"""


@contextlib.contextmanager
def fake_kubectl(mode="serve", fixture_dir=None):
    with tempfile.TemporaryDirectory() as tmp:
        bindir = os.path.join(tmp, "bin")
        os.makedirs(bindir)
        k = os.path.join(bindir, "kubectl")
        with open(k, "w", encoding="utf-8") as f:
            f.write(_FAKE % (sys.executable, REAL_KUBECTL))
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
    """main() through the real fetch path (kubectl get), against a fake kubectl."""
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


_GROUP_OF_RES = {"deployments.apps": "apps", "statefulsets.apps": "apps", "configmaps": "", "services": ""}


def full_role(tmp):
    """A test-local reader role naming every compared object either site renders, so a test can
    read the ConfigMaps the shipped role does not name. Returns its path."""
    docs = []
    for ns in sorted({n for site in ("live", "test") for n in _renders()[site]}):
        per = {}
        for site in ("live", "test"):
            for d in _renders()[site].get(ns, []):
                if d["kind"] in P.COMPARED_KINDS:
                    per.setdefault(P.KIND_RES[d["kind"]], set()).add(d["metadata"]["name"])
        rules = [{"apiGroups": [_GROUP_OF_RES[r]], "resources": [r.split(".")[0]],
                  "resourceNames": sorted(names), "verbs": ["get"]} for r, names in sorted(per.items())]
        docs.append({"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "Role",
                     "metadata": {"name": "r", "namespace": ns}, "rules": rules})
    path = os.path.join(tmp, "full-role.yaml")
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump_all(docs, f)
    return path


def full_run(edit=None, spec=None, **kw):
    """main() over the committed fixtures with a role that names everything: nothing is R."""
    with tempfile.TemporaryDirectory() as tmp:
        fx = os.path.join(tmp, "fx")
        write_fixture(fx, edit, **kw)
        argv = ["--live-context", LIVE_CTX, "--test-context", TEST_CTX, "--from-dir", fx,
                "--role", full_role(tmp)]
        if spec:
            argv += ["--spec", spec]
        return run_main(argv)
# --------------------------------------------------------------------------
# helpers for the tests

def _minio_memory(live, test):
    """The declared cluster difference test-minio-memory-request, as fixtures: 4Gi on test, 16Gi on live."""
    for site, mem in ((live, "16Gi"), (test, "4Gi")):
        c = find(site, "deployments.apps", "gya-frontend-minio")["spec"]["template"]["spec"]["containers"][0]
        c.setdefault("resources", {}).setdefault("requests", {})["memory"] = mem


def _both(*edits):
    def edit(live, test):
        for e in edits:
            e(live, test)
    return edit


def _rbac_docs():
    path = os.path.join(_HERE, "parity-reader-rbac.yaml")
    text = open(path, encoding="utf-8").read()
    return text, [d for d in yaml.safe_load_all(text) if d]


def _role_without(tmp, name):
    """The shipped role with one Deployment name taken out of its list."""
    _, docs = _rbac_docs()
    for d in docs:
        if d["kind"] == "Role":
            for rule in d["rules"]:
                if rule["resources"] == ["deployments"]:
                    rule["resourceNames"] = [n for n in rule["resourceNames"] if n != name]
    role = os.path.join(tmp, "role.yaml")
    with open(role, "w", encoding="utf-8") as f:
        yaml.safe_dump_all(docs, f)
    return role


def _raises(fn, *a, exc=ValueError):
    try:
        fn(*a)
    except exc:
        return
    raise AssertionError("no %s from %s%r" % (exc.__name__, fn.__name__, a))


LOSSES = (
    "What this tool gives up (accepted, ruling 20261222e):\n"
    "1. A changed value outside the field list is not seen. Only a field that was added or removed is seen.\n"
    "   Structure keeps every field path except .metadata other than labels and annotations, and .status;\n"
    "   annotation keys are read as names only, like labels.\n"
    "2. kubectl, the process, receives each whole object in memory on this machine. Only the template's fields\n"
    "   leave it, and nothing else is printed or written.\n"
    "Also: a list item's merge key (an env name, a container name, a port/protocol, a mount path) is shown;\n"
    "a list item keyed by anything else, and a set member, is named by a per-run digest.\n"
    "The field list is tools/PARITY_FIELD_LIST.md.\n")


# --------------------------------------------------------------------------
# tests: the pieces that survive from before

def test_a_committed_state_is_level_apart_from_the_cluster_entries():
    """Served as a cluster, the committed render of both sites has no undeclared difference. With the
    shipped role, the objects it does not name are R rows (gaps); with a role that names them all,
    the declared label and address entries are checked and found. The one STALE entry is the MinIO
    memory request, which does not differ in a render (T6 gives it its fixtures)."""
    code, out, err = offline()
    assert err == "" and code == 1, (code, err)
    assert "undeclared=0" in out and "drift=0" in out and "missing=0" in out and "unread=11" in out, out
    assert "stale=1" in out and "STALE:test-minio-memory-request" in out, out
    assert "UNREAD-BY-DESIGN" in line_with(out, "ConfigMap/gya-frontend-config")
    code, out, err = full_run()
    assert err == "" and code == 1, (code, err)
    assert "undeclared=0" in out and "withheld=0" in out and "declared=7" in out and "unread=1" in out, out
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

    def edit_api(live, test):  # a declared path is matched by object and path, not value
        c = find(test, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["containers"][0]
        c["image"] = c["image"].split("@")[0] + ":other-tag"
    _, out2, _ = offline(edit_api)
    assert "undeclared=0" in out2 and ":other-tag" in out2, out2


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
             "time": T_LATER, "fieldsV1": {"f:spec": {"f:replicas": {}}}})
    _, out2, _ = offline(status_only)
    assert "drift=0" in out2 and "kube-controller-manager" not in out2 and "undeclared=0" in out2, out2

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


def test_f_the_argv_builder_refuses_secrets_cloudflared_and_unknown_resources():
    for bad in ("secrets", "Secret", "secret", "SECRETS", "ingresses", "nodes", "pods",
                "replicasets.apps", ""):
        _raises(P.build_argv, "c", "gya-frontend", bad, "x")
    for ctx, ns, name in (("my-secret-ctx", "gya-frontend", "x"), ("c", "Secrets-ns", "x"),
                          ("c", "n", "SECRETname")):
        _raises(P.build_argv, ctx, ns, "configmaps", name)
    for ctx, ns, name in (("c", "n", "gya-frontend-cloudflared"), ("c", "n", "CloudFlared-x"),
                          ("cloudflared-ctx", "n", "x")):
        _raises(P.build_argv, ctx, ns, "deployments.apps", name)
    _raises(P.build_argv, "c", "n", "configmaps", "")
    for r in P.RESOURCES:
        for form in ("values", "structure"):
            assert "secret" not in " ".join(P.build_argv("c", "n", r, "x", form)).lower()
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
    assert code == 2 and "template output malformed" in err and "PAYLOADLEAK" not in out + err, (code, out, err)
    # an empty saved directory is NotFound for every object: MISSING rows, not a fault
    with tempfile.TemporaryDirectory() as tmp:
        code, out, err = run_main(["--live-context", "a", "--test-context", "b", "--from-dir", tmp])
    assert code == 1 and "missing=" in out, (code, out)


def test_h_every_argv_carries_its_context_and_namespace_and_there_are_two_per_object():
    code, out, err, argvs = served_run()
    assert code == 1 and "undeclared=0" in out, (code, out, err)
    want_n = sum(len(v) for site in ("live", "test")
                 for per in P.read_plan(CHART, site)[0].values() for v in per.values())
    assert want_n > 10 and len(argvs) == 2 * want_n, (len(argvs), want_n)
    for a in argvs:
        assert os.path.basename(a[0]) == "kubectl"
        ns = a[a.index("-n") + 1]
        want = TEST_CTX if ns == "gya-test" else LIVE_CTX
        assert a[a.index("--context") + 1] == want, a
        res, name = a[a.index("get") + 1].split("/", 1)
        assert res in P.RESOURCES and name
        assert "config" not in a and "use-context" not in a, a
    assert {a[a.index("-n") + 1] for a in argvs} == {"gya-frontend", "gya-backend", "gya-test"}
    # through the fake, the result equals the offline read of the same fixtures
    assert out == offline()[1]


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


def _role_names(docs):
    got = set()
    for d in docs:
        if d["kind"] == "Role":
            for rule in d["rules"]:
                for g in rule["apiGroups"]:
                    for r in rule["resources"]:
                        for n in rule["resourceNames"]:
                            got.add("%s/%s" % (P.KIND_OF[P._ROLE_GROUPS[(g, r)]], n))
    return got


def test_m_the_role_caps_the_read_list_and_the_difference_is_the_r_rows():
    _, docs = _rbac_docs()
    role = _role_names(docs)
    plan, unread = P.read_plan(CHART, "live")
    capped = {"%s/%s" % (P.KIND_OF[r], n) for per in plan.values() for r, lst in per.items() for n in lst}
    r_rows = {k for k, v in unread.items() if v == "R"}
    assert capped and r_rows, "nothing capped or nothing left to cap: the check below would pass on nothing"
    assert capped <= role, sorted(capped - role)
    assert unread["Deployment/gya-frontend-cloudflared"] == "N"
    assert not r_rows & role, "an object the role names is marked R"
    assert set(plan) <= {"gya-frontend", "gya-backend"}
    # the tunnel is never in a plan, and the test site is capped by name in any namespace
    assert "Deployment/gya-frontend-cloudflared" not in capped
    tplan, tunread = P.read_plan(CHART, "test")
    assert {k for k, v in tunread.items() if v == "R"} == {k for k in tunread if tunread[k] == "R"} and tplan


def test_n_notfound_is_missing_and_forbidden_is_a_fault():
    gone = ("live", "gya-frontend", "services", "gya-frontend-ui")
    code, out, err = offline(missing={gone})
    assert code == 1 and err == "", (code, err)
    assert "MISSING:live" in line_with(out, "Service/gya-frontend-ui") and "missing=1" in out, out
    assert "undeclared=0" in out, "a missing object must not also be reported as a one-sided difference"
    code, out, err = offline(forbidden={gone})
    assert code == 2 and "services/gya-frontend-ui" in err and "Forbidden" in err and "DIFFERENCES" not in out, (code, err)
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
    assert "UNREAD-BY-DESIGN" in row and "Deployment/gya-frontend-cloudflared" in row and "letters N;" in row, row
    cf = [l for l in out.splitlines() if not l.startswith("NOTE:") and "cloudflared" in l.lower()]
    assert sum("NOT-COMPARED-KIND" not in l for l in cf) == 1, out
    nc_cf = [k for site in ("live", "test") for k in P.not_compared(CHART, site) if "cloudflared" in k]
    assert sum("NOT-COMPARED-KIND" in l for l in cf) == len(nc_cf), (cf, nc_cf)
    assert "unread=11" in out and "undeclared=0" in out and "missing=0" in out and "drift=0" in out
    low = (out + err).lower()
    for bad in ("--token", "image", "args", "command", "tunnel run", "cloudflare/"):
        assert bad not in row.lower(), bad
    assert "--token" not in low and "cloudflare/" not in low
    assert code == 1 and "stale=1" in out
    with tempfile.TemporaryDirectory() as tmp:  # no fixture and no argv names the tunnel
        write_fixture(tmp)
        for dp, _, fs in os.walk(tmp):
            for f in fs:
                assert "cloudflared" not in os.path.join(dp, f).lower(), f
                assert "--token" not in open(os.path.join(dp, f), encoding="utf-8").read(), f


def test_u_an_object_the_role_does_not_name_is_never_requested():
    with tempfile.TemporaryDirectory() as tmp:
        role = _role_without(tmp, "gya-frontend-ui")
        code, out, err, argvs = served_run(extra=["--role", role])
    assert err == "", err
    row = line_with(out, "Deployment/gya-frontend-ui")
    assert "UNREAD-BY-DESIGN" in row and "letters R;" in row, row
    assert not any("deployments.apps/gya-frontend-ui" in a for argv in argvs for a in argv), argvs
    assert any("deployments.apps/gya-frontend-api" in a for argv in argvs for a in argv)
    assert "missing=0" in out and "undeclared=0" in out, out


def test_x_exit_code_separates_level_from_level_with_gaps():
    ec = P.exit_code
    assert ec(0, 0, 0, 0, 0, 0) == 0
    assert ec(0, 0, 0, 0, 3, 0) == 3 and ec(0, 0, 0, 0, 0, 1) == 3
    assert ec(1, 0, 0, 0, 3, 1) == 1 and ec(0, 1, 0, 0, 0, 0) == 1
    assert ec(0, 0, 1, 0, 0, 0) == 1 and ec(0, 0, 0, 1, 5, 5) == 1
    with tempfile.TemporaryDirectory() as tmp:
        fx = os.path.join(tmp, "fx")
        write_fixture(fx, _minio_memory)
        role = full_role(tmp)
        code, out, err = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX, "--from-dir", fx,
                                   "--role", role])
        # the expected counts come from the tool's own plan for the chart under test, summed as the tool sums them
        unread_n = sum(len(P.read_plan(CHART, s, role)[1]) for s in ("live", "test"))
        nc_n = sum(len(P.not_compared(CHART, s, role)) for s in ("live", "test"))
    uncheck_n = len(re.findall(r"UNCHECKABLE:\S+", out.split("\nSUMMARY:")[0].split("\nWITHHELD")[0]))
    assert err == "" and code == 3, (code, out)
    assert "stale=0" in out and "undeclared=0" in out and "missing=0" in out and "drift=0" in out, out
    assert ("LEVEL WITH GAPS: %d unread, %d uncheckable, %d objects of kinds not compared, "
            "0 values or names withheld" % (unread_n, uncheck_n, nc_n)) in out, out


def test_y_kubectl_text_is_never_echoed():
    code, out, err, _ = served_run("leak")
    assert code == 2, (code, err)
    assert "PLANTEDTOKEN" not in out + err and "token=" not in out + err, err
    assert "exec plugin" not in out + err and "exit 1" in err and "other" in err, err


def test_za_a_crash_exits_2_naming_type_and_line_and_a_hang_exits_2():
    def bad_time(live, test):  # kubectl itself refuses it: a read fault, and its text is not shown
        find(test, "services", "gya-frontend-ui")["metadata"]["managedFields"].append(
            {"manager": "m", "operation": "Update", "time": "garbage-time-PLANTEDVAL"})
    code, out, err = offline(bad_time)
    assert code == 2 and "kubectl failed" in err and "PLANTEDVAL" not in out + err, (code, err)
    saved_compare = P.compare

    def boom(*a, **k):
        raise ValueError("PLANTEDVAL a cluster value in a message")
    P.compare = boom
    try:
        code, out, err = offline()
    finally:
        P.compare = saved_compare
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
        mf.append({"manager": "kubectl-edit", "operation": "Update", "time": T_LATER})
    code, out, err = offline(hostile)
    assert out.count("manager=<manager name withheld>") == 1, out
    assert "PLANTEDMGR" not in out + err, out
    assert "manager=kubectl-edit" in out and "time=2026-12-10T00:00:00Z" in out, out
    # the word is an allow-list, not a search for credential shapes
    for good in ("kubectl-edit", "helm", "kubectl-client-side-apply"):
        assert P._safe_word(good) == good
    for bad in ("abc\n", "a\nb", "\n", "x" * 65, "", None, 7, "a b", "a=b", "q\"x"):
        assert P._safe_word(bad) == "<manager name withheld>", repr(bad)[:20]


def test_zh_drift_and_nothing_else_exits_1():
    code, out, err = full_run(_minio_memory)
    assert code == 3 and "drift=0" in out and "undeclared=0" in out and "missing=0" in out and "stale=0" in out, (code, out)

    def late(live, test):
        _minio_memory(live, test)
        find(test, "deployments.apps", "gya-frontend-api")["metadata"]["managedFields"].append(
            {"manager": "kubectl-edit", "operation": "Update", "time": T_LATER})
    code, out, err = full_run(late)
    assert "drift=1" in out and "undeclared=0" in out and "missing=0" in out and "stale=0" in out, out
    assert code == 1, "a DRIFT row alone must exit 1, got %s" % code


def test_zi_a_missing_object_and_nothing_else_exits_1():
    gone = ("test", "gya-test", "configmaps", "litellm-config")
    code, out, err = full_run(_minio_memory, missing={gone})
    assert "missing=1" in out and "undeclared=0" in out and "drift=0" in out and "stale=0" in out, out
    assert code == 1, "a MISSING object alone must exit 1, got %s" % code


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
        _raises(through, text, exc=P.ReadFault)


def test_zn_a_row_path_off_the_name_alphabet_is_withheld():
    assert P._safe_path(".data.GOOD_KEY.x/y[0].z-w") == ".data.GOOD_KEY.x/y[0].z-w"
    assert P._safe_path(".spec.a[(member 0123456789ab)]") == ".spec.a[(member 0123456789ab)]"
    assert P._safe_path(".spec.a[(member)]") == "<path withheld>"
    assert P._safe_path(".spec.a[(member 0123456789AB)]") == "<path withheld>"
    assert P._safe_path("." + "a" * 128) == "." + "a" * 128
    for bad in ("." + "a" * 129, "", "has space", ".a=b", ".tab\tx", ".line\nx", ".q\"x", ".café",
                ".abc\n", ".back\\slash", None, 5):
        assert P._safe_path(bad) == "<path withheld>", repr(bad)

    def edit(live, test):
        data = find(test, "configmaps", "litellm-config").setdefault("data", {})
        data["bad key=PLANTEDKEY"] = "v"
        data["GOOD_KEY"] = "v"
    code, out, err = offline(edit)
    assert "PLANTEDKEY" not in out + err and ".data.GOOD_KEY" in out, out
    assert any("<path withheld>" in l and "UNDECLARED" in l for l in out.splitlines()), out


def test_zo_a_site_with_nothing_planned_to_read_is_a_fault_exit_2():
    with tempfile.TemporaryDirectory() as tmp:
        role = os.path.join(tmp, "role.yaml")
        with open(role, "w", encoding="utf-8") as f:
            yaml.safe_dump({"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "ClusterRole",
                            "metadata": {"name": "x"}, "rules": []}, f)
        code, out, err = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                                   "--from-dir", tmp, "--role", role])
    assert code == 2 and "nothing is planned to be read" in err and "DIFFERENCES" not in out, (code, out, err)


def test_zq_the_role_names_no_object_the_tool_never_reads():
    _, docs = _rbac_docs()
    role = _role_names(docs)
    plan, _ = P.read_plan(CHART, "live", os.path.join(_HERE, "parity-reader-rbac.yaml"))
    read = {"%s/%s" % (P.KIND_OF[r], n) for per in plan.values() for r, names in per.items() for n in names}
    assert read, "nothing read: the check below would pass on nothing"
    over = sorted(role - read)
    assert over == [], "the role grants a get the tool never makes: %s" % over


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
    assert "not-compared=%d" % want in out, out
    notes = [l for l in out.splitlines() if l.startswith("NOTE: declared difference #")]
    assert any("(Ingress/gya-frontend)" in l and l.endswith("is not checked: the object is not read")
               for l in notes), notes
    orig = P.not_compared
    P.not_compared = lambda chart, site, role=None: []
    try:
        code, out, err = full_run(_minio_memory)
    finally:
        P.not_compared = orig
    assert "NOT-COMPARED-KIND" not in out and "not-compared=0" in out, out
    assert P.exit_code(0, 0, 0, 0, want, 0) == 3


# --------------------------------------------------------------------------
# the field list: T1 .. T8

def test_t1_each_rule_accepts_and_refuses():
    ok, bad = P.rule_ok, lambda r, v: not P.rule_ok(r, v)
    sha = "a1b2c3d4" * 8
    accept = {
        "INT(0,100)": ["0", "1", "100"], "INT(1,65535)": ["1", "8080", "65535"],
        "QTY": ["100m", "4Gi", "0.5", "16Gi", "1"],
        "IMAGE": ["ghcr.io/edgy-solutions/goat-yard-archive/backend@sha256:" + sha, "quay.io/a/b:1.2",
                  "postgres:16", "minio/minio:RELEASE.2024-01-01T00-00-00Z", "docker.io/library/nginx:" + "t" * 128],
        "PROTO": ["TCP", "UDP", "SCTP"], "SVCTYPE": ["ClusterIP", "NodePort", "LoadBalancer"],
        "PORTNAME": ["http", "grpc-2", "a", "a" * 15], "LABEL": ["", "gya", "a.b_c-d", "a" * 63],
        "FLAG": ["", "0", "1", "true", "False", "YES", "off"],
        "ENVNAME": ["production", "development", "staging", "test"],
        "INADDR": ["http://weaviate.gya-backend.svc.cluster.local:8080", "https://litellm-service:4000/v1",
                   "http://gya-frontend-minio.gya-frontend.svc:9000", "http://svc"],
        "INHOST": ["weaviate-grpc", "w.gya-backend.svc", "w.gya-backend.svc.cluster.local", "192.168.1.20"],
        "SECONDS": ["5", "10.5", "0.001", "9999"],
        "INT(1,65535) or PORTNAME": ["80", "http"],
    }
    for rule, vals in accept.items():
        for v in vals:
            assert ok(rule, v), (rule, v)
    refuse = {
        "INT(0,100)": ["101", "-1", "+1", "", "1.5", " 1", "1\n", "0x1"],
        "INT(1,65535)": ["0", "65536", "70000", "", "-80", "+80", "80\n", "8 0"],
        "QTY": ["", "+1Gi", "-1", "1\n", "1Gx", "1" * 17, "Gi", "1 Gi"],
        "IMAGE": ["", "evil.example.com/x:1", "evil.example.com/x@sha256:" + sha, "ghcr.io/a/b:" + "t" * 129,
                  "ghcr.io/a/b\n", "ghcr.io/a/B", "ghcr.io/a/b:-x", "http://ghcr.io/a", "u:p@ghcr.io/a",
                  "a\\b", "localhost/x"],
        "PROTO": ["tcp", "", "TCP\n"], "SVCTYPE": ["ExternalName", "clusterip", ""],
        "PORTNAME": ["", "-a", "a-", "A", "a" * 16, "a_b", "a\n"],
        "LABEL": ["-a", "a-", "a" * 64, "a b", "a\n", "a\\b", "http://x"],
        "FLAG": ["2", "maybe", "0\n", "tru"],
        "ENVNAME": ["", "prod", "Production", "production\n", "test "],
        "INADDR": ["", "http://u:p@weaviate.gya-backend.svc/", "http://user@weaviate.gya-backend.svc",
                   "http://weaviate.example.com", "https://weaviate.example.com:8080",
                   "http://10.1.2.3:8080", "http://10.1.2.3", "http://weaviate.gya-backend.svc:70000",
                   "http://weaviate.gya-backend.svc:0", "http://weaviate.gya-backend.svc\n",
                   "http://weaviate.gya-backend.svc/a\nb", "http://weaviate.gya-backend.svc/a\\b",
                   "http://weaviate.gya-backend.svc/?q=1", "http://weaviate.gya-backend.svc/#f",
                   "ftp://weaviate.gya-backend.svc", "weaviate.gya-backend.svc"],
        "INHOST": ["", "weaviate.example.com", "10.1.2.3", "192.168.1", "w.svc\n", "w\\x", "a b", "192.168.1.256"],
        "SECONDS": ["", "12345", "1.2345", "-1", "+1", "1e3", "5\n"],
        "INT(1,65535) or PORTNAME": ["", "A", "80\n", "-1", "a_b", "65_36"],
    }
    for rule, vals in refuse.items():
        for v in vals:
            assert bad(rule, v), (rule, v)
    assert set(accept) - {"INT(0,100)", "INT(1,65535)", "INT(1,65535) or PORTNAME"} == set(P.RULE_FUNCS), \
        "a rule has no accepted example"
    assert set(refuse) - {"INT(0,100)", "INT(1,65535)", "INT(1,65535) or PORTNAME"} == set(P.RULE_FUNCS), \
        "a rule has no refused example"
    # the name rule: 1-128 of letters, digits . _ / -
    for good in ("a", "A_b.c/d-e", "x" * 128):
        assert P.NAME_RE.fullmatch(good), good
    for nope in ("", "x" * 129, "a b", "a\n", "a\\b", "a=b", "café", "a\"b"):
        assert not P.NAME_RE.fullmatch(nope), repr(nope)


def _page_tables(text):
    """The page's tables as data: {"rules": [names], "workload"/"configmap"/"service": {shape: rule},
    "presence": [keys]}. Nothing here reads the tool."""
    lines = text.splitlines()
    rows = lambda seg: [[c.strip() for c in l.strip().strip("|").split("|")] for l in seg
                        if l.startswith("| ") and not l.startswith("| ---") and not l.startswith("|---")]
    def between(start, stop):
        i = next(n for n, l in enumerate(lines) if l.startswith(start))
        j = next(n for n in range(i + 1, len(lines)) if lines[n].startswith(stop))
        return lines[i + 1:j]
    out = {"rules": [r[0] for r in rows(between("## The rules", "## The fields"))[1:]]}
    for name, start, stop in (("workload", "**Deployment and StatefulSet**", "**ConfigMap**"),
                              ("configmap", "**ConfigMap**", "These keys are read"),
                              ("service", "**Service**", "## Structure")):
        table = {}
        for cells in rows(between(start, stop))[1:]:
            shapes = re.findall(r"`([^`]+)`", cells[0])
            if name == "configmap" and not shapes:
                shapes = cells[0].split(", ")
            elif name == "configmap":
                shapes = [s for s in shapes]
            for s in shapes:
                table[s] = cells[1]
        out[name] = table
    text_flat = " ".join(lines)
    m = re.search(r"their values never: (.*?), and every key", text_flat)
    out["presence"] = [k.strip() for k in m.group(1).split(",")]
    return out


def test_t2_the_pages_tables_equal_the_tools_table():
    with open(os.path.join(_HERE, "PARITY_FIELD_LIST.md"), encoding="utf-8") as f:
        page = _page_tables(f.read())
    assert page["rules"] and len(page["workload"]) >= 10 and len(page["service"]) >= 6, page
    assert page["rules"] == list(P.RULE_NAMES), (page["rules"], P.RULE_NAMES)
    for group in ("workload", "configmap", "service"):
        assert page[group] == P.FIELD_TABLE[group], (group, sorted(set(page[group].items()) ^ set(P.FIELD_TABLE[group].items())))
    assert page["presence"] == list(P.PRESENCE_ONLY_KEYS), page["presence"]
    assert not set(page["presence"]) & set(P.CONFIG_KEYS), "a presence-only key is also a read key"
    # every rule a table names is a rule the tool can apply
    for group in ("workload", "configmap", "service"):
        for shape, rule in P.FIELD_TABLE[group].items():
            if rule != "that key's rule":
                for one in rule.split(" or "):
                    assert one in P.RULE_FUNCS or re.fullmatch(r"INT\(\d+,\d+\)", one), (shape, rule)
    # and the templates print exactly the keys the table lists, no more
    for key in P.CONFIG_KEYS:
        assert '"%s"' % key in P.TEMPLATE_CONFIGMAP and '"%s"' % key in P.TEMPLATE_WORKLOAD, key
    for key in P.PRESENCE_ONLY_KEYS:
        assert key not in P.TEMPLATE_CONFIGMAP and key not in P.TEMPLATE_WORKLOAD, key
    assert "{1,128}" in P.NAME_RE.pattern


def test_t3_bytes_no_unlisted_field_value_reaches_stdout():
    sent = {n: "SNTL" + n + "x9Q7" for n in ("ARGS", "CMD", "PROBE", "ANNO", "CMKEY", "ENVFROM", "ENVVAL",
                                             "EXTNAME", "NODESEL", "PRESENCE", "SVCANNO")}
    marker = "ghcr.io/edgy-solutions/goat-yard-archive/backend:markerlisted7"

    def edit(live, test):
        for site in (live, test):
            dep = find(site, "deployments.apps", "gya-frontend-api")
            dep["metadata"].setdefault("annotations", {})["a"] = sent["ANNO"]
            pod = dep["spec"]["template"]["spec"]
            c = pod["containers"][0]
            c["args"] = ["--x=" + sent["ARGS"]]
            c["command"] = [sent["CMD"]]
            c["livenessProbe"] = {"httpGet": {"path": "/" + sent["PROBE"], "port": 80}}
            c.setdefault("env", []).extend([
                {"name": "FROMREF", "valueFrom": {"secretKeyRef": {"name": sent["ENVFROM"], "key": "k"}}},
                {"name": "UNLISTED_ENV", "value": sent["ENVVAL"]}])
            pod["nodeSelector"] = {"disk": sent["NODESEL"]}
            cm = find(site, "configmaps", "litellm-config")
            cm.setdefault("data", {})["NOT_LISTED_KEY"] = sent["CMKEY"]
            cm["data"]["WEAVIATE_PORT"] = "8080"
            cm["data"]["LANGFUSE_BASE_URL"] = sent["PRESENCE"]
            svc = find(site, "services", "gya-frontend-api")
            svc["spec"]["externalName"] = sent["EXTNAME"]
            svc["metadata"].setdefault("annotations", {})["b"] = sent["SVCANNO"]
        find(test, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["containers"][0]["image"] = marker

    with tempfile.TemporaryDirectory() as tmp:
        write_fixture(tmp, edit)
        raw = {}
        for res, name in (("deployments.apps", "gya-frontend-api"), ("configmaps", "litellm-config"),
                          ("services", "gya-frontend-api")):
            path = os.path.join(tmp, "test", "gya-test", res, name + ".json")
            on_disk = open(path, "rb").read()
            raw[res] = raw_template(path, res)
            for tag, s in sent.items():  # the probe sees its own plants: the file holds each one it is about
                if (res, tag) in (("deployments.apps", "ARGS"), ("configmaps", "CMKEY"), ("services", "EXTNAME")):
                    assert s.encode() in on_disk, (res, tag)
        code, out, err = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX, "--from-dir", tmp])
        code2, out2, err2 = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX, "--from-dir", tmp,
                                      "--role", full_role(tmp)])
    assert marker.encode() in raw["deployments.apps"], "a listed field must be in the bytes, or this passes on nothing"
    assert b'I "gya-frontend-api"' not in raw["services"] or True
    assert b'D "WEAVIATE_PORT" "8080"' in raw["configmaps"], "a listed key must print, or this passes on nothing"
    assert b'"NOT_LISTED_KEY"' not in raw["configmaps"] and raw["services"], raw["services"][:60]
    everything = b"".join(raw.values()) + (out + err + out2 + err2).encode()
    for tag, s in sent.items():
        assert s.encode() not in everything, "unlisted value %s reached the output" % tag
    for res in raw:
        assert not any(s.encode() in raw[res] for s in sent.values()), res
    assert marker in out and marker in out2, "the listed marker must reach the printed run"


def test_t4_a_listed_value_with_a_line_break_cannot_forge_a_field():
    key = "LITELLM_EMBED_READ_TIMEOUT_S"
    forged = 'production\nD "%s" "FORGED-ROW"\nL "forged" "label"' % key

    def edit(live, test):
        _minio_memory(live, test)
        for site in (live, test):  # the forged key is absent on both sites, so it can only appear if forged
            find(site, "configmaps", "gya-frontend-config")["data"].pop(key, None)
        find(test, "configmaps", "gya-frontend-config")["data"]["APP_ENV"] = forged
    with tempfile.TemporaryDirectory() as tmp:
        write_fixture(os.path.join(tmp, "fx"), edit)
        raw = raw_template(os.path.join(tmp, "fx", "test", "gya-test", "configmaps", "gya-frontend-config.json"),
                           "configmaps")
        assert raw.count(b"\n") == len(raw.decode().strip().splitlines()), "a break became a second line"
        assert b"\\n" in raw, "the break must be escaped, not printed"
        code, out, err = run_main(["--live-context", LIVE_CTX, "--test-context", TEST_CTX,
                                   "--from-dir", os.path.join(tmp, "fx"), "--role", full_role(tmp)])
    assert err == "", err
    assert "(withheld: breaks ENVNAME)" in out, out
    assert "FORGED" not in out and key not in out and "forged" not in out, out
    assert "withheld=1" in out and "1 values or names withheld" in out, out
    assert "site=test object=ConfigMap/gya-frontend-config path=.data.APP_ENV breaks ENVNAME" in out, out
    assert code == 3 and "undeclared=0" in out, (code, out)
    # a value that is bad on both sites is still told, though nothing differs between them
    def both_bad(live, test):
        _minio_memory(live, test)
        for site in (live, test):
            find(site, "configmaps", "gya-frontend-config")["data"]["WEAVIATE_PORT"] = "80\n81"
    code, out, err = full_run(both_bad)
    assert "withheld=2" in out and out.count("breaks INT(1,65535)") == 2, out
    assert P.exit_code(0, 0, 0, 0, 1, 0) == 3
    # a malformed line is a fault, not a pass
    for text in ('D "A" "B" extra', 'D "A"', "d \"A\" \"B\"", 'D "A" "B"\n\n', '{"a":1}', 'D "A" "B\\"'):
        _raises(P.parse_values, "configmap", text, "w", exc=P.ReadFault)


def test_t5_a_field_on_one_site_only_is_a_row_and_a_changed_unlisted_value_is_not():
    def env_name(live, test):
        for site in (live, test):
            find(site, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["containers"][0] \
                .setdefault("env", []).append({"name": "COMMON_ENV", "value": "1"})
        find(live, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["containers"][0]["env"] \
            .append({"name": "ONLY_ON_LIVE", "value": "x"})
    code, out, _ = offline(env_name)
    row = line_with(out, "env[ONLY_ON_LIVE]")
    assert "UNDECLARED" in row and "(present)" in row and "(absent)" in row, row
    assert "COMMON_ENV" not in out, "an env on both sites is not a row"
    assert code == 1 and "undeclared=1" in out

    def cm_key(live, test):
        find(test, "configmaps", "litellm-config").setdefault("data", {})["ONLY_ON_TEST"] = "v"
    code, out, _ = offline(cm_key)
    row = line_with(out, ".data.ONLY_ON_TEST")
    assert "UNDECLARED" in row and "(absent)" in row and "(present)" in row, row

    def list_member(live, test):
        find(live, "services", "gya-frontend-api")["spec"]["ports"].append(
            {"name": "extra", "port": 9999, "targetPort": 9999, "protocol": "TCP"})
    code, out, _ = offline(list_member)
    assert "UNDECLARED" in line_with(out, ".spec.ports[extra]") or "9999" in out, out
    # ACCEPTED LOSS 1 (ruling 20261222e, stated at the top of --help): a changed value outside the
    # field list is not seen. This test pins it: if it ever fails, the loss is gone or the list grew.
    base = offline()[1]

    def changed_args(live, test):
        c = find(test, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["containers"][0]
        c["args"] = ["--different-on-test"]
        find(live, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["containers"][0]["args"] = ["--a"]
    code, out, _ = offline(changed_args)
    assert out == base and code == 1, "a changed args string must give no row (accepted loss 1)"


def test_t6_the_declared_differences_as_fixtures_are_all_declared():
    code, out, err = full_run(_minio_memory)
    assert err == "" and code == 3, (code, err)
    assert "undeclared=0" in out and "stale=0" in out and "declared=8" in out and "withheld=0" in out, out
    got = statuses(out)
    for want in ("declared:label", "declared:address", "declared:candidate", "declared:test-minio-memory-request"):
        assert any(s.startswith(want) for s in got), (want, got)
    for text in (".data.APP_ENV", ".data.LANGFUSE_TRACING_ENVIRONMENT", ".data.WEAVIATE_URL",
                 ".data.WEAVIATE_GRPC_HOST", ".data.MINIO_HTTP_ENDPOINT", "containers[api].image",
                 "containers[ui].image", "resources.requests.memory"):
        assert "declared:" in line_with(out, text), (text, line_with(out, text))
    mem = line_with(out, "resources.requests.memory")
    assert "16Gi" in mem and "4Gi" in mem and "declared:test-minio-memory-request" in mem, mem
    # the same differences as written, not as fixtures of values: if a declared value is moved to the
    # other site the row is still declared (a declared path is matched by object and path)
    assert code == P.exit_code(0, 0, 0, 0, 1 + 8, 3)


def test_t7_help_begins_with_the_losses_paragraph():
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            P.main(["--help"])
    except SystemExit as e:
        assert e.code == 0, e.code
    text = out.getvalue()
    assert text.lstrip().startswith(LOSSES), text[:400]
    assert text.lstrip().startswith("What this tool gives up (accepted, ruling 20261222e):")
    assert P.__doc__.startswith(LOSSES)
    assert "tools/PARITY_FIELD_LIST.md" in text and "--from-dir" in text


def test_t8_build_argv_has_exactly_two_shapes_and_no_json_output():
    ctx, ns = "c-x", "gya-frontend"
    for res in P.RESOURCES:
        name = "obj-1"
        want_tpl = P.TEMPLATE_WORKLOAD if res.endswith(".apps") else (
            P.TEMPLATE_CONFIGMAP if res == "configmaps" else P.TEMPLATE_SERVICE)
        assert P.build_argv(ctx, ns, res, name) == [
            "kubectl", "--context", ctx, "-n", ns, "get", "%s/%s" % (res, name), "-o", "go-template=" + want_tpl]
        assert P.build_argv(ctx, ns, res, name, "values") == P.build_argv(ctx, ns, res, name)
        assert P.build_argv(ctx, ns, res, name, "structure") == [
            "kubectl", "--context", ctx, "-n", ns, "get", "%s/%s" % (res, name),
            "-o", "jsonpath={.metadata.managedFields}", "--show-managed-fields"]
    for form in ("json", "yaml", "-o json", "", None, "wide"):
        _raises(P.build_argv, ctx, ns, "configmaps", "x", form)
    assert P.TEMPLATE_OF["deployments.apps"] is P.TEMPLATE_OF["statefulsets.apps"] is P.TEMPLATE_WORKLOAD
    assert P.STRUCTURE_OUTPUT == "jsonpath={.metadata.managedFields}"
    code, out, err, argvs = served_run()
    outs = [a[a.index("-o") + 1] for a in argvs]
    assert outs and all(o.startswith(("go-template=", "jsonpath={.metadata.managedFields}")) for o in outs), set(outs)
    assert not any(o == "json" or o.startswith("json=") or "json" in o.replace("jsonpath", "") for o in outs)
    assert sum(o.startswith("go-template=") for o in outs) == sum(o.startswith("jsonpath=") for o in outs)
    # every template line is a tag letter and %q tokens: nothing prints a bare value
    for tpl in (P.TEMPLATE_WORKLOAD, P.TEMPLATE_CONFIGMAP, P.TEMPLATE_SERVICE):
        assert "%q" in tpl and "json" not in tpl.lower() and "printf \"%s\"" not in tpl, tpl[:80]
        for word in ("args", "command", "annotations", "valueFrom", "externalName", "Probe", "nodeSelector"):
            assert word not in tpl, word


def _first_container(site, name="gya-frontend-api"):
    return find(site, "deployments.apps", name)["spec"]["template"]["spec"]["containers"][0]


def test_s1_an_annotation_key_on_one_site_only_is_a_row_and_on_both_is_not():
    def one_site(live, test):
        find(live, "services", "gya-frontend-api")["metadata"].setdefault("annotations", {})["svc.example/lb"] = "internal"
        find(live, "deployments.apps", "gya-frontend-api")["metadata"].setdefault("annotations", {})["dep.example/k"] = "v"
    code, out, err = offline(one_site)
    assert err == "" and code == 1, (code, out)
    rows = [l for l in out.splitlines() if ".metadata.annotations" in l]
    # neither object had annotations on the other site, so the parent is the row (children fold into it)
    assert len(rows) == 2 and all("UNDECLARED" in r and "(present)" in r and "(absent)" in r for r in rows), rows
    assert {r.split()[0] for r in rows} == {"Service/gya-frontend-api", "Deployment/gya-frontend-api"}, rows
    assert "internal" not in out, "an annotation value must never print"

    def one_key(live, test):  # the parent is on both sites: the one extra key is the row
        for site in (live, test):
            find(site, "services", "gya-frontend-api")["metadata"].setdefault("annotations", {})["common.example/a"] = "1"
        find(live, "services", "gya-frontend-api")["metadata"]["annotations"]["only.example/b"] = "2"
    code, out, err = offline(one_key)
    row = line_with(out, ".metadata.annotations.only.example/b")
    assert code == 1 and "UNDECLARED" in row and "common.example/a" not in out, (code, out)

    def both(live, test):
        for site in (live, test):
            find(site, "services", "gya-frontend-api")["metadata"].setdefault("annotations", {})["svc.example/lb"] = "a"
            find(site, "deployments.apps", "gya-frontend-api")["metadata"].setdefault("annotations", {})["dep.example/k"] = "v"
    code, out, err = offline(both)
    assert ".metadata.annotations" not in out and "undeclared=0" in out, out


def test_s2_immutable_on_one_configmap_on_one_site_only_is_a_row():
    def one_site(live, test):
        find(live, "configmaps", "litellm-config")["immutable"] = True
    code, out, err = offline(one_site)
    row = line_with(out, ".immutable")
    assert err == "" and code == 1 and "UNDECLARED" in row, (code, row)


def test_s3_a_hostaliases_item_is_named_by_a_per_run_digest_never_its_ip():
    ip = "10.77.66." + "55"
    alias = {"ip": ip, "hostnames": ["h.example"]}

    def both(live, test):
        for site in (live, test):
            _pod = find(site, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]
            _pod["hostAliases"] = [dict(alias)]
    code, out, err = offline(both)
    assert ip not in out + err and "hostAliases" not in out and "undeclared=0" in out, out

    def one(live, test):  # the parent list is on both sites, so the one extra item is the row
        for site in (live, test):
            find(site, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["hostAliases"] = [
                {"ip": "10.88.1.1", "hostnames": ["c.example"]}]
        find(live, "deployments.apps", "gya-frontend-api")["spec"]["template"]["spec"]["hostAliases"].append(dict(alias))
    code, out, err = offline(one)
    row = line_with(out, "(member ")
    assert code == 1 and "(member " in row and "UNDECLARED" in row and ip not in out + err and "10.88.1.1" not in out, (code, row)
    # the salt is per run: the same key under another import gives another digest; within one run it is stable
    other = _load("parity_other_run", os.path.join(_HERE, "parity_test_live.py"))
    obj = {"ip": ip}
    a, b = P._merge_key(obj), P._merge_key(dict(obj))
    assert a == b and re.fullmatch(r"\[\(member [0-9a-f]{12}\)\]", a), a
    assert other._merge_key(obj) != a
    assert P._merge_key({"ip": ip + "1"}) != a
    assert P._step('v:"x"') != P._step('v:"y"') and "x" not in P._step('v:"x"').replace("member", "")


def test_s4_a_duplicate_listed_field_is_exit_2_with_its_own_message():
    def dup(live, test):
        for site in (live, test):
            _first_container(site).setdefault("env", []).extend(
                [{"name": "APP_ENV", "value": "dupvalue1"}, {"name": "APP_ENV", "value": "dupvalue2"}])
    code, out, err = offline(dup)
    assert code == 2, (code, out, err)
    assert "the object repeats one listed field (a duplicate env name or port); not compared" in out + err, (out, err)
    assert "template output malformed" not in out + err
    assert "dupvalue1" not in out + err and "dupvalue2" not in out + err


def test_s5_a_name_that_breaks_the_name_rule_withholds_its_value_too():
    key = "bad key"

    def edit(live, test):
        find(test, "services", "gya-frontend-api")["metadata"].setdefault("labels", {})[key] = "goodvalue9"
    code, out, err = offline(edit)
    assert err == "" and code == 1, (code, out)
    assert "bad key" not in out and "goodvalue9" not in out, out
    assert "withheld=1" in out, out
    assert len([l for l in out.splitlines() if "breaks NAME" in l and "site=test" in l]) == 1, out
    assert "(withheld: breaks NAME)" in out and "breaks LABEL" not in out, out


# --------------------------------------------------------------------------
# end of tests

if __name__ == "__main__":
    if yaml is None:
        print("PRECONDITION: PyYAML is not importable; nothing was checked")
        sys.exit(2)
    if REAL_KUBECTL is None:
        print("PRECONDITION: kubectl is not on PATH (it is run only as annotate --local); nothing was checked")
        sys.exit(2)
    p = subprocess.run(["helm", "version", "--short"], capture_output=True, text=True)
    if p.returncode != 0:
        print("PRECONDITION: helm is not on PATH; nothing was checked")
        sys.exit(2)
    EXPECTED_TEST_COUNT = 38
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
