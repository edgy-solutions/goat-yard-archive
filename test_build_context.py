"""Born-tests for the api build context (.dockerignore).

Two checkers exist and they are not interchangeable:

  check_api_build_context.py   asks the BUILDER what it sent. It needs a docker
                               daemon and it is the authority. 0.3.4's
                               acceptance asks for exactly this, because a
                               file-scoped assertion cannot see what the
                               builder actually sends.

  this suite                   scores the same standard -- REQUIRED_PATHS and
                               FORBIDDEN_PREFIXES, imported from that script --
                               with its OWN approximate .dockerignore matcher,
                               and checks the things a build cannot tell you:
                               that the standard is DERIVED from the Dockerfile
                               and pyproject.toml rather than pinned, that the
                               file names a reason for every group, and that
                               the real checker refuses instead of passing when
                               it cannot run.

The matcher here is an approximation of docker's pattern semantics. It is the
weaker witness on purpose, and two tests keep it honest: one exercises it in
both directions so a matcher that returns a constant cannot pass everything,
and one asserts the real checker refuses rather than skipping.

    python test_build_context.py

Exit 2 means a prerequisite was missing and nothing ran.
"""
import io
import os
import re
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
IGNORE = os.path.join(HERE, ".dockerignore")
CHECKER = os.path.join(HERE, "check_api_build_context.py")

sys.path.insert(0, HERE)
import check_api_build_context as chk  # noqa: E402


def _read(path):
    return io.open(path, encoding="utf-8", newline="").read()


_IGNORE_TEXT = _read(IGNORE)
_DOCKERFILE = _read(os.path.join(HERE, "Dockerfile"))
_PYPROJECT = _read(os.path.join(HERE, "pyproject.toml"))


def _pattern_lines():
    out = []
    for raw in _IGNORE_TEXT.splitlines():
        s = raw.strip()
        if s and not s.startswith("#"):
            out.append(s)
    return out


