#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)/tools:$PATH"
export LC_ALL=C

port=$(cd "$(dirname "$0")" && pwd -P)
for recipe in Makefile common.mk qnx.nto.toolchain.cmake nto-x86_64-o/Makefile nto-aarch64-le/Makefile; do
    if [[ ! -f $port/$recipe ]]; then
        printf 'T7: missing port recipe at build-files/ports/dcmtk/%s\n' "$recipe" >&2
        exit 1
    fi
done

: "${1:?Usage: bash build-files/ports/dcmtk/test-t7.sh RUNNING_X86_GUEST [WORK_PARENT]}"
guest=$1
parent=${2:-${TMPDIR:-/tmp}}
work=$(mktemp -d "$parent/dcmtk-t7.XXXXXXXX")
printf 'T7 work folder: %s\n' "$work"

make -C "$port" CPULIST='x86_64 aarch64' \
    WORK_ROOT="$work" INSTALL_ROOT_nto="$work/stage" USE_INSTALL_ROOT=1 PREFIX=/usr/local package

for arch in x86_64 aarch64; do
    cpu_dir=$arch
    if [[ $arch == aarch64 ]]; then
        cpu_dir=aarch64le
    fi
    stage="$work/stage/$cpu_dir/usr/local"
    package="$work/packages/dcmtk-qnx-0.1.0-$arch.tar.gz"
    unpacked="$work/unpacked/$arch"
    mkdir -p "$unpacked"
    tar -xzf "$package" -C "$unpacked"

    for file in lib/libdcmdata.a lib/libdcmnet.a include/dcmtk/dcmdata/dctk.h \
        lib/libofstd.a lib/liboflog.a lib/liboficonv.a lib/libdcmimgle.a \
        lib/libdcmimage.a lib/libdcmjpeg.a lib/libdcmjpls.a lib/libdcmtls.a \
        lib/libdcmqrdb.a lib/libdcmwlm.a include/dcmtk/config/osconfig.h; do
        if [[ ! -s $unpacked/$file ]]; then
            printf 'T7: %s package missing %s\n' "$arch" "$file" >&2
            exit 1
        fi
        cmp "$stage/$file" "$unpacked/$file"
    done
    grep -Fx '#define WITH_OPENSSL' "$unpacked/include/dcmtk/config/osconfig.h"

    case $arch in
        x86_64) machine='Advanced Micro Devices X86-64' ;;
        aarch64) machine='AArch64' ;;
    esac
    for tool in dump2dcm dcmdump echoscu storescu storescp; do
        binary="$unpacked/bin/$tool"
        test -x "$binary"
        cmp "$stage/bin/$tool" "$binary"
        readelf -h "$binary" | awk -v expected="$machine" '
            /^ *Machine:/ { sub(/^ *Machine: +/, ""); matches = ($0 == expected) }
            END { exit !matches }
        '
    done
    for file in share/dcmtk-3.7.1/dicom.dic share/doc/dcmtk-3.7.1/COPYRIGHT; do
        test -s "$unpacked/$file"
        cmp "$stage/$file" "$unpacked/$file"
    done
    grep -Fx 'upstream=DCMTK-3.7.1 108acdae424d6999b2e398243938d8c563315ecf' "$unpacked/BUILD-INFO"
    grep -Fx "architecture=$arch" "$unpacked/BUILD-INFO"
    printf 'T7: %s package has libraries, headers, tools and the dictionary\n' "$arch"
done

cat > "$work/order.dump" <<'EOF'
(0008,0016) UI [1.2.840.10008.5.1.4.1.1.7]
(0008,0018) UI [2.25.2040]
(0008,0050) SH [RECIPE001]
(0010,0010) PN [TEST^RECIPE]
EOF

cat > "$work/echo.sh" <<'EOF'
set -eu
export DCMDICTPATH="$PWD/share/dcmtk-3.7.1/dicom.dic"
bin/storescp -v --single-process -aet RECIPESCP 11112 > storescp.log 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || :; wait "$server" 2>/dev/null || :; cat storescp.log' EXIT
attempt=0
until kill -0 "$server" 2>/dev/null &&
    bin/echoscu -v -to 1 -ta 2 -td 2 -aec RECIPESCP 127.0.0.1 11112 > echoscu.log 2>&1; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 5 ]; then
        cat echoscu.log 2>/dev/null || :
        exit 1
    fi
    sleep 1
