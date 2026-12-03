#!/usr/bin/env bash
set -euo pipefail

: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
out=${1:?pass the output path for scanstation}
src=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
dcmtk=${DCMTK_BUILD_DIR:-"$HOME/build/dcmtk-qnx/port-c/build"}
upstream=$(sed -n 's/^DCMTK_SOURCE_DIR:STATIC=//p' "$dcmtk/CMakeCache.txt")
[[ -d "$upstream/dcmdata/libi2d" ]] || { printf 'Set DCMTK_BUILD_DIR to the guest build.\n' >&2; exit 1; }

includes=(-I "$dcmtk/config/include")
for module in dcmnet dcmdata oflog ofstd oficonv; do
    includes+=(-I "$upstream/$module/include")
done

sources=("$upstream/dcmdata/libi2d/"{i2d,i2dbmps,i2doutpl,i2dplsc}.cc)
libs=("$dcmtk/lib/"{libdcmnet,libdcmdata,liboflog,libofstd,liboficonv}.a)
if grep -q '^#define WITH_LIBXML' "$dcmtk/config/include/dcmtk/config/osconfig.h"; then
    sources+=("$upstream/dcmdata/libdcxml/xml2dcm.cc")
    libs+=(-lxml2)
fi

exec q++ -Vgcc_ntox86_64 -D_QNX_SOURCE -std=c++17 -Wall -Wextra -Werror -O2 \
    "${includes[@]}" "$src/scanstation.cpp" "${sources[@]}" "${libs[@]}" -lz -lsocket -o "$out"
