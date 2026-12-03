"""Check capture deadlines while the outbox retries and drains."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BUILD = Path.home() / "build/dcmtk-qnx/capture"
QVM = ROOT / "tools/qvm"
REMOTE = "/data/outbox-capture"
IDS = {f"2.25.1832277004615787123.{210000 + n}" for n in range(200)}

# Run the checked out script even when Windows wrote CRLF endings.
QVM_COMMAND = [str(QVM)]
if QVM.read_bytes().split(b"\n", 1)[0].endswith(b"\r"):
    QVM_COMMAND = ["bash", "-c", """exec bash -c "$(sed 's/\r$//' "$0")" "$0" "$@" """,
                   str(QVM)]

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from t5 import image, require


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def guests():
    listing = run(*QVM_COMMAND, "list", capture_output=True).stdout.splitlines()[1:]
    return {fields[0] for line in listing if (fields := line.split())[1] == "active"}


def active_count(name):
    running = guests()
    require(name in running, "Test guest is no longer active")
    return len(running)


@contextmanager
def guest_machine(name):
    while True:
        running = guests()
        require(name not in running, "Requested guest is already active")
        if sum(guest.startswith(("dcmtk-", "iec-")) for guest in running) < 2:
            break
        time.sleep(5)
    owned = True
    try:
        result = subprocess.run([*QVM_COMMAND, "up", name, "--mem", "2G", "--cpus", "2"],
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if result.returncode and ("limit reached" in result.stdout or "already up" in result.stdout):
            owned = False
            raise RuntimeError(result.stdout.strip())
        require(result.returncode == 0, "Could not start the test guest")
        yield
    finally:
        if owned:
            run(*QVM_COMMAND, "down", name, stdout=subprocess.DEVNULL)
            require(name not in guests(), "Test guest is still active")
            print("Guest stopped.")


def guest(name, command, *, root=False, **kwargs):
    return run(*QVM_COMMAND, "sudo" if root else "ssh", name, command, **kwargs)


def status(name):
    result = guest(name, "cat /dev/dicom/outbox", capture_output=True, timeout=20)
    rows = {}
    for uid, state, attempts in map(str.split, result.stdout.splitlines()):
        require(uid not in rows and state in {"queued", "failed", "sending", "sent"},
                "Unexpected outbox status")
        rows[uid] = (state, int(attempts))
    require(rows.keys() == IDS, "Expected 200 accepted jobs")
    return rows


def build_capture(work):
    run("qcc", "-Vgcc_ntox86_64", "-D_QNX_SOURCE", "-std=c11", "-Wall", "-Wextra",
        "-Werror", "-O2", str(HERE / "capture_loop.c"), "-o", str(work / "capture_loop"))


def prepare(work):
    dcmtk = Path(os.environ.get("DCMTK_BUILD_DIR", str(BUILD.parent / "port-c/build")))
    storescu = dcmtk / "bin/storescu"
    require(storescu.is_file(), "Set DCMTK_BUILD_DIR to a guest build with storescu")
    cache = (dcmtk / "CMakeCache.txt").read_text()
    source = next((line.split("=", 1)[1] for line in cache.splitlines()
                   if line.startswith("DCMTK_SOURCE_DIR:STATIC=")), "")
    dictionary = Path(source) / "dcmdata/data/dicom.dic"
    require(bool(source) and dictionary.is_file(), "DICOM dictionary is missing")
    run("bash", str(ROOT / "product/outbox/resmgr/build.sh"), str(work / "dicom-outboxd"))
    run("q++", "-Vgcc_ntox86_64", "-D_QNX_SOURCE", "-std=c++17",
        "-Wall", "-Wextra", "-Werror", "-O2",
        str(HERE.parent / "resmgr/client.cpp"), "-o", str(work / "client"))

    for index, uid in enumerate(sorted(IDS)):
        filename = f"{index}.dcm"
        (work / filename).write_bytes(image(uid, index))
        record = {"id": uid, "file_path": f"{REMOTE}/{filename}",
                  "tag_text": '{"00100010":"Fixture^Test"}'}
        (work / f"{index}.job").write_text(json.dumps(record) + "\n", encoding="utf-8")
    run("dcmodify", "-nb", "-i", "(0010,0020)=CAPTUREFIXTURE",
        "-i", "(0020,000D)=2.25.1832277004615787123.210901",
        "-i", "(0020,000E)=2.25.1832277004615787123.210902",
        *(str(file) for file in sorted(work.glob("*.dcm"))))
    return storescu, dictionary


def start_outbox(name, work, storescu, dictionary, port):
    guest(name, f"mkdir -m 755 {REMOTE} && chown qnxuser {REMOTE}", root=True)
    run(*QVM_COMMAND, "put", name, *sorted(work.iterdir()), storescu, dictionary, REMOTE + "/")
    guest(name, f"cd {REMOTE} && chmod 755 capture_loop client dicom-outboxd storescu")
    command = (f"cd {REMOTE} || exit 1; DCMDICTPATH={REMOTE}/dicom.dic "
               f"./dicom-outboxd --queue {REMOTE}/queue --storescu {REMOTE}/storescu "
               f"--plain 10.0.2.2 {port} ARCHIVE </dev/null >daemon.log 2>&1 &")
    guest(name, command, root=True, timeout=20)
    for _ in range(40):
        output = guest(name, f"cat {REMOTE}/daemon.log 2>/dev/null || true",
                       capture_output=True, timeout=15).stdout
        ready = re.search(r"^Outbox ready, pid ([1-9][0-9]*)$", output, re.MULTILINE)
        if ready:
            break
        time.sleep(0.25)
    else:
        raise RuntimeError(f"Outbox did not report ready. {output.strip()}")
    guest(name, f"cd {REMOTE} && for job in *.job; do ./client \"$job\" 0 || exit 1; done",
          timeout=300)
    return int(ready[1])


@contextmanager
def archive(port, folder):
    folder.mkdir()
    with subprocess.Popen(["storescp", "--log-level", "error", "--disable-host-lookup",
                           "--aetitle", "ARCHIVE", "--output-directory", str(folder),
                           str(port)], stdout=subprocess.DEVNULL) as server:
        try:
            for _ in range(40):
                require(server.poll() is None, "Archive stopped before it accepted connections")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Archive did not accept connections")
            yield server
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def capture(name, sender, seconds, red, archive_args=None, loaded=False):
    active = {active_count(name)}
    command = f"cd {REMOTE} && exec ./capture_loop {seconds} {sender}"
    if red:
        command += " red"
    elif loaded:
        command += " loaded"
    with tempfile.TemporaryFile(mode="w+t", dir=BUILD) as errors:
        with subprocess.Popen([*QVM_COMMAND, "ssh", name, command], text=True,
                              stdout=subprocess.PIPE, stderr=errors, start_new_session=True,
                              env={**os.environ, "QVM_TIMEOUT": str(seconds + 90)}) as process:
            try:
                require(select.select([process.stdout], [], [], 30)[0],
                        "Capture did not report ready")
                ready = process.stdout.readline().strip()
                if ready != "READY":
                    process.wait(timeout=5)
                    errors.seek(0)
                    raise RuntimeError(f"Capture did not start. {errors.read().strip()}")
                stored_during_capture = False
                if archive_args:
                    with archive(*archive_args) as server:
                        while process.poll() is None:
                            require(server.poll() is None, "Archive stopped during capture")
                            stored_during_capture |= any(archive_args[1].iterdir())
                            active.add(active_count(name))
                            time.sleep(1)
                        output = process.communicate()[0]
                else:
                    while process.poll() is None:
                        active.add(active_count(name))
                        time.sleep(1)
                    output = process.communicate()[0]
                errors.seek(0)
                require(process.returncode == 0, f"Capture loop stopped. {errors.read().strip()}")
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()

    result = re.fullmatch(r"RESULT ([0-9]+) ([0-9]+) ([0-9]+) ([0-9]+)", output.strip())
    require(result is not None, "Capture result is missing")
    frames, missed, late, gap = map(int, result.groups())
    require(frames == seconds * 100 and missed <= frames, "Capture frame count differs")
    if min(active) == max(active):
        guest_count = str(min(active))
    else:
        guest_count = f"{min(active)} to {max(active)}"
    return frames, missed, late, gap, guest_count, stored_during_capture


# Pass rule, written on 3 December 2026 before the run it judges.
# The saved control (evidence/tests-capture-before.txt) ran the capture at
# priority 8 under two load threads at priority 11: 35806 of 60000 frames
# on time, 59.7 %. With the capture at priority 20 above the outbox sender,
# each phase must have at least 90 % of frames on time, 30 points above the
# control. The guest shares the PC's cores with other emulated guests, so a
# host pause shows as a late frame whatever the priority; the limit leaves
# room for that and still asks for a clear win over the control.
CONTROL_MET, CONTROL_FRAMES = 35806, 60000
MET_PERCENT = 90

# Same run comparison, written on 3 December 2026 before the run it reports.
# After the retry phase, and while the archive is still closed, the same guest
# runs the capture twice under the same two load threads at priority 11:
# first at priority 20, then at priority 8. Only the capture priority differs.
# Both results are printed whatever they are. They are not part of the pass rule.
PAIR_SECONDS = 150


def within_limit(result):
    frames, missed = result[0], result[1]
    return (frames - missed) * 100 >= frames * MET_PERCENT


def print_result(phase, result):
    frames, missed, _, _, count, _ = result
    print(f"| {phase} | {frames} | {frames - missed} | {missed} | "
          f"{(frames - missed) * 100 / frames:.1f} % | {count} |")


def verify_archive(folder):
    files = sorted(folder.iterdir())
    require(len(files) == len(IDS), "Archive did not store 200 files")
    output = run("dcmdump", "+P", "0008,0018", *files, capture_output=True).stdout
    received = re.findall(r"^\(0008,0018\) UI \[([^\]]+)\]", output, re.MULTILINE)
    require(len(received) == len(IDS) and set(received) == IDS,
            "Archive instances differ from the 200 submitted instances")


def exercise(name, work, storescu, dictionary, seconds, red):
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
        sender = start_outbox(name, work, storescu, dictionary, port)
        before = status(name)
        print("Measured in the QEMU emulator on an x86_64 PC.")
        print("A frame copy that ends more than one 10 ms period after its tick misses the deadline.")
        print(f"Pass rule: at least {MET_PERCENT} % on time in the Retry and Drain phases.")
        print("| Phase | Frames | Deadlines met | Missed | On time | Active guests |")
        print("| --- | ---: | ---: | ---: | ---: | ---: |")
        retry = capture(name, sender, seconds, red)
        print_result("Retry with extra load" if red else "Retry", retry)
        after = status(name)
        require(all(state != "sent" for state, _ in after.values()),
                "A job reached the closed archive")
        require(any(attempts >= 2 and attempts > before[uid][1]
                    for uid, (_, attempts) in after.items()),
                "No repeat attempt observed during capture")
        if red:
            require(not within_limit(retry), "The low priority control met the deadline limit")
            print("PASS: the low priority control missed more deadlines than the limit allows")
            return
        require(within_limit(retry), "Capture missed more deadlines than the limit during retry")
        loaded_high = capture(name, sender, PAIR_SECONDS, False, loaded=True)
        print_result("Retry with load, priority 20", loaded_high)
        loaded_low = capture(name, sender, PAIR_SECONDS, True)
        print_result("Retry with load, priority 8", loaded_low)
        require(all(state != "sent" for state, _ in status(name).values()),
                "A job reached the closed archive")

    folder = work / "received"
    drain = capture(name, sender, seconds, False, (port, folder))
    print_result("Drain", drain)
    require(within_limit(drain), "Capture missed more deadlines than the limit during drain")
    require(drain[-1], "No archive delivery observed during capture")
    require(all(state == "sent" for state, _ in status(name).values()),
            "The queue did not drain")
    verify_archive(folder)
    def share(result):
        return f"{result[0] - result[1]} of {result[0]} ({(result[0] - result[1]) * 100 / result[0]:.1f} %)"
    print(f"Same run, same guest, same two load threads at priority 11: priority 20 met {share(loaded_high)}, "
          f"priority 8 met {share(loaded_low)}. Measured, not part of the pass rule.")
    print(f"PASS: at least {MET_PERCENT} % of capture deadlines met in each phase. The archive stored 200 instances.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--host", action="store_true", help="check deadline counts on the host")
    modes.add_argument("--build-only", action="store_true", help="build without a guest")
    modes.add_argument("--red", action="store_true", help="run the low priority control with load")
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--guest", default="dcmtk-g1")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 3600:
        parser.error("seconds must be from 1 to 3600")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", args.guest):
        parser.error("invalid guest name")
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="capture.", dir=BUILD) as tmp:
        work = Path(tmp)
        if args.host:
            run("cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                str(HERE / "test_deadlines.c"), "-o", str(work / "test_deadlines"))
            run(work / "test_deadlines")
            print("Host deadline accounting passed.")
            return
        build_capture(work)
        storescu, dictionary = prepare(work)
        if args.build_only:
            print("Capture and outbox built.")
            return
        with guest_machine(args.guest):
            exercise(args.guest, work, storescu, dictionary, args.seconds, args.red)


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        sys.exit(f"FAIL: {error}")
