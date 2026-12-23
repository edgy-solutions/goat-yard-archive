#!/bin/sh
# Build a throwaway git repo holding the base and fixed query_expansion.py, the timing script and test locks.
# Usage: setup.sh WORKTREE OUTDIR (OUTDIR must not exist)
set -eu
W=$1; T=$2
mkdir "$T"; mkdir "$T/repo"; mkdir "$T/repo/backend"; mkdir -p "$T/repo/evals/f19_span_timing"
cd "$T/repo"
git init -q
git -C "$W" show a617c64:backend/query_expansion.py > backend/query_expansion.py
git add backend/query_expansion.py
git -c user.name=t -c user.email=t@t commit -q -m base
BASE=$(git rev-parse --short HEAD)
cp "$W/backend/query_expansion.py" backend/query_expansion.py
cp "$W/evals/f19_span_timing/time_f19_b4.py" evals/f19_span_timing/
git -C "$W" show a617c64:backend/query_expansion.py > "$T/old.py"
cp "$T/old.py" "$T/wrong_old.py"; printf '\n# changed\n' >> "$T/wrong_old.py"
# Test locks: the real lock with the scratch base commit; one with a low call cap.
node -e '
const fs=require("fs"); const [src,base,dir]=process.argv.slice(1);
const L=JSON.parse(fs.readFileSync(src,"utf8")); L.base_commit=base;
fs.writeFileSync(dir+"/lock_ok.json", JSON.stringify(L,null,1)+"\n");
L.max_embed_calls=500; fs.writeFileSync(dir+"/lock_cap.json", JSON.stringify(L,null,1)+"\n");
L.max_embed_calls=0; fs.writeFileSync(dir+"/lock_cap0.json", JSON.stringify(L,null,1)+"\n");
L.max_embed_calls=3; fs.writeFileSync(dir+"/lock_cap3.json", JSON.stringify(L,null,1)+"\n");
' "$W/evals/f19_span_timing/RUN_LOCK_F19_B4.json" "$BASE" evals/f19_span_timing
printf 'tracked\n' > evals/f19_span_timing/tracked_note.txt
git add backend/query_expansion.py evals/f19_span_timing/time_f19_b4.py evals/f19_span_timing/lock_ok.json evals/f19_span_timing/lock_cap.json evals/f19_span_timing/lock_cap0.json evals/f19_span_timing/lock_cap3.json evals/f19_span_timing/tracked_note.txt
git -c user.name=t -c user.email=t@t commit -q -m fix
cp evals/f19_span_timing/lock_ok.json evals/f19_span_timing/lock_uncommitted.json
printf 'def endpoint_for_id(i):\n    assert i == "B4"\n    return "http://127.0.0.1:18934"\n' > "$T/stub_guard.py"
printf 'def endpoint_for_id(i):\n    assert i == "B4"\n    return ""\n' > "$T/stub_guard_empty.py"
echo "setup ok base=$BASE"
