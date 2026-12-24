"""Born-tests: the chart sets the scans bucket to read-only.

    python charts/test_scans_read_only.py

Renders are held in memory only (a render holds a Secret). If helm or the minio
subchart is absent this exits UNRUN (status 2): a check that cannot run has not
passed.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
_CHART = os.path.join(_HERE, "goat-yard-archive")

# Stand-in Secret names, as in test_collection_setting_chart.py: the chart
# refuses to render without them.
STORED_SECRET_ARGS = ["--set", "minio.existingSecret=test-only-minio-root",
                      "--set", "postgres.auth.existingSecret=test-only-postgres"]

_CALL = re.compile(r'^\s*createBucket \S+ "', re.M)
_JOB = re.compile(r'^kind:\s*Job\s*$', re.M)


def _helm(chart, values):
    cmd = ["helm", "template", "rel", chart] + STORED_SECRET_ARGS
    for v in values:
        cmd += ["-f", os.path.join(chart, v)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise AssertionError("helm template failed:\n%s" % p.stderr)
    return p.stdout


def r1():
    out = _helm(_CHART, [])
    lines = re.findall(r'^\s*createBucket scans .*$', out, re.M)
    assert len(lines) == 1, "want one createBucket scans line, got %d" % len(lines)
    m = re.match(r'^\s*createBucket scans "([^"]*)"', lines[0])
    assert m and m.group(1) == "download", "scans policy is %r" % (m and m.group(1))


def r2():
    # Every bucket the base list creates is read-only or private: any other
    # policy (public, upload, a custom name) fails.
    out = _helm(_CHART, [])
    pols = re.findall(r'^\s*createBucket \S+ "([^"]*)"', out, re.M)
    bad = [p for p in pols if p not in ("download", "none")]
    assert not bad, "found %r" % bad


def _no_bucket_job(values):
    out = _helm(_CHART, values)
    assert not _JOB.search(out), "a Job document is rendered"
    assert not _CALL.search(out), "a createBucket call is rendered"


def r3():
    _no_bucket_job(["values-frontend.yaml"])


def r4():
    _no_bucket_job(["values-frontend.yaml", "values-test.yaml"])


def r5():
    with open(os.path.join(_CHART, "values.yaml"), encoding="utf-8") as f:
        text = f.read()
    m = re.search(r'^\s*-\s*name:\s*scans\s*$\n((?:.*\n){0,3})', text, re.M)
    assert m, "no scans bucket entry"
    p = re.search(r'^\s*policy:\s*(\S+)', m.group(1), re.M)
    assert p and p.group(1) == "download", "policy is %r" % (p and p.group(1))


def main():
    if shutil.which("helm") is None:
        print("UNRUN: helm not found")
        return 2
    if not any(n.startswith("minio") for n in os.listdir(os.path.join(_CHART, "charts"))
               ) if os.path.isdir(os.path.join(_CHART, "charts")) else True:
        print("UNRUN: minio subchart not fetched")
        return 2
    checks = [("R1", r1), ("R2", r2), ("R3", r3), ("R4", r4), ("R5", r5)]
    failed = 0
    for name, fn in checks:
        try:
            fn()
            print("PASS", name)
        except Exception:
            failed += 1
            print("FAIL", name)
            traceback.print_exc()
    print("%d checks, %d failed" % (len(checks), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
