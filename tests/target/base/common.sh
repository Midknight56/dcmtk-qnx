#!/usr/bin/env bash
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)/tools:$PATH"

prepare_row() {
    row=$1
    work=$(realpath -m "${DCMTK_GATE_WORK:-$HOME/build/dcmtk-qnx/gate}")
    case $work in
        /mnt/*|"$root"|"$root"/*)
            echo 'Set DCMTK_GATE_WORK to a folder on the Linux disk outside this checkout.' >&2
            exit 2
            ;;
    esac
    machine="${GUEST_PREFIX:-dcmtk-gate}-$row-1"
    [[ $machine =~ ^[a-z0-9][a-z0-9-]*$ ]] || { echo 'Invalid guest prefix.' >&2; exit 2; }
    mkdir -p "$work"
    exec {row_lock}>"$work/$row.lock"
    flock "$row_lock"
    logs=$(mktemp -d "$work/$row.XXXXXXXX")
    source_dir="$work/upstream"
    printf 'Row logs: %s\n' "$logs"
}

use_qnx_kit() {
    if [[ -z ${QNX_TARGET:-} ]]; then
        set +u
        source "$HOME/qnx800/qnxsdp-env.sh"
        set -u
    fi
}

build_cross() {
    local build_group=$1 modules=$2 openssl=$3
    shift 3
    local targets=$*
    use_qnx_kit
    (
        flock 9
        DCMTK_BUILD_ROOT="$work/$build_group" DCMTK_SOURCE_DIR="$source_dir" \
            bash "$root/scripts/build-cross.sh" --modules "$targets" -- \
            "-DDCMTK_MODULES=$modules" "-DDCMTK_WITH_OPENSSL=$openssl" \
            "${optional_libraries[@]}"
    ) 9>"$work/build.lock" >"$logs/cross-build.log" 2>&1 || {
        echo "Could not build $row test programs. See $logs/cross-build.log" >&2
        return 1
    }
    cross_bin="$work/$build_group/x86_64/bin"
}

optional_libraries=(
    -DDCMTK_WITH_OPENJPEG=OFF -DDCMTK_WITH_PNG=OFF -DDCMTK_WITH_TIFF=OFF
    -DDCMTK_WITH_XML=OFF -DDCMTK_WITH_ZLIB=OFF -DDCMTK_WITH_SNDFILE=OFF
    -DDCMTK_WITH_WRAP=OFF
)

guest_owned=0
guest_state() {
    qvm list | awk -v name="$machine" '$1 == name { print $2 }'
}

stop_guest() {
    local result=$? state
    trap - EXIT
    if ((guest_owned)); then
        if ! qvm down "$machine" >"$logs/guest-down.log" 2>&1 ||
            ! state=$(guest_state) || [[ -n $state && $state != inactive ]]; then
            echo "Could not stop guest $machine. See $logs/guest-down.log" >&2
            result=1
        fi
    fi
    exit "$result"
}

watch_guest() {
    local state
    state=$(guest_state) || return 1
    if [[ -n $state && $state != inactive ]]; then
        echo "Guest $machine is already reserved." >&2
        return 1
    fi
    trap stop_guest EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    guest_owned=1
}

start_guest() {
    local attempt
    for ((attempt=0; attempt<=15; attempt++)); do
        watch_guest || return 1
        if qvm up "$machine" --mem 4G --cpus 8 >"$logs/guest-up.log" 2>&1; then
            return
        fi
        if grep -Eq 'already up|limit reached' "$logs/guest-up.log"; then
            guest_owned=0
        fi
        if ((attempt == 15)) || ! grep -Fq 'limit reached' "$logs/guest-up.log"; then
            echo "Could not reserve guest $machine. See $logs/guest-up.log" >&2
            return 1
        fi
        sleep 120
    done
}
