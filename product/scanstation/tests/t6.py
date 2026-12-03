"""Exercise the station terminal, queue device and independent archive."""

import json
import os
from pathlib import Path
import re
import runpy
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request


STATION = Path(__file__).resolve().parents[1]
ROOT = STATION.parents[1]
BUILD = Path.home() / "build/dcmtk-qnx/port-g"
MACHINE = "dcmtk-port-g-1"
REMOTE = "/data/scanstation-t6"
GUEST_HOST = "10.0.2.2"
DCMTK = Path(os.environ.get("DCMTK_BUILD_DIR", str(BUILD.parent / "dcmtk-port-c/build")))


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, timeout=90, **kwargs)


def guest(command, root=False, **kwargs):
    return run("qvm", "sudo" if root else "ssh", MACHINE, command, **kwargs)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def wait_for(probe, message):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if probe():
            return
        time.sleep(0.25)
    raise RuntimeError(message)


def host_ports():
    with socket.socket() as worklist, socket.socket() as dicom, socket.socket() as http:
        sockets = (worklist, dicom, http)
        for listener in sockets:
            listener.bind(("127.0.0.1", 0))
        return tuple(listener.getsockname()[1] for listener in sockets)


def archive(port, path, binary=False):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/{path}", timeout=2) as response:
        return response.read() if binary else json.load(response)


def begin_services(work, ports, stack):
    worklist, dicom, http = ports
    env = dict(os.environ, LD_PRELOAD=str(work / "loopback.so"))
    run("cc", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
        str(ROOT / "product/viewer-page/loopback.c"), "-ldl", "-o", str(work / "loopback.so"))
    run("python3", str(ROOT / "data/write-worklist.py"), str(work / "worklist"))
    config = work / "archive.json"
    config.write_text(json.dumps({
        "StorageDirectory": str(work / "archive"), "IndexDirectory": str(work / "archive"),
        "DicomAet": "ARCHIVE", "DicomPort": dicom, "DicomCheckCalledAet": True,
        "DicomAlwaysAllowStore": True, "HttpPort": http,
        "RemoteAccessAllowed": False, "AuthenticationEnabled": False,
    }), encoding="utf-8")
    for command in (("wlmscpfs", "--single-process", "-dfp", str(work / "worklist"), str(worklist)),
                    ("Orthanc", str(config))):
        with (work / f"{command[0]}.log").open("w") as log:
            stack.append(subprocess.Popen(command, env=env, stdout=log, stderr=log))

    def ready():
        for process in stack:
            require(process.poll() is None, f"Host fixture stopped. See {work}")
        try:
            with socket.create_connection(("127.0.0.1", worklist), timeout=2):
                return archive(http, "instances") == []
        except OSError:
            return False

    wait_for(ready, "Worklist and archive did not become ready")


def capture(port, script, picture, output, step, code=0):
    command = (f"cd {REMOTE} && DCMDICTPATH={REMOTE}/dicom.dic ./scanstation capture "
               f"{GUEST_HOST} {port} SCANSTATION WORKLIST {picture} {REMOTE}/{output}")
    try:
        result = guest(f"{command} < {script}", capture_output=True)
    except subprocess.CalledProcessError as error:
        if error.returncode != code:
            raise RuntimeError(f"{step}: exit {error.returncode}: {error.stderr.strip()}") from error
        return error.stdout, error.stderr
    require(code == 0, f"{step}: expected exit {code}")
    return result.stdout, result.stderr


