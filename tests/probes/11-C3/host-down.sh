#!/usr/bin/env bash
set -euo pipefail

state=$(realpath -- "${1:?supply the temporary directory used for host-up.sh}")
failed=0
for service in storescp orthanc; do
    pid_file="$state/$service.pid"
    [[ -f "$pid_file" ]] || continue
    read -r pid < "$pid_file"
    case "$service" in
        storescp) owned_arg="$state/storescp" ;;
        orthanc) owned_arg="$state/orthanc.json" ;;
    esac
    # Check the saved process still uses this run's directory before signaling it.
    if [[ "$pid" =~ ^[1-9][0-9]*$ && -r "/proc/$pid/cmdline" ]] &&
        grep -zFxq -- "$owned_arg" "/proc/$pid/cmdline"; then
        kill "$pid" 2>/dev/null || true
        for ((attempt = 0; attempt < 50; attempt++)); do
            grep -zFxq -- "$owned_arg" "/proc/$pid/cmdline" 2>/dev/null || break
            sleep 0.1
        done
        if grep -zFxq -- "$owned_arg" "/proc/$pid/cmdline" 2>/dev/null; then
            echo "Could not stop $service (PID $pid)" >&2
            failed=1
            continue
        fi
    fi
    rm -- "$pid_file"
done
exit "$failed"
