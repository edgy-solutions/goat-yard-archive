#!/usr/bin/env bash
# Test for .githooks/pre-commit. Every case is a real `git commit` in a throwaway repo.
#
# usage: .githooks/test_pre_commit.sh [path/to/pre-commit]
#   The default is the pre-commit beside this script. Pass another copy to test that copy.
#   Mutation proof: pass the hook from before the rename fix, and the RENAME cases must FAIL.
#
# The throwaway repo is made with mktemp and removed on exit. Nothing is written to this repo.
# Exits 0 only if every case passes AND the number of cases run equals EXPECTED.
# A short count means the script stopped early, and that is a failure.
set -u
EXPECTED=34

here=$(cd "$(dirname "$0")" && pwd)
HOOK=${1:-$here/pre-commit}
[ -f "$HOOK" ] || { echo "no hook at $HOOK" >&2; exit 2; }
HOOK=$(cd "$(dirname "$HOOK")" && pwd)/$(basename "$HOOK")

T=$(mktemp -d) || exit 2
trap 'rm -rf "$T"' EXIT
mkdir "$T/hooks" "$T/repo"
cp "$HOOK" "$T/hooks/pre-commit" && chmod +x "$T/hooks/pre-commit"
R=$T/repo
cd "$R" || exit 2

git init -q -b main .
git config user.name hook-test
git config user.email hook-test@invalid
git config commit.gpgsign false

png() { printf '\211PNG\r\n\032\n\000\000\000\rIHDR\000\000' > "$1"; }

# Baseline, committed before the hook is switched on.
mkdir -p pipeline/models pipeline/reextract pipeline/body pipeline/scripts src frontend docs
echo '{"a": 1}'     > pipeline/models/optimized.json
echo 'x = 1'        > pipeline/reextract/keep.py
echo 'y = 2'        > src/notes.py
echo 'note'         > docs/old.md
png frontend/logo.png
git add pipeline/models/optimized.json pipeline/reextract/keep.py src/notes.py docs/old.md frontend/logo.png && git commit -q -m baseline || exit 2
git config core.hooksPath "$T/hooks"
BASE=$(git rev-parse HEAD)

ran=0; failed=0
case_() { # expect desc cmd...
  local expect=$1 desc=$2; shift 2
  git reset -q --hard "$BASE"; git clean -qfdx -e .venv
  # git clean removes empty folders, so every case makes the folders it writes into.
  ( eval "$@" ) >/dev/null 2>&1
  ran=$((ran + 1))
  # A case that staged nothing tests nothing: a failed commit must not count as a refusal.
  if git diff --cached --quiet; then
    echo "FAIL expect=$expect got=NOTHING-STAGED $desc"; failed=$((failed + 1)); return
  fi
  local out got
  out=$(PATH=${COMMIT_PATH:-$PATH} git commit -q -m "test: $desc" 2>&1)
  if [ "$(git rev-parse HEAD)" != "$BASE" ]; then got=ALLOW
  elif printf '%s\n' "$out" | grep -q 'COMMIT REFUSED'; then
    got=REFUSE
    # REASON, when set, must appear in the refusal: a refusal for another reason is not a pass.
    if [ -n "${REASON:-}" ] && ! printf '%s\n' "$out" | grep -qF -- "$REASON"; then got=REFUSE-OTHER-REASON; fi
  else got=ERROR; fi   # the commit failed, but not by this hook's refusal
  if [ "$got" = "$expect" ]; then echo "PASS expect=$expect $desc"
  else echo "FAIL expect=$expect got=$got $desc"; failed=$((failed + 1)); fi
}

