"""Born-tests for the `goat-yard-archive` chart.

    python charts/test_image_helper.py

The name is historical: this file began as tests for the
`goat-yard-archive.image` helper and is now the chart's one suite, because
RELEASE_PROCESS.md runs one chart command and a second file would be a gate
somebody has to remember. It also holds the minio memory/strategy/hook pins,
the release-branch object-set pin, and D-007's config-rollout checks.

The helper lets a deployment be pinned to an exact artefact: it emits
`repository@<digest>` when `image.digest` is set and `repository:<tag>`
otherwise. These tests exist because the no-digest path is the one every
existing deploy already rides -- adding a branch to it has to be proved inert
before the new branch is worth anything.

This suite shells out to `helm template`. If helm is not on PATH, or the chart's
dependencies have not been fetched, it exits UNRUN (status 2) rather than
reporting a pass: a check that cannot run has not passed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import traceback

try:
    import yaml
except ImportError:  # named as a precondition in __main__, never skipped
    yaml = None

_HERE = os.path.dirname(os.path.abspath(__file__))
_CHART = os.path.join(_HERE, "goat-yard-archive")

API_REPO = "ghcr.io/edgy-solutions/goat-yard-archive/backend"
UI_REPO = "ghcr.io/edgy-solutions/goat-yard-archive/frontend"
DIGEST = "sha256:ac37c84fed147f96fb14c276a8fb51869d6b6d765257959e578bc6366d0c7d8e"
# What LIVE (values-frontend.yaml) is pinned to: release 0.3.3, smoked
# 2026-10-18. These were named PINNED_TEST_* while gya-test and live carried
# the same pair; they are live's pins, and are named for it now.
LIVE_API_DIGEST = "sha256:2fce1e3467d5f53e4f0700cdd51530db86cc85c8ef7231f091c6e69509b11433"
# Live's ui, recorded as-running from gya-test on 2026-10-25 rather than as a
# smoked release artefact; the pin says so. The check is still that it has not
# drifted back to a tag.
LIVE_UI_DIGEST = "sha256:f386254ee465b77ceee57b3f11ad8f1742e8f6d671e1fa71452aa819c1996da4"
# What values-test.yaml pins: the CANDIDATE under gate, here the 0.3.4 build of
# release-0.3.4 @ 155a381. A gate runs a candidate on test while live runs the
# release it would replace, so these differ from LIVE_* by design; that the two
# differ ONLY as a declared api+ui pair is test_gyatest_parity.py's check. A pin
# commit moves these together with values-test.yaml and evals/accept_0_3_3.py's
# TEST_*_DIGEST (evals/test_accept_0_3_3.py checks that half).
CANDIDATE_API_DIGEST = "sha256:8e0a8132910e84fb7386208f5099c656444944ba021e0520da36b2b59bae6148"
CANDIDATE_UI_DIGEST = "sha256:ab6f1292ba6c8ddd49b3810d4c4a34eb71d8816cc20a7330a4f7e233d77144bc"

VALUES_FILES = ["values.yaml", "values-test.yaml",
                "values-frontend.yaml", "values-backend.yaml"]

# The no-digest precondition, stated rather than borrowed. _render() renders a
# real environment file, and values-test.yaml now legitimately pins a digest
# (release 0.3.3). A test of the no-digest BRANCH must establish that branch
# itself: a check whose precondition comes from a deployable config file is not
# testing the helper, it is testing the config -- and it silently stopped
# testing anything the day that config changed.
NO_DIGEST = ["api.image.digest=", "ui.image.digest="]

# The stored-Secret precondition, stated. Since the credentials change
# (docs/notes/CHART_PLACEHOLDER_CREDENTIALS.md) the chart refuses to render unless
# the install names the stored Secrets: minio.existingSecret and
# postgres.auth.existingSecret are empty in every committed values file and are
# given at install time. _render() gives them here, as an install would, so these
# checks keep testing the image helper and the checksums. The names are test-only
# and match no live Secret. The refusal itself is checked in
# test_chart_credentials.py, not here.
STORED_SECRET_NAMES = ["minio.existingSecret=test-only-minio-root",
                       "postgres.auth.existingSecret=test-only-postgres"]


def _render(values="values-test.yaml", sets=(), expect_ok=True, extra_values=None,
            show_only=None):
    """Run `helm template` and return (rc, stdout, stderr).

    extra_values, if given, is an absolute path added as a second -f after the
    base file, so it overrides it. show_only, if given, is a template path
    (e.g. templates/litellm-configmap.yaml) rendered alone."""
    cmd = ["helm", "template", "rel", _CHART, "-f", os.path.join(_CHART, values)]
    if extra_values:
        cmd += ["-f", extra_values]
    if show_only:
        cmd += ["--show-only", show_only]
    for s in list(STORED_SECRET_NAMES) + list(sets):
        cmd += ["--set", s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if expect_ok and p.returncode != 0:
        raise AssertionError("helm template failed unexpectedly:\n%s" % p.stderr)
    return p.returncode, p.stdout, p.stderr


def _image_lines(out):
    return [l.strip() for l in out.splitlines() if l.strip().startswith("image:")]


def test_no_digest_renders_repository_colon_tag():
    _, out, _ = _render(sets=NO_DIGEST)
    assert ('image: "%s:latest"' % API_REPO) in out, _image_lines(out)


def test_ui_also_routes_through_the_helper():
    """Not just the backend: the frontend image is pinnable too."""
    _, out, _ = _render(sets=NO_DIGEST)
    assert any(l.startswith('image: "%s:' % UI_REPO) for l in _image_lines(out)), \
        _image_lines(out)


def test_digest_renders_repository_at_digest():
    _, out, _ = _render(sets=["api.image.digest=" + DIGEST])
    assert ('image: "%s@%s"' % (API_REPO, DIGEST)) in out, _image_lines(out)


def test_digest_does_not_leak_into_the_other_image():
    """Pinning the api must not pin the ui to the api's digest."""
    _, out, _ = _render(sets=["api.image.digest=" + DIGEST])
    ui_lines = [l for l in out.splitlines() if UI_REPO in l]
    assert ui_lines, "no ui image line rendered -- this check would pass on nothing"
    for line in ui_lines:
        assert DIGEST not in line, "ui image picked up the api digest: %s" % line


