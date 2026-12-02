#!/usr/bin/env bash
set -euo pipefail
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

    case $arch in
        x86_64) machine='Advanced Micro Devices X86-64' ;;
        aarch64) machine='AArch64' ;;
    esac
    for tool in dump2dcm dcmdump; do
        binary="$unpacked/bin/$tool"
        test -x "$binary"
        cmp "$stage/bin/$tool" "$binary"
        readelf -h "$binary" | awk -v expected="$machine" '
            /^ *Machine:/ { sub(/^ *Machine: +/, ""); matches = ($0 == expected) }
            END { exit !matches }
        '
    done
    test -s "$unpacked/share/dcmtk/dicom.dic"
    test -s "$unpacked/share/doc/dcmtk/COPYRIGHT"
    cmp "$stage/share/dcmtk/dicom.dic" "$unpacked/share/dcmtk/dicom.dic"
    cmp "$stage/share/doc/dcmtk/COPYRIGHT" "$unpacked/share/doc/dcmtk/COPYRIGHT"
    grep -Fx 'upstream=DCMTK-3.7.1 108acdae424d6999b2e398243938d8c563315ecf' "$unpacked/BUILD-INFO"
    grep -Fx "architecture=$arch" "$unpacked/BUILD-INFO"
    printf 'T7: %s package has both tools and the dictionary\n' "$arch"
done

cat > "$work/order.dump" <<'EOF'
(0008,0016) UI [1.2.840.10008.5.1.4.1.1.7]
(0008,0018) UI [2.25.2040]
(0008,0050) SH [RECIPE001]
(0010,0010) PN [TEST^RECIPE]
EOF

remote=$(qvm ssh "$guest" 'mktemp -d /tmp/dcmtk-t7.XXXXXXXX')
[[ $remote =~ ^/tmp/dcmtk-t7\.[[:alnum:]]{8}$ ]]
trap 'qvm ssh "$guest" "rm -r -- $remote"' EXIT
qvm put "$guest" "$work/packages/dcmtk-qnx-0.1.0-x86_64.tar.gz" "$work/order.dump" "$remote"
qvm ssh "$guest" "set -e
    cd '$remote'
    tar -xzf dcmtk-qnx-0.1.0-x86_64.tar.gz
    export DCMDICTPATH=\"\$PWD/share/dcmtk/dicom.dic\"
    bin/dump2dcm order.dump order.dcm
    bin/dcmdump +P AccessionNumber +P PatientName order.dcm" | tee "$work/guest-dump.log"
grep -F '[RECIPE001]' "$work/guest-dump.log" | grep -F 'AccessionNumber'
grep -F '[TEST^RECIPE]' "$work/guest-dump.log" | grep -F 'PatientName'
printf 'T7 PASS: both packages checked and the x86_64 guest read the test order\n'