echo "-- rule 1: data extensions under pipeline/(reextract|body|geometry)/"
case_ REFUSE "add pipeline/reextract/out.json"  'echo {} > pipeline/reextract/out.json && git add -f pipeline/reextract/out.json'
case_ REFUSE "add pipeline/body/run.jsonl"      'mkdir -p pipeline/body && echo {} > pipeline/body/run.jsonl && git add -f pipeline/body/run.jsonl'
case_ REFUSE "add pipeline/geometry/notes.md"   'mkdir -p pipeline/geometry && echo x > pipeline/geometry/notes.md && git add -f pipeline/geometry/notes.md'
case_ REFUSE "add pipeline/reextract/c.html"    'echo x > pipeline/reextract/c.html && git add -f pipeline/reextract/c.html'
case_ REFUSE "add pipeline/body/x.txt"         'mkdir -p pipeline/body && echo x > pipeline/body/x.txt && git add -f pipeline/body/x.txt'
echo "-- rule 2: a path naming a private data directory"
case_ REFUSE "add body_shadow_vol1/probe.py"    'mkdir -p body_shadow_vol1 && echo x > body_shadow_vol1/probe.py && git add -f body_shadow_vol1/probe.py'
case_ REFUSE "add scripts/reextract_vol7/a.py"  'mkdir -p scripts/reextract_vol7 && echo x > scripts/reextract_vol7/a.py && git add -f scripts/reextract_vol7/a.py'
case_ REFUSE "add truthset_review/a.py"         'mkdir -p truthset_review && echo x > truthset_review/a.py && git add -f truthset_review/a.py'
case_ REFUSE "add docs/audits/cards/c.py"       'mkdir -p docs/audits/cards && echo x > docs/audits/cards/c.py && git add -f docs/audits/cards/c.py'
case_ REFUSE "add data/commentary/v1.py"        'mkdir -p data/commentary && echo x > data/commentary/v1.py && git add -f data/commentary/v1.py'
case_ REFUSE "add x/dr-voluminous/y.py"         'mkdir -p x/dr-voluminous && echo x > x/dr-voluminous/y.py && git add -f x/dr-voluminous/y.py'
echo "-- rule 3: a new binary outside frontend/"
case_ REFUSE "add docs/scan.png (binary)"       'png docs/scan.png && git add -f docs/scan.png'
case_ REFUSE "add pipeline/scripts/b.bin"       'mkdir -p pipeline/scripts && png pipeline/scripts/b.bin && git add -f pipeline/scripts/b.bin'
echo "-- renames: each rule must see a file that arrives by git mv"
case_ REFUSE "RENAME pipeline/models/optimized.json -> pipeline/reextract/ (rule 1)" 'git mv pipeline/models/optimized.json pipeline/reextract/optimized.json'
case_ REFUSE "RENAME+EDIT pipeline/models/optimized.json -> pipeline/body/ (rule 1)" 'mkdir -p pipeline/body && git mv pipeline/models/optimized.json pipeline/body/o.json && echo "{\"a\": 1, \"b\": 2}" > pipeline/body/o.json && git add pipeline/body/o.json'
case_ REFUSE "RENAME docs/old.md -> pipeline/geometry/old.md (rule 1)"   'mkdir -p pipeline/geometry && git mv docs/old.md pipeline/geometry/old.md'
case_ REFUSE "RENAME src/notes.py -> body_shadow_vol1/notes.py (rule 2)" 'mkdir -p body_shadow_vol1 && git mv src/notes.py body_shadow_vol1/notes.py'
case_ REFUSE "RENAME src/ -> commentary/ (rule 2, directory move)"      'git mv src commentary'
case_ REFUSE "RENAME frontend/logo.png -> docs/logo.png (rule 3)"       'git mv frontend/logo.png docs/logo.png'
echo "-- allowed: the wall must admit code"
case_ ALLOW  "add pipeline/body/new_module.py"  'mkdir -p pipeline/body && echo "x=1" > pipeline/body/new_module.py && git add pipeline/body/new_module.py'
case_ ALLOW  "add pipeline/reextract/p.yaml"    'echo "a: 1" > pipeline/reextract/p.yaml && git add pipeline/reextract/p.yaml'
case_ ALLOW  "add frontend/public/icon.png"     'mkdir -p frontend/public && png frontend/public/icon.png && git add -f frontend/public/icon.png'
case_ ALLOW  "add docs/notes.md"                'echo x > docs/notes.md && git add docs/notes.md'
case_ ALLOW  "RENAME pipeline/reextract/keep.py -> pipeline/reextract/kept.py" 'git mv pipeline/reextract/keep.py pipeline/reextract/kept.py'
case_ ALLOW  "RENAME frontend/logo.png -> frontend/img/logo.png"         'mkdir -p frontend/img && git mv frontend/logo.png frontend/img/logo.png'
case_ ALLOW  "RENAME pipeline/models/optimized.json -> pipeline/models/o2.json" 'git mv pipeline/models/optimized.json pipeline/models/o2.json'

