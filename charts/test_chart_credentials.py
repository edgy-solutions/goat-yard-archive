"""Chart credentials: no literal credential in any values file, and every credential
read from a stored Secret (rulings 20f item 3, 20g).

Two parts.
  STATIC  -- parses the values files and templates as files. Needs PyYAML only.
  RENDER  -- `helm template` with and without the Secrets named. Needs helm and the
             chart's dependencies; when either is absent it prints UNRUN and the run
             exits 2, which is never a pass.

Prints key names and file positions only, never a value.
Run: python -B charts/test_chart_credentials.py
"""
import os, re, shutil, subprocess, sys, tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
CHART = os.path.join(HERE, "goat-yard-archive")
REPO = os.path.dirname(HERE)
TPL = os.path.join(CHART, "templates")
VALUES = ["values.yaml", "values-backend.yaml", "values-frontend.yaml", "values-test.yaml"]
OVERRIDES = [os.path.join(HERE, "weaviate-overrides", f)
             for f in sorted(os.listdir(os.path.join(HERE, "weaviate-overrides")))
             if f.endswith(".yaml")]
CRED_KEY = re.compile(r"(?i)(password|passwd|secret_?key|secretkey|access_?key|accesskey|"
                      r"api_?key|token|rootuser|webhooksecret)$")
K8S_NAME = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")
# The names of keys inside a stored Secret that the chart's values name. An
# allow-list, not a shape: an upper-case shape also admits a key ID or a hex
# credential written in capitals (cold review, 2026-12-22). A new name is added
# here on purpose.
SECRET_KEY_NAMES = {"TUNNEL_TOKEN", "LANGFUSE_USER_ID_KEY", "LANGFUSE_SECRET_KEY"}
EXPECTED_STATIC = 9

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS  " if ok else "FAIL  ") + name + (("  -- " + detail) if detail and not ok else ""))


def read(p):
    with open(p) as f:
        return f.read()


def walk(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, path + (str(k),))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, path + (str(i),))
    else:
        yield path, node


def literal_credentials(path):
    """(dotted key) for every credential-named key holding a non-empty scalar.
    A value under an `envSecrets` map that is a Kubernetes object name is a Secret
    reference, not a credential (the weaviate chart's meaning of envSecrets).
    A `secretKey` beside an `existingSecret` in the same map, holding one of
    SECRET_KEY_NAMES, names the key inside that stored Secret and is not a
    credential either. Any other `secretKey` (langfuse.secretKey) is."""
    out = []
    doc = yaml.safe_load(read(path)) or {}
    for keys, v in walk(doc):
        if not keys or not CRED_KEY.search(keys[-1]):
            continue
        if v is None or v == "" or v is False:
            continue
        if len(keys) >= 2 and keys[-2] == "envSecrets" and isinstance(v, str) and K8S_NAME.match(v):
            continue
        if keys[-1] == "secretKey" and v in SECRET_KEY_NAMES:
            parent = get(doc, ".".join(keys[:-1])) if len(keys) > 1 else doc
            if isinstance(parent, dict) and "existingSecret" in parent:
                continue
        out.append(".".join(keys))
    return out


def get(d, dotted):
    for k in dotted.split("."):
        if not isinstance(d, dict) or k not in d:
            return KeyError
        d = d[k]
    return d


def static():
    # 1. the population is real: the scanner finds a planted literal
    fd, tmp = tempfile.mkstemp(suffix=".yaml")
    os.close(fd)
    with open(tmp, "w") as f:
        f.write("minio:\n  rootPassword: planted\nb:\n  envSecrets:\n    AWS_SECRET_ACCESS_KEY: some-secret-name\n"
                "t:\n  existingSecret: \"\"\n  secretKey: TUNNEL_TOKEN\n"
                "langfuse:\n  secretKey: PLANTEDKEY\n"
                "u:\n  existingSecret: \"\"\n  secretKey: sk-lf-planted\n"
                "v:\n  existingSecret: \"\"\n  secretKey: PLANTED0123456789ABCDEF0123456789\n"
                "w:\n  secretKey: TUNNEL_TOKEN\n")
    try:
        found = literal_credentials(tmp)
    finally:
        os.remove(tmp)
    check("scanner sees a planted literal and passes a Secret name",
          found == ["minio.rootPassword", "langfuse.secretKey", "u.secretKey", "v.secretKey",
                    "w.secretKey"], repr(found))

    # 2. no literal credential in any values or overrides file
    bad = []
    for f in [os.path.join(CHART, v) for v in VALUES] + OVERRIDES:
        bad += ["%s:%s" % (os.path.relpath(f, REPO), k) for k in literal_credentials(f)]
    check("no literal credential in %d values files" % (len(VALUES) + len(OVERRIDES)), not bad, ", ".join(bad))

    # 3. values.yaml names the two Secret options, both empty by default
    base = yaml.safe_load(read(os.path.join(CHART, "values.yaml")))
    check("values.yaml: minio.existingSecret and postgres.auth.existingSecret present and empty",
          get(base, "minio.existingSecret") == "" and get(base, "postgres.auth.existingSecret") == ""
          and get(base, "postgres.auth.existingSecretPasswordKey") == "password")

    # 4. the guard template fails on each of the four conditions
    guard = read(os.path.join(TPL, "credentials-required.yaml"))
    conds = ["or .Values.minio.rootUser .Values.minio.rootPassword",
             "if not .Values.minio.existingSecret",
             "if .Values.postgres.auth.password",
             "if not .Values.postgres.auth.existingSecret"]
    lines = guard.split("\n")
    ok = all(any(c in l for l in lines) for c in conds)
    for c in conds:
        i = next((n for n, l in enumerate(lines) if c in l), None)
        ok = ok and i is not None and "fail" in lines[i + 1]
    check("credentials-required.yaml: a fail follows each of 4 conditions", ok and guard.count("{{- fail") == 4)

    # 5. no template but the guard reads a password from values
    stray = [f for f in os.listdir(TPL) if f != "credentials-required.yaml"
             and re.search(r"\.Values\.(postgres\.auth\.password|minio\.root(User|Password))", read(os.path.join(TPL, f)))]
    check("no template reads a password from values", not stray, ", ".join(stray))

    # 6. Postgres server takes POSTGRES_PASSWORD from the Secret
    pg = read(os.path.join(TPL, "postgres-deployment.yaml"))
    check("postgres-deployment: POSTGRES_PASSWORD from secretKeyRef on postgres.auth.existingSecret",
          re.search(r"- name: POSTGRES_PASSWORD\n\s+valueFrom:\n\s+secretKeyRef:\n\s+name: \{\{ \.Values\.postgres\.auth\.existingSecret", pg))

    # 7. API: POSTGRES_PASSWORD from the Secret, listed before the DATABASE_URL that expands it
    api = read(os.path.join(TPL, "api-deployment.yaml"))
    i_pw = api.find("- name: POSTGRES_PASSWORD")
    i_url = api.find("- name: DATABASE_URL")
    check("api-deployment: POSTGRES_PASSWORD (secretKeyRef) precedes DATABASE_URL using $(POSTGRES_PASSWORD)",
          0 <= i_pw < i_url and "secretKeyRef" in api[i_pw:i_url] and "$(POSTGRES_PASSWORD)" in api[i_url:i_url + 300])

    # 8. the chart-built Secret no longer carries a database URL
    sec = read(os.path.join(TPL, "secret.yaml"))
    check("secret.yaml: no DATABASE_URL key", not re.search(r"^\s*DATABASE_URL:", sec, re.M))

    # 9. compose refuses to start without POSTGRES_PASSWORD
    comp = yaml.safe_load(read(os.path.join(REPO, "docker-compose.yml")))
    v = get(comp, "services.postgres.environment.POSTGRES_PASSWORD")
    check("docker-compose: POSTGRES_PASSWORD is a required variable with no default",
          isinstance(v, str) and re.match(r"^\$\{POSTGRES_PASSWORD:\?[^}]+\}$", v))


