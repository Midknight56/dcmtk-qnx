#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd -P)
arch=x86_64
targets=()
while (($#)); do
    case "$1" in
        --arch) arch=${2:?missing architecture}; shift 2 ;;
        --modules)
            read -r -a targets <<< "${2:?missing target names}"
            (("${#targets[@]}")) || { echo 'Missing target names' >&2; exit 2; }
            shift 2
            ;;
        --help)
            echo 'Usage: bash scripts/build-cross.sh [--arch x86_64|aarch64] [--modules "target ..."] [-- -DNAME=VALUE ...]'
            exit 0
            ;;
        --) shift; break ;;
        *) echo "Unknown argument: $1" >&2; exit 2 ;;
    esac
done
case "$arch" in
    x86_64|aarch64) ;;
    *) echo "Unsupported architecture: $arch" >&2; exit 2 ;;
esac
for target in "${targets[@]}"; do
    [[ $target =~ ^[a-zA-Z0-9_]+$ ]] || { echo "Invalid target: $target" >&2; exit 2; }
done
for option in "$@"; do
    [[ $option == -D*=* ]] || { echo "Expected a CMake setting: $option" >&2; exit 2; }
done

: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
: "${QNX_HOST:?source ~/qnx800/qnxsdp-env.sh first}"
work=$(realpath -m "${DCMTK_BUILD_ROOT:-${XDG_CACHE_HOME:-$HOME/.cache}/dcmtk-qnx}")
src=$(realpath -m "${DCMTK_SOURCE_DIR:-$work/upstream}")
build=$(realpath -m "$work/$arch")
for path in "$build" "$src"; do
    if [[ $path == "$root" || $path == "$root/"* ]]; then
        echo "Use a source and build folder outside the repository: $path" >&2
        exit 2
    fi
done

export LC_ALL=C
bash "$root/scripts/fetch-upstream.sh" "$src"
cmake -S "$src" -B "$build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
    -DDCMTK_ENABLE_CHARSET_CONVERSION=oficonv \
    -DDCMTK_WITH_ICONV=OFF -DDCMTK_WITH_STDLIBC_ICONV=OFF "$@" \
    -DCMAKE_TOOLCHAIN_FILE="$root/cmake/qnx.toolchain.cmake" \
    -DQNX_ARCH="$arch" -C "$root/cmake/qnx-tryrun-answers.cmake"

build_args=()
if (("${#targets[@]}")); then
    build_args=(--target "${targets[@]}")
fi
cmake --build "$build" --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-4}" "${build_args[@]}"
printf 'Built DCMTK for %s in %s\n' "$arch" "$build"