def test_digest_wins_over_tag():
    """A leftover tag must not be able to defeat an explicit pin."""
    _, out, _ = _render(sets=["api.image.digest=" + DIGEST,
                              "api.image.tag=NOT-THE-PINNED-ONE"])
    assert ('image: "%s@%s"' % (API_REPO, DIGEST)) in out
    assert "NOT-THE-PINNED-ONE" not in out


def test_malformed_digest_fails_loud():
    rc, _, err = _render(sets=["api.image.digest=ac37c84f"], expect_ok=False)
    assert rc != 0, "a digest with no sha256: prefix rendered anyway"
    assert "must be a full digest" in err, err


def test_missing_tag_and_digest_fails_loud():
    rc, _, err = _render(sets=NO_DIGEST + ["api.image.tag="], expect_ok=False)
    assert rc != 0, "an image with neither tag nor digest rendered anyway"
    assert "image.tag is required" in err, err


def test_missing_repository_fails_loud():
    rc, _, err = _render(sets=["api.image.repository="], expect_ok=False)
    assert rc != 0, "an image with no repository rendered anyway"
    assert "image.repository is required" in err, err


def test_every_committed_values_file_still_renders():
    """The inert half: all four shipped values files must render cleanly with
    no digest set, since that is what every current deploy does -- once the
    install names the stored Secrets (STORED_SECRET_NAMES)."""
    for v in VALUES_FILES:
        rc, out, err = _render(values=v, expect_ok=False)
        assert rc == 0, "%s no longer renders: %s" % (v, err)
        assert _image_lines(out), "%s rendered no image lines at all" % v


def test_no_rendered_image_reference_is_malformed():
    """Across every values file: each image line is repo:tag or repo@sha256:,
    never both separators and never a dangling one."""
    for v in VALUES_FILES:
        _, out, _ = _render(values=v)
        for line in _image_lines(out):
            ref = line.split("image:", 1)[1].strip().strip('"')
            assert not ref.endswith(":") and not ref.endswith("@"), (v, line)
            if "@" in ref:
                assert ref.split("@", 1)[1].startswith("sha256:"), (v, line)


def test_values_test_is_still_pinned_by_digest():
    """The gya-test pin is itself a check. values-test.yaml must render the
    candidate artefact as repository@digest; if someone drops the digest the
    file goes back to floating on `:latest`, which is no longer a deploy target
    (ruling, Chris 2026-10-18), and that must fail here rather than at deploy."""
    _, out, _ = _render(values="values-test.yaml")
    pinned = [l for l in _image_lines(out) if l.startswith('image: "%s@' % API_REPO)]
    assert pinned, _image_lines(out)
    assert CANDIDATE_API_DIGEST in pinned[0], pinned


def test_values_test_ui_is_still_pinned_by_digest():
    """Same check for the ui image, which was the half left floating. The
    digest here is as-running, not a smoked artefact -- but a recorded
    as-running digest still beats a tag that moves under the release, which
    is the whole reason `:latest` is no longer a deploy target."""
    _, out, _ = _render(values="values-test.yaml")
    pinned = [l for l in _image_lines(out) if l.startswith('image: "%s@' % UI_REPO)]
    assert pinned, _image_lines(out)
    assert CANDIDATE_UI_DIGEST in pinned[0], pinned


def _flag_lines(out):
    """Every rendered GILL_STRUCTURED_ANSWER line, whichever ConfigMap it is in.

    Deliberately not scoped to one ConfigMap: if a second object ever starts
    rendering this key, the callers below fail loudly instead of asserting
    about the first one they happen to find."""
    return [l.strip() for l in out.splitlines()
            if l.strip().startswith("GILL_STRUCTURED_ANSWER:")]


def test_values_frontend_is_still_pinned_by_digest():
    """Production carries a pin too, and until now nothing checked it.

    values-test.yaml had pin assertions from the day it was pinned; prod did
    not, so the prod pin added for 0.3.3 (ruling, Chris 2026-11-01) could have
    been dropped back to a floating tag with a green suite. A guard on one
    environment and not the other is the asymmetry, not the coverage."""
    _, out, _ = _render(values="values-frontend.yaml")
    pinned = [l for l in _image_lines(out) if l.startswith('image: "%s@' % API_REPO)]
    assert pinned, _image_lines(out)
    assert LIVE_API_DIGEST in pinned[0], pinned


def test_values_frontend_ui_is_still_pinned_by_digest():
    """Same guard for the prod ui image. This digest's build provenance is
    unverified (it is recorded as-running from gya-test), which is a reason to
    label it honestly in the values file -- not a reason to leave it floating
    on a tag that can be re-pointed under the release."""
    _, out, _ = _render(values="values-frontend.yaml")
    pinned = [l for l in _image_lines(out) if l.startswith('image: "%s@' % UI_REPO)]
    assert pinned, _image_lines(out)
    assert LIVE_UI_DIGEST in pinned[0], pinned


