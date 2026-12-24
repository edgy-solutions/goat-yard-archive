"""F35: USFM_TO_FULL in build_bible_index.py must hold all 66 books and equal
usfm_to_book_name in get_md.py. Plain script: PASS/FAIL per check, exit 1 on failure.

Neither module is imported; both dict literals are read from source with ast.
Optional argv[1] overrides the build_bible_index.py path (used for mutation checks).
"""
import ast
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "build_bible_index.py"
GET_MD = HERE / "get_md.py"
BASE_REV = "a617c64"
EXPECTED_CHECKS = 4

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ((" -- " + detail) if (detail and not ok) else ""))


def extract_dict(path, var):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            if any(isinstance(t, ast.Name) and t.id == var for t in node.targets):
                return ast.literal_eval(node.value)
    raise ValueError(f"{var} not found in {path}")


def old_table():
    r = subprocess.run(
        ["git", "-C", str(HERE), "show", f"{BASE_REV}:pipeline/scripts/build_bible_index.py"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError("git show failed: " + r.stderr.strip())
    tree = ast.parse(r.stdout)
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            if any(isinstance(t, ast.Name) and t.id == "USFM_TO_FULL" for t in node.targets):
                return ast.literal_eval(node.value)
    raise ValueError("USFM_TO_FULL not found in old revision")


new = extract_dict(BUILD, "USFM_TO_FULL")
ref = extract_dict(GET_MD, "usfm_to_book_name")

check("tables_equal_get_md", new == ref,
      f"only in build: {sorted(set(new.items()) - set(ref.items()))}; only in get_md: {sorted(set(ref.items()) - set(new.items()))}")
check("has_66_entries", len(new) == 66, f"got {len(new)}")

try:
    old = old_table()
    changed = {k: (v, new.get(k)) for k, v in old.items() if new.get(k) != v}
    check("old_32_entries_unchanged", len(old) == 32 and not changed,
          f"old has {len(old)} entries; changed/missing: {changed}")
except Exception as e:  # git unavailable or revision missing: a failure, not a skip
    check("old_32_entries_unchanged", False, f"git not usable: {e}")

names = list(new.values())
dups = sorted({n for n in names if names.count(n) > 1})
check("no_shared_names", not dups, f"shared names: {dups}")

assert len(results) == EXPECTED_CHECKS, f"ran {len(results)} checks, expected {EXPECTED_CHECKS}"
fails = results.count(False)
print(f"{len(results)} checks, {fails} failures")
sys.exit(1 if fails else 0)
