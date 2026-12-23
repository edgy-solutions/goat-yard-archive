#!/bin/sh
# Run inside unshare -rn only. Usage: cases.sh VENV_PY TESTDIR FAKE_PY
PY=$1; T=$2; FAKE=$3
ip link set lo up
cd "$T/repo"
W="AMD Radeon RX 7900 XT (RADV NAVI31), discrete GPU"
L=evals/f19_span_timing
run() { # name lock old witness
  "$PY" -B -I $L/time_f19_b4.py --lock "$2" --old "$3" --new backend/query_expansion.py \
     --guard "$T/stub_guard.py" --witness "$4" --out "$T/out_$1" > "$T/$1.log" 2>&1
  echo "$1 rc=$?  $(tail -1 "$T/$1.log" | cut -c1-150)"
}
serve() { "$PY" -B -I "$FAKE" 18934 "$1" & SP=$!; sleep 1; }
stop() { kill $SP; wait $SP 2>/dev/null; }

run uncommitted $L/lock_uncommitted.json "$T/old.py" "$W"
run wrong_old $L/lock_ok.json "$T/wrong_old.py" "$W"
run no_witness $L/lock_ok.json "$T/old.py" "AMD Radeon (LLVMPIPE)"
run no_server $L/lock_ok.json "$T/old.py" "$W"
serve ok; run ok $L/lock_ok.json "$T/old.py" "$W"; run cap $L/lock_cap.json "$T/old.py" "$W"; stop
serve slow_canary; run slow_canary $L/lock_ok.json "$T/old.py" "$W"; stop
serve drop_digest; run drop_digest $L/lock_ok.json "$T/old.py" "$W"; stop
serve change_version; run change_version $L/lock_ok.json "$T/old.py" "$W"; stop
serve ok_backlog5; run ok_backlog5 $L/lock_ok.json "$T/old.py" "$W"; stop
serve fail_embeds; run fail_embeds $L/lock_ok.json "$T/old.py" "$W"; stop