def test_prod_ships_the_pairing_the_gate_actually_scored():
    """The claim this test has guarded since ruling 2026-11-01 item 2 -- live
    never runs an api/ui pairing no gate scored -- now lives in
    test_gyatest_parity.py, which states it the way a gate actually runs:

      - test runs the CANDIDATE pair and live the release it would replace, so
        their api and ui images may differ, but only as the two `candidate`
        entries of test-differences.yaml, and only together (a half-promoted
        pair is refused: test_a_half_promoted_candidate_pair_fails);
      - when live takes the candidate, both entries go stale and the promoting
        commit must remove them (test_a_promoted_candidate_goes_stale);
      - every other image, and every other field, renders the same on both
        sites unless a listed difference says why.

    The old body asserted prod == test images outright. That cannot hold while
    a candidate is pinned on test, so it had failed on every release branch
    since the 0.3.4 pin. This runs the parity suite whole, so RELEASE_PROCESS
    step 3 stays one command."""
    here = os.path.dirname(os.path.abspath(__file__))
    p = subprocess.run([sys.executable, "-B", os.path.join(here, "test_gyatest_parity.py")],
                       capture_output=True, text=True)
    tail = p.stdout.strip().splitlines()[-1:] or [""]
    assert p.returncode == 0, "parity suite rc=%s, last line %r\n%s" % (
        p.returncode, tail[0], "\n".join(l for l in p.stdout.splitlines() if "FAIL" in l)[:2000])
    assert tail[0].endswith("passed") and tail[0].split("/")[0] == tail[0].split("/")[1].split()[0], tail


def test_values_frontend_ships_the_flag_on():
    """The flip itself, asserted on the RENDER rather than on the values file.

    A file-scoped read cannot see the merge: values.yaml defaults this key to
    "0" and values-frontend.yaml overlays it, so grepping either file alone
    answers a different question than "what does prod deploy". Only the render
    knows. (Written after predicting this key would be ABSENT from the
    before-render and finding it already there at "0" -- the miss that
    motivates asserting here.)"""
    _, out, _ = _render(values="values-frontend.yaml")
    flags = _flag_lines(out)
    assert flags == ['GILL_STRUCTURED_ANSWER: "1"'], flags


def test_values_yaml_default_stays_off():
    """The chart DEFAULT stays "0": a fresh install without the prod overlay
    must not silently inherit the flip. Prod is on because values-frontend.yaml
    says so, not because the default moved under everyone."""
    _, out, _ = _render(values="values.yaml")
    flags = _flag_lines(out)
    assert flags == ['GILL_STRUCTURED_ANSWER: "0"'], flags



# ---- the minio deploy shape (ruling 13 item 5) --------------------------
#
# 529484f and a674cd2 carried three fixes into prod's values-frontend.yaml for
# 0.3.2, and release-0.3.3 was branched without them. The 2026-11-15 drift gate
# caught ONE of the three -- requests.memory 4Gi live against 16Gi rendered --
# and the object count caught a second as 19 rendered against 18. It could not
# see the third at all: `strategy` is not among drift_hash.py's compared keys,
# so a RollingUpdate regression on a one-replica ReadWriteOnce volume would have
# reached the upgrade and hung it with no gate line anywhere. These checks sit
# at the earliest point their inputs exist, which is the render, not the cluster.

MINIO_MEMORY = "4Gi"          # subchart default is 16Gi; worker5 cannot fit it
MINIO_STRATEGY = "Recreate"   # one replica on a RWO local-path volume


def _docs(out):
    return [d for d in yaml.safe_load_all(out) if isinstance(d, dict)]


def _kinds(docs):
    return sorted("%s/%s" % (d.get("kind"), d.get("metadata", {}).get("name"))
                  for d in docs)


def _minio_deployment(docs):
    """The minio Deployment, or an AssertionError naming its absence.

    A guard whose subject did not render would pass on nothing, so the absence
    is a failure of the guard rather than a vacuous success.
    """
    found = [d for d in docs
             if d.get("kind") == "Deployment"
             and d.get("metadata", {}).get("name", "").endswith("-minio")]
    assert len(found) == 1, (
        "expected exactly one minio Deployment in the render, found %d -- these "
        "guards assert a property OF that object and cannot pass without it"
        % len(found))
    return found[0]


def _minio_container(dep):
    cs = dep["spec"]["template"]["spec"]["containers"]
    found = [c for c in cs if c.get("name", "").endswith("minio")]
    assert len(found) == 1, [c.get("name") for c in cs]
    return found[0]


def test_values_frontend_minio_requests_4gi():
    _, out, _ = _render(values="values-frontend.yaml")
    c = _minio_container(_minio_deployment(_docs(out)))
    got = c.get("resources", {}).get("requests", {}).get("memory")
    assert got == MINIO_MEMORY, (
        "minio requests.memory rendered %r, expected %r. The subchart default is "
        "16Gi and k3s-worker5 has 20968Mi allocatable against 10016Mi of "
        "requests, so 16Gi leaves the pod Pending on Insufficient memory -- the "
        "pod is pinned to that node by the local-path PV, not by the dmz label."
        % (got, MINIO_MEMORY))


def test_values_frontend_minio_strategy_is_recreate():
    _, out, _ = _render(values="values-frontend.yaml")
    got = _minio_deployment(_docs(out))["spec"].get("strategy", {}).get("type")
    assert got == MINIO_STRATEGY, (
        "minio strategy.type rendered %r, expected %r. RollingUpdate with "
        "maxUnavailable 0 asks a second pod to go Ready before the first is "
        "removed, which one replica on a 50Gi ReadWriteOnce local-path volume "
        "cannot do. THE DRIFT GATE CANNOT SEE THIS KEY: `strategy` is not in "
        "drift_hash.py's compared set, so this check is the only thing between a "
        "branch that lacks the override and an upgrade that hangs."
        % (got, MINIO_STRATEGY))


