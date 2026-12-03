#!/usr/bin/env bash
set -eo pipefail

root=$(cd -- "$(dirname -- "$0")/../../.." && pwd)
work="$HOME/build/dcmtk-qnx/11-W-qnx-events"
mkdir -p "$work"
source "$HOME/qnx800/qnxsdp-env.sh"
export DCMTK_BUILD_DIR=${DCMTK_BUILD_DIR:-"$work/x86_64"}

if [[ ! -f "$DCMTK_BUILD_DIR/bin/storescu" ]]; then
    DCMTK_BUILD_ROOT="$work" bash "$root/scripts/build-cross.sh" --modules storescu -- \
        '-DDCMTK_MODULES=ofstd;oflog;oficonv;dcmdata;dcmtls;dcmnet' \
        -DDCMTK_WITH_OPENSSL=OFF -DDCMTK_WITH_OPENJPEG=OFF -DDCMTK_WITH_PNG=OFF \
        -DDCMTK_WITH_TIFF=OFF -DDCMTK_WITH_XML=OFF -DDCMTK_WITH_ZLIB=OFF \
        -DDCMTK_WITH_SNDFILE=OFF -DDCMTK_WITH_WRAP=OFF >"$work/dcmtk.log" 2>&1 || {
            tail -25 "$work/dcmtk.log" >&2
            exit 1
        }
fi

out=${1:?pass the destination on the Linux disk}
mkdir -p "$out"
bash "$root/product/outbox/resmgr/build.sh" "$out/dicom-outboxd"
bash "$root/product/scanstation/build.sh" "$out/scanstation"
q++ -Vgcc_ntox86_64 -D_QNX_SOURCE -std=c++17 -Wall -Wextra -Werror -O2 \
    "$root/product/outbox/tests/resmgr/client.cpp" -o "$out/write-check"
q++ -Vgcc_ntox86_64 -D_QNX_SOURCE -std=c++17 -Wall -Wextra -Werror -O2 \
    "$root/tests/target/events/event-exit.cpp" -o "$out/event-exit"
source_tree=$(sed -n 's/^DCMTK_SOURCE_DIR:STATIC=//p' "$DCMTK_BUILD_DIR/CMakeCache.txt")
cp "$DCMTK_BUILD_DIR/bin/storescu" "$source_tree/dcmdata/data/dicom.dic" "$out/"
echo "Built outbox, station and two guest test clients"
