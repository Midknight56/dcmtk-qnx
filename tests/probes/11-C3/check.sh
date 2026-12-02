#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)/tools:$PATH"

probe_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
state=$(mktemp -d)
cleanup() {
    if [[ -x "$probe_dir/host-down.sh" ]]; then
        "$probe_dir/host-down.sh" "$state"
    fi
    rm -rf -- "$state"
}
trap cleanup EXIT

if [[ ! -x "$probe_dir/host-up.sh" ]]; then
    echo "FAIL: host-up.sh is missing or cannot run" >&2
    exit 1
fi
"$probe_dir/host-up.sh" "$state"
archive=http://127.0.0.1:8042

case "${1:-host}" in
    host)
        echoscu -v -aec HOSTSCP 127.0.0.1 11112
        storescu -v -aec HOSTSCP 127.0.0.1 11112 "$state/phantom.dcm"
        echoscu -v -aec ARCHIVE 127.0.0.1 4242
        storescu -v -aec ARCHIVE 127.0.0.1 4242 "$state/phantom.dcm"

        shopt -s nullglob
        received=("$state/storescp/"*)
        [[ ${#received[@]} -eq 1 && -s "${received[0]}" ]]
        dcmdump +P PatientName "${received[0]}" | grep -F '[TEST^PHANTOM]'
        ;;
    guest)
        vm=${2:?supply the name of a running guest}
        bin=${3:?supply the guest directory containing echoscu and storescu}
        guest_env=()
        if [[ -n "${GUEST_DCMDICTPATH:-}" ]]; then
            guest_env=(env "DCMDICTPATH=$GUEST_DCMDICTPATH")
        fi
        qvm put "$vm" "$state/phantom.dcm" "$bin"
        qvm ssh "$vm" "${guest_env[@]}" "$bin/echoscu" -v -aec HOSTSCP 10.0.2.2 11112 2>&1 |
            tee "$state/guest-echo.log"
        grep -Fq 'Association Accepted' "$state/guest-echo.log"
        qvm ssh "$vm" "${guest_env[@]}" "$bin/storescu" -v -aec ARCHIVE 10.0.2.2 4242 "$bin/phantom.dcm"
        ;;
    *)
        echo "usage: $0 [host | guest VM BIN_DIR]" >&2
        exit 2
        ;;
esac

id=$(curl -fsS --max-time 5 "$archive/instances" | python3 -c '
import json, sys
instances = json.load(sys.stdin)
if len(instances) != 1:
    sys.exit(f"Expected one archive instance, found {len(instances)}")
print(instances[0])
')
printf 'Orthanc /instances: ["%s"]\n' "$id"
patient=$(curl -fsS --max-time 5 "$archive/instances/$id/simplified-tags" |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["PatientName"])')
[[ "$patient" == 'TEST^PHANTOM' ]]
printf 'Orthanc PatientName: %s\n' "$patient"
printf '%s probe: PASS\n' "${1:-host}"
