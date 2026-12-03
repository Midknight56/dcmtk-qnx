#!/usr/bin/env bash
set -euo pipefail

: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
out=${1:?pass the output path for dicom-outboxd}
src=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
dcmtk=${DCMTK_BUILD_DIR:-"$HOME/build/dcmtk-qnx/port-c/build"}
upstream=$(sed -n 's/^DCMTK_SOURCE_DIR:STATIC=//p' "$dcmtk/CMakeCache.txt")
[[ -d "$upstream/dcmdata/include" ]] || { printf 'Build DCMTK first. Set DCMTK_BUILD_DIR to its guest build.\n' >&2; exit 1; }

includes=(-I "$dcmtk/config/include")
for module in dcmdata oflog ofstd oficonv; do
    includes+=(-I "$upstream/$module/include")
done

exec q++ -Vgcc_ntox86_64 -D_QNX_SOURCE -std=c++17 -Wall -Wextra -Werror -O2 \
    "${includes[@]}" "$src/daemon.cpp" "$src/protocol.cpp" "$src/../disk_outbox.cpp" \
    "$dcmtk/lib/libdcmdata.a" "$dcmtk/lib/liboflog.a" "$dcmtk/lib/libofstd.a" \
    "$dcmtk/lib/liboficonv.a" -lz -lsocket -o "$out"
