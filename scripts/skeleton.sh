#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"
cd "$(dirname "$0")/.."
root=$PWD
work=${DCMTK_BUILD_ROOT:-"$root/build"}
src=${DCMTK_SOURCE_DIR:-"$root/_upstream/dcmtk"}
machine=${SKELETON_MACHINE:-dcmtk-found-1}
mkdir -p "$work" evidence
exec > >(tee "$root/evidence/skeleton.txt") 2>&1
tmp=$(mktemp -d "$work/echo.XXXXXXXX")
server=
owned=0
cleanup() {
    if [[ -n $server ]]; then kill "$server" 2>/dev/null || true; wait "$server" 2>/dev/null || true; fi
    if ((owned)); then qvm down "$machine"; fi
    rm -f "$tmp/port" "$tmp/server.txt" "$tmp/client.txt"
    rmdir "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
bash scripts/fetch-upstream.sh "$src"
storescp=${STORESCP:-$(command -v storescp || true)}
if [[ -z $storescp ]]; then
    if [[ ! -x "$work/host-dcmtk/bin/storescp" ]]; then
        CC="${HOST_CC:-gcc}" CXX="${HOST_CXX:-g++}" cmake -S "$src" -B "$work/host-dcmtk" -DDCMTK_WITH_OPENSSL=OFF \
            -DDCMTK_MODULES='ofstd;oflog;oficonv;dcmdata;dcmtls;dcmnet'
        cmake --build "$work/host-dcmtk" --parallel 4 --target storescp
    fi
    storescp="$work/host-dcmtk/bin/storescp"
fi
# Build the client before reserving a guest. CMake tracks changes to the source.
if [[ -z ${QNX_TARGET:-} ]]; then
    set +u
    source "$HOME/qnx800/qnxsdp-env.sh"
    set -u
fi
cmake -S "$src" -B "$work/skeleton-client" \
    -DCMAKE_TOOLCHAIN_FILE="$root/cmake/qnx.toolchain.cmake" \
    -C "$root/cmake/qnx-tryrun-answers.cmake" -DQNX_ARCH=x86_64 \
    -DDCMTK_WITH_OPENSSL=OFF -DDCMTK_WITH_ICONV=OFF -DDCMTK_WITH_STDLIBC_ICONV=OFF \
    -DDCMTK_MODULES='ofstd;oflog;oficonv;dcmdata;dcmtls;dcmnet' >"$work/skeleton-configure.txt" 2>&1 || {
        tail -30 "$work/skeleton-configure.txt"; exit 1;
    }
cmake --build "$work/skeleton-client" --parallel 4 --target echoscu >"$work/skeleton-build.txt" 2>&1 || {
    tail -30 "$work/skeleton-build.txt"; exit 1;
}
retries=${QVM_CAPACITY_RETRIES:-15}
[[ $retries =~ ^[0-9]+$ ]] || { echo 'Invalid QVM_CAPACITY_RETRIES'; exit 2; }
for ((attempt=0; attempt<=retries; attempt++)); do
    if msg=$(qvm up "$machine" --mem 4G --cpus 8 2>&1); then owned=1; break; fi
    case "$msg" in
        *"did not answer ssh"*|*"stopped while booting"*) owned=1 ;;
    esac
    if [[ $msg != *"limit reached"* || $attempt == "$retries" ]]; then
        echo "$msg" >&2
        exit 1
    fi
    sleep 120
done
qvm ssh "$machine" 'mkdir -p dcmtk-echo'
qvm put "$machine" "$work/skeleton-client/bin/echoscu" "$src/dcmdata/data/dicom.dic" dcmtk-echo/
# Bind one local socket. Pass its accepted connection to the host archive.
DCMDICTPATH="$src/dcmdata/data/dicom.dic" python3 - "$tmp/port" "$storescp" >"$tmp/server.txt" 2>&1 <<'PY' &
import os
from pathlib import Path
import socket
import sys
with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    Path(sys.argv[1]).write_text(str(listener.getsockname()[1]))
    conn, _ = listener.accept()
    os.dup2(conn.fileno(), 0)
os.execlp(sys.argv[2], sys.argv[2], "--inetd", "--ignore", "--verbose")
PY
server=$!
for i in {1..100}; do
    [[ -s "$tmp/port" ]] && break
    kill -0 "$server" || { cat "$tmp/server.txt"; exit 1; }
    sleep 0.1
done
port=$(cat "$tmp/port")
if ! QVM_TIMEOUT=60 qvm ssh "$machine" "cd dcmtk-echo && chmod +x echoscu && DCMDICTPATH=dicom.dic ./echoscu -v -to 10 -ta 10 -td 10 10.0.2.2 $port" >"$tmp/client.txt" 2>&1; then
    cat "$tmp/client.txt" "$tmp/server.txt" >&2
    exit 1
fi
wait "$server"
server=
cat "$tmp/client.txt"
grep -Fq 'Association Accepted' "$tmp/client.txt"
grep -Eq 'Received Echo Response \(Success\)' "$tmp/client.txt"
echo 'Association accepted'
