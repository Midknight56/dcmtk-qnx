#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
dest=${1:-"$root/_upstream/dcmtk"}
url=https://github.com/DCMTK/dcmtk
tag=DCMTK-3.7.1
commit=108acdae424d6999b2e398243938d8c563315ecf
if [[ ! -d "$dest/.git" ]]; then
    mkdir -p "$(dirname "$dest")"
    git clone --depth 1 --branch "$tag" "$url" "$dest"
fi
cd "$dest"
[[ $(git rev-parse HEAD) == "$commit" && $(git rev-parse "$tag^{commit}") == "$commit" ]] || {
    echo "Unexpected source revision, expected $tag at $commit" >&2
    exit 1
}
export LC_ALL=C
shopt -s nullglob
for patch in "$root"/patches/*.patch; do
    if git apply --reverse --check "$patch" 2>/dev/null; then
        continue
    fi
    git apply --check "$patch"
    git apply "$patch"
done
echo "$tag at $commit"
