#!/bin/sh
set -u

usage() {
    printf 'Usage: %s <suite directory> [--exhaustive] <module>...\n' "$0" >&2
    exit 2
}

[ "$#" -ge 2 ] || usage
suite_dir=$1
shift
mode=
if [ "$1" = --exhaustive ]; then
    mode=--exhaustive
    shift
fi
[ "$#" -gt 0 ] || usage
for module do
    case "$module" in
        ''|*[!a-zA-Z0-9_]*) usage ;;
    esac
done
cd -- "$suite_dir" || exit 2
export LC_ALL=C

catalog_size() {
    awk -v label="'$module':" '
        NF == 7 && $0 == "There are " $3 " tests for module " label &&
        $3 ~ /^[0-9]+$/ { count = $3; matches++ }
        $0 == "No tests to run!" { count = 0; matches++ }
        END {
            if (matches != 1) exit 1
            print count
        }
    '
}

result_counts() {
    awk -v label="'$module':" -v expected="$selected" '
        NF == 9 && $0 == "Test results for module " label " " $6 " succeeded, " $8 " failed." &&
        $6 ~ /^[0-9]+$/ && $8 ~ /^[0-9]+$/ {
            passed = $6
            failed = $8
            matches++
        }
        $0 == "No tests to run!" && expected == 0 {
            passed = failed = 0
            matches++
        }
        END {
            if (matches != 1 || passed + failed != expected) exit 1
            print passed, failed
        }
    '
}

row() {
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$module" "$1" "$2" "$3" "$4" "$5"
}

report_error() {
    row - - - - ERROR
    printf '%s: %s\n%s\n' "$module" "$1" "$2" >&2
    return 1
}

run_module() {
    suite=./${module}_tests
    if [ ! -f "$suite" ] || [ ! -x "$suite" ]; then
        row - - - - MISSING
        printf '%s: missing executable %s\n' "$module" "$suite" >&2
        return 1
    fi

    if ! listing=$("$suite" --exhaustive --list 2>&1) ||
        ! total=$(printf '%s\n' "$listing" | catalog_size) ||
        [ "$total" -eq 0 ]; then
        report_error 'could not list registered tests' "$listing"
        return 1
    fi

    selected=$total
    if [ -z "$mode" ]; then
        if ! listing=$("$suite" --list 2>&1) ||
            ! selected=$(printf '%s\n' "$listing" | catalog_size) ||
            [ "$selected" -gt "$total" ]; then
            report_error 'could not list selected tests' "$listing"
            return 1
        fi
    fi

    rc=0
    output=$("$suite" ${mode:+"$mode"} 2>&1) || rc=$?
    if ! counts=$(printf '%s\n' "$output" | result_counts); then
        report_error "invalid test summary (exit $rc)" "$output"
        return 1
    fi
    read -r passed failed <<EOF
$counts
EOF
    skipped=$((total - selected))
    if [ "$rc" -ne 0 ] || [ "$failed" -ne 0 ]; then
        row "$passed" "$selected" "$skipped" "$failed" FAIL
        printf '%s: suite exit %s\n%s\n' "$module" "$rc" "$output" >&2
        return 1
    fi
    status=PASS
    if [ "$selected" -eq 0 ]; then
        status=SKIPPED
    fi
    row "$passed" "$selected" "$skipped" "$failed" "$status"
}

printf 'T2\nModule\tPassed\tRun\tSkipped\tFailed\tStatus\n'
result=0
for module do
    run_module || result=1
done
exit "$result"
