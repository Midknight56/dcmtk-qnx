#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 1
source scripts/lib/gate-lib.sh
gate_begin "DCMTK foundation"
gate_case H1 "Host queue and scan station contracts" make --no-print-directory -C tests/host test CXX="${HOST_CXX:-g++}"
gate_case T0 "Guest echo to host archive" bash scripts/skeleton.sh
gate_case T1 "Original port build error retained" grep -Em1 'error:|CMake Error|undefined reference|No rule to make target' evidence/before.txt
gate_todo T2 "Upstream tests pass per module"
gate_todo T3 "Cross and native test counts agree"
gate_todo T4 "Network exchanges and independent archive"
gate_todo T5 "1000 objects survive power and network cuts"
gate_todo T6 "Operator session from worklist to storage"
gate_todo T7 "Build recipe works from clean checkout"
gate_end