def test_values_frontend_renders_no_minio_hook_job():
    _, out, _ = _render(values="values-frontend.yaml")
    jobs = [d for d in _docs(out) if d.get("kind") == "Job"]
    assert jobs == [], (
        "the minio post-install/post-upgrade hook job rendered: %s. It needs "
        "minio.buckets AND minio.users overridden with EMPTY LISTS -- the parent "
        "values.yaml sets buckets and the subchart's own values.yaml ships a "
        "truthy users default, so omitting either leaves the job in the render. "
        "That job is mc-image ImagePullBackOff on prod and it failed the 0.3.2 "
        "upgrade at revision 31."
        % [d.get("metadata", {}).get("name") for d in jobs])


def test_each_minio_guard_can_fail():
    """The mutation control: put the three subchart defaults back and require
    each assertion above to fire. A guard proved only by a green suite is not
    proved -- the suite would be just as green with all three deleted."""
    _, out, _ = _render(values="values-frontend.yaml", sets=(
        "minio.resources.requests.memory=16Gi",
        "minio.deploymentUpdate.type=RollingUpdate",
        "minio.users[0].accessKey=console",
        "minio.users[0].secretKey=test-only-not-a-credential",
        "minio.users[0].policy=consoleAdmin",
    ))
    docs = _docs(out)
    dep = _minio_deployment(docs)
    got_mem = _minio_container(dep).get("resources", {}).get("requests", {}).get("memory")
    assert got_mem == "16Gi", (
        "control did not restore the 16Gi default (got %r), so the memory guard "
        "is not shown to read the place that moves" % (got_mem,))
    got_strat = dep["spec"].get("strategy", {}).get("type")
    assert got_strat == "RollingUpdate", (
        "control did not restore RollingUpdate (got %r), so the strategy guard "
        "is not shown to read the place that moves" % (got_strat,))
    jobs = [d for d in docs if d.get("kind") == "Job"]
    assert len(jobs) == 1, (
        "control did not produce the hook job (%d found), so the no-Job guard is "
        "not shown to be able to fail" % len(jobs))


def test_values_frontend_renders_the_expected_object_set():
    """A release-branch pin on WHICH objects render, not on how many.

    The 2026-11-15 gate read 19 rendered objects against 0.3.2's 18, and the one
    extra was the hook job. A bare count would have said a number moved; this
    says which object arrived. It is a deliberate pin: a legitimate new object
    updates this list in the same commit that adds it.
    """
    _, out, _ = _render(values="values-frontend.yaml")
    expected = sorted([
        "ConfigMap/gya-frontend-config",
        "ConfigMap/gya-frontend-minio",
        "ConfigMap/litellm-config",
        "Deployment/gya-frontend-api",
        "Deployment/gya-frontend-cloudflared",
        "Deployment/gya-frontend-minio",
        "Deployment/gya-frontend-ui",
        "Deployment/litellm",
        "Ingress/gya-frontend",
        "PersistentVolumeClaim/gya-frontend-minio",
        # No Secret/gya-frontend-minio: _render() sets minio.existingSecret (STORED_SECRET_NAMES), and
        # the MinIO subchart then reads the stored Secret instead of rendering its own placeholder one.
        "PodDisruptionBudget/gya-frontend-api",
        "PodDisruptionBudget/gya-frontend-cloudflared",
        "PodDisruptionBudget/gya-frontend-ui",
        "PodDisruptionBudget/litellm",
        "Secret/gya-frontend-secrets",
        "Service/gya-frontend-api",
        "Service/gya-frontend-minio",
        "Service/gya-frontend-minio-console",
        "Service/gya-frontend-ui",
        "Service/litellm-service",
        "ServiceAccount/minio-sa",
    ])
    got = _kinds(_docs(out))
    assert got == expected, (
        "rendered object set moved.\n  only rendered: %s\n  only expected: %s"
        % (sorted(set(got) - set(expected)), sorted(set(expected) - set(got))))


# --- LiteLLM image pin and master-key permit (ruling 20261220a) ---------------
#
# 18-20 Dec 2026: on restart the floating `main-latest` tag pulled a LiteLLM
# build that refuses to start without a master key, and search was down. Live
# and gya-test were fixed by hand to the digest below plus the permit variable.
# A `helm upgrade` from a chart without both would bring the crash loop back,
# so both are checked in every values file that renders LiteLLM.

LITELLM_REPO = "ghcr.io/berriai/litellm"
LITELLM_DIGEST = "sha256:1a9625b107f09f80f312ffaa3c7f7f3c0b2bf59a49ed0d5b8c3e90edcc30bb90"
LITELLM_PERMIT = "LITELLM_DANGEROUSLY_PERMIT_WEAK_OR_UNSET_MASTER_KEY"
# The population, stated: which shipped values files render LiteLLM.
# values-backend.yaml sets litellm.enabled: false.
LITELLM_VALUES = ["values.yaml", "values-test.yaml", "values-frontend.yaml"]
LITELLM_ABSENT = ["values-backend.yaml"]


def _litellm_container(docs):
    dep = _by_name(docs, "Deployment/litellm")
    cs = [c for c in dep["spec"]["template"]["spec"]["containers"]
          if c.get("name") == "litellm"]
    assert len(cs) == 1, "expected one litellm container, found %d" % len(cs)
    return cs[0]


