"""Record the guest terminal and the live product viewer."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from io import BytesIO
import importlib.util
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from PIL import Image
import pexpect

from check import CLIPS, VIEW_FPS



ROOT = Path(__file__).resolve().parents[1]
TAGGER_HOME = Path.home() / "build/dcmtk-qnx/11-k"
GATE_REPORT = ROOT / "evidence/gate-20261203-pair.md"
GATE_PAIR = "priority 20 met 14986 of 15000 (99.9 %), priority 8 met 9000 of 15000 (60.0 %)"
GATE_ROWS = {
    "H1": ("Queue and station contracts", "Passed"),
    "T0": ("Archive connection", "Association accepted"),
    "T1": ("Original port error record", "Record retained"),
    "T2 base": ("Base modules", "275 of 275"),
    "T2 image": ("Image handling", "6 of 6"),
    "T2 network": ("Network modules", "54 of 54"),
    "T3": ("Build check agreement", "274 of 274"),
    "T4": ("Network exchanges", "7 of 7"),
    "T5": ("Archive recovery", "1,000 of 1,000 objects"),
    "T6": ("Operator session and tagging", "7 checks"),
    "T7": ("Clean build recipe", "2 packages, 4 echoes"),
    "T8": ("Capture under load while retrying", "priority 20: 99.9 %, priority 8: 60.0 %"),
    "T9": ("Results as pulses", "0 status polls"),
    "T10": ("Boot start as qnxuser", "Other users refused"),
}


def gate_rows():
    rows = {}
    report = GATE_REPORT.read_text(encoding="utf-8")
    if GATE_PAIR not in report:
        raise ValueError("gate evidence has no same run priority pair")
    for line in report.splitlines():
        cells = [cell.strip() for cell in line.split("|")[1:-1]]
        if len(cells) == 5 and cells[0] in GATE_ROWS:
            key, _, result, detail, _ = cells
            if key in rows or result != "PASS":
                raise ValueError(f"invalid gate evidence for {key}")
            rows[key] = detail
    expected = {
        "H1": "contracts passed", "T0": "Association accepted", "T1": "citrus_csmap",
        "T2 base": "275 of 275", "T2 image": "6 of 6", "T2 network": "54 of 54",
        "T3": "274 of 274", "T4": "7 of 7", "T5": "1000 of 1000 objects through /dev/dicom/outbox, 1000 distinct IDs",
        "T6": "3 session checks and 4 tagger checks passed", "T7": "2 packages checked, order read, 4 echoes",
        "T8": "at least 90 % of capture deadlines met in each phase",
        "T9": "20 images, 20 first outcomes, 5 retry outcomes, 0 status polls",
        "T10": "user1 was refused with EACCES",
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


def pause_until(start, seconds):
    time.sleep(max(0, start + seconds - time.monotonic()))


@contextmanager
def terminal(work, station, name):
    info = subprocess.check_output(["qvm", "info", station.MACHINE], text=True)
    port = re.search(r"^ssh_port=(\d+) ", info, re.M)[1]
    guest_shell = (
        f"cd {station.REMOTE} && "
        "export PS1='QNX> ' ENV=/dev/null TERM=vt100 && exec /bin/sh -i"
    )
    ssh = [
        "sshpass", "-e", "ssh", "-tt", "-p", port,
        "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
        "-o", "LogLevel=ERROR", "qnxuser@127.0.0.1", guest_shell,
    ]
    session = pexpect.spawn(
        "asciinema", ["rec", "-q", "--cols", "86", "--rows", "23",
                      "-c", shlex.join(ssh), str(work / name)],
        encoding="utf-8", timeout=15, env={**os.environ, "SSHPASS": "qnxuser"},
    )
    session.delaybeforesend = 0
    try:
        session.expect_exact("QNX> ")
        yield session, time.monotonic()
        session.sendline("exit")
        session.expect(pexpect.EOF)
        session.close()
        if session.exitstatus != 0:
            raise ValueError("Terminal recording did not close cleanly")
    finally:
        session.close(force=True)


def record_viewer(work, name, url, size, duration, ready, refresh):
    from playwright.sync_api import sync_playwright

    directory = work / name
    directory.mkdir()
    width, height = size
    with sync_playwright() as player:
        browser = player.chromium.launch(headless=True, args=["--disable-gpu"],
                                         executable_path=os.environ.get("FILM_CHROMIUM"))
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto(url, wait_until="load", timeout=5000)
            start = time.monotonic()
            for index in range(duration * VIEW_FPS):
                pause_until(start, index / VIEW_FPS)
                if refresh.is_set() and index % (VIEW_FPS // 2) == 0:
                    page.reload(wait_until="load", timeout=3000)
                (directory / f"{index:04}.png").write_bytes(
                    page.screenshot(timeout=3000, animations="disabled")
                )
                if not index:
                    ready.set()
            marker = page.locator("dd").all_text_contents()
            if len(marker) != 3:
                raise ValueError("The viewer did not show the stored image")
            if name == "arrival" and page.evaluate("document.documentElement.scrollHeight > innerHeight"):
                raise ValueError("The full archive page does not fit in the capture")
        finally:
            browser.close()
            if browser.is_connected():
                raise ValueError("Browser is still connected after cleanup")
    print(f"Browser closed: {name}.", flush=True)
    return marker


def start_viewer(pool, work, name, url, size, duration, refresh):
    ready = threading.Event()
    recording = pool.submit(record_viewer, work, name, url, size, duration, ready, refresh)
    deadline = time.monotonic() + 15
    while not ready.wait(0.1):
        if recording.done():
            recording.result()
        if time.monotonic() >= deadline:
            raise ValueError("Viewer did not produce its first frame")
    return recording


def abdomen_picture(work):
    draw = runpy.run_path(str(ROOT / "product/tagger/samples.py"))["write_samples"]
    picture = next(path for path, label in draw(work) if label == "ABDOMEN")
    return picture.rename(work / "abdomen.bmp")


@contextmanager
def model_listener(work, station, bitmap):
    weights = Path(os.environ.get("FILM_TAGGER_MODEL", TAGGER_HOME / "model/model.int8.onnx")).expanduser()
    python = Path(os.environ.get("FILM_TAGGER_PYTHON", TAGGER_HOME / ".venv/bin/python")).expanduser()
    receipt, log = work / "model-receipt.txt", work / "model.log"
    receipt.write_text("", encoding="ascii")
    with log.open("w", encoding="utf-8") as output:
        process = subprocess.Popen(
            [str(python), "-B", str(ROOT / "film/serve-suggestion.py"), str(weights), str(bitmap), str(receipt)],
            stdout=output, stderr=output,
        )

    def ready():
        if process.poll() is not None:
            raise ValueError("Picture suggestions stopped during startup. " + log.read_text().strip())
        return bool(re.search(r"^Listening on (\d+)$", log.read_text(), re.M))

    try:
        station.wait_for(ready, "Picture suggestions did not start")
        port = int(re.search(r"^Listening on (\d+)$", log.read_text(), re.M)[1])
        yield port, receipt
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@contextmanager
def forward_model(station, port):
    with tempfile.TemporaryDirectory(prefix="film-forward.") as folder:
        control = Path(folder) / "socket"
        command = ("qvm", "ssh", station.MACHINE, "-S", str(control))
        try:
            station.run(*command, "-o", "ExitOnForwardFailure=yes", "-M", "-fNT",
                        "-R", f"127.0.0.1:{port}:127.0.0.1:{port}")
            yield
        finally:
            if control.exists():
                station.run(*command, "-O", "exit")


def record_suggestion(work, station, worklist, status, services, previous):
    bitmap = abdomen_picture(work)
    with model_listener(work, station, bitmap) as (port, receipt), forward_model(station, port):
        station.run("qvm", "put", station.MACHINE, str(bitmap), station.REMOTE + "/")
        station.guest(
            f"cd {station.REMOTE} && printf '%s\n' '#!/bin/sh' "
            f"'export DCMDICTPATH={station.REMOTE}/dicom.dic SCANSTATION_TAGGER_PORT={port}' "
            f"'exec ./scanstation capture {station.GUEST_HOST} {worklist} "
            f"SCANSTATION WORKLIST abdomen.bmp {station.REMOTE}/suggestion.dcm' > suggest && chmod +x suggest"
        )
        duration = sum(CLIPS["05-suggestion"][1])
        with terminal(work, station, "suggestion.cast") as (shell, start):
            pause_until(start, 0.4)
            shell.sendline("./suggest")
            shell.expect_exact("Enter order number or cancel:")
            pause_until(start, 1.4)
            shell.sendline("2")
            shell.expect_exact("Selected PHANTOM002")
            shell.expect(r"PatientName=([^\r\n]+)\r?\nStudyDescription=([^\r\n]+)\r?\n")
            name, study = shell.match.groups()
            shell.expect_exact("BodyPartExamined (picture)=CHEST")
            shell.expect_exact("Enter confirm, reject or cancel:")
            pause_until(start, 4.1)
            shell.sendline("reject")
            shell.expect_exact("Enter PatientName:")
            shell.sendline(name)
            shell.expect_exact("Enter StudyDescription:")
            shell.sendline(study)
            shell.expect_exact("Enter BodyPartExamined or leave blank:")
            pause_until(start, 5.6)
            shell.sendline("ABDOMEN")
            shell.expect_exact(f"PatientName={name}")
            shell.expect_exact(f"StudyDescription={study}")
            shell.expect_exact("BodyPartExamined=ABDOMEN")
            shell.expect_exact("Enter confirm, reject or cancel:")
            pause_until(start, 7.4)
            shell.sendline("confirm")
            shell.expect_exact("Confirmed tags")
            shell.expect(r"Submitted ([0-9.]+)")
            uid = shell.match[1]
            shell.expect_exact("QNX> ")
            pause_until(start, duration + 1)

        station.require(receipt.read_text().splitlines() == ["bitmap"],
                        "The model did not receive exactly one matching bitmap")
    print("Model and tunnel stopped. The model received only the original bitmap.", flush=True)

    station.wait_for(lambda: status(uid) == ["sent", "1"], "Corrected image did not reach the archive once")
    station.wait_for(lambda: services["receipts"].read_text().splitlines() == ["received"] * 3,
                     "Archive did not record a third receipt")
    current = set(services["hospital"].glob("*.dcm"))
    added = current - set(previous)
    station.require(set(previous) <= current and len(added) == 1,
                    "The archive did not keep the prior images and add exactly one corrected image")
    expected = {"0008,0018": uid, "0008,1030": study, "0010,0010": name, "0018,0015": "ABDOMEN"}
    tags = station.run("dcmdump", "--quiet", "--convert-to-utf8",
                       *(option for tag in expected for option in ("+P", tag)),
                       str(added.pop()), capture_output=True).stdout
    actual = dict(re.findall(r"^\(([0-9a-f,]+)\) \w+ \[([^\r\n]*)\]\s+#", tags, re.M))
    station.require(actual == expected, "Archived fields differ from the confirmed correction")
    print("The archive stored the confirmed ABDOMEN with the original name and study.", flush=True)


def capture(work, machine):
    station = station_module()
    station.BUILD = work
    station.MACHINE = machine
    station.REMOTE = "/data/station"
    services = {}
    order_time = CLIPS["01-order"][1][0]
    confirm_time = CLIPS["02-confirm"][1][0]
    archive_time = CLIPS["03-archive"][1][0]
    recovery_time = CLIPS["04-recovery"][1][0]

    def begin_services(folder, ports, stack):
        worklist, dicom, http = ports
        hospital = folder / "hospital"
        hospital.mkdir()
        station.run("cc", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                    str(ROOT / "product/viewer-page/loopback.c"), "-ldl", "-o", str(folder / "loopback.so"))
        station.run("python3", str(ROOT / "film/write-worklist.py"), str(folder / "worklist"))
        env = {**os.environ, "LD_PRELOAD": str(folder / "loopback.so")}
        receipts = folder / "receipts.txt"
        archive = (
            "storescp", "--single-process", "-aet", "ARCHIVE", "-od", str(hospital), "-fe", ".dcm",
            "-xcr", f"echo received >> {shlex.quote(str(receipts))}", "-xs", str(dicom),
        )

        def start(name, command, environment=None):
            with (folder / f"{name}.log").open("a", encoding="utf-8") as log:
                process = subprocess.Popen(command, env=environment, stdout=log, stderr=log)
            stack.append(process)
            return process

        start("worklist", ("wlmscpfs", "--single-process", "-dfp", str(folder / "worklist"), str(worklist)), env)
        start("viewer", ("python3", str(ROOT / "product/viewer-page/serve.py"), str(hospital), str(http)))
        url = f"http://127.0.0.1:{http}/"

        def reachable(port):
            with socket.socket() as probe:
                probe.settimeout(1)
                return probe.connect_ex(("127.0.0.1", port)) == 0

        def start_archive():
            process = start("archive", archive, env)
            station.wait_for(lambda: process.poll() is None and reachable(dicom), "Archive listener was unavailable")
            return process

        process = start_archive()
        station.wait_for(lambda: reachable(worklist) and reachable(http), "Local services did not start")
        services.update(hospital=hospital, url=url, process=process, start=start_archive,
                        reachable=reachable, receipts=receipts)

    def exercise(ports, bitmap):
        worklist, dicom, _ = ports
        guest = station.guest
        guest("hostname station", root=True)
        guest(
            f"cd {station.REMOTE} && printf '%s\n' '#!/bin/sh' "
            f"'export DCMDICTPATH={station.REMOTE}/dicom.dic' "
            f"'exec ./scanstation capture {station.GUEST_HOST} {worklist} "
            'SCANSTATION WORKLIST phantom.bmp "$PWD/$1"\' > capture && chmod +x capture'
        )

        def status(uid):
            output = guest(f"{station.REMOTE}/scanstation status", capture_output=True).stdout
            return next((row.split()[1:] for row in output.splitlines() if row.split()[0] == uid), [])

        def readback(recording, uid, count):
            fields = recording.result(timeout=30)
            station.require(fields == ["CALIBRATION^CONFIRMED", "PHANTOM002", uid],
                            "Visible archive fields differ from the confirmed station fields")
            files = sorted(services["hospital"].glob("*.dcm"))
            station.require(len(files) == count, "Archive has the wrong image count")
            station.require(services["receipts"].read_text().splitlines() == ["received"] * count,
                            "Archive has the wrong receipt count")
            with urllib.request.urlopen(f"{services['url']}image/{uid}.png", timeout=5) as response:
                picture = Image.open(BytesIO(response.read())).convert("RGB")
            with Image.open(bitmap) as original:
                station.require(picture.size == original.size and picture.tobytes() == original.convert("RGB").tobytes(),
                                "Viewer pixels differ from the captured chart")
            return files

        with ThreadPoolExecutor(max_workers=1) as pool:
            first_refresh = threading.Event()
            with terminal(work, station, "station.cast") as (shell, start):
                pause_until(start, 0.2)
                shell.sendline("uname -a")
                shell.expect(r"QNX\s+station\s+8[.]")
                shell.expect_exact("QNX> ")
                pause_until(start, 1)
                shell.sendline("./capture first.dcm")
                shell.expect_exact("Enter order number or cancel:")
                pause_until(start, 4)
                shell.sendline("2")
                shell.expect_exact("Selected PHANTOM002")
                shell.expect_exact("PatientName=PHANTOM^CALIBRATION")
                shell.expect_exact("Enter confirm, reject or cancel:")
                pause_until(start, order_time + 1)
                shell.sendline("reject")
                shell.expect_exact("Enter PatientName:")
                pause_until(start, order_time + 3.5)
                shell.sendline("CALIBRATION^CONFIRMED")
                shell.expect_exact("Enter StudyDescription:")
                pause_until(start, order_time + 6)
                shell.sendline('Confirmed "chart"')
                shell.expect_exact("Enter confirm, reject or cancel:")
                pause_until(start, order_time + 8)
                first = start_viewer(pool, work, "arrival", services["url"], (1720, 766),
                                     archive_time, first_refresh)
                pause_until(start, order_time + 11)
                shell.sendline("confirm")
                shell.expect_exact("Confirmed tags")
                shell.expect(r"Submitted ([0-9.]+)")
                first_uid = shell.match[1]
                first_refresh.set()
                shell.expect_exact("QNX> ")
                pause_until(start, order_time + confirm_time + 1)
            station.wait_for(lambda: status(first_uid) == ["sent", "1"], "First image did not reach the archive once")
            initial = readback(first, first_uid, 1)
            print("First image stored. Visible fields and pixels match.", flush=True)

            archive = services["process"]
            archive.terminate()
            archive.wait(timeout=10)
            station.require(not services["reachable"](dicom), "Archive listener stayed open")
            transcript, _ = station.capture(worklist, "complete.txt", "phantom.bmp", "queued.dcm", "Queue the next chart")
            second_uid = re.search(r"^Submitted ([0-9.]+)$", transcript, re.M)[1]
            station.wait_for(lambda: status(second_uid)[:1] == ["failed"], "Second image did not wait in the outbox")
            print("Archive listener stopped. One image is waiting in the station outbox.", flush=True)

            with terminal(work, station, "recovery.cast") as (shell, start):
                shell.sendline("./scanstation status")
                shell.expect(rf"{re.escape(second_uid)} failed \d+")
                shell.expect_exact("QNX> ")
                refresh = threading.Event()
                recovery = start_viewer(pool, work, "recovery", services["url"], (850, 740),
                                        recovery_time + 2, refresh)
                browser_start = time.monotonic() - start
                time.sleep(4)
                services["start"]()
                refresh.set()
                station.wait_for(lambda: status(second_uid)[:1] == ["sent"], "The queued image did not reach the archive")
                shell.sendline("./scanstation status")
                shell.expect(rf"{re.escape(second_uid)} sent \d+")
                shell.expect_exact("QNX> ")
                final = readback(recovery, second_uid, 2)
            station.require(len(set(final) - set(initial)) == 1 and initial[0] in final,
                            "The archive did not retain exactly one new image")
            print("Archive returned. Exactly one new image and one new receipt. Fields and pixels match.", flush=True)
            record_suggestion(work, station, worklist, status, services, final)
            (work / "capture.json").write_text(
                json.dumps({"gate": gate_rows(), "recovery_offset": browser_start}), encoding="utf-8"
            )

    station.begin_services = begin_services
    station.exercise = exercise
    station.main()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("machine")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        capture(args.work, args.machine)
    except pexpect.ExceptionPexpect as error:
        seen = re.search(r"before \(last \d+ chars\): (.*)", str(error))
        sys.exit(f"Terminal recording stopped: {str(error).splitlines()[0]} Last screen text: "
                 f"{seen[1] if seen else 'none'}")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Film capture stopped. {error}")
