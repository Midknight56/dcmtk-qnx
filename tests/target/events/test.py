"""Receive archive completions in the capture station on one fresh guest."""

import os
import re
import subprocess

from harness import (DEVICE, QVM, REMOTE, archive_ids, capture_command, capture_results,
                     guest, install, main, require, scene, start_guest, stop, stop_guest,
                     wait_for)


MACHINE = "dcmtk-g1"


def exercise(work, ports, services):
    worklist, dicom, http = ports

    def daemon_log():
        return guest(MACHINE, f"cat {REMOTE}/outbox.log", capture_output=True).stdout

    guest(MACHINE, f"cd {REMOTE} && DCMDICTPATH={REMOTE}/dicom.dic ./dicom-outboxd "
          f"--queue {REMOTE}/queue --storescu {REMOTE}/storescu --plain 10.0.2.2 {dicom} ARCHIVE "
          "</dev/null >outbox.log 2>&1 &", root=True)
    guest(MACHINE, f"waitfor {DEVICE} 15", capture_output=True)
    ready = re.search(r"^Outbox ready, pid ([0-9]+)$", daemon_log(), re.MULTILINE)
    require(ready is not None, "The outbox did not report its process ID")
    guest(MACHINE, f"{REMOTE}/event-exit", capture_output=True)
    wait_for(lambda: re.findall(r"^Completion registrations ([0-9]+)$", daemon_log(), re.MULTILINE)
             == ["1", "0"], "The exiting client left a completion registration")
    guest(MACHINE, f"kill -0 {ready[1]}", capture_output=True)
    print("PASS early exit released its registration and the outbox stayed up")

    sent = []
    for index in range(15):
        result = guest(MACHINE, capture_command(worklist, index), capture_output=True)
        sent.append(capture_results(result.stdout, ["sent"]))
    require(sorted(archive_ids(http)) == sorted(sent), "Archive differs from the first 15 completions")
    print("PASS 15 stations received sent on the first attempt")

    stop(services[-1])
    clients = []
    transcripts = []
    try:
        for index in range(15, 20):
            transcript = work / f"station{index}.txt"
            transcripts.append(transcript)
            with transcript.open("w", encoding="utf-8") as log:
                clients.append(subprocess.Popen((*QVM, "ssh", MACHINE, capture_command(worklist, index, True)),
                                                stdout=log, stderr=subprocess.STDOUT))

        def first_failures():
            require(all(process.poll() is None for process in clients),
                    "A station closed before the retry. See the station output in " + str(work))
            return all(re.search(r"^[0-9.]+ failed$", path.read_text(), re.MULTILINE) for path in transcripts)

        wait_for(first_failures, "Five stations did not report a failed attempt")
        with (work / "archive-retry.log").open("w", encoding="utf-8") as log:
            env = dict(os.environ, LD_PRELOAD=str(work / "loopback.so"))
            services.append(subprocess.Popen(("Orthanc", work / "archive.json"), env=env, stdout=log, stderr=log))
        for process, transcript in zip(clients, transcripts):
            require(process.wait(timeout=110) == 0, "A retry station exited with an error")
            sent.append(capture_results(transcript.read_text(), ["failed", "sent"]))
    finally:
        for process in clients:
            stop(process)

    require(len(set(sent)) == 20 and sorted(archive_ids(http)) == sorted(sent),
            "Archive does not contain the 20 notified images")
    log = daemon_log()
    require("Outbox status snapshot" not in log, "A station polled the outbox status")
    require("Could not deliver completion event" not in log, "The outbox lost a completion event")
    require(log.rstrip().endswith("Completion registrations 0"), "A completion registration remained open")
    guest(MACHINE, f"{REMOTE}/scanstation status", capture_output=True)
    require(daemon_log().splitlines().count("Outbox status snapshot") == 1, "Status read control was not counted")
    print("PASS 5 stations received failed and then sent on retry")
    print("PASS 20 images, 20 first outcomes, 5 retry outcomes, 0 status polls")


def run():
    with scene("events") as (work, ports, services):
        start_guest(MACHINE)
        try:
            install(MACHINE, work)
            exercise(work, ports, services)
        finally:
            stop_guest(MACHINE)
            print("Test guest is down")


if __name__ == "__main__":
    main(run)