def test_litellm_is_pinned_by_digest_wherever_it_renders():
    """Live (values-frontend), test (values-frontend + values-test), and the
    base file all render LiteLLM as repository@digest, never on a tag. The
    backend file must not render it at all: if it ever did, this check would
    not cover it, so it fails instead."""
    scored = 0
    for v in LITELLM_VALUES:
        _, out, _ = _render(values=v)
        img = _litellm_container(_docs(out))["image"]
        assert img == "%s@%s" % (LITELLM_REPO, LITELLM_DIGEST), (v, img)
        scored += 1
    for v in LITELLM_ABSENT:
        _, out, _ = _render(values=v)
        assert "Deployment/litellm" not in _kinds(_docs(out)), (
            "%s now renders LiteLLM; add it to LITELLM_VALUES" % v)
    assert scored == len(LITELLM_VALUES) == 3, scored


def test_litellm_permit_variable_is_set_and_can_be_removed():
    """The permit variable renders as "true" wherever LiteLLM renders, and
    switching the value off removes it. The off branch is rendered here so that
    this check can see a template that ignores the value."""
    for v in LITELLM_VALUES:
        _, out, _ = _render(values=v)
        env = {e["name"]: e.get("value")
               for e in _litellm_container(_docs(out)).get("env", [])}
        assert env.get(LITELLM_PERMIT) == "true", (v, env.get(LITELLM_PERMIT))
    _, out, _ = _render(values="values-frontend.yaml",
                        sets=["litellm.permitWeakOrUnsetMasterKey=false"])
    names = [e["name"] for e in _litellm_container(_docs(out)).get("env", [])]
    assert LITELLM_PERMIT not in names, names
    assert "LANGFUSE_HOST" in names, (
        "the off render lost the rest of the env block too: %s" % names)


def test_litellm_probes_use_the_process_checks_never_plain_health():
    """Startup and liveness on /health/liveliness, readiness on
    /health/readiness, all on port 4000. Plain /health is refused by name:
    on LiteLLM it calls every configured model, so a probe on it would call the
    Ollama servers every few seconds."""
    want = {"startupProbe": "/health/liveliness",
            "livenessProbe": "/health/liveliness",
            "readinessProbe": "/health/readiness"}
    for v in LITELLM_VALUES:
        _, out, _ = _render(values=v)
        c = _litellm_container(_docs(out))
        for probe, path in want.items():
            got = (c.get(probe) or {}).get("httpGet") or {}
            assert got.get("path") == path, (v, probe, got)
            assert got.get("path") != "/health", (v, probe, got)
            assert got.get("port") == 4000, (v, probe, got)


def test_litellm_runs_two_copies_on_different_nodes():
    """values-frontend (live) and values-test render two copies, REQUIRED
    anti-affinity on both the node hostname and the power-group label
    (ruling 20261220h), each with a selector that matches the pod's own label,
    a one-at-a-time rollout (no surge: two power groups leave no room for a
    third pod), and a PodDisruptionBudget of one over the same label. A selector
    that matched nothing would let both copies share a node, so the match is
    checked against the pod template, not against a constant."""
    for v in ("values-frontend.yaml", "values-test.yaml"):
        _, out, _ = _render(values=v)
        docs = _docs(out)
        dep = _by_name(docs, "Deployment/litellm")
        assert dep["spec"]["replicas"] == 2, (v, dep["spec"]["replicas"])
        pod_labels = dep["spec"]["template"]["metadata"]["labels"]
        terms = (dep["spec"]["template"]["spec"].get("affinity", {})
                 .get("podAntiAffinity", {})
                 .get("requiredDuringSchedulingIgnoredDuringExecution", []))
        assert len(terms) == 2, (v, terms)
        assert sorted(t["topologyKey"] for t in terms) == [
            "kubernetes.io/hostname", "power-group"], (v, terms)
        for t in terms:
            sel = t["labelSelector"]["matchLabels"]
            assert sel and all(pod_labels.get(k) == val for k, val in sel.items()), (
                v, sel, pod_labels)
        ru = (dep["spec"].get("strategy") or {}).get("rollingUpdate") or {}
        assert dep["spec"]["strategy"]["type"] == "RollingUpdate", (v, dep["spec"])
        assert ru.get("maxSurge") == 0 and ru.get("maxUnavailable") == 1, (v, ru)
        pdb = _by_name(docs, "PodDisruptionBudget/litellm")
        assert pdb["spec"]["minAvailable"] == 1, (v, pdb["spec"])
        psel = pdb["spec"]["selector"]["matchLabels"]
        assert psel and all(pod_labels.get(k) == val for k, val in psel.items()), (
            v, psel, pod_labels)
        tol = {t["key"]: t.get("tolerationSeconds")
               for t in dep["spec"]["template"]["spec"].get("tolerations", [])}
        assert tol.get("node.kubernetes.io/unreachable") == 30, (v, tol)
        assert tol.get("node.kubernetes.io/not-ready") == 30, (v, tol)


def test_litellm_single_copy_renders_no_budget_and_no_anti_affinity():
    """With one copy a PodDisruptionBudget of one would block every node drain,
    and the anti-affinity has nothing to separate. The one-copy branch is
    rendered here so a template that always emits them fails."""
    _, out, _ = _render(values="values-frontend.yaml", sets=["litellm.replicas=1"])
    docs = _docs(out)
    dep = _by_name(docs, "Deployment/litellm")
    assert dep["spec"]["replicas"] == 1, dep["spec"]["replicas"]
    assert "affinity" not in dep["spec"]["template"]["spec"], (
        dep["spec"]["template"]["spec"].get("affinity"))
    assert "strategy" not in dep["spec"], dep["spec"].get("strategy")
    assert "PodDisruptionBudget/litellm" not in _kinds(docs), _kinds(docs)


