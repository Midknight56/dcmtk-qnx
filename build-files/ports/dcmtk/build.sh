#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C

root=$(cd "$(dirname "$0")/../../.." && pwd -P)
if [[ $# != 2 || ( $1 != x86_64 && $1 != aarch64 ) ]]; then
    echo 'Usage: bash build-files/ports/dcmtk/build.sh {x86_64|aarch64} WORK_FOLDER' >&2
    exit 2
fi

arch=$1
work=$(realpath -m "$2")
if [[ $work == "$root" || $work == "$root/"* ]]; then
    echo "Use a work folder outside the checkout: $work" >&2
    exit 2
fi

build=$(realpath -m "$work/build")
source_dir=$(realpath -m "$build/upstream")
packages=$(realpath -m "$work/packages")
for path in "$build" "$source_dir" "$packages"; do
    if [[ $path != "$work/"* ]]; then
        echo "Expected a path inside the work folder: $path" >&2
        exit 2
    fi
done

DCMTK_BUILD_ROOT="$build" DCMTK_SOURCE_DIR="$source_dir" \
    bash "$root/scripts/build-cross.sh" --arch "$arch" --modules 'dump2dcm dcmdump'

mkdir -p "$packages"
stage=$(mktemp -d "$packages/.dcmtk-$arch.XXXXXXXX")
trap 'rm -r -- "$stage"' EXIT
install -Dm755 "$build/$arch/bin/dump2dcm" "$stage/payload/bin/dump2dcm"
install -Dm755 "$build/$arch/bin/dcmdump" "$stage/payload/bin/dcmdump"
install -Dm644 "$source_dir/dcmdata/data/dicom.dic" "$stage/payload/share/dcmtk/dicom.dic"
install -Dm644 "$source_dir/COPYRIGHT" "$stage/payload/share/doc/dcmtk/COPYRIGHT"

version=0.1.0
commit=$(git -C "$source_dir" rev-parse HEAD)
tag=$(git -C "$source_dir" describe --tags --exact-match "$commit")
printf 'version=%s\narchitecture=%s\nupstream=%s %s\n' \
    "$version" "$arch" "$tag" "$commit" > "$stage/payload/BUILD-INFO"

archive="dcmtk-qnx-$version-$arch.tar.gz"
tar -czf "$stage/$archive" -C "$stage/payload" BUILD-INFO bin share
mv -fT -- "$stage/$archive" "$packages/$archive"
printf 'Package: %s\n' "$packages/$archive"
