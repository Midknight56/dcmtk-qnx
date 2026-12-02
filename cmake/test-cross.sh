#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"
export LC_ALL=C

if (($# != 5)); then
    echo "Usage: bash cmake/test-cross.sh MACHINE SOURCE NATIVE_BIN CROSS_BIN LOG_DIR" >&2
    exit 2
fi

machine=$1
source_dir=$(realpath "$2")
native_bin=$3
cross_bin=$(realpath "$4")
log_dir=$(realpath -m "$5")
[[ $machine =~ ^[a-z0-9][a-z0-9-]*$ && $native_bin =~ ^[a-zA-Z0-9_./-]+$ ]] || exit 2
mkdir -p "$log_dir"

modules=(ofstd oficonv dcmdata)
programs=()
for module in "${modules[@]}"; do
    programs+=("$cross_bin/${module}_tests")
done

data=$(mktemp "$log_dir/data.XXXXXXXX")
remote=
cleanup() {
    rm -f "$data"
    if [[ -n $remote ]]; then
        qvm ssh "$machine" "rm -rf '$remote'" >> "$log_dir/setup.log" 2>&1
    fi
}
trap cleanup EXIT

tar -cf "$data" -C "$source_dir/oficonv/data" csmapper esdb \
    -C "$source_dir/dcmdata/data" dicom.dic private.dic

remote=$(qvm ssh "$machine" 'mktemp -d "$HOME/dcmtk-t3.XXXXXXXX"' 2>"$log_dir/setup.log")
[[ $remote =~ ^/[a-zA-Z0-9_./-]+/dcmtk-t3\.[a-zA-Z0-9]+$ ]] || { remote=; exit 2; }
{
    qvm ssh "$machine" "mkdir -p '$remote/native' '$remote/cross'"
    qvm put "$machine" "$data" "$remote/"
    qvm put "$machine" "${programs[@]}" "$remote/cross/"
    for module in "${modules[@]}"; do
        name=${module}_tests
        qvm ssh "$machine" "cp '$native_bin/$name' '$remote/native/' && chmod +x '$remote/cross/$name'"
    done
    for flavor in native cross; do
        qvm ssh "$machine" "cd '$remote/$flavor' && tar -xf '../${data##*/}'"
    done
} >> "$log_dir/setup.log" 2>&1

run_suite() {
    local flavor=$1 module=$2 rc=0 summary passed failed
    local log=$log_dir/$flavor-$module.log
    local signature=$log_dir/$flavor-$module.txt
    local failures=$log_dir/$flavor-$module-failures.txt
    local pattern="^Test results for module '$module': ([0-9]+) succeeded, ([0-9]+) failed\.$"
    QVM_TIMEOUT=600 qvm ssh "$machine" \
        "cd '$remote/$flavor' && ulimit -c 0 &&
         export LC_ALL=C DCMDICTPATH=dicom.dic:private.dic DCMICONVPATH=. &&
         ./${module}_tests --verbose" > "$log" 2>&1 || rc=$?
    printf 'Exit: %s\n' "$rc" >> "$log"

    summary=$(grep -E "$pattern" "$log" || true)
    if [[ ! $summary =~ $pattern ]]; then
        printf 'FAIL: %s %s produced no complete test summary (exit %s).\n' "$flavor" "$module" "$rc"
        return 1
    fi
    passed=${BASH_REMATCH[1]}
    failed=${BASH_REMATCH[2]}
    sed -n "s/.*Running test '\([^']*\)'\.\.\.$/\1/p" "$log" | sort > "$signature"
    sed -n "s/^FAILED test '\([^']*\)'.*/Failed: \1/p" "$log" | sort -u > "$failures"
    if ((passed + failed == 0 || $(wc -l < "$signature") != passed + failed ||
        $(wc -l < "$failures") != failed || rc != failed)); then
        printf 'FAIL: %s %s results are incomplete. See %s\n' "$flavor" "$module" "$log"
        return 1
    fi
    {
        printf '%s\n' "$summary"
        cat "$failures"
    } >> "$signature"
    printf '%s %s: %s passed, %s run.\n' "$flavor" "$module" "$passed" "$((passed + failed))"
}

result=0
for module in "${modules[@]}"; do
    if ! run_suite native "$module"; then
        result=1
    fi
    if ! run_suite cross "$module"; then
        result=1
    fi
    if [[ -s "$log_dir/native-$module.txt" && -s "$log_dir/cross-$module.txt" ]] &&
       ! diff -u "$log_dir/native-$module.txt" "$log_dir/cross-$module.txt"; then
        printf 'FAIL: native and cross %s results differ.\n' "$module"
        result=1
    fi
done

if ((result == 0)); then
    echo 'PASS: T3 native and cross suite results match.'
fi
exit "$result"