# --- D-007: a config-only upgrade must restart the pods that read the config --
#
# `envFrom` is resolved once, at container start. Before this fix the api and
# ui pod templates carried no checksum, so an upgrade changing only a ConfigMap
# value updated the object and left the pod template byte-identical: no new
# ReplicaSet, no rollout, a `deployed` revision, and a container still holding
# the old value. These checks are written so that each can see that state come
# back -- and the control, an unrelated change, is shown NOT to move the
# hashes, because a hash that moves for everything says nothing about what
# changed.
#
# Names below are the ones values-frontend.yaml renders; the object-set pin
# above holds the same spellings.

SHARED_CONFIG = "ConfigMap/gya-frontend-config"
SHARED_SECRET = "Secret/gya-frontend-secrets"
SHARED_CONSUMERS = ["Deployment/gya-frontend-api", "Deployment/gya-frontend-ui"]
CHECKSUM_KEYS = ("checksum/config", "checksum/secret")


def _by_name(docs, name):
    """The one object named `Kind/name`, or an AssertionError naming its absence."""
    kind, _, nm = name.partition("/")
    found = [d for d in docs
             if d.get("kind") == kind and d.get("metadata", {}).get("name") == nm]
    assert len(found) == 1, (
        "expected exactly one %s in the render, found %d -- a check about its "
        "annotations cannot pass without it" % (name, len(found)))
    return found[0]


def _pod_annotations(dep):
    return dep["spec"]["template"]["metadata"].get("annotations", {}) or {}


def _shared_names(docs):
    """The shared ConfigMap and Secret names, read out of this render.

    Derived rather than hardcoded because the fullname differs per overlay:
    `gya-frontend-*` over the prod values file, `rel-goat-yard-archive-*` over
    values.yaml. The chart renders exactly one Secret ending in `-secrets`
    (secret.yaml is unconditional, and minio's is `<fullname>-minio`), so the
    prefix comes from that object. `litellm-config` also ends in `-config` and
    is not its sibling, which is why the suffix alone is not the rule.
    """
    secs = [d["metadata"]["name"] for d in docs
            if d.get("kind") == "Secret"
            and d.get("metadata", {}).get("name", "").endswith("-secrets")]
    assert len(secs) == 1, (
        "expected exactly one shared Secret in the render, found %s -- the "
        "population of every check below is derived from it" % secs)
    full = secs[0][: -len("-secrets")]
    cfg = full + "-config"
    # Both names are checked against the render. Matching a consumer on EITHER
    # ref means a wrong ConfigMap name would otherwise be carried by the Secret
    # ref and never noticed -- and a deployment reading the config and not the
    # Secret, which is a plausible next change, would drop out of every
    # population below without a word.
    rendered = set(_kinds(docs))
    for name in ("ConfigMap/" + cfg, "Secret/" + secs[0]):
        assert name in rendered, (
            "derived %s is not in the render -- the population of every check "
            "below comes from these two names" % name)
    return cfg, secs[0]


def _shared_env_consumers(docs):
    """Every Deployment whose containers read the shared ConfigMap or Secret.

    Read out of the render rather than listed, so a deployment that picks up
    `envFrom` later falls into the population of the check that already exists.
    minio and litellm read their own objects and are not members.
    """
    wanted = set(_shared_names(docs))
    out = []
    for d in docs:
        if d.get("kind") != "Deployment":
            continue
        hit = False
        for c in d["spec"]["template"]["spec"].get("containers", []):
            for ref in (c.get("envFrom") or []):
                for body in ref.values():
                    if (body or {}).get("name") in wanted:
                        hit = True
        if hit:
            out.append(d)
    return out


def _is_digest(v):
    return (isinstance(v, str) and len(v) == 64
            and all(ch in "0123456789abcdef" for ch in v))


def test_the_shared_config_is_read_by_exactly_the_two_known_deployments():
    """The population, established before anything is claimed about it.

    If a third deployment starts reading the shared ConfigMap this fails, rather
    than leaving it quietly uncovered: the check below asserts a property of
    every member, and would otherwise be satisfied by whichever set rendered.
    """
    _, out, _ = _render(values="values-frontend.yaml")
    docs = _docs(out)
    _by_name(docs, SHARED_CONFIG)
    _by_name(docs, SHARED_SECRET)
    got = sorted(_kinds(_shared_env_consumers(docs)))
    assert got == SHARED_CONSUMERS, (
        "the set of deployments reading the shared ConfigMap/Secret moved: %s" % got)


def test_every_shared_config_consumer_carries_both_checksums():
    """The fix, over the derived population rather than over a named pair."""
    _, out, _ = _render(values="values-frontend.yaml")
    deps = _shared_env_consumers(_docs(out))
    assert deps, "no consumer rendered -- this check would pass on nothing"
    for d in deps:
        name = d["metadata"]["name"]
        ann = _pod_annotations(d)
        for key in CHECKSUM_KEYS:
            assert key in ann, "%s pod template has no %s" % (name, key)
            assert _is_digest(ann[key]), (
                "%s %s is not a sha256 digest: %r" % (name, key, ann[key]))


def test_the_checksums_are_on_the_pod_template_not_the_deployment():
    """Where the annotation sits IS the mechanism.

    On the Deployment's own metadata it would change the Deployment object and
    leave the pod template identical -- the same deployed-and-wrong state the
    defect describes, now with an annotation present as evidence that it had
    been fixed.
    """
    _, out, _ = _render(values="values-frontend.yaml")
    docs = _docs(out)
    for name in SHARED_CONSUMERS:
        dep = _by_name(docs, name)
        top = dep.get("metadata", {}).get("annotations", {}) or {}
        for key in CHECKSUM_KEYS:
            assert key not in top, (
                "%s carries %s on the Deployment metadata, where it rolls "
                "nothing" % (name, key))
            assert key in _pod_annotations(dep), "%s lost %s" % (name, key)


