"""What the BUILDER actually sends for the api image, read from the builder.

The .dockerignore acceptance in docs/releases/0.3.4.md says the context check
must come from `docker build --no-cache` or from the context tar, never from
reading the .dockerignore file: "A file-scoped assertion cannot see what the
builder actually sends."

So this script builds a throwaway image over the SAME context root as the api
image -- `.`, which is the context in .github/workflows/build-containers.yml --
copies the whole context into it, and lists what arrived. The .dockerignore is
applied by the builder to the context, not to the Dockerfile, so a probe image
sees exactly the file set the api build sees.

    python check_api_build_context.py

Exit codes, and they are the point of the script:

    0   the context was read and every assertion held
    1   the context was read and an assertion FAILED
    3   REFUSED -- the context could not be read at all

3 is not a pass. There is no skip path here: a check that silently succeeds
when it could not run is worse than no check, because it is quoted as evidence
afterwards. The test suite asserts that this script exits 3 and not 0 when the
daemon is unreachable, which is a live assertion on any machine without one.

REQUIRED_PATHS and FORBIDDEN_PREFIXES are the shared standard. test_build_
context.py imports them, scores them with its own approximate matcher, and
derives entries for REQUIRED_PATHS from the Dockerfile and pyproject.toml so
the list cannot quietly fall behind the build. The approximate matcher is the
weaker witness; this script is the one that sees the builder.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE_TAG = "gya-context-probe:check"

# Paths that MUST be in the api build context, with the reason. The suite
# derives the first two groups from the build files and fails if this list
# falls behind them.
REQUIRED_PATHS = {
    "pyproject.toml": "explicit COPY; uv sync reads it",
    "uv.lock": "explicit COPY; the pinned dependency set",
    ".s2i/bin/run": "RUN chmod +x and CMD -- and a dot directory",
    "pipeline": "the package the project is NAMED after, so `uv run` can "
                "install it at container start",
    "backend/main.py": "the application",
    "backend/data/printed_page_readings.json": "the printed-page readings "
                                               "D-009 ships",
    "baml_client/sync_client.py": "the generated BAML client",
    "setup.cfg": "tool configuration read inside the image",
}

# Prefixes that must NOT appear. docs/ is the ruled one; the rest are what the
# .dockerignore claims to remove, scored here against the builder.
FORBIDDEN_PREFIXES = {
    "docs/": "the ruled reason this file exists -- a docs commit must not be "
             "able to change an image",
    "charts/": "a chart edit must not change an image",
    "evals/": "the eval workflow runs from a checkout, not this image",
    "frontend/": "its own image, its own context",
    "baml_src/": "the image uses the generated client",
    ".git/": "never shipped",
    ".github/": "CI description",
    "test/": "pipeline-era tests",
}

FORBIDDEN_NAMES = {
    ".env": "a secret would be baked in by COPY . /app/",
}

PROBE_DOCKERFILE = """FROM busybox:1.36
COPY . /ctx/
RUN find /ctx -type f | sed 's|^/ctx/||' | sort > /context_files.txt
CMD ["cat", "/context_files.txt"]
"""


def refuse(msg):
    print("REFUSED  %s" % msg)
    print("REFUSED  the api build context was NOT read. This is not a pass.")
    return 3


def docker_server_version():
    # No docker PROGRAM at all is the same answer as no daemon: the context
    # cannot be read. Before 2026-12-22 this raised FileNotFoundError and the
    # script died with exit 1 -- which reads as "an assertion failed", a
    # verdict this script never reached. It must REFUSE (3) instead.
    try:
        p = subprocess.run(["docker", "version", "--format",
                            "{{.Server.Version}}"],
                           capture_output=True, text=True)
    except OSError as e:
        return None, "no docker program could be started (%s: %s)" % (
            type(e).__name__, e)
    if p.returncode != 0:
        return None, (p.stderr or p.stdout or "").strip()
    return p.stdout.strip(), ""


def main():
    ver, err = docker_server_version()
    if not ver:
        return refuse("no reachable docker daemon: %s" % err.splitlines()[:1])
    print("docker server %s" % ver)

    with tempfile.TemporaryDirectory() as td:
        dockerfile = os.path.join(td, "Dockerfile.contextprobe")
        with open(dockerfile, "w", encoding="utf-8", newline="\n") as f:
            f.write(PROBE_DOCKERFILE)

        build = subprocess.run(
            ["docker", "build", "--no-cache", "--progress", "plain",
             "-f", dockerfile, "-t", PROBE_TAG, "."],
            cwd=HERE, capture_output=True, text=True, errors="replace")
        if build.returncode != 0:
            print((build.stderr or "")[-3000:])
            return refuse("the probe build failed, so no context was read")

        run = subprocess.run(["docker", "run", "--rm", PROBE_TAG],
                             capture_output=True, text=True, errors="replace")
        if run.returncode != 0:
            print((run.stderr or "")[-2000:])
            return refuse("the probe image would not run")

    files = [ln.strip() for ln in run.stdout.splitlines() if ln.strip()]
    if not files:
        return refuse("the probe listed ZERO files -- an empty listing would "
                      "pass every forbidden-prefix assertion on nothing")
    print("context: %d files" % len(files))

    failures = []
    present = set(files)
    dirs = {d for f in files for d in _ancestors(f)}

    for path, why in sorted(REQUIRED_PATHS.items()):
        if path not in present and path not in dirs:
            failures.append("MISSING  %s  (%s)" % (path, why))

    for prefix, why in sorted(FORBIDDEN_PREFIXES.items()):
        hit = [f for f in files if f.startswith(prefix)]
        if hit:
            failures.append("PRESENT  %s  %d path(s), e.g. %s  (%s)"
                            % (prefix, len(hit), hit[0], why))

    for name, why in sorted(FORBIDDEN_NAMES.items()):
        hit = [f for f in files if f == name or f.endswith("/" + name)]
        if hit:
            failures.append("PRESENT  %s  %r  (%s)" % (name, hit[:3], why))

    out = os.path.join(HERE, "api_build_context.json")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"docker_server": ver, "file_count": len(files),
                   "files": files, "failures": failures}, f, indent=1)
    print("listing written to %s" % out)

    for line in failures:
        print("  " + line)
    print("")
    print("%d assertion(s) failed over %d context files"
          % (len(failures), len(files)))
    return 1 if failures else 0


def _ancestors(path):
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


if __name__ == "__main__":
    raise SystemExit(main())
