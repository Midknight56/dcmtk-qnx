#!/usr/bin/env bash
set -euo pipefail
umask 077

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
base="$HOME/build/dcmtk-qnx/port-h"
state="$base/demo-state"
host=127.0.0.1
ports='( sport = :11112 or sport = :11113 or sport = :4242 or sport = :8042 or sport = :8088 )'
expected=$(printf '%s\n' "$host:11112" "$host:11113" "$host:4242" "$host:8042" "$host:8088")

for command in storescp wlmscpfs Orthanc echoscu dump2dcm dcmdump dcmj2pnm python3 cc curl ss flock setsid; do
    command -v "$command" >/dev/null || { printf 'Missing required command: %s\n' "$command" >&2; exit 1; }
done

mkdir -p -- "$base"
exec 9>"$base/demo.lock"
flock -x 9
if [[ -e "$state" ]]; then
    printf 'Demo state already exists. Run bash scripts/demo-down.sh first.\n' >&2
    exit 1
fi
if [[ -n "$(ss -Hltn "$ports")" ]]; then
    printf 'A demo port is already in use.\n' >&2
    exit 1
fi

pids=()
rollback() {
    local pid
    for pid in "${pids[@]}"; do
        kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
    done
    if (( ${#pids[@]} )); then wait "${pids[@]}" 2>/dev/null || true; fi
    rm -rf -- "$state"
}
trap rollback EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

start() {
    local service=$1 pid
    shift
    setsid "$@" </dev/null > "$state/$service.log" 2>&1 9>&- &
    pid=$!
    pids+=("$pid")
    printf '%s\n' "$pid" > "$state/$service.pid"
}

mkdir -- "$state" "$state/hospital" "$state/archive"
python3 "$root/data/write-worklist.py" "$state/worklist"
cc -Wall -Wextra -Werror -shared -fPIC "$root/product/viewer-page/loopback.c" -ldl -o "$state/loopback.so"
cat > "$state/archive.json" <<'JSON'
{
  "Name": "Independent archive",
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

cd -- "$state"
local_only=(env "LD_PRELOAD=$state/loopback.so")
start hospital "${local_only[@]}" storescp --single-process -aet HOSTSCP -od "$state/hospital" -fe .dcm 11112
start worklist "${local_only[@]}" wlmscpfs --single-process -dfp "$state/worklist" 11113
start archive "${local_only[@]}" Orthanc "$state/archive.json"
start viewer python3 "$root/product/viewer-page/serve.py" "$state/hospital" 8088

ready=0
for ((attempt = 0; attempt < 40; attempt++)); do
    kill -0 "${pids[@]}" 2>/dev/null || break
    listeners=$(ss -Hltn "$ports" | awk '{print $4}' | sort)
    if [[ "$listeners" == "$expected" ]] &&
        echoscu -q -to 1 -ta 1 -td 1 -aec HOSTSCP "$host" 11112 &&
        curl -fsS --max-time 1 "http://$host:8042/system" >/dev/null &&
        curl -fsS --max-time 1 "http://$host:8088/" >/dev/null; then
        ready=1
        break
    fi
    sleep 0.25
done
if (( ! ready )); then
    printf 'The demo did not start with all five local listeners.\n' >&2
    ss -Hltn "$ports" >&2
    tail -n 8 -- "$state"/*.log >&2
    exit 1
fi

trap - EXIT INT TERM
cat <<'TEXT'
Hospital archive    127.0.0.1:11112  HOSTSCP
Hospital worklist   127.0.0.1:11113  WORKLIST
Independent archive 127.0.0.1:4242  ARCHIVE
Archive API        http://127.0.0.1:8042
Viewer             http://127.0.0.1:8088
Test order         PHANTOM001  TEST^PHANTOM
Stop               bash scripts/demo-down.sh
TEXT
