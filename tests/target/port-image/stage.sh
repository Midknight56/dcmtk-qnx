#!/usr/bin/env bash
set -euo pipefail
if (($# != 3)); then
    printf 'Usage: %s <host bin> <target bin> <suite directory>\n' "$0" >&2
    exit 2
fi
package=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$package/../../.." && pwd)
host=$(cd "$1" && pwd)
target=$(cd "$2" && pwd)
mkdir -p "$3/image-fixtures"
stage=$(cd "$3" && pwd)
fixtures=$stage/image-fixtures

for tool in dcm2pnm dcm2img dcmdump dcmcjpeg dcmdjpeg dcmcjpls dcmdjpls; do
    install -m 755 "$target/$tool" "$stage/$tool"
done
for module in dcmimgle dcmimage dcmjpeg dcmjpls; do
    install -m 755 "$package/image-suite.sh" "$stage/${module}_tests"
done

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export LC_ALL=C
test -x "$host/img2dcm" && test -x "$host/dcm2img" || {
    printf 'The host bin folder must contain img2dcm and dcm2img.\n' >&2
    exit 1
}
PATH="$host:$PATH" python3 "$root/data/render-phantom.py" "$fixtures/rgb.dcm"
"$host/dcm2pnm" +G +obp "$fixtures/rgb.dcm" "$work/mono.bmp"
"$host/img2dcm" -i BMP "$work/mono.bmp" "$fixtures/mono.dcm"
"$host/dcm2pnm" +Rr +P +opb "$fixtures/mono.dcm" "$fixtures/rotated.pnm"
"$host/dcm2pnm" +C 25 35 83 59 +opb "$fixtures/rgb.dcm" "$fixtures/cropped.pnm"
"$host/dcm2pnm" +opb "$fixtures/mono.dcm" "$work/original.pnm"

reference() {
    local codec=$1 variant=$2
    shift 2
    "$host/dcmc$codec" "$@" "$fixtures/mono.dcm" "$work/encoded.dcm"
    "$host/dcmd$codec" "$work/encoded.dcm" "$work/decoded.dcm"
    "$host/dcm2pnm" +opb "$work/decoded.dcm" "$fixtures/$codec-$variant.pnm"
    if [[ $variant == lossless ]]; then
        cmp "$work/original.pnm" "$fixtures/$codec-$variant.pnm"
    fi
}

reference jpeg lossless +e1
reference jpeg lossy +eb +q 95
reference jpls lossless +el
reference jpls lossy +en +md 2