def test_a_config_only_change_moves_the_pod_template():
    """The witness for the defect: before the fix, two renders differing by one
    ConfigMap value had byte-identical pod templates."""
    _, a, _ = _render(values="values-frontend.yaml")
    _, b, _ = _render(values="values-frontend.yaml",
                      sets=["api.env.WEAVIATE_URL=http://moved.invalid"])
    da, db = _docs(a), _docs(b)
    assert _by_name(da, SHARED_CONFIG)["data"] != _by_name(db, SHARED_CONFIG)["data"], (
        "the ConfigMap did not change, so this is not a config-only-change test")
    for name in SHARED_CONSUMERS:
        pa, pb = _by_name(da, name), _by_name(db, name)
        assert pa["spec"]["template"] != pb["spec"]["template"], (
            "%s pod template is unchanged by a ConfigMap change -- no rollout, "
            "and the container keeps the old value" % name)
        assert (_pod_annotations(pa)["checksum/config"]
                != _pod_annotations(pb)["checksum/config"]), (
            "%s checksum/config did not move with the ConfigMap" % name)


def test_a_config_only_change_leaves_the_secret_checksum_alone():
    """Two hashes, each naming what it is computed from. One combined hash would
    roll the pod just as well and could not say which object moved."""
    _, a, _ = _render(values="values-frontend.yaml")
    _, b, _ = _render(values="values-frontend.yaml",
                      sets=["api.env.WEAVIATE_URL=http://moved.invalid"])
    da, db = _docs(a), _docs(b)
    for name in SHARED_CONSUMERS:
        assert (_pod_annotations(_by_name(da, name))["checksum/secret"]
                == _pod_annotations(_by_name(db, name))["checksum/secret"]), (
            "%s checksum/secret moved for a ConfigMap-only change" % name)


def test_a_secret_only_change_moves_the_secret_checksum():
    """The case with teeth. 2026-10-18 was a rotation, and a rotation under the
    old chart updated the Secret and restarted nothing."""
    _, a, _ = _render(values="values-frontend.yaml")
    _, b, _ = _render(values="values-frontend.yaml",
                      sets=["api.env.LANGFUSE_SECRET_KEY=rotated-not-a-real-key"])
    da, db = _docs(a), _docs(b)
    assert _by_name(da, SHARED_SECRET)["data"] != _by_name(db, SHARED_SECRET)["data"], (
        "the Secret did not change, so this is not a secret-only-change test")
    for name in SHARED_CONSUMERS:
        aa = _pod_annotations(_by_name(da, name))
        bb = _pod_annotations(_by_name(db, name))
        assert aa["checksum/secret"] != bb["checksum/secret"], (
            "%s checksum/secret did not move with the Secret -- a rotation "
            "still would not restart it" % name)
        assert aa["checksum/config"] == bb["checksum/config"], (
            "%s checksum/config moved for a Secret-only change" % name)


def test_an_unrelated_change_moves_neither_checksum():
    """The control, and not a formality.

    A hash taken over the values instead of over the rendered objects would move
    for any edit at all. It would still fix the defect, and it would make every
    upgrade a restart and the annotation useless as a signal of what changed.
    """
    # The knob was api.replicaCount until the daily limits became per copy
    # (RULING_20261220o item 1): the ConfigMap now divides each total by the
    # number of copies, so a replica change IS a config change and rightly rolls
    # the pods. The pull policy touches neither the ConfigMap nor the Secret.
    _, a, _ = _render(values="values-frontend.yaml")
    _, b, _ = _render(values="values-frontend.yaml", sets=["api.image.pullPolicy=IfNotPresent"])
    da, db = _docs(a), _docs(b)
    def _policy(docs):
        return (_by_name(docs, "Deployment/gya-frontend-api")["spec"]["template"]
                ["spec"]["containers"][0]["imagePullPolicy"])
    ra, rb = _policy(da), _policy(db)
    assert ra != rb, "pullPolicy did not take effect, so this control tests nothing"
    for name in SHARED_CONSUMERS:
        aa = _pod_annotations(_by_name(da, name))
        bb = _pod_annotations(_by_name(db, name))
        assert aa == bb, (
            "%s checksums moved for a change to neither object: %s vs %s"
            % (name, aa, bb))


def test_neither_annotation_carries_the_secret_material():
    """A digest, not the value.

    The annotation is readable by anyone who can read the Deployment; it must
    say THAT the Secret changed and no more. The marker is checked to have
    reached the Secret first, or the search below would be looking for something
    that was never there.
    """
    import base64
    marker = "sentinel-not-a-real-key-7f3a1c"
    _, out, _ = _render(values="values-frontend.yaml",
                        sets=["api.env.LANGFUSE_SECRET_KEY=" + marker])
    docs = _docs(out)
    sec = _by_name(docs, SHARED_SECRET)
    b64 = base64.b64encode(marker.encode()).decode()
    assert sec.get("data", {}).get("LANGFUSE_SECRET_KEY") == b64, (
        "the marker never reached the Secret, so this check would pass on nothing")
    for name in SHARED_CONSUMERS:
        blob = "; ".join("%s=%s" % kv for kv in sorted(_pod_annotations(
            _by_name(docs, name)).items()))
        for form in (marker, b64):
            assert form not in blob, (
                "%s annotations contain the secret material itself" % name)


