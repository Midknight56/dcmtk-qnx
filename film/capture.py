"""Capture the real scan station session and archive recovery."""

import argparse
from collections import Counter
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
GATE_REPORT = ROOT / "evidence/gate-lead-20261202-repo-qvm.md"
GATE_ROWS = {
    "H1": ("Queue and station contracts", "Passed"),
    "T0": ("Archive connection", "Association accepted"),
    "T1": ("Original port error record", "Record retained"),
    "T2 base": ("Base modules", "275 of 275"),
    "T2 image": ("Image handling", "6 of 6"),
    "T2 network": ("Network modules", "54 of 54"),
    "T3": ("Build check agreement", "274 of 274"),
    "T4": ("Network exchanges", "7 of 7"),
    "T5": ("Archive recovery", "1,000 unique images"),
    "T6": ("Operator session and tagging", "7 checks"),
    "T7": ("Clean build recipe", "2 packages, 4 echoes"),
}


def gate_rows():
    rows = {}
    for line in GATE_REPORT.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.split("|")[1:-1]]
        if len(cells) == 5 and cells[0] in GATE_ROWS:
            key, _, result, detail, _ = cells
            if key in rows or result != "PASS":
                raise ValueError(f"invalid gate evidence for {key}")
            rows[key] = detail
    expected = {
        "H1": "contracts passed", "T0": "Association accepted", "T1": "citrus_csmapper.c",
        "T2 base": "275 of 275", "T2 image": "6 of 6", "T2 network": "54 of 54",
        "T3": "274 of 274", "T4": "7 of 7", "T5": "1000 unique ids, 1000 matching objects",
        "T6": "3 session checks and 4 tagger checks passed", "T7": "2 packages checked, order read, 4 echoes",
    }
    if rows.keys() != expected.keys() or any(proof not in rows[key] for key, proof in expected.items()):
        raise ValueError("gate evidence differs from the film table")
    return [[key, *value, "PASS"] for key, value in GATE_ROWS.items()]


def station_module():
    path = ROOT / "product/scanstation/tests/t6.py"
    spec = importlib.util.spec_from_file_location("station_check", path)
    station = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(station)
    return station


def capture(work, machine):
    station = station_module()
    station.BUILD = work
    station.MACHINE = machine
    station.REMOTE = "/data/station"
    services = []
    results = {"gate": gate_rows()}

    start_services = station.begin_services

    def remember_services(folder, ports, processes):
        start_services(folder, ports, processes)
        services.extend((folder, processes))

    station.begin_services = remember_services

    def exercise(ports, bitmap):
        worklist, dicom, http = ports
        folder, processes = services
        pixels = bitmap.read_bytes()[54:]
        stride = 256 * 3
        expected_pixels = b"".join(pixels[n:n + stride] for n in range(len(pixels) - stride, -1, -stride))

        def status(uid):
            command = f"{station.REMOTE}/scanstation status"
            rows = station.guest(command, capture_output=True).stdout.splitlines()
            return next((line.split()[1:] for line in rows if line.split()[0] == uid), [])

        def submit(name):
            transcript, _ = station.capture(worklist, "complete.txt", "phantom.bmp", f"{name}.dcm", name)
            submitted = re.search(r"^Submitted ([0-9.]+)$", transcript, re.M)
            station.require(submitted and "Confirmed tags" in transcript, "confirmation or submission missing")
            return transcript, submitted[1]

        def instances():
            return station.archive(http, "instances")

        def archived(instance, uid):
            tags = station.archive(http, f"instances/{instance}/simplified-tags")
            expected = {
                "SOPInstanceUID": uid, "AccessionNumber": "PHANTOM002", "PatientID": "CALIBRATION",
                "PatientName": "CALIBRATION^CONFIRMED", "StudyDescription": 'Confirmed "chart"',
                "Rows": "256", "Columns": "256",
            }
            station.require(all(tags.get(key) == value for key, value in expected.items()),
                            "archive fields differ from confirmed fields")
            raw = station.archive(http, f"instances/{instance}/frames/0/raw", binary=True)
            station.require(raw == expected_pixels, "archive pixels differ from captured chart")
            return tags, raw

        transcript, first = submit("confirmed")
        station.wait_for(lambda: status(first) == ["sent", "1"], "first image did not reach archive once")
        initial = instances()
        station.require(len(initial) == 1, "expected one initial archive image")
        tags, raw = archived(initial[0], first)
        results.update(transcript=transcript.splitlines(), first=first, fields=tags)
        (work / "chart.rgb").write_bytes(raw)
        print("Confirmed chart stored. Archive fields and pixels match.")

        archive = processes[1]
        command = archive.args
        archive.terminate()
        archive.wait(timeout=10)
        for port in (dicom, http):
            with socket.socket() as probe:
                probe.settimeout(2)
                station.require(probe.connect_ex(("127.0.0.1", port)) != 0,
                                "archive listener is still open")
        _, second = submit("queued")
        station.wait_for(lambda: status(second) == ["failed", "1"],
                         "second image did not enter the retry queue")
        results["second"] = second
        print("Archive stopped. One image is waiting to retry.")

        env = {**os.environ, "LD_PRELOAD": str(folder / "loopback.so")}
        with (folder / "archive-return.log").open("w", encoding="utf-8") as log:
            processes.append(subprocess.Popen(command, env=env, stdout=log, stderr=log))
        station.wait_for(lambda: status(second)[:1] == ["sent"], "queued image did not reach archive")
        final = instances()
        received = set(final) - set(initial)
        station.require(len(final) == 2 and len(received) == 1 and initial[0] in final,
                        "archive did not retain exactly one new image")
        restored = received.pop()
        archived(restored, second)
        changes = station.archive(http, "changes?limit=100")
        new_images = Counter(change["ID"] for change in changes["Changes"]
                             if change["ChangeType"] == "NewInstance")
        station.require(changes["Done"] and new_images == Counter(final),
                        "archive did not record exactly one receipt per image")
        results["archive_before"] = len(initial)
        results["archive_after"] = len(final)
        results["new_receipts"] = new_images[restored]
        results["attempts"] = int(status(second)[1])
        print("Archive returned. Exactly one new receipt. Archive fields and pixels match.")

    station.exercise = exercise
    station.main()
    (work / "capture.json").write_text(json.dumps(results), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("machine")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        capture(args.work, args.machine)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Film capture stopped. {error}")