def exercise(ports, bitmap):
    worklist, _, http = ports

    def status():
        return guest(f"{REMOTE}/scanstation status", capture_output=True).stdout.splitlines()

    cancelled, _ = capture(worklist, "cancel.txt", "phantom.bmp", "cancelled.dcm",
                           "Query worklist for cancellation")
    print(cancelled, end="")
    require("1 PHANTOM001 PHANTOM PHANTOM001" in cancelled and
            "2 PHANTOM002 CALIBRATION PHANTOM002" in cancelled, "Expected both worklist orders")
    require("Selected PHANTOM001" in cancelled and "Cancelled" in cancelled,
            "Expected explicit cancellation of the first order")
    guest(f"test ! -e {REMOTE}/cancelled.dcm")
    require(status() == [] and archive(http, "instances") == [], "Cancellation queued or stored an image")
    print("PASS: Cancelled session left no file, job or archive instance")

    _, wrap_error = capture(worklist, "complete.txt", "missing.bmp", "missing.dcm",
                            "Reject missing picture after confirmation", code=1)
    require("picture" in wrap_error, "Expected picture error")
    guest(f"test ! -e {REMOTE}/missing.dcm")
    require(status() == [] and archive(http, "instances") == [], "Failed wrap queued or stored an image")
    print("PASS: Failed wrap left no file, job or archive instance")

    completed, _ = capture(worklist, "complete.txt", "phantom.bmp", "captured.dcm",
                           "Confirm and submit corrected tags")
    print(completed, end="")
    proposal = ("Selected PHANTOM002", "PatientName=TEST^CALIBRATION",
                "StudyDescription=Calibration chart", "Proposal rejected",
                'PatientName=CALIBRATION^CONFIRMED', 'StudyDescription=Confirmed "chart"',
                "Confirmed tags")
    position = 0
    for marker in proposal:
        position = completed.find(marker, position)
        require(position >= 0, f"Missing operator step {marker}")
        position += len(marker)
    submitted = re.search(r"^Submitted ([0-9.]+)$", completed, re.MULTILINE)
    require(submitted is not None, "Expected submitted image ID")
    uid = submitted[1]
    wait_for(lambda: status() == [f"{uid} sent 1"], "Expected one sent job with one attempt")
    instances = archive(http, "instances")
    require(len(instances) == 1, f"Expected one archive instance, found {len(instances)}")
    instance = instances[0]
    tags = archive(http, f"instances/{instance}/simplified-tags")
    expected = {
        "AccessionNumber": "PHANTOM002", "PatientID": "CALIBRATION",
        "StudyInstanceUID": "2.25.265310147353300431179965549997381426022",
        "PatientName": 'CALIBRATION^CONFIRMED', "StudyDescription": 'Confirmed "chart"',
        "SOPInstanceUID": uid, "Rows": "256", "Columns": "256",
        "RequestAttributesSequence": [{"ScheduledProcedureStepID": "PHANTOM002"}],
    }
    for tag, value in expected.items():
        require(tags.get(tag) == value, f"Archive {tag} differs: {tags.get(tag)!r}")
    pixels = bitmap.read_bytes()[54:]
    stride = 256 * 3
    expected_pixels = b"".join(pixels[n:n + stride] for n in range(len(pixels) - stride, -1, -stride))
    require(archive(http, f"instances/{instance}/frames/0/raw", binary=True) == expected_pixels,
            "Archive pixels differ from the fixture")
    print(f"PASS: Status {uid} sent 1. One image with the chosen order, confirmed tags and matching pixels")


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="t6.", dir=BUILD))
    print(f"T6 run files: {work}")
    build_script = STATION / "build.sh"
    binary = work / "scanstation"
    if build_script.is_file():
        run("bash", str(build_script), str(binary))
    run("bash", str(ROOT / "product/outbox/resmgr/build.sh"), str(work / "dicom-outboxd"))
    source = next(line.split("=", 1)[1] for line in (DCMTK / "CMakeCache.txt").read_text().splitlines()
                  if line.startswith("DCMTK_SOURCE_DIR:STATIC="))
    dictionary = Path(source) / "dcmdata/data/dicom.dic"
    bitmap = work / "phantom.bmp"
    runpy.run_path(str(ROOT / "data/render-phantom.py"))["draw_bitmap"](bitmap)
    cancel = work / "cancel.txt"
    cancel.write_text("1\ncancel\n", encoding="utf-8")
    complete = work / "complete.txt"
    complete.write_text('2\nreject\nCALIBRATION^CONFIRMED\nConfirmed "chart"\nconfirm\n', encoding="utf-8")

    services = []
    ports = host_ports()
    owned = False
    try:
        begin_services(work, ports, services)
        boot = subprocess.run(("qvm", "up", MACHINE, "--mem", "4G", "--cpus", "8"),
                              text=True, capture_output=True)
        owned = boot.returncode == 0 or not any(marker in boot.stderr for marker in (
            "already up", "limit reached", "only ", "lock busy"))
        require(boot.returncode == 0, "Guest startup was unavailable. " + boot.stderr.strip())
        guest(f"mkdir -m 755 {REMOTE} && chown qnxuser {REMOTE}", root=True)
        files = [work / "dicom-outboxd", DCMTK / "bin/storescu", dictionary, bitmap, cancel, complete]
        if binary.is_file():
            files.append(binary)
        run("qvm", "put", MACHINE, *(str(path) for path in files), REMOTE + "/")
        guest(f"cd {REMOTE} || exit 1; DCMDICTPATH={REMOTE}/dicom.dic ./dicom-outboxd "
              f"--queue {REMOTE}/queue --storescu {REMOTE}/storescu --plain {GUEST_HOST} {ports[1]} ARCHIVE "
              "</dev/null >outbox.log 2>&1 &", root=True)
        guest("waitfor /dev/dicom/outbox 15")
        exercise(ports, bitmap)
    finally:
        try:
            if owned:
                subprocess.run(("qvm", "get", MACHINE, f"{REMOTE}/outbox.log", str(work)),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        finally:
            try:
                if owned:
                    run("qvm", "down", MACHINE)
                    active = subprocess.run(("systemctl", "is-active", "--quiet", f"qvm-{MACHINE}.service"))
                    require(active.returncode != 0, "Guest still running after cleanup")
                    print("Guest is down")
            finally:
                for service in services:
                    if service.poll() is None:
                        service.terminate()
                    service.wait(timeout=10)
    print("T6 passed")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        sys.exit(f"T6 failed: {error}")
