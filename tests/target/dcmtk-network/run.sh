#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)/tools:$PATH"

case ${1:-} in
    t2) row=t2-network ;;
    t4) row=t4 ;;
    *) echo 'Usage: bash tests/target/dcmtk-network/run.sh t2|t4' >&2; exit 2 ;;
esac

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
source "$root/tests/target/base/common.sh"
prepare_row "$row"

if [[ $1 == t2 ]]; then
    programs=(dcmnet_tests dcmtls_tests dcmqrdb_tests dcmwlm_tests storescu)
else
    programs=(echoscu storescu findscu movescu dcmqrscp)
fi
build_cross network 'ofstd;oflog;oficonv;dcmdata;dcmnet;dcmtls;dcmqrdb;dcmwlm' ON "${programs[@]}"

start_guest
bin=$(qvm ssh "$machine" pwd)/network-bin
qvm ssh "$machine" mkdir -p "$bin"
files=()
for program in "${programs[@]}"; do files+=("$cross_bin/$program"); done
qvm put "$machine" "${files[@]}" "$source_dir/dcmdata/data/dicom.dic" "$bin/"
qvm ssh "$machine" "cd '$bin' && chmod +x ${programs[*]}"
# The archive runs on Linux and needs the host OpenSSL installation.
PATH="/usr/bin:/bin:$PATH" bash "$root/tests/target/dcmtk-network/check.sh" "$1" "$machine" "$bin" \
    2>&1 | tee "$logs/checks.txt"
