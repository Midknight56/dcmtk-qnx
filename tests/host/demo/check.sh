#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
host=127.0.0.1
patient='TEST^PHANTOM'
order=PHANTOM001
instance=2.25.265310147353300431179965549997381426014
ports='( sport = :11112 or sport = :11113 or sport = :4242 or sport = :8042 or sport = :8088 )'

fail() {
    printf 'FAIL: %s\n' "$*" >&2
    exit 1
}

if [[ "${1:-}" == --stopped ]]; then
    listeners=$(ss -Hltn "$ports")
    [[ -z "$listeners" ]] || fail 'A demo port still has a listener'
    state="$HOME/build/dcmtk-qnx/port-h/demo-state"
    for command_line in /proc/[0-9]*/cmdline; do
        if grep -zFq -- "$state/" "$command_line" 2>/dev/null; then
            fail "A demo process is still running: $command_line"
        fi
    done
    printf 'PASS: No demo process or listener remains\n'
    exit
fi

[[ -f "$root/scripts/demo-up.sh" ]] || fail 'scripts/demo-up.sh is missing'
[[ -f "$root/scripts/demo-down.sh" ]] || fail 'scripts/demo-down.sh is missing'
[[ -f "$root/data/render-phantom.py" ]] || fail 'The phantom renderer is missing'

listeners=$(ss -Hltn "$ports")
addresses=$(awk '{print $4}' <<< "$listeners" | sort)
expected=$(printf '%s\n' "$host:11112" "$host:11113" "$host:4242" "$host:8042" "$host:8088")
[[ "$addresses" == "$expected" ]] || fail "Expected five loopback listeners. Found: $addresses"
printf 'PASS: All five listeners use %s\n' "$host"

tmp=$(mktemp -d "$HOME/build/dcmtk-qnx/port-h/demo-check.XXXXXXXX")
trap 'rm -f -- "$tmp"/*; rmdir -- "$tmp"' EXIT

findscu -W -v -X -od "$tmp" -to 3 -ta 3 -td 3 -aet SCANSTATION -aec WORKLIST \
    -k "AccessionNumber=$order" -k PatientName -k PatientID \
    -k 'ScheduledProcedureStepSequence[0].ScheduledStationAETitle' \
    "$host" 11113 > "$tmp/find.log" 2>&1 || { cat "$tmp/find.log"; fail 'Worklist query failed'; }
shopt -s nullglob
responses=("$tmp"/rsp*.dcm)
[[ ${#responses[@]} == 1 ]] || { cat "$tmp/find.log"; fail 'Expected one matching order'; }
reply=$(dcmdump +P PatientName +P AccessionNumber +P ScheduledStationAETitle "${responses[0]}")
for value in "$patient" "$order" SCANSTATION; do
    grep -Fq "[$value]" <<< "$reply" || fail "Worklist response is missing $value"
done
printf 'PASS: Worklist returned %s for %s\n' "$order" "$patient"

viewer="http://$host:8088"
archive="http://$host:8042"
curl -fsS --max-time 5 "$viewer/" > "$tmp/empty.html"
grep -Fq 'No images stored yet' "$tmp/empty.html" || fail 'Viewer should start empty'

python3 "$root/data/render-phantom.py" "$tmp/phantom.dcm"
storescu -q -to 3 -ta 3 -td 3 -aet SCANSTATION -aec HOSTSCP "$host" 11112 "$tmp/phantom.dcm"
storescu -q -to 3 -ta 3 -td 3 -aet SCANSTATION -aec ARCHIVE "$host" 4242 "$tmp/phantom.dcm"

archive_id=$(curl -fsS --max-time 5 "$archive/instances" | python3 -c '
import json
import sys

instances = json.load(sys.stdin)
if len(instances) != 1:
    sys.exit(f"Expected one archive instance, found {len(instances)}")
print(instances[0])
')
curl -fsS --max-time 5 "$archive/instances/$archive_id/simplified-tags" |
    python3 -c '
import json
import sys

tags = json.load(sys.stdin)
for key, value in zip(("PatientName", "AccessionNumber", "SOPInstanceUID"), sys.argv[1:]):
    if tags.get(key) != value:
        sys.exit(f"Expected {key} {value!r}, got {tags.get(key)!r}")
' "$patient" "$order" "$instance"
printf 'PASS: Independent archive contains exactly instance %s with the right tags\n' "$instance"

status=$(curl -fsS --max-time 5 -o "$tmp/viewer.html" -w '%{http_code}' "$viewer/")
[[ "$status" == 200 ]] || fail "Unexpected viewer response: $status"
for expected_text in "$patient" "$order" "$instance"; do
    grep -Fq "$expected_text" "$tmp/viewer.html" || fail "Viewer is missing $expected_text"
done
grep -Fq "src=\"/image/$instance.png\"" "$tmp/viewer.html" || fail 'Viewer has no link to the stored image'
status=$(curl -fsS --max-time 5 -o "$tmp/view.png" -w '%{http_code}' "$viewer/image/$instance.png")
[[ "$status" == 200 ]] || fail "Unexpected image response: $status"
dcmj2pnm --quiet --write-png "$tmp/phantom.dcm" "$tmp/expected.png"
cmp "$tmp/expected.png" "$tmp/view.png" || fail 'Viewer image does not match the sent phantom'
printf 'PASS: Hospital archive stored the phantom and the viewer served the matching image\n'

newest=2.25.265310147353300431179965549997381426024
cp -- "$tmp/phantom.dcm" "$tmp/newest.dcm"
dcmodify --no-backup -m "SOPInstanceUID=$newest" -m 'AccessionNumber=PHANTOM002' \
    -m 'PatientName=TEST^CALIBRATION' -m 'PatientID=CALIBRATION' \
    -m 'StudyInstanceUID=2.25.265310147353300431179965549997381426022' \
    -m 'SeriesInstanceUID=2.25.265310147353300431179965549997381426023' "$tmp/newest.dcm"
storescu -q -to 3 -ta 3 -td 3 -aet SCANSTATION -aec HOSTSCP "$host" 11112 "$tmp/newest.dcm"
curl -fsS --max-time 5 "$viewer/" > "$tmp/latest.html"
for value in "$newest" 'PHANTOM002' 'TEST^CALIBRATION'; do
    grep -Fq "$value" "$tmp/latest.html" || fail "Newest image page is missing $value"
done
curl -fsS --max-time 5 "$viewer/image/$instance.png" > "$tmp/previous.png"
cmp "$tmp/expected.png" "$tmp/previous.png" || fail 'Previous image link changed'
status=$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "$viewer/image/2.25.1.png")
[[ "$status" == 404 ]] || fail "Unexpected response for missing image: $status"
printf 'PASS: Viewer switched to the newest image and kept the previous image link\n'
