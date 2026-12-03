#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)/tools:$PATH"
umask 077

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
mode=${1:?expected t2 or t4}
machine=${2:?expected guest name}
bin=${3:?expected guest directory with test executables}
base="$HOME/build/dcmtk-qnx/port-c"
demo_state="$HOME/build/dcmtk-qnx/port-h/demo-state"
[[ "$mode" == t2 || "$mode" == t4 ]]
[[ "$machine" =~ ^[a-zA-Z0-9_-]+$ && "$bin" =~ ^/[a-zA-Z0-9_/.-]+$ ]]

mkdir -p -- "$base"
run=$(mktemp -d "$base/$mode.XXXXXXXX")
printf 'Exchange and service logs: %s\n' "$run"
guest_home=$(qvm ssh "$machine" pwd)
[[ "$guest_home" =~ ^/[a-zA-Z0-9_/.-]+$ ]]
remote="$guest_home/${run##*/}"
qvm ssh "$machine" mkdir -- "$remote"

demo_started=0
archive_pid=
query_started=0
cleanup() {
    local result=$?
    if (( query_started )); then
        qvm ssh "$machine" "kill \$(cat '$remote/query.pid')" || result=1
        qvm get "$machine" "$remote/query.log" "$run" || result=1
    fi
    if [[ -n "$archive_pid" ]]; then
        kill "$archive_pid" 2>/dev/null || true
        wait "$archive_pid" 2>/dev/null || true
    fi
    rm -f -- "$run/trusted.key" "$run/unrelated.key" || result=1
    if (( demo_started )); then
        cp -- "$demo_state/worklist.log" "$run/host-worklist.log" || result=1
        bash "$root/scripts/demo-down.sh" || result=1
    fi
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

fail() {
    printf 'FAIL: %s\n' "$*" >&2
    exit 1
}

guest() {
    local program=$1 command
    shift
    printf -v command '%q ' env "DCMDICTPATH=$bin/dicom.dic" "$bin/$program" "$@"
    qvm ssh "$machine" "$command"
}

check() {
    local name=$1 expected=$2
    shift 2
    if ! "$@" > "$run/$name.log" 2>&1; then
        cat "$run/$name.log" >&2
        fail "$name command returned an error"
    fi
    if ! grep -Fq -- "$expected" "$run/$name.log"; then
        cat "$run/$name.log" >&2
        fail "$name expected response: $expected"
    fi
}

if [[ "$mode" == t2 ]]; then
    check tls-build 'OpenSSL ' guest storescu --version
    qvm put "$machine" "$root/scripts/run-tests-on-target.sh" "$remote"
    qvm ssh "$machine" env "DCMDICTPATH=$bin/dicom.dic" sh \
        "$remote/run-tests-on-target.sh" "$bin" --exhaustive dcmnet dcmtls dcmqrdb dcmwlm 2>&1 |
        tee "$run/t2.log"
    exit
fi

patient='TEST^PHANTOM'
order=PHANTOM001
study=2.25.265310147353300431179965549997381426012
instance=2.25.265310147353300431179965549997381426014
guest_host=10.0.2.2
archive=http://127.0.0.1:18042
timeouts=(-to 5 -ta 5 -td 5)

bash "$root/scripts/demo-up.sh" > "$run/demo.log" 2>&1 || {
    cat "$run/demo.log" >&2
    fail 'The host demo did not start'
}
demo_started=1
check echo 'Received Echo Response (Success)' \
    guest echoscu -v "${timeouts[@]}" -aec HOSTSCP "$guest_host" 11112
printf 'PASS: Echo\n'

check worklist 'Received Final Find Response (Success)' \
    guest findscu -v "${timeouts[@]}" -W -X -od "$remote" -aet SCANSTATION -aec WORKLIST \
    -k "AccessionNumber=$order" -k PatientName -k PatientID \
    -k 'ScheduledProcedureStepSequence[0].ScheduledStationAETitle' "$guest_host" 11113
qvm get "$machine" "$remote/rsp0001.dcm" "$run"
qvm ssh "$machine" test ! -f "$remote/rsp0002.dcm" || fail 'Expected one worklist reply'
reply=$(dcmdump +P PatientName +P AccessionNumber +P ScheduledStationAETitle "$run/rsp0001.dcm")
for value in "$patient" "$order" SCANSTATION; do
    grep -Fq "[$value]" <<< "$reply" || fail "Worklist response is missing $value"
done
printf 'PASS: Worklist returned %s for %s\n' "$order" "$patient"

python3 "$root/data/render-phantom.py" "$run/phantom.dcm"
qvm put "$machine" "$run/phantom.dcm" "$remote"
qvm ssh "$machine" mkdir -- "$remote/qr" "$remote/moved"
cat > "$run/dcmqrscp.cfg" <<EOF
NetworkTCPPort = 21112
MaxPDUSize = 16384
MaxAssociations = 4
HostTable BEGIN
receiver = (SCANSTATION, localhost, 21113)
HostTable END
VendorTable BEGIN
VendorTable END
AETable BEGIN
QUERY $remote/qr RW (10, 16mb) ANY
AETable END
EOF
qvm put "$machine" "$run/dcmqrscp.cfg" "$remote"
qvm ssh "$machine" "DCMDICTPATH='$bin/dicom.dic' '$bin/dcmqrscp' -s -v -c '$remote/dcmqrscp.cfg' </dev/null >'$remote/query.log' 2>&1 & echo \$! >'$remote/query.pid'"
query_started=1
for ((attempt = 0; attempt < 10; attempt++)); do
    if guest echoscu -q -to 1 -ta 1 -td 1 -aec QUERY 127.0.0.1 21112 > "$run/query-ready.log" 2>&1; then
        break
    fi
    if (( attempt == 9 )); then
        qvm ssh "$machine" cat "$remote/query.log" >&2
        cat "$run/query-ready.log" >&2
        fail 'The test query archive did not answer echo'
    fi
    sleep 0.2
done
check store 'Received Store Response (Success)' \
    guest storescu -v "${timeouts[@]}" -aec QUERY 127.0.0.1 21112 "$remote/phantom.dcm"
printf 'PASS: Store\n'
qvm ssh "$machine" mkdir -- "$remote/find"
check find 'Received Final Find Response (Success)' \
    guest findscu -v "${timeouts[@]}" -S -X -od "$remote/find" -aec QUERY \
    -k QueryRetrieveLevel=STUDY -k "StudyInstanceUID=$study" -k AccessionNumber 127.0.0.1 21112
qvm get "$machine" "$remote/find/rsp0001.dcm" "$run/find.dcm"
qvm ssh "$machine" test ! -f "$remote/find/rsp0002.dcm" || fail 'Expected one study reply'
reply=$(dcmdump +P StudyInstanceUID +P AccessionNumber "$run/find.dcm")
for value in "$study" "$order"; do
    grep -Fq "[$value]" <<< "$reply" || fail "Find response is missing $value"
done
printf 'PASS: Find returned study %s for %s\n' "$study" "$order"

check move 'Received Final Move Response (Success)' \
    guest movescu -v "${timeouts[@]}" -S +P 21113 -od "$remote/moved" -aec QUERY \
    -aet SCANSTATION -aem SCANSTATION -k QueryRetrieveLevel=STUDY \
    -k "StudyInstanceUID=$study" 127.0.0.1 21112
files=$(qvm ssh "$machine" ls -1 "$remote/moved")
[[ "$files" =~ ^[a-zA-Z0-9_.-]+$ ]] || fail 'Expected one moved image'
qvm get "$machine" "$remote/moved/$files" "$run/moved.dcm"
reply=$(dcmdump +P SOPInstanceUID "$run/moved.dcm")
grep -Fq "[$instance]" <<< "$reply" || fail 'Moved image has the wrong instance id'
printf 'PASS: Move returned instance %s\n' "$instance"

# Use the same host loopback guard as the demo.
guard="$demo_state/loopback.so"
[[ -f "$guard" ]] || fail 'The host demo loopback guard is missing'
[[ -z "$(ss -Hltn '( sport = :14242 or sport = :18042 )')" ]] || fail 'A test archive port is in use'
for name in trusted unrelated; do
    openssl req -new -x509 -newkey rsa:2048 -nodes -days 1 -subj "/CN=Test archive $name" \
        -keyout "$run/$name.key" -out "$run/$name.crt" >> "$run/certificates.log" 2>&1
done
qvm put "$machine" "$run/trusted.crt" "$run/unrelated.crt" "$remote"
cat > "$run/archive.json" <<EOF
{
  "Name": "Encrypted test archive",
  "StorageDirectory": "archive",
  "IndexDirectory": "archive",
  "DicomAet": "TESTTLS",
  "DicomPort": 14242,
  "DicomCheckCalledAet": true,
  "DicomAlwaysAllowStore": true,
  "DicomTlsEnabled": true,
  "DicomTlsCertificate": "trusted.crt",
  "DicomTlsPrivateKey": "trusted.key",
  "DicomTlsTrustedCertificates": "trusted.crt",
  "DicomTlsRemoteCertificateRequired": false,
  "HttpPort": 18042,
  "RemoteAccessAllowed": false,
  "AuthenticationEnabled": false
}
EOF
(
    cd -- "$run"
    exec env "LD_PRELOAD=$guard" Orthanc "$run/archive.json"
) > "$run/archive.log" 2>&1 &
archive_pid=$!
for ((attempt = 0; attempt < 30; attempt++)); do
    listeners=$(ss -Hltn '( sport = :14242 or sport = :18042 )' | awk '{print $4}' | sort)
    if [[ "$listeners" == $'127.0.0.1:14242\n127.0.0.1:18042' ]] &&
        curl -fsS --max-time 1 "$archive/system" > /dev/null 2>&1; then
        break
    fi
    if (( attempt == 29 )) || ! kill -0 "$archive_pid" 2>/dev/null; then
        cat "$run/archive.log" >&2
        fail 'The encrypted archive did not start on loopback'
    fi
    sleep 0.2
done
send_tls() {
    guest storescu -v "${timeouts[@]}" -aec TESTTLS +tla -rc +cf "$remote/$1.crt" \
        "$guest_host" 14242 "$remote/phantom.dcm"
}
if send_tls unrelated > "$run/reject.log" 2>&1; then
    cat "$run/reject.log" >&2
    fail 'The send accepted an untrusted certificate'
fi
grep -Fiq 'certificate verify failed' "$run/reject.log" || {
    cat "$run/reject.log" >&2
    fail 'The send did not report certificate rejection'
}
curl -fsS --max-time 5 "$archive/instances" |
    python3 -c 'import json, sys; sys.exit(json.load(sys.stdin) != [])' ||
    fail 'The rejected send changed archive contents'
printf 'PASS: Certificate rejection left the archive empty\n'

check encrypted-store 'Received Store Response (Success)' send_tls trusted
archive_id=$(curl -fsS --max-time 5 "$archive/instances" | python3 -c '
import json
import sys

ids = json.load(sys.stdin)
if len(ids) != 1:
    sys.exit(f"Expected one independent archive instance, found {len(ids)}")
print(ids[0])
')
curl -fsS --max-time 5 "$archive/instances/$archive_id/simplified-tags" > "$run/archive-tags.json"
python3 - "$run/archive-tags.json" "$patient" "$order" "$instance" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as source:
    tags = json.load(source)
for key, expected in zip(("PatientName", "AccessionNumber", "SOPInstanceUID"), sys.argv[2:]):
    if tags.get(key) != expected:
        sys.exit(f"Expected {key} {expected!r}, got {tags.get(key)!r}")
PY
printf 'PASS: Encrypted delivery stored instance %s for %s in the independent archive\n' "$instance" "$order"
