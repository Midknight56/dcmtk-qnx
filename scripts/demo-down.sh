#!/usr/bin/env bash
set -euo pipefail
umask 077

base="$HOME/build/dcmtk-qnx/port-h"
state="$base/demo-state"
[[ -d "$base" ]] || exit 0
exec 9>"$base/demo.lock"
flock -x 9
[[ -d "$state" ]] || exit 0

owned() {
    [[ "$pid" =~ ^[1-9][0-9]*$ && -r "/proc/$pid/cmdline" ]] &&
        grep -zFxq -- "$argument" "/proc/$pid/cmdline" 2>/dev/null
}

failed=0
for service in viewer archive worklist hospital; do
    file="$state/$service.pid"
    [[ -f "$file" ]] || continue
    read -r pid < "$file"
    case "$service" in
        viewer|hospital) argument="$state/hospital" ;;
        archive) argument="$state/archive.json" ;;
        worklist) argument="$state/worklist" ;;
    esac
    if owned; then
        kill -- "-$pid" 2>/dev/null || true
        for ((attempt = 0; attempt < 50; attempt++)); do
            owned || break
            sleep 0.1
        done
        if owned; then
            printf 'Could not stop the %s process.\n' "$service" >&2
            failed=1
            continue
        fi
    fi
    rm -- "$file"
done
if (( failed )); then
    exit 1
fi
rm -rf -- "$state"
printf 'Demo stopped.\n'
