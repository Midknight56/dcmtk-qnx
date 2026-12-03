"""Shared fixtures for the event and startup runs."""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import runpy
import signal
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[3]
BUILD = Path.home() / "build/dcmtk-qnx/events"
QVM = ("bash", ROOT / "tools/qvm")
MACHINE = "dcmtk-g3"
REMOTE = "/data/station-events"
DEVICE = "/dev/dicom/outbox"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "product/scanstation/tests"))
from t6 import archive, begin_services, host_ports, require, wait_for


def run(*args, check=True, timeout=120, **options):
    return subprocess.run(args, check=check, timeout=timeout, text=True, **options)


def guest(machine, command, root=False, **options):
    return run(*QVM, "sudo" if root else "ssh", machine, command, **options)


def machine_states():
    rows = run(*QVM, "list", capture_output=True).stdout.splitlines()[1:]
    return dict(row.split()[:2] for row in rows)


def stop_guest(machine):
    run(*QVM, "down", machine, capture_output=True)
    require(machine_states().get(machine) != "active", "The test guest is still active")



def guest_limit():
    """How many test guests this PC may run at once. GUEST_LIMIT, default 2."""
    value = os.environ.get("GUEST_LIMIT", "2")
    require(value.isdigit() and 1 <= int(value) <= 99, "Set GUEST_LIMIT to a number from 1 to 99.")
    return int(value)

def start_guest(machine, keep=False):
    while True:
        states = machine_states()
        require(states.get(machine) != "active", "The test guest name is already in use")
        active = sum(state == "active" and name.startswith(("dcmtk-", "iec-"))
                     for name, state in states.items())
        if active < guest_limit():
            break
        print("Waiting for a guest slot", flush=True)
        time.sleep(10)
    args = ["--keep"] if keep else []
    try:
        result = run(*QVM, "up", machine, "--mem", "2G", "--cpus", "2", *args,
                     check=False, capture_output=True, timeout=420)
    except subprocess.TimeoutExpired:
        if machine_states().get(machine) == "active":
            stop_guest(machine)
        raise
    if result.returncode == 0:
        return
    if "already up" not in result.stderr and machine_states().get(machine) == "active":
        stop_guest(machine)
    detail = result.stderr.splitlines()[-1] if result.stderr else "no error text"
    raise RuntimeError(f"Could not start the test guest, exit {result.returncode}, {detail}")


def stop(process):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


@contextmanager
def scene(suite):
    BUILD.mkdir(parents=True, exist_ok=True)
    with (BUILD / "build.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run("bash", ROOT / "tests/target/events/build.sh", BUILD / "bin", timeout=900)
    work = Path(tempfile.mkdtemp(prefix=suite + ".", dir=BUILD))
    bitmap = work / "phantom.bmp"
    runpy.run_path(str(ROOT / "data/render-phantom.py"))["draw_bitmap"](bitmap)
    (work / "confirm.txt").write_text("1\nconfirm\n", encoding="utf-8")
    ports = host_ports()
    services = []
    try:
        begin_services(work, ports, services)
        yield work, ports, services
    finally:
        for process in reversed(services):
            stop(process)


def install(machine, work, extra=()):
    guest(machine, f"mkdir -m 755 {REMOTE} && chown qnxuser {REMOTE}", root=True)
    files = ("dicom-outboxd", "scanstation", "storescu", "dicom.dic", "write-check", "event-exit")
    run(*QVM, "put", machine, *(BUILD / "bin" / name for name in files),
        work / "phantom.bmp", work / "confirm.txt", *extra, REMOTE + "/")
    guest(machine, f"cd {REMOTE} && chmod 755 dicom-outboxd scanstation storescu write-check event-exit")


def capture_command(worklist_port, suffix, retries=False):
    retry = " --wait-for-retry" if retries else ""
    return (f"cd {REMOTE} && DCMDICTPATH={REMOTE}/dicom.dic ./scanstation capture "
            f"10.0.2.2 {worklist_port} SCANSTATION WORKLIST phantom.bmp {REMOTE}/scan{suffix}.dcm"
            f"{retry} < confirm.txt")


def capture_results(output, expected):
    submitted = re.findall(r"^Submitted ([0-9.]+)$", output, re.MULTILINE)
    require(len(submitted) == 1, "The station did not submit exactly one image")
    uid = submitted[0]
    states = re.findall(rf"^{re.escape(uid)} (sent|failed)$", output, re.MULTILINE)
    require(states == expected, f"Expected completion states {expected}, got {states}")
    return uid


def archive_ids(http):
    return [archive(http, f"instances/{key}")["MainDicomTags"]["SOPInstanceUID"]
            for key in archive(http, "instances")]


def main(mrun):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        mrun()
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr.strip(), file=sys.stderr)
        sys.exit(f"Test command exited with {error.returncode}")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
