#!/bin/sh
set -eu

if [ "$(id -u)" != 0 ]; then
    echo 'The outbox startup script needs root to register the device.' >&2
    exit 1
fi

home=${1:?Pass the absolute installed outbox folder.}
shift
case "$home" in
    /*) ;;
    *) echo 'Use an absolute outbox folder.' >&2; exit 1 ;;
esac

device=/dev/dicom/outbox
if [ -c "$device" ]; then
    echo 'The outbox device is already registered.' >&2
    exit 1
fi
if [ ! -x "$home/dicom-outboxd" ] || [ ! -x "$home/storescu" ] || [ ! -r "$home/dicom.dic" ]; then
    echo 'Install the daemon, archive sender and dictionary before starting the outbox.' >&2
    exit 1
fi

umask 077
queue=$home/queue
if [ -L "$queue" ]; then
    echo 'The outbox queue must be a directory.' >&2
    exit 1
fi
mkdir -p -m 700 "$queue"
chmod 700 "$queue"
chown qnxuser "$queue"

DCMDICTPATH="$home/dicom.dic" "$home/dicom-outboxd" \
    --queue "$queue" --storescu "$home/storescu" "$@" </dev/null >>"$home/outbox.log" 2>&1 &
pid=$!
if ! waitfor "$device" 15 || ! kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || :
    wait "$pid" 2>/dev/null || :
    echo "The outbox did not register $device. See $home/outbox.log." >&2
    exit 1
fi
