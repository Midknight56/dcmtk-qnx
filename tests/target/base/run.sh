#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)/tools:$PATH"

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
source "$root/tests/target/base/common.sh"
prepare_row t2-base

modules=(ofstd oficonv dcmdata)
build_cross base 'ofstd;oflog;oficonv;dcmdata' OFF "${modules[@]/%/_tests}"
archive="$logs/base.tar"
tar -cf "$archive" -C "$cross_bin" "${modules[@]/%/_tests}" \
    -C "$source_dir/oficonv/data" csmapper esdb \
    -C "$source_dir/dcmdata/data" dicom.dic private.dic \
    -C "$root/scripts" run-tests-on-target.sh

start_guest
remote=/tmp/dcmtk-base
qvm ssh "$machine" "mkdir -p '$remote'"
qvm put "$machine" "$archive" "$remote/"
QVM_TIMEOUT=600 qvm ssh "$machine" \
    "cd '$remote' && tar -xf base.tar && ulimit -c 0 &&
     LC_ALL=C DCMDICTPATH=dicom.dic:private.dic DCMICONVPATH=. \
     sh run-tests-on-target.sh . --exhaustive ${modules[*]}" 2>&1 | tee "$logs/suites.txt"