def test_every_overlay_renders_both_checksums_on_every_consumer():
    """Breadth over the committed overlays, not the prod one alone.

    values-backend.yaml renders neither deployment. That is asserted rather
    than skipped: an overlay that silently stopped rendering its consumers
    would otherwise pass this check by having nothing to check.
    """
    scored = 0
    for v in VALUES_FILES:
        _, out, _ = _render(values=v)
        deps = _shared_env_consumers(_docs(out))
        if v == "values-backend.yaml":
            assert not deps, (
                "values-backend.yaml now renders a shared-config consumer (%s); "
                "it needs the annotations and a line in this check"
                % _kinds(deps))
            continue
        assert len(deps) == 2, "%s rendered %d consumers, expected 2" % (v, len(deps))
        for d in deps:
            ann = _pod_annotations(d)
            for key in CHECKSUM_KEYS:
                assert _is_digest(ann.get(key)), (
                    "%s / %s has no %s digest: %r"
                    % (v, d["metadata"]["name"], key, ann.get(key)))
            scored += 1
    assert scored == 6, (
        "expected 6 consumer renders across the overlays, scored %d -- the "
        "breadth claim is over a set that moved" % scored)


# --- litellm.ollamaNodes: round robin (strings) vs priority (map entries) ---
# Base file: values.yaml itself, which renders LiteLLM and carries the default
# list. (values-test.yaml also renders it but is an environment file; the
# default list is a property of values.yaml.)
NODE_E = "http://192.168.1.179:11434"
NODE_F = "http://192.168.1.188:11434"
NODE_B4 = "http://192.168.1.198:11434"
B4_FIRST_NODES = [{"url": NODE_B4, "order": 1},
                  {"url": NODE_E, "order": 2},
                  {"url": NODE_F, "order": 2}]
LITELLM_CONFIGMAP = "templates/litellm-configmap.yaml"
NO_URL_REQUIRED = 'required "litellm.ollamaNodes: a map entry needs url"'


def _litellm_config(out):
    cms = [d for d in _docs(out) if d.get("kind") == "ConfigMap"
           and d.get("metadata", {}).get("name") == "litellm-config"]
    assert len(cms) == 1, "expected one litellm-config ConfigMap, got %d" % len(cms)
    return yaml.safe_load(cms[0]["data"]["config.yaml"])


def _entries(cfg, model_name):
    return [m["litellm_params"] for m in cfg["model_list"]
            if m["model_name"] == model_name]


def _expected_timeouts():
    with open(os.path.join(_CHART, "values.yaml")) as f:
        r = yaml.safe_load(f)["litellm"]["router"]
    return {"qwen3-embedding": r["embedTimeoutS"], "local-router": r["routerTimeoutS"]}


def test_ollama_nodes_default_is_round_robin_over_e_and_f():
    _, out, _ = _render(values="values.yaml")
    cfg = _litellm_config(out)
    for name in ("qwen3-embedding", "local-router"):
        es = _entries(cfg, name)
        assert [e["api_base"] for e in es] == [NODE_E, NODE_F], (name, es)
        assert not any("order" in e for e in es), (name, es)
    assert len(cfg["model_list"]) == 4, len(cfg["model_list"])


def test_ollama_nodes_b4_first_orders_b4_and_adds_nothing_else():
    import tempfile
    _, base, _ = _render(values="values.yaml")
    default = _litellm_config(base)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "b4.yaml")
        with open(p, "w") as f:
            yaml.safe_dump({"litellm": {"ollamaNodes": B4_FIRST_NODES}}, f)
        _, out, _ = _render(values="values.yaml", extra_values=p)
    cfg = _litellm_config(out)
    timeouts = _expected_timeouts()
    for name in ("qwen3-embedding", "local-router"):
        es = _entries(cfg, name)
        assert len(es) == 3, (name, es)
        for e in es:
            want = 1 if e["api_base"] == NODE_B4 else 2
            assert e.get("order") == want, (name, e)
            assert e.get("timeout") == timeouts[name], (name, e, timeouts[name])
        assert sorted(e["api_base"] for e in es) == sorted([NODE_B4, NODE_E, NODE_F])
    assert cfg["router_settings"] == default["router_settings"]
    # Strip what the B4 list adds; the rest must equal the default render.
    stripped = []
    for m in cfg["model_list"]:
        if m["litellm_params"]["api_base"] == NODE_B4:
            continue
        lp = {k: v for k, v in m["litellm_params"].items() if k != "order"}
        stripped.append({**m, "litellm_params": lp})
    assert stripped == default["model_list"], "B4 list changed more than order and B4"


def test_ollama_nodes_map_entry_without_url_fails_loud():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "nourl.yaml")
        with open(p, "w") as f:
            yaml.safe_dump({"litellm": {"ollamaNodes": [{"order": 1}]}}, f)
        rc, _, err = _render(values="values.yaml", expect_ok=False, extra_values=p,
                             show_only=LITELLM_CONFIGMAP)
    assert rc != 0, "the LiteLLM ConfigMap rendered a map entry with no url"
    assert "litellm.ollamaNodes: a map entry needs url" in err, err
    with open(os.path.join(_CHART, LITELLM_CONFIGMAP)) as f:
        n = f.read().count(NO_URL_REQUIRED)
    assert n == 2, "expected the no-url check in both model blocks, found %d" % n


if __name__ == "__main__":
    if shutil.which("helm") is None:
        print("UNRUN  helm is not on PATH -- these checks did not run")
        sys.exit(2)
    if not os.path.isdir(os.path.join(_CHART, "charts")):
        print("UNRUN  chart dependencies absent -- run `helm dependency build %s`"
              % _CHART)
        sys.exit(2)
    if yaml is None:
        print("UNRUN  PyYAML absent -- the minio shape checks parse the render and did not run")
        sys.exit(2)

    EXPECTED_TEST_COUNT = 39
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
