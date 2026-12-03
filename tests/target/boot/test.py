"""Start from the image startup hook and check two guest accounts."""

import errno
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "events"))
from harness import (DEVICE, MACHINE, REMOTE, ROOT, archive_ids, capture_command, capture_results,
                     guest, install, main, require, scene, start_guest, stop_guest)


HOME = "/data/outbox-boot"
STARTUP = "/system/etc/startup/post_startup.sh"
SCRIPT = ROOT / "product/outbox/boot/outbox-start.sh"


def stage(work, port):
    wrapper = work / "post-startup.sh"
    wrapper.write_text(f"#!/bin/sh\nsh {STARTUP}.saved || exit $?\n"
                       f"exec sh {HOME}/outbox-start.sh {HOME} --plain 10.0.2.2 {port} ARCHIVE\n",
                       encoding="utf-8")
    install(MACHINE, work, (SCRIPT, wrapper))
    guest(MACHINE, f"set -e; test -f {STARTUP}; test ! -e {STARTUP}.saved; mkdir -m 755 {HOME}; "
          f"cd {REMOTE}; cp dicom-outboxd storescu dicom.dic outbox-start.sh {HOME}/; "
          f"cp -p {STARTUP} {STARTUP}.saved; cp post-startup.sh {STARTUP}.new; "
          f"chmod 755 {STARTUP}.new; mv {STARTUP}.new {STARTUP}; sync", root=True, capture_output=True)
    guest(MACHINE, f"test ! -e {DEVICE} && test ! -e {HOME}/queue", capture_output=True)


def exercise(ports):
    worklist, _, http = ports
    guest(MACHINE, f"waitfor {DEVICE} 25", capture_output=True)
    result = guest(MACHINE, f"cat {HOME}/outbox.log; ls -ld {HOME}/queue {DEVICE}",
                   root=True, capture_output=True).stdout
    ready = re.search(r"^Outbox ready, pid ([0-9]+)$", result, re.MULTILINE)
    require(ready is not None, "The startup hook did not start the outbox")
    require(re.search(r"^drwx------\s+\d+\s+qnxuser\s+.* /data/outbox-boot/queue$", result, re.MULTILINE),
            "The queue directory does not have the expected owner and mode")
    require(re.search(r"^crw-rw-r--\s+\d+\s+root\s+qnxuser\s+.* /dev/dicom/outbox$", result, re.MULTILINE),
            "The device does not have the expected owner, group and mode")
    account = guest(MACHINE, "id -un && id -u && id -g", capture_output=True).stdout.split()
    require(len(account) == 3 and account[0] == "qnxuser", "Expected the station account")
    credentials = guest(MACHINE, f"pidin -p {ready[1]} -F %U:%V:%W:%X:%Y:%Z",
                        root=True, capture_output=True).stdout.splitlines()
    expected = account[1:] * 3
    require(len(credentials) == 2 and re.split(r"\s*:\s*", credentials[1].strip()) == expected,
            "The outbox did not drop its real, effective and saved IDs to qnxuser")
    print("PASS the outbox runs as qnxuser after boot")
    captured = guest(MACHINE, capture_command(worklist, 0), capture_output=True)
    uid = capture_results(captured.stdout, ["sent"])
    require(archive_ids(http) == [uid], "The archive does not hold the station image")
    print("PASS boot started the outbox and qnxuser sent one image")

    command = (f"sudo -u user1 id -un && sudo -u user1 {REMOTE}/write-check "
               f"{REMOTE}/confirm.txt {errno.EACCES}")
    refused = guest(MACHINE, command, root=True, capture_output=True)
    require(refused.stdout.strip() == "user1", "The denied write did not run as user1")
    print("PASS user1 was refused with EACCES")


def run():
    with scene("boot") as (work, ports, _):
        start_guest(MACHINE)
        try:
            stage(work, ports[1])
        finally:
            stop_guest(MACHINE)
        start_guest(MACHINE, keep=True)
        try:
            exercise(ports)
        finally:
            stop_guest(MACHINE)
            print("Test guest is down")


if __name__ == "__main__":
    main(run)
