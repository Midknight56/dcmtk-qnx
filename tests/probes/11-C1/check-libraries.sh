#!/bin/sh
set -eu

build_dir=${1:?usage: check-libraries.sh BUILD_DIR}
missing=0

for library in libofstd.a libdcmdata.a; do
    archive="$build_dir/lib/$library"
    if [ -s "$archive" ] && members=$(ar t "$archive" 2>/dev/null) && [ -n "$members" ]; then
        printf 'PASS: %s is a readable static library\n' "$library"
    else
        printf 'FAIL: %s is missing or unreadable\n' "$library"
        missing=1
    fi
done

exit "$missing"
