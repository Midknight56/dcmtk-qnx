id: send-dicom-from-qnx
title: Send a medical image to an archive with Scan Relay
summary: Build DCMTK for QNX 8.0. Send a made up image and watch the outbox retry when the archive returns.
categories: Porting & Open Source
tags: intermediate
platforms: QEMU, Windows (WSL)
published: 2026-12-02
status: published
authors: Adrian Ferguson
feedback_link: https://github.com/qnx/codelabs/issues

# Send a medical image to an archive with Scan Relay
## Introduction
Duration: 1:00

### Overview

DICOM is a format and transfer protocol for medical images. DCMTK gives us two tools. The sender, `storescu`, runs on QNX. The receiver, `storescp`, saves images on the host.

Send one image directly. Then turn off the receiver and submit a second image to the outbox. The outbox keeps the job on disk. When the receiver returns, check that it receives one copy of that image.

Use only the test chart made by this lab. The receiver stays on the host's local network address. The lab connection uses plain DICOM.

### Prerequisites

* Ubuntu 24.04 in Windows Subsystem for Linux (WSL). Use a fresh Bash terminal and keep the same terminal for all steps.
* The QNX 8.0 development kit installed at `~/qnx800`.
* Git, Make, CMake, Ninja, a C compiler and Python 3. Install the Ubuntu `dcmtk`, `openssh-client` and `sshpass` packages on the host.
* A local checkout of the Scan Relay project. Open its root folder in your terminal. It must include `build-files/ports/dcmtk/` and `product/outbox/`.
* A fresh x86_64 QNX 8.0 Quick Start Target Image (QSTI) for QEMU. Follow the [QSTI codelab for WSL](https://qnx.github.io/codelabs/docs/qsti-qemu-on-wsl/). Skip the network bridge setup. In the QEMU launch command, replace the `-netdev bridge` option and its value with `-netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22`. Keep the network card on `net0`. Set the display option to `-display none`. This setup gives the guest the host address `10.0.2.2` and lets the host reach the guest through port 2222.

---
## Fetch and build DCMTK
Duration: 6:00

Build the package for the same processor as the guest. The recipe fetches the pinned DCMTK source and applies the QNX patches. The build and its log stay on the Linux disk.

```bash
set -eo pipefail
umask 077
parent=${CODELAB_WORK_PARENT:-$HOME/dicom-lab}
mkdir -p "$parent"
work=$(mktemp -d "$parent/run.XXXXXXXX")
source ~/qnx800/qnxsdp-env.sh > /dev/null

make -C build-files/ports/dcmtk CPULIST=x86_64 WORK_ROOT="$work" JLEVEL=6 package \
    > "$work/build.log" 2>&1 || { tail -n 30 "$work/build.log"; exit 1; }
stage="$work/stage/x86_64/usr/local"
grep -Fx 'architecture=x86_64' "$stage/BUILD-INFO"
```

You will see this line when the package is ready.

```text
architecture=x86_64
```

---
## Copy the tools to the target
Duration: 3:00

Build the outbox service and a small client that submits one job to it. Copy both tools, the sender and its DICOM dictionary [the list of known image fields] to the guest. Enter the guest account password at the prompt. The usual port is 2222. If you picked another port, set `QSTI_PORT` to that port first.

<!-- fresh guest -->

```bash
if [[ ! -v SSHPASS ]]; then
    read -rsp 'Guest password: ' SSHPASS
    printf '\n'
fi
export SSHPASS
port=${QSTI_PORT:-2222}
ssh_options=(-o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$work/known_hosts")
guest() { sshpass -e ssh "${ssh_options[@]}" -p "$port" qnxuser@127.0.0.1 "$@"; }
copy() { sshpass -e scp -q "${ssh_options[@]}" -P "$port" "$@" "qnxuser@127.0.0.1:$remote/"; }
as_admin() { printf '%s\n' "$SSHPASS" | guest "sudo -S -p '' sh -c '$1'"; }

DCMTK_BUILD_DIR="$work/x86_64/build" \
    bash product/outbox/resmgr/build.sh "$work/dicom-outboxd"
q++ -Vgcc_ntox86_64 -D_QNX_SOURCE -std=c++17 -O2 \
    product/outbox/tests/resmgr/client.cpp -o "$work/submit"
remote=$(guest 'umask 077; mktemp -d /data/home/qnxuser/dicom-lab.XXXXXXXX')
dictionary=("$stage"/share/dcmtk-*/dicom.dic)
copy "$stage/bin/storescu" "${dictionary[@]}" "$work/dicom-outboxd" "$work/submit"
guest "chmod 700 '$remote/storescu' '$remote/dicom-outboxd' '$remote/submit'"
guest "DCMDICTPATH='$remote/dicom.dic' '$remote/storescu' --version" | grep '^\$dcmtk: storescu '
```

You will see the sender report its version from the guest.

```text
$dcmtk: storescu v3.7.1 2026-10-15 $
```

---
## Send the chart directly
Duration: 3:00

The chart has a ring, bars and gray steps. The project draws it from scratch. Start the test receiver on port 31112. A small library limits the receiver to the host's loopback address [an address private to the host]. Let the receiver pick a fresh file name for every arrival, so a repeat would leave another file.

![A made up chart with a ring, bars and gray steps](chart.png)

```bash
python3 data/render-phantom.py "$work/direct.dcm"
copy "$work/direct.dcm"
mkdir "$work/archive"
cc -shared -fPIC product/viewer-page/loopback.c -ldl -o "$work/loopback.so"
archive_pid=
stop_archive() {
    if [[ -n "$archive_pid" ]]; then
        kill "$archive_pid" 2>/dev/null || true
        wait "$archive_pid" 2>/dev/null || true
        archive_pid=
    fi
}
trap stop_archive EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

start_archive() {
    local attempt
    test -z "$(ss -Hltn 'sport = :31112')"
    LD_PRELOAD="$work/loopback.so" storescp --single-process +uf -aet LABARCHIVE \
        -od "$work/archive" -fe .dcm 31112 > "$work/archive.log" 2>&1 &
    archive_pid=$!
    for ((attempt = 0; attempt < 30; attempt++)); do
        kill -0 "$archive_pid" || break
        if [[ $(ss -Hltn 'sport = :31112' | awk '{print $4}') == 127.0.0.1:31112 ]] &&
            echoscu -q -to 1 -ta 1 -td 1 -aec LABARCHIVE 127.0.0.1 31112; then
            return 0
        fi
        sleep 0.2
    done
    cat "$work/archive.log" >&2
    return 1
}
instance_id() {
    dcmdump +P SOPInstanceUID "$1" | sed -n 's/.*\[\([^]]*\)\].*/\1/p'
}

start_archive
guest "DCMDICTPATH='$remote/dicom.dic' '$remote/storescu' -v -to 3 -ta 3 -td 3 \
    -aec LABARCHIVE 10.0.2.2 31112 '$remote/direct.dcm'" 2>&1 |
    grep -Fx 'I: Received Store Response (Success)'
shopt -s nullglob
files=("$work"/archive/*.dcm)
test "${#files[@]}" -eq 1
direct_id=$(instance_id "$work/direct.dcm")
test -n "$direct_id"
test "$(instance_id "${files[0]}")" = "$direct_id"
printf 'Archive has %s image with the original ID.\n' "${#files[@]}"
```

You will see the store reply and the file check. The ID identifies one DICOM image.

```text
I: Received Store Response (Success)
Archive has 1 image with the original ID.
```

---
## Queue an image while the archive is off
Duration: 3:00

Stop the receiver. Give a copy of the same chart a new image ID. Start the service that exposes `/dev/dicom/outbox`. Submit a job by writing one JSON record [a text record with named fields] to that device. The client exits successfully when the service has kept its own copy on disk.

```bash
stop_archive
test -z "$(ss -Hltn 'sport = :31112')"
retry_id=2.25.265310147353300431179965549997381426015
cp "$work/direct.dcm" "$work/retry.dcm"
dcmodify -nb -i "SOPInstanceUID=$retry_id" "$work/retry.dcm"
printf '{"id":"%s","file_path":"%s/retry.dcm","tag_text":"{\\"00100010\\":\\"TEST^PHANTOM\\"}"}\n' \
    "$retry_id" "$remote" > "$work/job.json"
copy "$work/retry.dcm" "$work/job.json"

as_admin "cd $remote; DCMDICTPATH=$remote/dicom.dic $remote/dicom-outboxd \
    --queue $remote/queue --storescu $remote/storescu --plain 10.0.2.2 31112 LABARCHIVE \
    </dev/null >daemon.log 2>&1 &"
guest 'waitfor /dev/dicom/outbox 10'
guest "'$remote/submit' '$remote/job.json' 0"
printf 'Outbox accepted the job.\n'

wait_status() {
    local state=$1 attempt status
    for ((attempt = 0; attempt < 60; attempt++)); do
        status=$(guest 'cat /dev/dicom/outbox')
        if awk -v id="$retry_id" -v state="$state" -v min="$2" \
            '$1 == id && $2 == state && $3 >= min { print $1, $2; found=1 }
             END { exit !found }' <<< "$status"; then
            return 0
        fi
        sleep 0.25
    done
    guest "cat '$remote/daemon.log'" >&2
    return 1
}
wait_status failed 1
files=("$work"/archive/*.dcm)
test "${#files[@]}" -eq 1
```

You will see the job enter the outbox. The status `failed` records the first send attempt while the receiver was off. The job still waits on disk for a retry. The receiver's folder still contains only the direct send.

```text
Outbox accepted the job.
2.25.265310147353300431179965549997381426015 failed
```

---
## Bring the archive back
Duration: 2:00

Start the receiver in the same folder. The outbox retries on its own. Wait for the status to become `sent`. Count the files and compare their IDs with the two you sent.

```bash
start_archive
wait_status sent 2
files=("$work"/archive/*.dcm)
test "${#files[@]}" -eq 2
for file in "${files[@]}"; do
    instance_id "$file"
done | sort > "$work/received-ids"
printf '%s\n' "$direct_id" "$retry_id" | sort | diff - "$work/received-ids"
printf 'Archive has two images, one copy of each ID.\n'
```

The archive has one file from the direct send and one file from the retry. For a service that uses retries, keep the same image ID on every attempt.

```text
2.25.265310147353300431179965549997381426015 sent
Archive has two images, one copy of each ID.
```

---
## Stop the test
Duration: 1:00

Stop the receiver. You will see the stop message. Stop your QEMU guest when you finish. The two images and the build log stay in your work folder.

```bash
stop_archive
test -z "$(ss -Hltn 'sport = :31112')"
unset SSHPASS
printf 'Test archive stopped.\n'
```

```text
Test archive stopped.
```