def helm(*args):
    p = subprocess.run(["helm", "template", "rel", CHART] + list(args), capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def render():
    if shutil.which("helm") is None:
        print("UNRUN  helm is not on PATH -- the render checks did not run")
        return None
    if not os.path.isdir(os.path.join(CHART, "charts")):
        print("UNRUN  chart dependencies absent -- run `helm dependency build %s`" % CHART)
        return None
    fe = ["-f", os.path.join(CHART, "values-frontend.yaml")]
    be = ["-f", os.path.join(CHART, "values-backend.yaml")]
    named = ["--set", "minio.existingSecret=s-minio", "--set", "postgres.auth.existingSecret=s-pg"]
    n0 = len(results)
    rc, _, err = helm(*fe)
    check("render frontend, no Secrets named: refused, message names minio.existingSecret",
          rc != 0 and "minio.existingSecret is not set" in err)
    rc, _, err = helm(*(fe + ["--set", "minio.existingSecret=s-minio"]))
    check("render frontend, MinIO Secret only: refused, message names postgres.auth.existingSecret",
          rc != 0 and "postgres.auth.existingSecret is not set" in err)
    rc, _, err = helm(*(be))
    check("render backend, no Secret named: refused on postgres", rc != 0 and "postgres.auth.existingSecret is not set" in err)
    rc, out, err = helm(*(fe + named))
    check("render frontend, both named: renders", rc == 0, err[-300:])
    docs = [d for d in yaml.safe_load_all(out) if d]
    mdep = [d for d in docs if d.get("kind") == "Deployment" and "minio" in d["metadata"]["name"]]
    menv = str(mdep[0]["spec"]["template"]["spec"]["containers"][0].get("env")) if mdep else ""
    check("rendered MinIO Deployment reads root credentials from s-minio", "s-minio" in menv, menv[:200])
    adep = [d for d in docs if d.get("kind") == "Deployment" and d["metadata"]["name"].endswith("-api")]
    aenv = adep[0]["spec"]["template"]["spec"]["containers"][0].get("env", []) if adep else []
    names = [e["name"] for e in aenv]
    check("rendered API env: POSTGRES_PASSWORD from s-pg, then DATABASE_URL",
          names[:2] == ["POSTGRES_PASSWORD", "DATABASE_URL"]
          and aenv[0]["valueFrom"]["secretKeyRef"]["name"] == "s-pg")
    rc, _, err = helm(*(fe + named + ["--set", "minio.rootPassword=x"]))
    check("render with a literal minio.rootPassword: refused", rc != 0 and "set in values" in err)
    rc, _, err = helm(*(be + named + ["--set", "postgres.auth.password=x"]))
    check("render with a literal postgres.auth.password: refused", rc != 0 and "set in values" in err)
    return len(results) - n0


def main():
    static()
    n_static = len(results)
    n_render = render()
    failed = [n for n, ok in results if not ok]
    print("STATIC %d checks ran (expected %d)" % (n_static, EXPECTED_STATIC))
    if n_static != EXPECTED_STATIC:
        print("FAIL  static check count %d != %d" % (n_static, EXPECTED_STATIC))
        return 1
    if failed:
        print("FAILED: %d" % len(failed))
        return 1
    if n_render is None:
        print("RESULT static pass; render UNRUN (not a pass)")
        return 2
    print("RESULT all %d checks pass" % len(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
