#!/bin/sh
set -u

module=${0##*/}
module=${module%_tests}
base=$(CDPATH= cd -- "$(dirname "$0")" && pwd) || exit 2
fixtures=$base/image-fixtures

case "$module" in
    dcmimgle) cases=monochrome_rotation ;;
    dcmimage) cases=rgb_crop ;;
    dcmjpeg|dcmjpls) cases='lossless_round_trip lossy_round_trip' ;;
    *) printf 'Unknown image suite: %s\n' "$module" >&2; exit 2 ;;
esac

list=no
for arg do
    case "$arg" in
        --list) list=yes ;;
        --exhaustive) ;;
        *) printf 'Unknown argument: %s\n' "$arg" >&2; exit 2 ;;
    esac
done
if [ "$list" = yes ]; then
    set -- $cases
    printf "There are %s tests for module '%s':\n" "$#" "$module"
    printf '  %s\n' "$@"
    exit 0
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/dcmtk-image.XXXXXXXX") || exit 2
trap 'rm -rf "$work"' EXIT
export LC_ALL=C

check_pixels() {
    awk -v format="$3" -v width="$4" -v height="$5" -v limit="$6" -v reference="$1" '
        {
            image = (FILENAME == reference ? 1 : 2)
            for (field = 1; field <= NF; field++) {
                value = $field
                at = ++tokens[image]
                if (at == 1) {
                    if (value != format) invalid = 1
                } else if (value !~ /^[0-9]+$/) {
                    invalid = 1
                } else if (at == 2) {
                    if (value != width) invalid = 1
                } else if (at == 3) {
                    if (value != height) invalid = 1
                } else if (at == 4) {
                    if (value != 255) invalid = 1
                } else if (value > 255) {
                    invalid = 1
                } else if (image == 1) {
                    sample[at] = value
                } else {
                    delta = value - sample[at]
                    if (delta < 0) delta = -delta
                    if (delta > maximum) maximum = delta
                }
            }
        }
        END {
            expected = 4 + width * height * (format == "P3" ? 3 : 1)
            if (invalid || tokens[1] != expected || tokens[2] != expected) {
                print "Invalid image format, dimensions or pixel count"
                exit 1
            }
            printf "%s %dx%d, maximum sample difference %d (limit %d)\n",
                format, width, height, maximum, limit
            if (maximum > limit) exit 1
        }
    ' "$1" "$2"
}

monochrome_rotation() {
    "$base/dcm2pnm" +Rr +P +opb "$fixtures/mono.dcm" "$work/result.pnm" &&
        check_pixels "$fixtures/rotated.pnm" "$work/result.pnm" P2 256 256 0
}

rgb_crop() {
    "$base/dcm2pnm" +C 25 35 83 59 +opb "$fixtures/rgb.dcm" "$work/result.pnm" &&
        check_pixels "$fixtures/cropped.pnm" "$work/result.pnm" P3 83 59 0
}

codec_round_trip() {
    limit=$1
    syntax=$2
    variant=$3
    shift 3
    codec=${module#dcm}
    "$base/dcmc$codec" "$@" "$fixtures/mono.dcm" "$work/encoded.dcm" &&
        uid=$("$base/dcmdump" -Un +P 0002,0010 "$work/encoded.dcm") &&
        printf '%s\n' "$uid" | grep -F "[$syntax]" >/dev/null &&
        "$base/dcmd$codec" "$work/encoded.dcm" "$work/decoded.dcm" &&
        "$base/dcm2pnm" +opb "$work/decoded.dcm" "$work/result.pnm" &&
        check_pixels "$fixtures/$codec-$variant.pnm" "$work/result.pnm" P2 256 256 "$limit"
}

lossless_round_trip() {
    case "$module" in
        dcmjpeg) codec_round_trip 0 1.2.840.10008.1.2.4.70 lossless +e1 ;;
        dcmjpls) codec_round_trip 0 1.2.840.10008.1.2.4.80 lossless +el ;;
    esac
}

lossy_round_trip() {
    case "$module" in
        dcmjpeg) codec_round_trip 2 1.2.840.10008.1.2.4.50 lossy +eb +q 95 ;;
        dcmjpls) codec_round_trip 2 1.2.840.10008.1.2.4.81 lossy +en +md 2 ;;
    esac
}

passed=0
failed=0
for test_case in $cases; do
    printf 'Running %s\n' "$test_case"
    if "$test_case"; then
        passed=$((passed + 1))
    else
        printf 'Failed %s\n' "$test_case" >&2
        failed=$((failed + 1))
    fi
done
printf "Test results for module '%s': %d succeeded, %d failed.\n" "$module" "$passed" "$failed"
[ "$failed" -eq 0 ]
