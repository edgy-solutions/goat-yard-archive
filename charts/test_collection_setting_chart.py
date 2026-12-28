"""Born-tests for the two collection-name keys in the chart's ConfigMap.

    python charts/test_collection_setting_chart.py

GYA_CHUNK_COLLECTION and GYA_ENTITY_COLLECTION are rendered only when set under
api.env. With neither set the ConfigMap must be byte-identical to what git's
HEAD template renders, so a site that does not use the setting is untouched.

Only the ConfigMap is picked out of each render and compared in memory; the
full render holds a Secret and is never written anywhere. The HEAD comparison
copies the chart folder to a temp directory and puts HEAD's configmap.yaml in
the copy. If helm is absent, or the chart's dependencies have not been fetched,
this exits UNRUN (status 2): a check that cannot run has not passed.

HEAD is read from the checkout this file sits in. A run on a copy with no .git
(git archive) names the checkout in GYA_CHART_HEAD_GIT; the copy must then be
that checkout's HEAD, or the comparison is against the wrong tree.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
_CHART = os.path.join(_HERE, "goat-yard-archive")
_CM_REL = "charts/goat-yard-archive/templates/configmap.yaml"
_SOURCE = "# Source: goat-yard-archive/templates/configmap.yaml"

CHUNK = "GYA_CHUNK_COLLECTION"
ENTITY = "GYA_ENTITY_COLLECTION"

_head_chart = []  # one temp copy of the chart carrying HEAD's template

# The install line names the stored credential Secrets: from #7 on, the chart
# refuses to render without them. Stand-in names, as in
# test_weaviate_copies_chart.py; a chart before #7 never reads them. Every
# render here carries them, so a refused render is refused for the value under
# test and not for a missing Secret name.
STORED_SECRET_ARGS = ["--set", "minio.existingSecret=test-only-minio-root",
                      "--set", "postgres.auth.existingSecret=test-only-postgres"]


def _helm(chart, values, sets):
    cmd = ["helm", "template", "rel", chart] + STORED_SECRET_ARGS
    for v in values:
        cmd += ["-f", os.path.join(chart, v)]
    for s in sets:
        cmd += ["--set", s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise AssertionError("helm template failed:\n%s" % p.stderr)
    return p.stdout


def _configmap(out):
    """The bytes of the one ConfigMap document rendered from configmap.yaml."""
    docs = [d for d in out.split("\n---\n") if _SOURCE in d]
    assert len(docs) == 1, "expected one configmap.yaml document, found %d" % len(docs)
    return docs[0]


def _head_copy():
    if not _head_chart:
        tmp = tempfile.mkdtemp(prefix="gya_chart_head_")
        copy = os.path.join(tmp, "goat-yard-archive")
        shutil.copytree(_CHART, copy)
        repo = os.environ.get("GYA_CHART_HEAD_GIT") or _HERE
        head = subprocess.run(["git", "show", "HEAD:" + _CM_REL], cwd=repo,
                              capture_output=True)
        assert head.returncode == 0 and head.stdout, head.stderr
        with open(os.path.join(copy, "templates", "configmap.yaml"), "wb") as f:
            f.write(head.stdout)
        _head_chart.append(copy)
    return _head_chart[0]


FRONTEND = ["values-frontend.yaml"]
FRONTEND_TEST = ["values-frontend.yaml", "values-test.yaml"]
SETS_BOTH = ["api.env.%s=CommentaryChunkV2" % CHUNK,
             "api.env.%s=TheologicalEntityV2" % ENTITY]


def _check_default(values):
    new = _configmap(_helm(_CHART, values, []))
    old = _configmap(_helm(_head_copy(), values, []))
    assert CHUNK not in new and ENTITY not in new, "a key rendered with nothing set"
    assert new.encode() == old.encode(), "default ConfigMap differs from HEAD's"


def test_default_render_frontend_has_neither_key_and_equals_head():
    _check_default(FRONTEND)


def test_default_render_frontend_plus_test_has_neither_key_and_equals_head():
    _check_default(FRONTEND_TEST)


def test_both_set_renders_both_keys_quoted():
    for values in (FRONTEND, FRONTEND_TEST):
        cm = _configmap(_helm(_CHART, values, SETS_BOTH))
        assert '  %s: "CommentaryChunkV2"\n' % CHUNK in cm + "\n", cm
        assert '  %s: "TheologicalEntityV2"\n' % ENTITY in cm + "\n", cm


def test_each_key_renders_alone():
    only_chunk = _configmap(_helm(_CHART, FRONTEND, SETS_BOTH[:1]))
    assert '"CommentaryChunkV2"' in only_chunk and ENTITY not in only_chunk
    only_entity = _configmap(_helm(_CHART, FRONTEND, SETS_BOTH[1:]))
    assert '"TheologicalEntityV2"' in only_entity and CHUNK not in only_entity


def test_setting_the_keys_changes_nothing_else_in_the_configmap():
    base = _configmap(_helm(_CHART, FRONTEND, [])).splitlines()
    with_keys = _configmap(_helm(_CHART, FRONTEND, SETS_BOTH)).splitlines()
    extra = [l for l in with_keys if l not in base]
    assert sorted(extra) == sorted(
        ['  %s: "CommentaryChunkV2"' % CHUNK, '  %s: "TheologicalEntityV2"' % ENTITY]), extra
    assert [l for l in with_keys if l in base] == base, "an existing line moved or went"


def _render_fails(sets):
    cmd = ["helm", "template", "rel", _CHART, "-f",
           os.path.join(_CHART, "values-frontend.yaml")] + STORED_SECRET_ARGS
    for s in sets:
        cmd += ["--set-string", s]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode != 0, "render did not fail for %r" % (sets,)
    return p.stderr


def test_empty_or_bad_value_fails_the_render_naming_path_and_rule():
    for key in (CHUNK, ENTITY):
        for bad in ("", "bad-name", "lower", "Has Space", "A" * 101):
            err = _render_fails(["api.env.%s=%s" % (key, bad)])
            assert "api.env.%s" % key in err, err
            assert "^[A-Z][A-Za-z0-9_]{0,99}$" in err, err


def test_non_string_value_fails_the_render():
    for key in (CHUNK, ENTITY):
        cmd = ["helm", "template", "rel", _CHART, "-f",
               os.path.join(_CHART, "values-frontend.yaml"),
               "--set", "api.env.%s=5" % key] + STORED_SECRET_ARGS
        p = subprocess.run(cmd, capture_output=True, text=True)
        assert p.returncode != 0, "numeric value accepted for %s" % key
        # The refusal must be this value's, not some other render failure.
        assert "api.env.%s" % key in p.stderr, p.stderr


if __name__ == "__main__":
    if shutil.which("helm") is None:
        print("UNRUN  helm is not on PATH -- these checks did not run")
        sys.exit(2)
    if not os.path.isdir(os.path.join(_CHART, "charts")):
        print("UNRUN  chart dependencies absent -- run `helm dependency build %s`"
              % _CHART)
        sys.exit(2)

    EXPECTED_TEST_COUNT = 7
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  expected %d tests, collected %d -- a test silently disappeared"
              % (EXPECTED_TEST_COUNT, len(tests)))
        sys.exit(1)

    failed = 0
    ran = 0
    for name, fn in tests:
        try:
            ran += 1
            fn()
            print("  ok    %s" % name)
        except KeyboardInterrupt:
            raise
        except BaseException:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    if ran != EXPECTED_TEST_COUNT:
        print("FAIL  ran %d of %d" % (ran, EXPECTED_TEST_COUNT))
        sys.exit(1)
    for d in _head_chart:
        shutil.rmtree(os.path.dirname(d), ignore_errors=True)
    print("")
    print("%d/%d passed" % (len(tests) - failed, len(tests)))
    sys.exit(1 if failed else 0)
