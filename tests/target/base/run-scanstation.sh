#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
source "$root/tests/target/base/common.sh"
prepare_row t6

build_cross scanstation 'ofstd;oflog;oficonv;dcmdata;dcmtls;dcmnet' OFF storescu
export DCMTK_BUILD_DIR="${cross_bin%/bin}"
export SCANSTATION_TEST_GUEST="$machine" SCANSTATION_TEST_WORK="$logs"
unset TAGGER_MODEL
watch_guest

run_check() {
    local name=$1 expected=$2 log="$logs/$1.txt" count
    if ! python3 -Bu - "$root/product/scanstation/tests/$name.py" >"$log" 2>&1 <<'PY'
import importlib.util
import os
from pathlib import Path
import signal
import sys

path = Path(sys.argv[1])
sys.path.insert(0, str(path.parent))
import t6

signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
t6.BUILD = Path(os.environ["SCANSTATION_TEST_WORK"])
t6.MACHINE = os.environ["SCANSTATION_TEST_GUEST"]

if path.stem == "t6-tagger":
    spec = importlib.util.spec_from_file_location("tagger_check", path)
    tagger = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tagger)
    tagger.BUILD = t6.BUILD
    tagger.MACHINE = t6.MACHINE
    t6.REMOTE = tagger.REMOTE
    t6.exercise = tagger.exercise

t6.main()
PY
    then
        printf 'Could not complete %s. See %s\n' "$name" "$log" >&2
        return 1
    fi
    count=$(grep -c '^PASS:' "$log") || count=0
    if [[ $count != "$expected" ]] || ! grep -Fxq 'T6 passed' "$log"; then
        printf 'Expected %s passing checks for %s. See %s\n' "$expected" "$name" "$log" >&2
        return 1
    fi
}

run_check t6 3
run_check t6-tagger 4
printf '3 session checks and 4 tagger checks passed\n'