def _to_regex(pat):
    """Approximate docker's .dockerignore matcher.

    * does not cross a slash, ** does, ? is one non-slash character, and a
    trailing slash is dropped (docker cleans the pattern). Deliberately
    err on the side of matching MORE: an over-match shows up as a required
    path reading excluded, which fails a test loudly, while an under-match
    would quietly say a secret is excluded when it is not.
    """
    p = pat.rstrip("/")
    out, i = "", 0
    while i < len(p):
        if p[i:i + 3] == "**/":
            out += "(?:.*/)?"
            i += 3
        elif p[i:i + 2] == "**":
            out += ".*"
            i += 2
        elif p[i] == "*":
            out += "[^/]*"
            i += 1
        elif p[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(p[i])
            i += 1
    return re.compile("^" + out + "$")


_REGEXES = [(p, _to_regex(p)) for p in _pattern_lines()]


def excluded(path):
    """True if the context would drop this path, by pattern or by ancestor."""
    path = path.replace("\\", "/").strip("/")
    parts = path.split("/")
    candidates = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
    for pat, rx in _REGEXES:
        for c in candidates:
            if rx.match(c):
                return pat
    return None


# --------------------------------------------------------------------------
# the file itself

def test_the_dockerignore_EXISTS_and_uses_NO_exception_lines():
    assert os.path.isfile(IGNORE), IGNORE
    bad = [p for p in _pattern_lines() if p.startswith("!")]
    assert not bad, (
        "the matcher in this suite does not implement docker's exception "
        "precedence, and the .dockerignore says so. Remove these or teach "
        "the matcher: %r" % bad)
    assert _pattern_lines(), "no patterns at all -- this file does nothing"


def test_the_MATCHER_is_exercised_in_BOTH_directions():
    # A matcher that answered one constant would pass every other test in this
    # file. docs/ is ruled excluded; pyproject.toml is an explicit COPY.
    assert excluded("docs/releases/0.3.4.md"), "the matcher excludes nothing"
    assert excluded("backend/__pycache__/main.cpython-312.pyc")
    assert not excluded("pyproject.toml"), "the matcher excludes everything"
    assert not excluded("backend/main.py")


def test_every_PATTERN_GROUP_carries_a_REASON():
    # Groups are separated by blank lines. Every group that contains a pattern
    # must have at least one comment line above it inside the group, so an
    # exclusion cannot arrive without a stated reason.
    group, groups = [], []
    for raw in _IGNORE_TEXT.splitlines():
        if raw.strip() == "":
            if group:
                groups.append(group)
            group = []
        else:
            group.append(raw)
    if group:
        groups.append(group)

    unreasoned = []
    for g in groups:
        pats = [l for l in g if l.strip() and not l.strip().startswith("#")]
        comments = [l for l in g if l.strip().startswith("#")]
        if pats and not comments:
            unreasoned.append(pats[0])
    assert not unreasoned, (
        "pattern group(s) with no comment stating why: %r" % unreasoned)
    assert len(groups) > 3, groups


# --------------------------------------------------------------------------
# the ruled standard

def test_the_RULED_exclusions_all_MATCH():
    # docs/releases/0.3.4.md section 1: "at least docs/, .git/, charts/,
    # evals/baselines/, **/__pycache__/, and the lane trees".
    ruled = {
        "docs/releases/0.3.4.md": "docs/",
        "docs/audits/SMOKE.md": "docs/",
        ".git/config": ".git/",
        "charts/goat-yard-archive/values.yaml": "charts/",
        "evals/baselines/zone3.json": "evals/baselines/",
        "backend/__pycache__/main.cpython-312.pyc": "**/__pycache__/",
        "baml_client/__pycache__/x.pyc": "**/__pycache__/",
        "body_shadow_vol1/notes.py": "the lane trees",
        "reextract_vol1/page001.json": "the lane trees",
        "truthset_review/signed.json": "the lane trees",
        "dr-voluminous/ladder/items.json": "the lane trees",
    }
    missed = {p: why for p, why in ruled.items() if not excluded(p)}
    assert not missed, "ruled exclusions that do NOT match: %r" % missed


def test_every_FORBIDDEN_PREFIX_in_the_REAL_checker_is_excluded_here():
    # One standard, two checkers. If the authority scores a prefix, the
    # approximate matcher must agree, or the two disagree about the build and
    # whichever ran last is the answer.
    assert chk.FORBIDDEN_PREFIXES, "the real checker forbids nothing"
    missed = []
    for prefix in chk.FORBIDDEN_PREFIXES:
        probe = prefix.rstrip("/") + "/probe_file.txt"
        if not excluded(probe):
            missed.append(prefix)
    assert not missed, (
        "check_api_build_context.py forbids these, the .dockerignore does "
        "not remove them: %r" % missed)


def test_the_AUTHORITY_scores_the_RULED_prefixes():
    # The test above only checks one direction: everything the authority
    # forbids, this file removes. That direction passes if the authority
    # forbids almost nothing, so the ruled items have to be IN the authority
    # too -- otherwise the check that actually reads the builder stops
    # asserting the thing the ruling asked for.
    for prefix in ("docs/", "charts/", ".git/"):
        assert prefix in chk.FORBIDDEN_PREFIXES, (
            "%s is ruled and the real context check does not score it"
            % prefix)
    assert any(p == "evals/" or p.startswith("evals/")
               for p in chk.FORBIDDEN_PREFIXES), chk.FORBIDDEN_PREFIXES
    assert ".env" in chk.FORBIDDEN_NAMES, chk.FORBIDDEN_NAMES


def test_every_REQUIRED_PATH_in_the_REAL_checker_SURVIVES():
    assert chk.REQUIRED_PATHS, "the real checker requires nothing"
    killed = {p: excluded(p) for p in chk.REQUIRED_PATHS if excluded(p)}
    assert not killed, (
        "the build needs these and the context drops them (path -> the "
        "pattern that did it): %r" % killed)


def test_SECRETS_cannot_be_baked_in_by_COPY():
    # `COPY . /app/` would put any of these in the image. A CI checkout has no
    # .env, so the registry images are clean; this is about a local build from
    # a working tree.
    for p in (".env", ".env.production", "backend/.env",
              "key.pem", "tls.key", "secrets-prod.yaml"):
        assert excluded(p), "a secret-shaped path survives the context: %s" % p


# --------------------------------------------------------------------------
# the standard is DERIVED from the build, not pinned

def test_the_REQUIRED_set_is_DERIVED_from_the_DOCKERFILE():
    # Every concrete path the Dockerfile names -- COPY source, chmod target,
    # CMD target -- must be in REQUIRED_PATHS and must survive. A new COPY of
    # a path this file excludes then fails here instead of in a container.
    def rel(operand):
        # Only a leading "./" comes off. str.lstrip("./") strips any leading
        # dot or slash, which turned .s2i/bin/run into s2i/bin/run and quietly
        # asserted about a path that does not exist.
        o = operand.strip().strip('"')
        while o.startswith("./"):
            o = o[2:]
        return o

    named = set()
    for src in re.findall(r"^COPY (?!--from)(.+)$", _DOCKERFILE, re.M):
        parts = src.split()
        for operand in parts[:-1]:
            if operand not in (".", "./") and "*" not in operand:
                named.add(rel(operand))
    for tgt in re.findall(r"RUN chmod \+x (\S+)", _DOCKERFILE):
        named.add(rel(tgt))
    for tgt in re.findall(r'CMD \["([^"]+)"', _DOCKERFILE):
        named.add(rel(tgt))
    for path in sorted(named):
        assert os.path.exists(os.path.join(HERE, path)), (
            "the parse produced %r, which is not a path in the tree -- the "
            "parse is wrong, not the build" % path)

    assert len(named) >= 3, (
        "the Dockerfile parse found %r -- a parse that finds nothing asserts "
        "nothing about it" % named)
    for path in sorted(named):
        assert not excluded(path), (
            "the Dockerfile names %s and the context drops it (%s)"
            % (path, excluded(path)))
        assert path in chk.REQUIRED_PATHS, (
            "the Dockerfile names %s and REQUIRED_PATHS does not, so the "
            "real context check would not notice it going missing" % path)


def test_the_REQUIRED_set_covers_the_package_the_PROJECT_IS_NAMED_AFTER():
    # .s2i/bin/run starts the app with `uv run`, which syncs and INSTALLS the
    # project. The build backend then looks for the package directory matching
    # the project name, so excluding it breaks container start -- at `uv run`,
    # with a message about a wheel. This is derived, not remembered.
    name = re.search(r'^name = "([^"]+)"', _PYPROJECT, re.M)
    backend = re.search(r'^build-backend = "([^"]+)"', _PYPROJECT, re.M)
    assert name and backend, (name, backend)
    pkg = name.group(1).replace("-", "_")
    assert "uv run" in _read(os.path.join(HERE, ".s2i", "bin", "run")), (
        "the premise of this test is that the entrypoint runs `uv run`; it "
        "does not any more, so re-derive whether the package is needed")
    assert os.path.isdir(os.path.join(HERE, pkg)), (
        "project %r but no %s/ directory -- re-derive what the build backend "
        "%s packages" % (name.group(1), pkg, backend.group(1)))
    assert not excluded(pkg), (
        "the project is named %r and the context drops %s/ (%s): `uv run` "
        "would fail at container start" % (name.group(1), pkg, excluded(pkg)))
    assert pkg in chk.REQUIRED_PATHS, pkg


def test_everything_the_RUNTIME_opens_by_RELATIVE_PATH_survives():
    # Derived population: the data files backend modules name as literals.
    # backend/data/printed_page_readings.json and kjv_fast_lookup.json are the
    # live cases, and *.json is deliberately not a pattern because of them.
    runtime = []
    for base in sorted(os.listdir(os.path.join(HERE, "backend"))):
        if not base.endswith(".py"):
            continue
        if base.startswith("test_") or base.startswith("mutate_"):
            continue
        runtime.append(os.path.join(HERE, "backend", base))
    assert len(runtime) > 5, runtime

    literals = set()
    for path in runtime:
        text = _read(path)
        for m in re.findall(r'"([A-Za-z0-9_./-]+\.(?:json|yaml|yml|txt))"',
                            text):
            literals.add(m)
    assert literals, (
        "no relative data-file literal found in any backend runtime module -- "
        "this check would pass on an empty set")

    dropped = {}
    for lit in sorted(literals):
        for candidate in (lit, "backend/" + lit):
            if excluded(candidate):
                dropped[candidate] = excluded(candidate)
    assert not dropped, (
        "a backend module reads these by relative path and the context drops "
        "them: %r" % dropped)


def test_the_HARNESSES_are_excluded_and_NONE_is_imported_by_the_app():
    # Test and mutation files are repo artifacts, not product. Excluding them
    # is only safe while nothing in the running app imports one, which is the
    # same declaration-against-the-build check the stage_health work uses.
    assert excluded("backend/test_stage_health.py")
    assert excluded("backend/mutate_d006_born_test.py")
    main = _read(os.path.join(HERE, "backend", "main.py"))
    bad = [m for m in re.findall(r"^(?:from|import) (\w+)", main, re.M)
           if m.startswith("test_") or m.startswith("mutate_")]
    assert not bad, "the app imports a harness this context drops: %r" % bad


# --------------------------------------------------------------------------
# the authority, and the fact that it refuses

def test_the_REAL_checker_exists_and_does_NOT_use_this_matcher():
    text = _read(CHECKER)
    assert "docker" in text and "--no-cache" in text, (
        "the authority must read the context from the builder")
    assert "test_build_context" not in text, (
        "the authority imports this suite's approximate matcher, so it would "
        "agree with it by construction")
    assert "return 3" in text and "REFUSED" in text


def test_the_REAL_checker_REFUSES_instead_of_passing_when_it_cannot_run():
    # The precondition is stated both ways on purpose, because the answer
    # depends on the machine: without a reachable daemon the script must exit
    # 3 and say REFUSED; with one it must reach a verdict and must NEVER exit
    # 3. Either way, "could not run" is not allowed to look like a pass.
    p = subprocess.run([sys.executable, "-B", CHECKER], cwd=HERE,
                       capture_output=True, text=True, errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    # No docker PROGRAM is the no-daemon case too. Before 2026-12-22 the probe
    # below raised FileNotFoundError there, so on a machine without docker this
    # test crashed instead of asserting the refusal it exists to assert.
    try:
        probe = subprocess.run(
            ["docker", "version", "--format", "{{.Server.Version}}"],
            capture_output=True, text=True)
        daemon = probe.returncode == 0 and probe.stdout.strip()
    except OSError:
        daemon = False
    if daemon:
        assert p.returncode in (0, 1), (p.returncode, out[-1500:])
        assert p.returncode != 3, (
            "a daemon answered and the checker still refused: %s" % out[-800:])
    else:
        assert p.returncode == 3, (
            "no daemon is reachable and the checker exited %d instead of "
            "refusing: %s" % (p.returncode, out[-1500:]))
        assert "REFUSED" in out and "not a pass" in out, out[-1500:]


def test_the_REAL_checker_REFUSES_when_there_is_NO_docker_program():
    # The no-PROGRAM branch, driven on every machine: the checker is run with a
    # PATH that holds nothing, so no docker can be found whether or not this
    # machine has one. The test above can only reach the branch its machine
    # happens to be on; this one does not depend on that.
    import tempfile
    empty = tempfile.mkdtemp(prefix="no_docker_")
    try:
        env = dict(os.environ)
        env["PATH"] = empty
        p = subprocess.run([sys.executable, "-B", CHECKER], cwd=HERE, env=env,
                           capture_output=True, text=True, errors="replace")
    finally:
        os.rmdir(empty)
    out = (p.stdout or "") + (p.stderr or "")
    assert p.returncode == 3, (
        "no docker program and the checker exited %d instead of refusing: %s"
        % (p.returncode, out[-1500:]))
    assert "REFUSED" in out and "not a pass" in out, out[-1500:]
    assert "no docker program" in out, out[-1500:]
    assert "Traceback" not in out, out[-1500:]


def test_the_UI_context_is_NAMED_as_unprotected():
    # This file protects one image. Believing otherwise is how a frontend
    # context with node_modules in it gets called clean.
    low = _IGNORE_TEXT.lower()
    assert "frontend/.dockerignore" in low, (
        "the file must say that the ui image has its own context and no "
        "ignore file of its own")
    assert "context: frontend" in _IGNORE_TEXT, (
        "name the ui context as the workflow spells it")
    assert "context: frontend" in _read(
        os.path.join(HERE, ".github", "workflows", "build-containers.yml")), (
        "the claim about the ui context is about the workflow; re-derive it")


if __name__ == "__main__":
    if not os.path.isfile(os.path.join(HERE, "Dockerfile")):
        print("UNRUN  no Dockerfile at %s -- these checks did not run" % HERE)
        sys.exit(2)

    EXPECTED_TEST_COUNT = 16
    tests = [(k, v) for k, v in sorted(globals().items())
             if k.startswith("test_")]
    if len(tests) != EXPECTED_TEST_COUNT:
        print("FAIL  expected %d tests, collected %d -- a test silently "
              "disappeared" % (EXPECTED_TEST_COUNT, len(tests)))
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
