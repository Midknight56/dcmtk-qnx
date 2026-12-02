#!/usr/bin/env bash
set -euo pipefail

if (($# < 2 || $# > 3)); then
    echo 'Usage: bash tests/target/base/check-gate.sh GATE_TABLE T2_TABLE [FAILURE_TABLE]' >&2
    exit 2
fi

result=0
expect() {
    if ! grep -E "$2" <(sed 's/\r$//' "$1") >/dev/null; then
        printf 'Missing expected row in %s: %s\n' "$1" "$2" >&2
        result=1
    fi
}

for row in 'T2 base' 'T2 image' 'T2 network' T3 T4 T5; do
    expect "$1" "^\| $row \| [^|]+ \| PASS \|"
done
expect "$1" '^\| T6 \| [^|]+ \| PASS \| 3 session checks and 4 tagger checks passed \|'
expect "$1" '^\| T7 \| [^|]+ \| PASS \| 2 packages checked, order read, 4 echoes passed \|'
expect "$1" '^Red: 0 of [0-9]+\.'

while read -r module count kind; do
    expect "$2" "^\| $module \| $count \| $count \| PASS \| $kind \|$"
done <<'ROWS'
ofstd 79 upstream
oficonv 57 upstream
dcmdata 139 upstream
dcmimgle 1 our checks
dcmimage 1 our checks
dcmjpeg 2 our checks
dcmjpls 2 our checks
dcmnet 42 upstream
dcmtls 2 upstream
dcmqrdb 7 upstream
dcmwlm 3 upstream
ROWS

if (($# == 3)); then
    expect "$3" '^\| T2 base \| [^|]+ \| FAIL \([1-9][0-9]*\) \| .*oficonv'
fi

if ((result == 0)); then
    echo 'Gate rows, module counts and requested failure evidence match.'
fi
exit "$result"
