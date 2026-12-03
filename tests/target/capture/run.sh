#!/usr/bin/env bash
set -eo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
if [[ -z ${QNX_TARGET:-} ]]; then
    source "$HOME/qnx800/qnxsdp-env.sh"
fi
if [[ -z ${DCMTK_BUILD_DIR:-} && -n ${DCMTK_GATE_WORK:-} &&
      -x $DCMTK_GATE_WORK/network/x86_64/bin/storescu ]]; then
    export DCMTK_BUILD_DIR="$DCMTK_GATE_WORK/network/x86_64"
fi
exec python3 -B "$root/product/outbox/tests/capture/test.py" "$@"
