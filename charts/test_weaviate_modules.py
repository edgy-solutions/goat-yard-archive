"""Weaviate runs no vectorizer module: assert the override and the code agree.

    python -B charts/test_weaviate_modules.py

Needs PyYAML. Reads source with ast; imports nothing from the project.
Skips baml_client/ (generated), virtualenvs, caches and test files.
See docs/notes/WEAVIATE_NO_VECTORIZER_MODULE.md.
"""
import ast
import os
import sys
import traceback

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERRIDE = os.path.join(ROOT, "charts", "weaviate-overrides", "values-transformers-cpu.yaml")
SCAN_DIRS = ("backend", "pipeline")
SKIP_DIRS = {"baml_client", ".venv", "venv", "__pycache__", "node_modules", ".git"}
EXPECTED_CHECKS = 8
MIN_CREATES = 4  # setup_weaviate_schema.py x2, copy_test_to_prod.py x2 at the time of writing


def source_files():
    out = []
    for top in SCAN_DIRS:
        for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, top)):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for f in filenames:
                if f.endswith(".py") and not f.startswith("test_") and not f.endswith("_test.py"):
                    out.append(os.path.join(dirpath, f))
    return sorted(out)


def dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def scan(tree):
    """Return (creates, bad_creates, near_text_uses, module_vectorizers) for one parsed file."""
    creates, bad, near, modvec = 0, [], [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("near_text", "with_near_text"):
            near.append(node.lineno)
        if isinstance(node, ast.Call):
            name = dotted(node.func)
            if name.endswith("collections.create"):
                creates += 1
                kw = {k.arg: k.value for k in node.keywords}
                v = kw.get("vectorizer_config")
                ok = isinstance(v, ast.Call) and dotted(v.func).endswith("Configure.Vectorizer.none") \
                    and "vector_config" not in kw and "vectorizer" not in kw
                if not ok:
                    bad.append(node.lineno)
            if (".Vectorizer." in name or ".NamedVectors." in name or ".Vectors." in name) \
                    and not name.endswith(".none"):
                modvec.append((node.lineno, name))
    return creates, bad, near, modvec


def scan_all():
    tot_creates, bad, near, modvec, files = 0, [], [], [], source_files()
    for p in files:
        with open(p, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=p)
        c, b, n, m = scan(tree)
        rel = os.path.relpath(p, ROOT)
        tot_creates += c
        bad += ["%s:%d" % (rel, l) for l in b]
        near += ["%s:%d" % (rel, l) for l in n]
        modvec += ["%s:%d %s" % (rel, l, nm) for l, nm in m]
    return files, tot_creates, bad, near, modvec


def load_override():
    with open(OVERRIDE, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def check_override_default_none():
    assert load_override()["default_vectorizer_module"] == "none"


def check_override_module_disabled():
    assert load_override()["modules"]["text2vec-transformers"]["enabled"] is False


def check_override_module_list():
    mods = [m.strip() for m in load_override()["env"]["ENABLE_MODULES"].split(",")]
    assert "backup-s3" in mods, mods
    assert not [m for m in mods if m.startswith(("text2vec", "multi2vec", "img2vec", "ref2vec"))], mods


def check_population_nonempty():
    files, creates, _, _, _ = scan_all()
    rels = {os.path.relpath(p, ROOT) for p in files}
    assert "backend/gill_search.py" in rels and "pipeline/scripts/setup_weaviate_schema.py" in rels, len(rels)
    assert not any("baml_client" in r for r in rels)
    assert creates >= MIN_CREATES, creates


def check_every_create_has_no_vectorizer():
    _, _, bad, _, _ = scan_all()
    assert not bad, bad


def check_no_near_text():
    _, _, _, near, _ = scan_all()
    assert not near, near


def check_no_module_vectorizer_config():
    _, _, _, _, modvec = scan_all()
    assert not modvec, modvec


def check_scanner_sees_planted_faults():
    planted = (
        "client.collections.create(name='X', vectorizer_config=Configure.Vectorizer.text2vec_transformers())\n"
        "client.collections.create(name='Y')\n"
        "client.collections.create(name='Z', vectorizer_config=Configure.Vectorizer.none())\n"
        "coll.query.near_text(query='grace')\n"
    )
    c, b, n, m = scan(ast.parse(planted))
    assert c == 3 and b == [1, 2] and n == [4], (c, b, n)
    assert m == [(1, "Configure.Vectorizer.text2vec_transformers")], m


if __name__ == "__main__":
    checks = [(k, v) for k, v in sorted(globals().items()) if k.startswith("check_") and callable(v)]
    if len(checks) != EXPECTED_CHECKS:
        print("expected %d checks, found %d" % (EXPECTED_CHECKS, len(checks)))
        sys.exit(1)
    failed = 0
    for name, fn in checks:
        try:
            fn()
            print("  PASS  %s" % name)
        except Exception:
            failed += 1
            print("  FAIL  %s" % name)
            traceback.print_exc()
    print("\n%d/%d passed" % (len(checks) - failed, len(checks)))
    sys.exit(1 if failed else 0)
