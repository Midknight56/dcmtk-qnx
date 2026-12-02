#!/bin/sh
set -eu

runner=$1
fixtures=$(mktemp -d)
trap 'rm -rf "$fixtures"' EXIT

cat > "$fixtures/suite" <<'EOF'
#!/bin/sh
module=${0##*/}
module=${module%_tests}
total=2
if [ "${1:-}" = --exhaustive ]; then
    total=3
    shift
fi
if [ "${1:-}" = --list ]; then
    printf "There are %s tests for module '%s':\n" "$total" "$module"
    exit 0
fi
case "$module" in
    pass) failed=0 ;;
    fail) failed=1 ;;
    incomplete) exit 0 ;;
    wrongcount) total=1; failed=0 ;;
esac
printf "Test results for module '%s': %s succeeded, %s failed.\n" \
    "$module" "$((total - failed))" "$failed"
exit "$failed"
EOF

for module in pass fail incomplete wrongcount; do
    cp "$fixtures/suite" "$fixtures/${module}_tests"
    chmod +x "$fixtures/${module}_tests"
done
cp "$fixtures/suite" "$fixtures/blocked_tests"
chmod -x "$fixtures/blocked_tests"

errors=0
check() {
    label=$1
    expected=$2
    module=$3
    passed=$4
    run=$5
    skipped=$6
    failed=$7
    status=$8
    shift 8
    rc=0
    output=$(/bin/sh "$runner" "$fixtures" "$@" 2>&1) || rc=$?
    header=$(printf 'Module\tPassed\tRun\tSkipped\tFailed\tStatus')
    row=$(printf '%s\t%s\t%s\t%s\t%s\t%s' \
        "$module" "$passed" "$run" "$skipped" "$failed" "$status")
    if [ "$rc" -eq "$expected" ] &&
        printf '%s\n' "$output" | grep -Fxq "$header" &&
        printf '%s\n' "$output" | grep -Fxq "$row"; then
        printf 'PASS %s\n' "$label"
    else
        printf 'FAIL %s: exit %s, expected %s\n' "$label" "$rc" "$expected"
        errors=$((errors + 1))
    fi
    printf '%s\n' "$output"
}

check absent 1 absent - - - - MISSING absent
check nonexecutable 1 blocked - - - - MISSING blocked
check failing 1 fail 1 2 1 1 FAIL fail
check continued 1 pass 2 2 1 0 PASS absent fail pass
check passing 0 pass 2 2 1 0 PASS pass
check exhaustive 0 pass 3 3 0 0 PASS --exhaustive pass
check missing_summary 1 incomplete - - - - ERROR incomplete
check wrong_count 1 wrongcount - - - - ERROR wrongcount
[ "$errors" -eq 0 ]
