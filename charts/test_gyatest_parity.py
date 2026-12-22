"""gya-test is level with live, apart from a committed list of differences.

Renders both sites from THIS commit exactly as they are deployed (release
names, namespaces and overlay order from RELEASE_0_3_4_RUNBOOK.md), flattens
every object, and compares them field by field against
goat-yard-archive/test-differences.yaml. It fails on:

  - a rendered difference no entry names;
  - an entry that matches no difference (the list cannot go stale);
  - an entry for a `never_allowed` path, whatever its reason;
  - a `candidate` entry anywhere but the api and ui container images;
  - a `normalize` rule that matched nothing.

Offline: `helm template` only, no cluster. The cluster half of "level"
(what is running, the Secrets' key sets, hand edits) is the parity script's,
not this file's.

Secret data is compared for equality and reported by KEY NAME ONLY. No value
of a Secret, plain or base64, is ever put into a message; test
`test_a_secret_difference_is_reported_without_its_value` proves that with a
sentinel.

Run (from the repo root, helm on PATH):
    python -B charts/test_gyatest_parity.py
"""
import io
import os
import re
import subprocess
import sys
import traceback

try:
    import yaml
except ImportError:  # named as a precondition in __main__, never skipped
    yaml = None

_HERE = os.path.dirname(os.path.abspath(__file__))
_CHART = os.path.join(_HERE, "goat-yard-archive")
_SPEC = os.path.join(_CHART, "test-differences.yaml")
_REPO = os.path.dirname(_HERE)
KUBE_VERSION = "1.30.0"

# The four renders, as deployed. Order of -f files matters: values-test.yaml
# comes AFTER values-frontend.yaml (the later file wins).
LIVE = [("gya-frontend", "gya-frontend", ["values-frontend.yaml"]),
        ("gya-backend", "gya-backend", ["values-backend.yaml"])]
TEST = [("gya-frontend-test", "gya-test", ["values-frontend.yaml", "values-test.yaml"]),
        ("gya-backend-test", "gya-test", ["values-backend.yaml"])]

# The only places a `candidate` entry may name: the images built from this repo.
CANDIDATE_PATHS = {
    ("Deployment/gya-frontend-api", ".spec.template.spec.containers[api].image"),
    ("Deployment/gya-frontend-ui", ".spec.template.spec.containers[ui].image"),
}
KINDS = {"label", "address", "ingress", "candidate", "limit"}

# Files under backend/ (tests excluded) that read APP_ENV, which the list
# declares a trace label only. A new reader must be justified again.
APP_ENV_READERS = {"backend/main.py", "backend/gill_search.py"}


# --------------------------------------------------------------------------
# rendering and flattening

# The operator names the stored credential Secrets on the install line; no
# values file holds them today, and from #7 on the chart refuses to render
# without them. A render gets a stand-in name only for a key that none of its
# values files sets, so a name a values file does set is rendered as written
# and a difference between the sites is seen (cold review, 2026-12-22: an
# unconditional --set-string overrode every values file and hid one). Whether
# the names given on the install lines match is a cluster question for the
# parity script, not for this render.
STORED_SECRET_NAMES = ["minio.existingSecret=test-only-minio-root",
                       "postgres.auth.existingSecret=test-only-postgres"]


def _values_set(values, dotted):
    """True if any of the values files gives `dotted` a non-empty value."""
    for v in values:
        with open(os.path.join(_CHART, v), encoding="utf-8") as f:
            d = yaml.safe_load(f) or {}
        for k in dotted.split("."):
            d = d.get(k) if isinstance(d, dict) else None
        if d not in (None, ""):
            return True
    return False


def _stand_ins(values):
    return [s for s in STORED_SECRET_NAMES if not _values_set(values, s.split("=", 1)[0])]