done
cat echoscu.log
EOF

cat > "$work/fork-echo.sh" <<'EOF'
set -eu
export DCMDICTPATH="$PWD/share/dcmtk-3.7.1/dicom.dic"
port=11113
bin/storescp -v --fork -aet RECIPESCP "$port" > storescp-fork.log 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || :; wait "$server" 2>/dev/null || :; cat storescp-fork.log' EXIT

listening()
{
    netstat -an -p tcp > fork-sockets.txt
    awk -v port="$port" '$4 ~ ("[.:]" port "$") && $6 == "LISTEN" { ready = 1 }
        END { exit !ready }' fork-sockets.txt
}

attempt=0
until listening; do
    if ! kill -0 "$server" 2>/dev/null || [ "$attempt" -ge 5 ]; then
        echo 'T7: storescp --fork did not start listening'
        exit 1
    fi
    attempt=$((attempt + 1))
    sleep 1
done

for request in 1 2 3; do
    kill -0 "$server"
    result=0
    bin/echoscu -v -to 1 -ta 2 -td 2 -aec RECIPESCP 127.0.0.1 "$port" > "fork-echo-$request.log" 2>&1 || result=$?
    cat "fork-echo-$request.log"
    if [ "$result" -ne 0 ]; then
        echo "T7: fork echo $request failed"
        exit 1
    fi
    grep -iFq 'Received Echo Response (Success)' "fork-echo-$request.log"

    child=$(sed -n 's/^.*Association Received in child process (pid: \([1-9][0-9]*\)).*$/\1/p' storescp-fork.log |
        sed -n "${request}p")
    if [ -z "$child" ] || [ "$child" = "$server" ]; then
        echo "T7: fork echo $request has no child process in the server log"
        exit 1
    fi
    attempt=0
    while kill -0 "$child" 2>/dev/null; do
        if [ "$attempt" -ge 5 ]; then
            echo "T7: storescp child $child for echo $request did not exit"
            exit 1
        fi
        attempt=$((attempt + 1))
        sleep 1
    done
    kill -0 "$server"
    printf 'T7: fork echo %s succeeded and child %s exited\n' "$request" "$child"
done

test "$(grep -cF 'Association Received in child process' storescp-fork.log)" -eq 3
if grep -Ei 'EINTR|Interrupted system call' storescp-fork.log; then
    exit 1
fi
EOF

remote=$(qvm ssh "$guest" 'mktemp -d /tmp/dcmtk-t7.XXXXXXXX')
[[ $remote =~ ^/tmp/dcmtk-t7\.[[:alnum:]]{8}$ ]]
trap 'qvm ssh "$guest" "rm -r -- $remote"' EXIT
qvm put "$guest" "$work/packages/dcmtk-qnx-0.1.0-x86_64.tar.gz" \
    "$work/order.dump" "$work/echo.sh" "$work/fork-echo.sh" "$remote"
qvm ssh "$guest" "set -e
    cd '$remote'
    tar -xzf dcmtk-qnx-0.1.0-x86_64.tar.gz
    export DCMDICTPATH=\"\$PWD/share/dcmtk-3.7.1/dicom.dic\"
    bin/dump2dcm order.dump order.dcm
    bin/dcmdump +P AccessionNumber +P PatientName order.dcm" | tee "$work/guest-dump.log"
grep -F '[RECIPE001]' "$work/guest-dump.log" | grep -F 'AccessionNumber'
grep -F '[TEST^RECIPE]' "$work/guest-dump.log" | grep -F 'PatientName'
qvm ssh "$guest" "cd '$remote' && sh ./echo.sh" | tee "$work/guest-echo.log"
grep -iF 'Association accepted' "$work/guest-echo.log"
grep -iF 'Received Echo Response (Success)' "$work/guest-echo.log"
qvm ssh "$guest" "cd '$remote' && sh ./fork-echo.sh" | tee "$work/guest-fork-echo.log"
printf 'T7 PASS: both packages checked and the x86_64 guest read the order and completed single process and fork echoes\n'
