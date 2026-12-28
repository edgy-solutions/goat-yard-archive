#!/bin/sh
# Run inside unshare -rn only. Usage: cases.sh VENV_PY TESTDIR FAKE_PY
PY=$1; T=$2; FAKE=$3
ip link set lo up
cd "$T/repo"
W="AMD Radeon RX 7900 XT (RADV NAVI31), discrete GPU"
L=evals/f19_span_timing
# CD-1, CD-2, CF-B1: the fake server's address must appear in no output. Counted as occurrences, apart: the bare
# host, and the bare port as a whole number (not inside 0.18934906 or 118934).
count() { # files... -> "host=N port=N"
  h=$(cat "$@" 2>/dev/null | grep -F -o "127.0.0.1" | wc -l)
  p=$(cat "$@" 2>/dev/null | grep -E -o '(^|[^0-9.])18934([^0-9.]|$)' | wc -l)
  echo "host=$h port=$p"
}
run() { # name lock old witness [guard]
  "$PY" -B -I $L/time_f19_b4.py --lock "$2" --old "$3" --new backend/query_expansion.py \
     --guard "${5:-$T/stub_guard.py}" --witness "$4" --out "$T/out_$1" > "$T/$1.log" 2>&1
  rc=$?
  echo "$1 rc=$rc leak $(count "$T/$1.log" "$T/out_$1"/*.json)  $(tail -1 "$T/$1.log" | cut -c1-150)"
}
# Positive control for the count itself: a URL, a split (host, port) pair, and two numbers that only contain the port.
printf 'http://127.0.0.1:18934/api x\n(%s, 18934) 0.18934906 118934\n' "'127.0.0.1'" > "$T/leak_control.txt"
echo "leak_control $(count "$T/leak_control.txt")  (must be host=2 port=2)"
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
serve tags_500; run tags_500 $L/lock_ok.json "$T/old.py" "$W"; stop
serve canary_500; run canary_500 $L/lock_ok.json "$T/old.py" "$W"; stop
serve ok; run cap_in_canary $L/lock_cap0.json "$T/old.py" "$W"
run cap_in_init $L/lock_cap3.json "$T/old.py" "$W"
run empty_guard $L/lock_ok.json "$T/old.py" "$W" "$T/stub_guard_empty.py"
printf 'changed\n' >> $L/tracked_note.txt; run dirty $L/lock_ok.json "$T/old.py" "$W"; git checkout -q -- $L/tracked_note.txt; stop
serve echo_addr; run echo_addr $L/lock_ok.json "$T/old.py" "$W"; stop
# CX: crashes are run faults (rc 2), never rc 1 "ran, degraded"
serve version_not_json; run version_not_json $L/lock_ok.json "$T/old.py" "$W"; stop
serve duration_str; run duration_str $L/lock_ok.json "$T/old.py" "$W"; stop
mkdir "$T/out_out_exists"; serve ok; run out_exists $L/lock_ok.json "$T/old.py" "$W"; stop