def _render_one(release, namespace, values, sets=()):
    cmd = ["helm", "template", release, _CHART, "-n", namespace,
           "--kube-version", KUBE_VERSION]
    for v in values:
        cmd += ["-f", os.path.join(_CHART, v)]
    for s in _stand_ins(values) + list(sets):
        cmd += ["--set-string", s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        # stderr can quote a value; keep only its first line, cut short.
        raise AssertionError("helm template %s failed: %s"
                             % (release, (p.stderr.splitlines() or [""])[0][:200]))
    try:
        return [d for d in yaml.safe_load_all(p.stdout) if d]
    except yaml.YAMLError as e:
        # The parser's message quotes the source line, which may hold a
        # rendered value. Keep the position only.
        mark = getattr(e, "problem_mark", None)
        where = "line %d" % (mark.line + 1) if mark is not None else "unknown position"
        raise AssertionError("helm template %s rendered YAML that does not parse (%s)"
                             % (release, where)) from None


def _site(renders, sets=()):
    """Merge a site's renders into {"Kind/name": doc}. Duplicates refuse."""
    out = {}
    for release, ns, values in renders:
        extra = sets if release.startswith("gya-frontend") else ()
        for d in _render_one(release, ns, values, extra):
            key = "%s/%s" % (d["kind"], d["metadata"]["name"])
            assert key not in out, "two renders of one site both emit %s" % key
            out[key] = d
    return out


def _flat(x, p=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _flat(v, "%s.%s" % (p, k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            key = v["name"] if isinstance(v, dict) and "name" in v else i
            yield from _flat(v, "%s[%s]" % (p, key))
    else:
        yield p, x


def load_spec(path=_SPEC):
    with io.open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


# --------------------------------------------------------------------------
# the check

def _normalized(rule, path, live_v, test_v):
    if "path_suffix" in rule and path.endswith(rule["path_suffix"]):
        return [live_v, test_v] in [list(p) for p in rule["pairs"]]
    if "path_contains" in rule and rule["path_contains"] in path:
        return True
    return False


def diff_sites(live, test, spec):
    """Return (differences, fired).

    differences: list of (object, path, side) where side is "both" for a field
    that differs or exists on one side only, or "live"/"test" for a whole
    object rendered on one side only (path None). Values are NOT returned.
    fired: {normalize rule id: count}.
    """
    rules = spec.get("normalize") or []
    fired = {r["id"]: 0 for r in rules}
    diffs = []
    for key in sorted(set(live) | set(test)):
        if key not in test:
            diffs.append((key, None, "live"))
            continue
        if key not in live:
            diffs.append((key, None, "test"))
            continue
        a, b = dict(_flat(live[key])), dict(_flat(test[key]))
        for path in sorted(set(a) | set(b)):
            if path in a and path in b and a[path] == b[path]:
                continue
            hit = None
            for r in rules:
                if path in a and path in b and _normalized(r, path, a[path], b[path]):
                    hit = r["id"]
                    break
            if hit:
                fired[hit] += 1
                continue
            diffs.append((key, path, "both"))
    return diffs, fired


def check_spec(spec):
    """Problems with the list itself, before it is applied."""
    problems = []
    for i, d in enumerate(spec.get("differences") or []):
        tag = "differences[%d] %s" % (i, d.get("object"))
        for f in ("object", "kind", "basis", "reason"):
            if not str(d.get(f) or "").strip():
                problems.append("%s: no %s" % (tag, f))
        if ("path" in d) == ("only_in" in d):
            problems.append("%s: needs exactly one of path / only_in" % tag)
        if "only_in" in d and d["only_in"] not in ("live", "test"):
            problems.append("%s: only_in must be live or test" % tag)
        if d.get("kind") not in KINDS:
            problems.append("%s: kind %r is not one of %s" % (tag, d.get("kind"), sorted(KINDS)))
        if d.get("kind") == "candidate" and (d.get("object"), d.get("path")) not in CANDIDATE_PATHS:
            problems.append("%s: kind candidate is allowed only on the api and ui "
                            "container images, not %s" % (tag, d.get("path")))
        if (d.get("object"), d.get("path")) in CANDIDATE_PATHS and d.get("kind") != "candidate":
            problems.append("%s: %s is the candidate image and may be declared only "
                            "as kind candidate, not %r" % (tag, d.get("path"), d.get("kind")))
        for n in spec.get("never_allowed") or []:
            if (d.get("object"), d.get("path")) == (n["object"], n["path"]):
                problems.append("%s: %s is never allowed to differ (%s)"
                                % (tag, n["path"], n["basis"]))
    # The candidate is a PAIR: the gate scored api and ui together, so live
    # takes both or neither. One entry without the other means a half-promoted
    # pair -- live running an api/ui combination no gate scored.
    cands = {(d.get("object"), d.get("path")) for d in spec.get("differences") or []
             if d.get("kind") == "candidate"}
    if cands and cands != CANDIDATE_PATHS:
        problems.append("candidate entries must name the api AND ui images together; "
                        "listed: %s" % sorted(o for o, _ in cands))
    for n in spec.get("never_allowed") or []:
        if not str(n.get("basis") or "").strip():
            problems.append("never_allowed %s %s: no basis" % (n.get("object"), n.get("path")))
    ids = [r.get("id") for r in spec.get("normalize") or []]
    if len(ids) != len(set(ids)):
        problems.append("normalize: duplicate ids %s" % ids)
    for r in spec.get("normalize") or []:
        for f in ("id", "basis", "reason"):
            if not str(r.get(f) or "").strip():
                problems.append("normalize %s: no %s" % (r.get("id"), f))
        if ("path_suffix" in r) == ("path_contains" in r):
            problems.append("normalize %s: needs exactly one of path_suffix / path_contains" % r.get("id"))
        if "path_suffix" in r and not r.get("pairs"):
            problems.append("normalize %s: path_suffix without pairs" % r.get("id"))
    for c in spec.get("cluster") or []:
        for f in ("id", "object", "side", "basis", "reason"):
            if not str(c.get(f) or "").strip():
                problems.append("cluster %s: no %s" % (c.get("id"), f))
        if not (c.get("key") or c.get("field")):
            problems.append("cluster %s: names neither key nor field" % c.get("id"))
        if c.get("side") not in ("live", "test", "both"):
            problems.append("cluster %s: side must be live, test or both" % c.get("id"))
    return problems


def check(live, test, spec):
    """Every problem, as text that never carries a value."""
    problems = check_spec(spec)
    diffs, fired = diff_sites(live, test, spec)
    entries = spec.get("differences") or []
    used = [0] * len(entries)
    for obj, path, side in diffs:
        match = [i for i, d in enumerate(entries)
                 if d.get("object") == obj and
                 ((path is None and d.get("only_in") == side) or
                  (path is not None and d.get("path") == path))]
        if not match:
            if path is None:
                problems.append("UNDECLARED: %s renders on %s only" % (obj, side))
            else:
                problems.append("UNDECLARED: %s %s differs" % (obj, path))
        for i in match:
            used[i] += 1
    for i, d in enumerate(entries):
        if not used[i]:
            problems.append("STALE: %s %s is listed but no longer differs; remove it"
                            % (d.get("object"), d.get("path") or "only_in " + str(d.get("only_in"))))
    for rid, n in sorted(fired.items()):
        if not n:
            problems.append("NORMALIZE NEVER FIRED: %s" % rid)
    return problems


# --------------------------------------------------------------------------
# cached committed renders (each mutation arm renders its own)

_CACHE = {}


def _committed():
    if not _CACHE:
        _CACHE["live"] = _site(LIVE)
        _CACHE["test"] = _site(TEST)
        _CACHE["spec"] = load_spec()
    return _CACHE["live"], _CACHE["test"], _CACHE["spec"]


# --------------------------------------------------------------------------
# tests: the committed state

def test_the_list_is_well_formed():
    _, _, spec = _committed()
    assert spec.get("version") == 1, spec.get("version")
    assert spec.get("differences"), "no differences section: the probe read nothing"
    assert spec.get("never_allowed"), "no never_allowed section"
    problems = check_spec(spec)
    assert not problems, problems


def test_committed_test_is_level_with_live_apart_from_the_list():
    live, test, spec = _committed()
    # A probe that read nothing passes on nothing: both sites render objects.
    assert len(live) >= 10 and len(test) >= 10, (len(live), len(test))
    problems = check(live, test, spec)
    assert not problems, "\n".join(problems)


def test_every_normalize_rule_fires_on_the_committed_render():
    live, test, spec = _committed()
    _, fired = diff_sites(live, test, spec)
    assert fired and all(fired.values()), fired


def test_the_debug_flag_renders_off_on_both_sites():
    """Decision 2, ruling 2026-12-22: off for gate runs. Asserted on the value
    as well as through the diff, because equal-and-ON would pass the diff."""
    live, test, _ = _committed()
    for name, site in (("live", live), ("test", test)):
        v = site["ConfigMap/gya-frontend-config"]["data"].get("GYA_DEBUG_STAGES")
        assert v == "0", (name, v)


def test_backend_releases_need_no_entry():
    live, test, spec = _committed()
    diffs, _ = diff_sites(live, test, spec)
    # The chart renders no Weaviate object; only the backend objects are checked.
    backend = [d for d in diffs if "gya-backend" in d[0]]
    assert not backend, backend
    assert not [e for e in spec["differences"] if "gya-backend" in e["object"]]


def test_app_env_is_read_only_where_the_list_says():
    """The list calls APP_ENV a trace label. That is a claim about code, so it
    is checked against the code: the set of non-test files in backend/ that
    read it."""
    found = set()
    for root, _, files in os.walk(os.path.join(_REPO, "backend")):
        for f in files:
            if not f.endswith(".py") or f.startswith("test_"):
                continue
            p = os.path.join(root, f)
            with io.open(p, encoding="utf-8", errors="replace") as fh:
                if re.search(r"""getenv\(\s*["']APP_ENV["']|environ[^\n]*["']APP_ENV["']""", fh.read()):
                    found.add(os.path.relpath(p, _REPO).replace(os.sep, "/"))
    assert found, "no reader found at all: the probe missed"
    assert found == APP_ENV_READERS, sorted(found)


# --------------------------------------------------------------------------
# tests: mutation arms -- each must make the check fail, for the right reason

def _test_with(sets):
    return _site(TEST, sets=sets)


def test_an_undeclared_difference_fails():
    live, _, spec = _committed()
    problems = check(live, _test_with(["api.replicaCount=3"]), spec)
    assert any(p.startswith("UNDECLARED: Deployment/gya-frontend-api .spec.replicas")
               for p in problems), problems


def test_turning_debug_on_for_test_fails():
    live, _, spec = _committed()
    problems = check(live, _test_with(["api.env.GYA_DEBUG_STAGES=1"]), spec)
    assert any("UNDECLARED" in p and "GYA_DEBUG_STAGES" in p for p in problems), problems


def test_declaring_the_debug_flag_is_refused():
    live, test, spec = _committed()
    bad = dict(spec)
    bad["differences"] = list(spec["differences"]) + [{
        "object": "ConfigMap/gya-frontend-config", "path": ".data.GYA_DEBUG_STAGES",
        "kind": "label", "basis": "mutation arm", "reason": "mutation arm"}]
    problems = check(live, test, bad)
    assert any("never allowed" in p and "GYA_DEBUG_STAGES" in p for p in problems), problems


def test_a_difference_that_closes_goes_stale():
    live, _, spec = _committed()
    problems = check(live, _test_with(["api.env.APP_ENV=production"]), spec)
    assert any(p.startswith("STALE: ConfigMap/gya-frontend-config .data.APP_ENV") for p in problems), problems
    assert any(p.startswith("STALE: ConfigMap/gya-frontend-config .data.LANGFUSE_TRACING_ENVIRONMENT")
               for p in problems), problems


def test_a_candidate_entry_off_the_built_images_is_refused():
    live, test, spec = _committed()
    bad = dict(spec)
    bad["differences"] = list(spec["differences"]) + [{
        "object": "Deployment/gya-frontend-minio",
        "path": ".spec.template.spec.containers[minio].image",
        "kind": "candidate", "basis": "mutation arm", "reason": "mutation arm"}]
    problems = check(live, test, bad)
    assert any("kind candidate is allowed only" in p for p in problems), problems


def test_relabelling_half_the_candidate_pair_is_refused():
    """The half-promoted case again, with the lone ui entry re-labelled
    `label`. The pair rule counts only `candidate` entries, so the image
    paths must refuse any other kind, or the relabel walks past it."""
    live, test, spec = _committed()
    bad = dict(spec)
    bad["differences"] = []
    for d in spec["differences"]:
        if d.get("object") == "Deployment/gya-frontend-api" and d.get("kind") == "candidate":
            continue
        if d.get("object") == "Deployment/gya-frontend-ui" and d.get("kind") == "candidate":
            d = dict(d, kind="label")
        bad["differences"].append(d)
    problems = check_spec(bad)
    assert any("may be declared only as kind candidate" in p for p in problems), problems


def test_a_promoted_candidate_goes_stale():
    """Promotion: live takes test's api digest. The candidate entry must then
    fail as stale, so the commit that promotes also removes it."""
    live, test, spec = _committed()
    img = test["Deployment/gya-frontend-api"]["spec"]["template"]["spec"]["containers"]
    digest = [c["image"] for c in img if c["name"] == "api"][0].split("@", 1)[1]
    promoted = {}
    for release, ns, values in LIVE:
        extra = ["api.image.digest=" + digest] if release == "gya-frontend" else []
        for d in _render_one(release, ns, values, extra):
            promoted["%s/%s" % (d["kind"], d["metadata"]["name"])] = d
    problems = check(promoted, test, spec)
    assert any(p.startswith("STALE: Deployment/gya-frontend-api .spec.template.spec.containers[api].image")
               for p in problems), problems


def test_a_half_promoted_candidate_pair_fails():
    """Live takes the candidate api digest but not the ui one. The api entry
    goes stale and is removed; the ui entry alone must then be refused, or a
    pairing no gate scored would pass."""
    live, test, spec = _committed()
    img = test["Deployment/gya-frontend-api"]["spec"]["template"]["spec"]["containers"]
    digest = [c["image"] for c in img if c["name"] == "api"][0].split("@", 1)[1]
    half = {}
    for release, ns, values in LIVE:
        extra = ["api.image.digest=" + digest] if release == "gya-frontend" else []
        for d in _render_one(release, ns, values, extra):
            half["%s/%s" % (d["kind"], d["metadata"]["name"])] = d
    bad = dict(spec)
    bad["differences"] = [d for d in spec["differences"]
                          if (d.get("object"), d.get("path")) !=
                          ("Deployment/gya-frontend-api", ".spec.template.spec.containers[api].image")]
    problems = check(half, test, bad)
    assert any("api AND ui images together" in p for p in problems), problems
    assert not [p for p in problems if p.startswith(("UNDECLARED", "STALE"))], problems


def test_an_object_on_one_side_only_is_seen():
    live, _, spec = _committed()
    problems = check(live, _test_with(["cloudflared.enabled=true"]), spec)
    # Either the tunnel now renders on test too (the only_in entry goes stale)
    # or the chart refuses to render it without its token reference; both are
    # seen. What must not happen is silence.
    # The committed chart renders the tunnel on test too, so the only_in entry
    # must go stale. (A chart that refused the render would raise in
    # _test_with and fail this test loudly, not pass it.)
    assert any(p.startswith("STALE: Deployment/gya-frontend-cloudflared") for p in problems), problems


def test_a_normalize_rule_that_never_fires_fails():
    live, test, spec = _committed()
    bad = dict(spec)
    bad["normalize"] = list(spec["normalize"]) + [{
        "id": "mutation-never-matches", "basis": "mutation arm", "reason": "mutation arm",
        "path_suffix": ".no-such-label", "pairs": [["a", "b"]]}]
    problems = check(live, test, bad)
    assert "NORMALIZE NEVER FIRED: mutation-never-matches" in problems, problems


def test_a_secret_difference_is_reported_without_its_value():
    live, _, spec = _committed()
    sentinel = "SENTINEL-not-a-credential-7f3a"
    problems = check(live, _test_with(["api.env.LANGFUSE_SECRET_KEY=" + sentinel]), spec)
    hit = [p for p in problems if "Secret/gya-frontend-secrets .data.LANGFUSE_SECRET_KEY" in p]
    assert hit, problems
    import base64
    b64 = base64.b64encode(sentinel.encode()).decode()
    text = "\n".join(problems)
    assert sentinel not in text and b64 not in text and b64[:12] not in text


def test_reversing_the_overlay_order_is_seen():
    """The runbook's order rule, checked: values-test.yaml first lets
    values-frontend.yaml win, so test renders live's images and the
    candidate entries go stale. A render with the wrong order must not pass."""
    live, _, spec = _committed()
    wrong = [("gya-frontend-test", "gya-test", ["values-test.yaml", "values-frontend.yaml"]),
             ("gya-backend-test", "gya-test", ["values-backend.yaml"])]
    problems = check(live, _site(wrong), spec)
    assert any(p.startswith("STALE: Deployment/gya-frontend-api .spec.template.spec.containers[api].image")
               for p in problems), problems
    assert any(p.startswith("STALE: Deployment/gya-frontend-ui .spec.template.spec.containers[ui].image")
               for p in problems), problems


def test_a_stored_secret_name_set_in_a_values_file_is_seen():
    """A values file that names a stored Secret is rendered as written: the
    stand-in must not paper over a name that differs between the sites. A key
    counts as read when forcing another name with --set-string changes test's
    render; for every key read, the same name from a values file must show as
    a difference. At least one key must be read, or this checks nothing."""
    import tempfile
    live, test, spec = _committed()
    read = []
    for key in [s.split("=", 1)[0] for s in STORED_SECRET_NAMES]:
        name = "other-name-from-a-values-file"
        forced = _test_with([key + "=" + name])
        is_read = forced != test
        with tempfile.TemporaryDirectory() as tmp:
            extra = os.path.join(tmp, "values-extra.yaml")
            node = name
            for k in reversed(key.split(".")):
                node = {k: node}
            with open(extra, "w", encoding="utf-8") as f:
                yaml.safe_dump(node, f)
            assert _stand_ins([extra]) == [s for s in STORED_SECRET_NAMES if not s.startswith(key + "=")]
            changed = [(r, ns, v + [extra] if r.startswith("gya-frontend") else v) for r, ns, v in TEST]
            from_file = _site(changed)
        assert from_file == forced, "%s: a values-file name renders unlike the same name on --set-string" % key
        if is_read:
            read.append(key)
            hit = [p for p in check(live, from_file, spec) if p.startswith("UNDECLARED:")]
            assert hit, "%s: a values-file name was not seen as a difference" % key
    assert read, "the chart reads none of %s; this test checks nothing" % STORED_SECRET_NAMES
    print("  stored-Secret keys the chart reads: %s" % read)


def test_unparseable_render_output_is_refused_without_its_text():
    """The parse guard reports a position only; the rendered line can hold a value."""
    sentinel = "SNTL91c2"
    bad = "a: b\nkey: [" + sentinel + "\n"
    # The probe must be able to see a leak: the parser's own message quotes the
    # line (cut short past about 75 characters, so the sentinel is short and early).
    try:
        list(yaml.safe_load_all(bad))
    except yaml.YAMLError as e:
        assert sentinel in str(e), "probe cannot see a leak: the parser's message lacks the sentinel"
    else:
        raise AssertionError("probe text parses; it tests nothing")

    class _P:
        returncode = 0
        stderr = ""
        stdout = bad

    real = subprocess.run
    subprocess.run = lambda *a, **k: _P()
    try:
        _render_one("gya-frontend", "gya-frontend", ["values-frontend.yaml"])
    except AssertionError as e:
        msg = str(e)
    else:
        msg = None
    finally:
        subprocess.run = real
    assert msg is not None, "an unparseable render was accepted"
    assert "does not parse (line" in msg and sentinel not in msg, msg


if __name__ == "__main__":
    if yaml is None:
        print("PRECONDITION: PyYAML is not importable; nothing was checked")
        sys.exit(2)
    p = subprocess.run(["helm", "version", "--short"], capture_output=True, text=True)
    if p.returncode != 0:
        print("PRECONDITION: helm is not on PATH; nothing was checked")
        sys.exit(2)
    EXPECTED_TEST_COUNT = 20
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
