#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)/tools:$PATH"

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
source "$root/tests/target/base/common.sh"
prepare_row t2-image

modules='ofstd;oflog;oficonv;dcmdata;dcmimgle;dcmimage;dcmjpeg;dcmjpls;dcmapps'
tools=(dcm2pnm dcm2img dcmcjpeg dcmdjpeg dcmcjpls dcmdjpls)
build_cross image "$modules" OFF "${tools[@]}" dcmdump
host_build="$work/image/host"
(
    flock 9
    cmake -S "$source_dir" -B "$host_build" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
        -DDCMTK_ENABLE_CHARSET_CONVERSION=oficonv -DDCMTK_WITH_OPENSSL=OFF \
        "-DDCMTK_MODULES=$modules" "${optional_libraries[@]}"
    cmake --build "$host_build" --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-4}" \
        --target "${tools[@]}" img2dcm
) 9>"$work/build.lock" >"$logs/host-build.log" 2>&1 || {
    echo "Could not build the image reference programs. See $logs/host-build.log" >&2
    exit 1
}
stage="$logs/stage"
DCMDICTPATH="$source_dir/dcmdata/data/dicom.dic" \
    bash "$root/tests/target/port-image/stage.sh" "$host_build/bin" "$cross_bin" "$stage" \
    >"$logs/stage.log" 2>&1 || {
        echo "Could not stage the image checks. See $logs/stage.log" >&2
        exit 1
    }

cp "$root/scripts/run-tests-on-target.sh" "$source_dir/dcmdata/data/dicom.dic" "$stage/"
archive="$logs/image.tar"
tar -cf "$archive" -C "$stage" .

start_guest
remote=/tmp/dcmtk-image
qvm ssh "$machine" "mkdir -p '$remote'"
qvm put "$machine" "$archive" "$remote/"
QVM_TIMEOUT=600 qvm ssh "$machine" \
    "cd '$remote' && tar -xf image.tar &&
     DCMDICTPATH=dicom.dic sh run-tests-on-target.sh . --exhaustive dcmimgle dcmimage dcmjpeg dcmjpls" \
    2>&1 | tee "$logs/suites.txt"
