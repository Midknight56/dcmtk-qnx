#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"
root=$(cd "$(dirname "$0")/.." && pwd)
machine=dcmtk-found-1
modules=
while (($#)); do
    case "$1" in
        --machine) machine=${2:?missing machine}; shift 2 ;;
        --modules) modules=${2:?missing module names}; shift 2 ;;
        *) echo "Unknown argument: $1" >&2; exit 2 ;;
    esac
done
[[ $machine =~ ^[a-zA-Z0-9_-]+$ ]] || exit 2
read -r -a targets <<< "$modules"
for target in "${targets[@]}"; do
    [[ $target =~ ^[a-zA-Z0-9_]+$ ]] || { echo "Invalid target: $target" >&2; exit 2; }
done
cd "$root"
work=${DCMTK_BUILD_ROOT:-"$root/build"}
mkdir -p "$work" evidence
src="${DCMTK_SOURCE_DIR:-$root/_upstream/dcmtk}"
bash scripts/fetch-upstream.sh "$src"
# The digest keeps source and configure caches separate when a patch changes.
archive=$(mktemp "$work/source.XXXXXXXX")
trap 'rm -f "$archive"' EXIT
tar --sort=name --mtime=@0 --owner=0 --group=0 --exclude=.git -C "$src" -czf "$archive" .
key=$(sha256sum "$archive" | cut -c1-20)
remote="dcmtk-foundation/$key"
qvm ssh "$machine" "mkdir -p $remote/src $remote/build"
if ! qvm ssh "$machine" "test -f $remote/source.ready"; then
    qvm put "$machine" "$archive" "$remote/"
    qvm ssh "$machine" "cd $remote && tar -xzf $(basename "$archive") -C src && rm $(basename "$archive") && touch source.ready"
fi
# Select targets at build time so CMake retains the upstream dependency graph.
configure_rc=0
QVM_TIMEOUT=2400 qvm ssh "$machine" "cd $remote && cmake -S src -B build -DCMAKE_BUILD_TYPE=Release" \
    > evidence/native-configure.txt 2>&1 || configure_rc=$?
tail -n 12 evidence/native-configure.txt
if ((configure_rc)); then
    qvm get "$machine" "$remote/build/CMakeCache.txt" "$work/native-cache.txt" || true
    exit "$configure_rc"
fi
qvm get "$machine" "$remote/build/CMakeCache.txt" "$work/native-cache.txt"
args=
if ((${#targets[@]})); then
    args="--target ${targets[*]}"
fi
start=$SECONDS
rc=0
QVM_TIMEOUT=2400 qvm ssh "$machine" "cd $remote && cmake --build build --parallel 6 $args" \
    > evidence/native-build.txt 2>&1 || rc=$?
echo "DCMTK build seconds: $((SECONDS-start)), exit: $rc" | tee -a evidence/native-build.txt
tail -n 12 evidence/native-build.txt
(( rc == 0 )) || exit "$rc"
if qvm ssh "$machine" "test -x $remote/build/bin/echoscu"; then
    qvm get "$machine" "$remote/build/bin/echoscu" "$work/echoscu"
    chmod +x "$work/echoscu"
fi
