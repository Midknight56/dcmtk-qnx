#!/usr/bin/env bash
set -eo pipefail
cd -- "$(dirname -- "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
mode=${1:-capture}
machine=${2:-l5-sol-a-1}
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
        machine=${2:-l5-sol-a-1}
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
        if python3 -Bu film/capture.py "$film_work" "$machine" > "$film_work/capture.log" 2>&1; then
            cat "$film_work/capture.log"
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

if [[ -n ${FILM_TOOLS:-} ]]; then
    libs=$FILM_TOOLS/lib/x86_64-linux-gnu
    export PATH="$FILM_TOOLS/bin:$PATH"
    export LD_LIBRARY_PATH="$libs:$libs/blas:$libs/lapack${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    export TESSDATA_PREFIX="$FILM_TOOLS/share/tesseract-ocr/5/tessdata"
fi

case "$mode" in
    capture)
        python3 -B film/render.py "$film_work"
        python3 -B film/check.py
        ;;
    check) python3 -B film/check.py ;;
    plant) python3 -B film/plant.py "$film_work" ;;
esac
