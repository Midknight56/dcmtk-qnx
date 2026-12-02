#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$root/tests/target/base/common.sh"
prepare_row t3

modules='ofstd;oflog;oficonv;dcmdata'
programs=(ofstd_tests oficonv_tests dcmdata_tests)
build_cross base "$modules" OFF "${programs[@]}"
archive="$logs/source.tar.gz"
tar -czf "$archive" --exclude='./.git' -C "$source_dir" .

start_guest
remote=dcmtk-native
qvm ssh "$machine" "mkdir -p '$remote'"
qvm put "$machine" "$archive" "$remote/"
qvm ssh "$machine" "cd '$remote' && tar -xzf source.tar.gz"
QVM_TIMEOUT=1800 qvm ssh "$machine" \
    "cd '$remote' &&
     cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
     -DCMAKE_C_FLAGS=-D_QNX_SOURCE -DCMAKE_CXX_FLAGS=-D_QNX_SOURCE \
     -DCMAKE_C_STANDARD_LIBRARIES=-lsocket -DCMAKE_CXX_STANDARD_LIBRARIES=-lsocket \
     -DDCMTK_ENABLE_CHARSET_CONVERSION=oficonv -DDCMTK_WITH_ICONV=OFF \
     -DDCMTK_WITH_STDLIBC_ICONV=OFF -DDCMTK_WITH_OPENSSL=OFF \
     -DDCMTK_MODULES='$modules' ${optional_libraries[*]} &&
     cmake --build build --parallel 4 --target ${programs[*]}" >"$logs/native-build.log" 2>&1 || {
        echo "Could not build the T3 native test programs. See $logs/native-build.log" >&2
        exit 1
    }
bash "$root/cmake/test-cross.sh" "$machine" "$source_dir" "$remote/build/bin" "$cross_bin" "$logs" \
    2>&1 | tee "$logs/comparison.txt"