echo "-- Python steps: the project's uv .venv, or a loud refusal (never python3 from PATH)"
# A stand-in for Lane B's ratchet: it records which interpreter ran it, and refuses on a flag.
# Every uv call here is offline. Needs uv, with CPython 3.11.1 and 3.11.18 already installed.
command -v uv >/dev/null 2>&1 || { echo "FAIL: uv not on PATH, so the Python-step cases cannot run"; exit 1; }
export UV_OFFLINE=1 HOOKTEST_RAN_UNDER=$T/ran_under HOOKTEST_FAIL=$T/ratchet_fail
git reset -q --hard "$BASE"; git clean -qfdx
printf '[project]\nname = "hooktest"\nversion = "0"\nrequires-python = ">=3.11"\ndependencies = []\n' > pyproject.toml
cat > pipeline/reextract/hebrew_span_ceiling.py <<'PY'
import os, sys
open(os.environ["HOOKTEST_RAN_UNDER"], "w").write(sys.prefix)
if os.path.exists(os.environ["HOOKTEST_FAIL"]):
    print("COMMIT REFUSED (test stand-in for the ratchet)")
    sys.exit(1)
PY
uv lock -q --python 3.11.1 && uv sync -q --frozen --python 3.11.1 || { echo "FAIL: could not build the test .venv"; exit 1; }
git add pyproject.toml uv.lock pipeline/reextract/hebrew_span_ceiling.py
git commit -q -m "baseline with a ratchet stand-in" || { echo "FAIL: baseline commit with the stand-in was refused"; exit 1; }
BASE=$(git rev-parse HEAD)
check_() { # desc test-expression...
  local desc=$1; shift; ran=$((ran + 1))
  if eval "$@"; then echo "PASS $desc"; else echo "FAIL $desc"; failed=$((failed + 1)); fi
}
NOUV_PATH=$(dirname "$(command -v git)"):/bin   # git and the system python3, no uv

rm -f "$T/ran_under"
case_ ALLOW  "Python step runs, staged code commits"    'echo "x=1" > pipeline/reextract/a.py && git add pipeline/reextract/a.py'
check_       "the Python step ran in the project .venv"  '[ "$(cat "$T/ran_under" 2>/dev/null)" = "$R/.venv" ]'
touch "$T/ratchet_fail"
REASON="test stand-in" case_ REFUSE "the Python step refuses, the commit is refused" 'echo "x=1" > pipeline/reextract/a.py && git add pipeline/reextract/a.py'
rm -f "$T/ratchet_fail"
COMMIT_PATH=$NOUV_PATH REASON="uv is not on PATH" case_ REFUSE "uv not on PATH (system python3 present): refused" 'echo "x=1" > pipeline/reextract/a.py && git add pipeline/reextract/a.py'
mv .venv "$T/venv.good"
REASON="has no .venv" case_ REFUSE "no .venv: refused"                       'echo "x=1" > pipeline/reextract/a.py && git add pipeline/reextract/a.py'
check_       "the hook did not create a .venv"         '[ ! -e .venv ]'
uv venv -q --python 3.11.18 .venv >/dev/null 2>&1
check_       "setup: a .venv on 3.11.18 exists"        '[ "$(.venv/bin/python -c "import sys; print(sys.version.split()[0])" 2>/dev/null)" = 3.11.18 ]'
REASON="not 3.11.1" case_ REFUSE ".venv on 3.11.18, not 3.11.1: refused"   'echo "x=1" > pipeline/reextract/a.py && git add pipeline/reextract/a.py'
rm -rf .venv && mv "$T/venv.good" .venv

echo "ran=$ran expected=$EXPECTED failed=$failed"
[ "$ran" -eq "$EXPECTED" ] || { echo "FAIL: case count $ran != $EXPECTED"; exit 1; }
[ "$failed" -eq 0 ] || exit 1
echo "ALL PASS"
