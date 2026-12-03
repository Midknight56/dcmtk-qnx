#!/usr/bin/env bash
set -eo pipefail

probe_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
work_dir=~/build/dcmtk-qnx/sol-b
source ~/qnx800/qnxsdp-env.sh

case "${1:-}" in
  before)
    # Use the same compilers without the toolchain file or run answers.
    toolchain=(
      -DCMAKE_SYSTEM_NAME=QNX
      -DCMAKE_SYSTEM_PROCESSOR=x86_64
      -DCMAKE_C_COMPILER="$QNX_HOST/usr/bin/qcc"
      -DCMAKE_CXX_COMPILER="$QNX_HOST/usr/bin/q++"
      -DCMAKE_C_COMPILER_TARGET=gcc_ntox86_64
      -DCMAKE_CXX_COMPILER_TARGET=gcc_ntox86_64_cxx
      -DCMAKE_FIND_ROOT_PATH="$QNX_TARGET"
      -DCMAKE_FIND_ROOT_PATH_MODE_PROGRAM=NEVER
      -DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=ONLY
      -DCMAKE_FIND_ROOT_PATH_MODE_INCLUDE=ONLY
      -DCMAKE_FIND_ROOT_PATH_MODE_PACKAGE=ONLY
    )
    ;;
  after)
    toolchain=(-DCMAKE_TOOLCHAIN_FILE="$probe_dir/qnx-x86_64.cmake"
               -C "$probe_dir/answers.cmake")
    ;;
  *)
    printf 'Usage: bash %s before|after\n' "$0" >&2
    exit 2
    ;;
esac

build_dir="$work_dir/build-$1"
cmake --fresh -S "$work_dir/upstream" -B "$build_dir" -G Ninja "${toolchain[@]}" \
  -DCMAKE_BUILD_TYPE=Release \
  -DDCMTK_NO_TRY_RUN:BOOL=TRUE \
  '-DDCMTK_MODULES=ofstd;oflog;oficonv;dcmdata' \
  -DDCMTK_ENABLE_CHARSET_CONVERSION=oficonv \
  -DDCMTK_WITH_TIFF=OFF -DDCMTK_WITH_PNG=OFF -DDCMTK_WITH_XML=OFF \
  -DDCMTK_WITH_ZLIB=OFF -DDCMTK_WITH_OPENSSL=OFF -DDCMTK_WITH_ICONV=OFF \
  -DDCMTK_WITH_OPENJPEG=OFF -DDCMTK_WITH_DOXYGEN=OFF
cmake --build "$build_dir" --parallel 4 --target ofstd oficonv dcmdata ofstd_tests
test -x "$build_dir/bin/ofstd_tests"
printf 'PASS: ofstd, oficonv and dcmdata built. ofstd_tests is ready.\n'
