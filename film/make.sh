#!/usr/bin/env bash
set -eo pipefail
cd -- "$(dirname -- "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
mode=${1:-capture}
machine=${2:-dcmtk-ga-1}
film_python=${FILM_PYTHON:-python3}
case "$mode" in
    capture|check|plant) ;;
    *) printf 'Use capture, check or plant.\n' >&2; exit 2 ;;
esac

film_work=$(mktemp -d -t station-film.XXXXXXXX)
trap 'rm -rf -- "$film_work"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ $mode == capture ]]; then
    [[ $machine =~ ^[a-z0-9][a-z0-9-]*$ ]] || exit 2
    source "$HOME/qnx800/qnxsdp-env.sh"
    if [[ -z ${DCMTK_BUILD_DIR:-} ]]; then
        root=$PWD
        export DCMTK_GATE_WORK=$film_work/build
        export GUEST_PREFIX=$machine
        source tests/target/base/common.sh
        prepare_row film
        build_cross scanstation 'ofstd;oflog;oficonv;dcmdata;dcmtls;dcmnet' OFF storescu
        export DCMTK_BUILD_DIR="${cross_bin%/bin}"
        machine=${2:-dcmtk-ga-1}
    fi
    mkdir "$film_work/bin"
    sed 's/\r$//' tools/qvm > "$film_work/bin/qvm"
    chmod +x "$film_work/bin/qvm"
    export PATH="$film_work/bin:$PATH"
    qvm list > "$film_work/machines"
    if awk -v name="$machine" '$1 == name && $2 != "inactive" {found=1} END {exit !found}' "$film_work/machines"; then
        printf 'The assigned machine is already in use.\n' >&2
        exit 1
    fi
    for attempt in {1..20}; do
        if "$film_python" -Bu film/capture.py "$film_work" "$machine" > "$film_work/capture.log" 2>&1; then
            sed '/^T6 run files: /d' "$film_work/capture.log" | tee "$film_work/receipt.txt"
            qvm list | awk -v name="$machine" '$1 == name && $2 == "inactive" { print "Guest inactive: " $1 "."; down=1 } END { exit !down }' | tee -a "$film_work/receipt.txt"
            break
        fi
        if (( attempt == 20 )) || ! grep -Fq 'limit reached:' "$film_work/capture.log"; then
            cat "$film_work/capture.log" >&2
            exit 1
        fi
        printf 'All guest slots are in use. Waiting for one to open.\n'
        sleep 20
    done
fi

case "$mode" in
    capture)
        "$film_python" -B film/render.py "$film_work" --output "$film_work/bundle"
        "$film_python" -B film/check.py --output "$film_work/bundle" | tee "$film_work/check.txt"
        cp -- "$film_work/bundle/"* evidence/film/
        rm -f -- evidence/film/05-gate.mp4 evidence/film/05-gate.png
        cp -- "$film_work/receipt.txt" film/live-run.txt
        cp -- "$film_work/check.txt" film/check-after.txt
        ;;
    check) "$film_python" -B film/check.py ;;
    plant) "$film_python" -B film/plant.py "$film_work" ;;
esac
