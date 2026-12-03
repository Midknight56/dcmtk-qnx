#!/usr/bin/env bash
# Try the scan station with one command.
# Starts the local worklist, hospital archive and viewer (scripts/demo-up.sh),
# one QNX guest with the outbox device service, then opens the station prompt.
# Stop it with Ctrl+C or by leaving the guest shell; everything is taken down.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export DCMTK_GATE_WORK=${DCMTK_TRY_WORK:-$HOME/build/dcmtk-qnx/try}
export GUEST_PREFIX=${TRY_GUEST_PREFIX:-dcmtk-try}
source "$root/tests/target/base/common.sh"
use_qnx_kit
prepare_row station
remote=/data/station
guest_host=10.0.2.2

echo "Building the station and the outbox. The first build takes several minutes."
build_cross scanstation 'ofstd;oflog;oficonv;dcmdata;dcmtls;dcmnet' OFF storescu
export DCMTK_BUILD_DIR="${cross_bin%/bin}"
bash "$root/product/scanstation/build.sh" "$logs/scanstation" >"$logs/station-build.log" 2>&1
bash "$root/product/outbox/resmgr/build.sh" "$logs/dicom-outboxd" >"$logs/outbox-build.log" 2>&1
source=$(sed -n 's/^DCMTK_SOURCE_DIR:STATIC=//p' "$DCMTK_BUILD_DIR/CMakeCache.txt")
python3 -c 'import runpy, sys, pathlib; runpy.run_path(sys.argv[1])["draw_bitmap"](pathlib.Path(sys.argv[2]))' \
    "$root/data/render-phantom.py" "$logs/phantom.bmp"

cleanup() {
    qvm down "$machine" >/dev/null 2>&1 || true
    bash "$root/scripts/demo-down.sh" >/dev/null 2>&1 || true
    echo "Station, guest and local services stopped."
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

bash "$root/scripts/demo-up.sh"
qvm up "$machine" --mem 4G --cpus 8 >"$logs/guest.log" 2>&1 || {
    tail -5 "$logs/guest.log" >&2
    exit 1
}
qvm sudo "$machine" "mkdir -m 755 $remote && chown qnxuser $remote && hostname station" >/dev/null
qvm put "$machine" "$logs/scanstation" "$logs/dicom-outboxd" "$DCMTK_BUILD_DIR/bin/storescu" \
    "$source/dcmdata/data/dicom.dic" "$logs/phantom.bmp" "$remote/" >/dev/null
qvm sudo "$machine" "cd $remote || exit 1; DCMDICTPATH=$remote/dicom.dic ./dicom-outboxd --queue $remote/queue --storescu $remote/storescu --plain $guest_host 11112 HOSTSCP </dev/null >outbox.log 2>&1 &" >/dev/null
qvm ssh "$machine" "waitfor /dev/dicom/outbox 15"
qvm ssh "$machine" "cd $remote && printf '%s\n' '#!/bin/sh' 'export DCMDICTPATH=$remote/dicom.dic' 'exec ./scanstation capture $guest_host 11113 SCANSTATION WORKLIST phantom.bmp \"\$PWD/\$1\"' > capture && chmod +x capture"

cat <<TEXT

The station is ready on the QNX guest.
  ./capture first.dcm       pick an order, review the fields, then confirm, reject or cancel
  ./scanstation status      see each send job and its state
  exit                      leave the guest and stop everything
Viewer of the hospital archive: http://127.0.0.1:8088

TEXT
# qvm ssh reads no input, so open the prompt with ssh directly, as the film does.
port=$(qvm info "$machine" | sed -n 's/^ssh_port=\([0-9]*\) .*/\1/p')
SSHPASS=qnxuser sshpass -e ssh -tt -p "$port" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR qnxuser@127.0.0.1 "cd $remote && export PS1='QNX> ' ENV=/dev/null TERM=vt100 && exec /bin/sh -i"
