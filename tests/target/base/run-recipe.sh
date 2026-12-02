#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
source "$root/tests/target/base/common.sh"
prepare_row t7
use_qnx_kit
start_guest

log="$logs/checks.txt"
if ! bash "$root/build-files/ports/dcmtk/test-t7.sh" "$machine" "$logs" >"$log" 2>&1 ||
    ! grep -Fq 'T7 PASS:' "$log"; then
    printf 'Could not complete the recipe checks. See %s\n' "$log" >&2
    exit 1
fi

printf '2 packages checked, order read, 4 echoes passed\n'
