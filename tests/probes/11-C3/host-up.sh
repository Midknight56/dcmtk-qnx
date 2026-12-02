#!/usr/bin/env bash
set -euo pipefail

probe_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
state=$(realpath -- "${1:?supply an empty temporary directory}")
if [[ ! -d "$state" || -n "$(ls -A -- "$state")" ]]; then
    echo "Use an empty temporary directory" >&2
    exit 1
fi
if [[ -n "$(ss -Hltn '( sport = :11112 or sport = :4242 or sport = :8042 )')" ]]; then
    echo "A probe port is already in use" >&2
    exit 1
fi

trap '"$probe_dir/host-down.sh" "$state"' EXIT
mkdir -- "$state/storescp"
python3 "$probe_dir/phantom.py" "$state/phantom.bmp"
img2dcm -i BMP -k 'PatientName=TEST^PHANTOM' -k PatientID=PHANTOM \
    "$state/phantom.bmp" "$state/phantom.dcm"

cat > "$state/orthanc.json" <<'JSON'
{
  "Name": "DICOM probe",
  "StorageDirectory": "archive",
  "IndexDirectory": "archive",
  "DicomAet": "ARCHIVE",
  "DicomPort": 4242,
  "DicomCheckCalledAet": true,
  "DicomAlwaysAllowEcho": true,
  "DicomAlwaysAllowStore": true,
  "HttpPort": 8042,
  "RemoteAccessAllowed": false,
  "AuthenticationEnabled": false
}
JSON

storescp -v -aet HOSTSCP -od "$state/storescp" 11112 > "$state/storescp.log" 2>&1 &
echo "$!" > "$state/storescp.pid"
Orthanc "$state/orthanc.json" > "$state/orthanc.log" 2>&1 &
echo "$!" > "$state/orthanc.pid"

for ((attempt = 0; attempt < 50; attempt++)); do
    if ! kill -0 "$(cat "$state/storescp.pid")" "$(cat "$state/orthanc.pid")" 2>/dev/null; then
        break
    fi
    if echoscu -q -to 1 -ta 1 -td 1 -aec HOSTSCP 127.0.0.1 11112 &&
        curl -fsS --max-time 1 http://127.0.0.1:8042/system >/dev/null 2>&1; then
        trap - EXIT
        exit 0
    fi
    sleep 0.2
done
echo "Host probe services did not start" >&2
tail -n 10 "$state/storescp.log" "$state/orthanc.log" >&2
exit 1
