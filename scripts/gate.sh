#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 1
source scripts/lib/gate-lib.sh

DCMTK_GATE_WORK=$(realpath -m "${DCMTK_GATE_WORK:-$HOME/build/dcmtk-qnx/gate}") || exit 1
export DCMTK_GATE_WORK
case $DCMTK_GATE_WORK in
  /mnt/*|"$PWD"|"$PWD"/*)
    echo 'Set DCMTK_GATE_WORK to a folder on the Linux disk outside this checkout.' >&2
    exit 2
    ;;
esac
export DCMTK_BUILD_ROOT="${DCMTK_BUILD_ROOT:-$DCMTK_GATE_WORK/skeleton}"
export DCMTK_SOURCE_DIR="${DCMTK_SOURCE_DIR:-$DCMTK_GATE_WORK/skeleton/upstream}"
mkdir -p "$DCMTK_GATE_WORK" || exit 1
gate_logs=$(mktemp -d "$DCMTK_GATE_WORK/gate.XXXXXXXX") || exit 1
printf 'Gate logs: %s\n' "$gate_logs"

run_row() {
  local kind=$2 rc=0 bad summary log="$gate_logs/$1.txt"
  shift 2
  "$@" >"$log" 2>&1 || rc=$?
  if ((rc)); then
    bad=$(awk -F '\t' 'NF == 6 && $6 ~ /^(ERROR|FAIL|MISSING|SKIPPED)$/ {print $1 " " $6}' "$log" | paste -sd ',')
    if [[ -n $bad ]]; then
      printf '%s\n' "$bad"
    else
      awk '/[^[:space:]]/ {last = $0}
           /^(FAIL:|T5 FAIL:)/ {issue = $0}
           END {print (issue ? issue : last)}' "$log"
    fi
    return "$rc"
  fi
  case $kind in
    modules)
      awk -F '\t' '$6 == "PASS" && NF == 6 {passed += $2; run += $3}
        END {printf "%d of %d passed\n", passed, run; if (!run || passed != run) exit 1}' "$log"
      ;;
    comparisons)
      awk '/^native [[:alnum:]]+: [0-9]+ passed, [0-9]+ run\.$/ {passed += $3; run += $5}
        END {printf "%d of %d matched and passed on both builds\n", passed, run
             if (!run || passed != run) exit 1}' "$log"
      ;;
    exchanges)
      summary=$(grep -c '^PASS:' "$log")
      printf '%s of 7 passed\n' "$summary"
      [[ $summary == 7 ]]
      ;;
    outbox)
      grep -m1 '^PASS: 1000 of 1000 objects through /dev/dicom/outbox' "$log"
      ;;
  esac
}

print_t2() {
  printf '\n## T2 module counts\n\n'
  printf '| Module | Passed | Run | Result | Source |\n| --- | --- | --- | --- | --- |\n'
  print_modules "$gate_logs/t2-base.txt" upstream ofstd oficonv dcmdata
  print_modules "$gate_logs/t2-image.txt" 'our checks' dcmimgle dcmimage dcmjpeg dcmjpls
  print_modules "$gate_logs/t2-network.txt" upstream dcmnet dcmtls dcmqrdb dcmwlm
}

print_modules() {
  local log=$1 kind=$2
  shift 2
  awk -F '\t' -v modules="$*" -v kind="$kind" '
    BEGIN {count = split(modules, module, " ")}
    NF == 6 {passed[$1] = $2; run[$1] = $3; result[$1] = $6}
    END {
      for (i = 1; i <= count; i++) {
        name = module[i]
        printf "| %s | %s | %s | %s | %s |\n", name,
          (name in passed ? passed[name] : "-"),
          (name in run ? run[name] : "-"),
          (name in result ? result[name] : "No result"), kind
      }
    }' "$log"
}

# Save the whole output in the gate logs and repeat the last PASS line at the end,
# so the table shows the result, not a cleanup line.
last_pass() {
  local out rc log="$gate_logs/$1.txt"
  shift
  out=$("$@" 2>&1); rc=$?
  printf '%s
' "$out" >"$log"
  printf '%s\n' "$out"
  printf '%s\n' "$out" | grep -E '^PASS|test passed' | tail -1
  return "$rc"
}

gate_begin "DCMTK foundation"
gate_case H1 "Host queue and scan station contracts" make --no-print-directory -C tests/host test CXX="${HOST_CXX:-g++}"
gate_case T0 "Guest echo to host archive" bash scripts/skeleton.sh
gate_case T1 "Original port build error retained" grep -Em1 'error:|CMake Error|undefined reference|No rule to make target' evidence/before.txt
gate_case 'T2 base' "Base module suites" run_row t2-base modules bash tests/target/base/run.sh
gate_case 'T2 image' "Image checks" run_row t2-image modules bash tests/target/port-image/run.sh
gate_case 'T2 network' "Network module suites" run_row t2-network modules bash tests/target/dcmtk-network/run.sh t2
gate_case T3 "Cross and native test counts agree" run_row t3 comparisons bash cmake/run.sh
gate_case T4 "Network exchanges and independent archive" run_row t4 exchanges bash tests/target/dcmtk-network/run.sh t4
if [[ -f product/outbox/tests/t5.py ]]; then
  gate_case T5 "1000 objects survive power and network cuts" run_row t5 outbox bash tests/target/base/run-outbox.sh
else
  gate_todo T5 "1000 objects survive power and network cuts"
fi
gate_case T6 "Operator session from worklist to storage" bash tests/target/base/run-scanstation.sh
gate_case T7 "Build recipe works from clean checkout" bash tests/target/base/run-recipe.sh
# T8 measures timing. Set TIMING_LOCK to a lock file to keep other timing runs off the PC while it runs.
gate_case T8 "Capture keeps 100 frames a second while the outbox retries" last_pass t8 ${TIMING_LOCK:+flock "$TIMING_LOCK"} bash tests/target/capture/run.sh --seconds 300 --guest "${GUEST_PREFIX:-dcmtk-gate}-t8-1"
gate_case T9 "Stations get archive results as pulses, no polling" last_pass t9 python3 -B tests/target/events/test.py
gate_case T10 "Outbox starts at boot as qnxuser and refuses other users" last_pass t10 python3 -B tests/target/boot/test.py
mkdir -p evidence || exit 1
t2_table="evidence/gate-t2-${gate_logs##*.}.md"
print_t2 | tee "$t2_table"
printf '\nT2 evidence: %s\n\n' "$t2_table"
gate_end
