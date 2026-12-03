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
if [[ -z ${DCMTK_BUILD_DIR:-} ]]; then
    # No network build from an earlier row: build storescu for the guest here.
    work=${DCMTK_GATE_WORK:-$HOME/build/dcmtk-qnx}/capture-dcmtk
    mkdir -p "$work"
    export DCMTK_BUILD_DIR="$work/x86_64"
    if [[ ! -x $DCMTK_BUILD_DIR/bin/storescu ]]; then
        DCMTK_BUILD_ROOT="$work" bash "$root/scripts/build-cross.sh" --modules storescu --             '-DDCMTK_MODULES=ofstd;oflog;oficonv;dcmdata;dcmtls;dcmnet'             -DDCMTK_WITH_OPENSSL=OFF -DDCMTK_WITH_OPENJPEG=OFF -DDCMTK_WITH_PNG=OFF             -DDCMTK_WITH_TIFF=OFF -DDCMTK_WITH_XML=OFF -DDCMTK_WITH_ZLIB=OFF             -DDCMTK_WITH_SNDFILE=OFF -DDCMTK_WITH_WRAP=OFF >"$work/dcmtk.log" 2>&1 || {
                tail -25 "$work/dcmtk.log" >&2
                exit 1
            }
    fi
fi
exec python3 -B "$root/product/outbox/tests/capture/test.py" "$@"
