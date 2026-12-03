"""Run the outbox fault test with an independent archive on the WSL host."""

import argparse
from collections import Counter
from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import shlex
import signal
import socket
from socketserver import StreamRequestHandler, ThreadingTCPServer
import sqlite3
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time


COUNT = 1000
MACHINE = "dcmtk-port-f-1"
REMOTE = "/data/outbox-t5"
OUTBOX = Path(__file__).resolve().parents[1]
BUILD = Path.home() / "build/dcmtk-qnx/port-f"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def element(group, tag, vr, data):
    header = struct.pack("<HH2s", group, tag, vr)
    if vr == b"OB":
        return header + struct.pack("<HI", 0, len(data)) + data
    return header + struct.pack("<H", len(data)) + data


def image(uid, index):
    sop = b"1.2.840.10008.5.1.4.1.1.7"
    def null_pad(data):
        return data + b"\0" * (len(data) % 2)

    meta = b"".join(
        element(2, tag, vr, value)
        for tag, vr, value in (
            (1, b"OB", b"\0\1"), (2, b"UI", null_pad(sop)),
            (3, b"UI", null_pad(uid.encode())), (16, b"UI", b"1.2.840.10008.1.2.1\0"),
            (18, b"UI", null_pad(b"2.25.1832277004615787123")),
        )
    )
    fields = [
        (8, 0x0016, b"UI", null_pad(sop)), (8, 0x0018, b"UI", null_pad(uid.encode())),
        (8, 0x0060, b"CS", b"OT"), (16, 0x0010, b"PN", b"Fixture^Test"),
        (40, 4, b"CS", b"MONOCHROME2 "),
        (0x7FE0, 0x0010, b"OB", struct.pack("<I", index)),
    ]
    fields.extend(
        (40, tag, b"US", struct.pack("<H", value))
        for tag, value in ((2, 1), (16, 2), (17, 2), (256, 8), (257, 8), (258, 7), (259, 0))
    )
    return b"\0" * 128 + b"DICM" + element(2, 0, b"UL", struct.pack("<I", len(meta))) + meta + b"".join(
        element(group, tag, vr, value) for group, tag, vr, value in sorted(fields)
    )


def fixtures(work):
    expected = {}
    folder = work / "input"
    folder.mkdir()
    for index in range(COUNT):
        uid = f"2.25.1832277004615787123.{100000 + index}"
        expected[uid] = image(uid, index)
        (folder / f"{uid}.dcm").write_bytes(expected[uid])
    with tarfile.open(work / "input.tar", "w") as bundle:
        bundle.add(folder, arcname="input")
    return expected


class ArchiveHandler(StreamRequestHandler):
    def handle(self):
        archive = self.server
        try:
            uid, length = self.rfile.readline(128).decode().split()
            require(uid in archive.expected and int(length) == len(archive.expected[uid]),
                    "invalid archive request")
            data = self.rfile.read(int(length))
            require(data == archive.expected[uid], f"archive content mismatch for {uid}")
            with archive.lock:
                mode = archive.mode
                archive.requests[uid] += 1
            if mode != "drop":
                with sqlite3.connect(archive.db) as db:
                    db.execute("PRAGMA synchronous = FULL")
                    db.execute("INSERT INTO images VALUES (?, ?) ON CONFLICT (uid) DO NOTHING", (uid, data))
                    row = db.execute("SELECT data FROM images WHERE uid = ?", (uid,)).fetchone()
                    require(row == (data,), f"archive id conflict for {uid}")
            if mode in ("drop", "hold"):
                archive.interrupted_id = uid
                archive.at_boundary.set()
                require(archive.release.wait(90), f"archive test did not release {mode}")
                return
            self.wfile.write(f"OK {uid}\n".encode())
        except Exception as error:
            archive.errors.append(str(error))


class Archive(ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, work, expected):
        super().__init__(("127.0.0.1", 0), ArchiveHandler)
        self.db = work / "archive.db"
        self.expected = expected
        self.lock = threading.Lock()
        self.at_boundary = threading.Event()
        self.release = threading.Event()
        self.requests = Counter()
        self.errors = []
        self.mode = "normal"
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE images (uid TEXT PRIMARY KEY, data BLOB NOT NULL)")

    def interrupt(self, mode):
        with self.lock:
            self.at_boundary.clear()
            self.release.clear()
            self.mode = mode

    def resume(self):
        with self.lock:
            self.mode = "normal"
            self.release.set()

    def stored(self):
        with sqlite3.connect(self.db) as db:
            return dict(db.execute("SELECT uid, data FROM images"))


def qmp(path, command, args=None):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(10)
        conn.connect(str(path))
        with conn.makefile("rwb") as stream:
            require("QMP" in json.loads(stream.readline()), "missing monitor greeting")
            for request in ({"execute": "qmp_capabilities"}, {"execute": command, "arguments": args or {}}):
                stream.write(json.dumps(request).encode() + b"\n")
                stream.flush()
                while True:
                    reply = json.loads(stream.readline())
                    if "event" not in reply:
                        require("return" in reply, f"monitor rejected {request}: {reply}")
                        break


class Runner:
    def __init__(self, work, host):
        self.work = work
        self.host = host
        self.address = "127.0.0.1" if host else "10.0.2.2"
        self.monitor = work / "monitor"
        self.owns_guest = False

    def boot(self, keep=False):
        if self.host:
            return
        command = (["qvm", "up", MACHINE, "--mem", "4G", "--cpus", "8"]
                   + (["--keep"] if keep else [])
                   + ["--", "-qmp", f"unix:{self.monitor},server=on,wait=off"])
        for attempt in range(16):
            result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if not result.returncode:
                self.owns_guest = True
                print("Guest resumed with its existing disk" if keep else "Guest ready with a fresh disk")
                return
            if "did not answer ssh" in result.stdout or "stopped while booting" in result.stdout:
                self.owns_guest = True
            if "limit reached" not in result.stdout or attempt == 15:
                raise RuntimeError(result.stdout.strip())
            print("Waiting for an open guest slot")
            time.sleep(120)

    def prepare(self):
        if self.host:
            return
        subprocess.run(
            ["qvm", "sudo", MACHINE, f"mkdir -m 700 {REMOTE} && chown qnxuser {REMOTE}"],
            check=True,
        )
        subprocess.run(["qvm", "put", MACHINE, str(self.work / "t5"),
                        str(self.work / "input.tar"), REMOTE + "/"], check=True)
        subprocess.run(["qvm", "ssh", MACHINE, f"cd {REMOTE} && chmod +x t5 && tar xf input.tar"], check=True)

    def command(self, *args):
        if self.host:
            return ["./t5", *args]
        return ["qvm", "ssh", MACHINE, f"cd {REMOTE} && exec ./t5 {shlex.join(args)}"]

    def run(self, *args):
        subprocess.run(self.command(*args), cwd=self.work, check=True,
                       env={**os.environ, "QVM_TIMEOUT": "1200"})

    @contextmanager
    def start(self, *args):
        with subprocess.Popen(self.command(*args), cwd=self.work, text=True,
                              stdout=subprocess.PIPE, start_new_session=True) as process:
            try:
                yield process
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=30)

    def cut_power(self, sender):
        require(sender.poll() is None, "sender had already stopped")
        if self.host:
            sender.kill()
        else:
            subprocess.run(["qvm", "cut", MACHINE], check=True)
        require(sender.wait(timeout=30) != 0, "sender survived the interruption")

    def reopen(self, uid):
        if not self.host:
            self.down()
            self.monitor.unlink(missing_ok=True)
            self.boot(keep=True)
        self.run("pending", uid)
        self.run("recover")

    def down(self):
        if self.owns_guest:
            subprocess.run(["qvm", "down", MACHINE], check=True)
            state = guest_state()
            require(state in ("inactive", "unknown"), f"guest state after cleanup: {state}")
            self.owns_guest = False
            print("Guest is down")


def guest_state():
    """Return the guest's state as the guest manager lists it, or "unknown" if it is not listed."""
    listing = subprocess.run(["qvm", "list"], text=True, capture_output=True, check=True).stdout
    for line in listing.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 2 and fields[0] == MACHINE:
            return fields[1]
    return "unknown"


def run_t5(runner, archive):
    runner.prepare()
    runner.run("focused")
    runner.run("seed")
    endpoint = (runner.address, str(archive.server_address[1]))

    archive.interrupt("drop")
    with runner.start("drop", *endpoint) as sender:
        require(archive.at_boundary.wait(30), "network test request did not reach archive")
        failed_id = archive.interrupted_id
        print(f"Network cut after reading request and before acceptance: {failed_id}")
        if runner.host:
            archive.resume()
        else:
            qmp(runner.monitor, "set_link", {"name": "net0", "up": False})
            try:
                time.sleep(5)
            finally:
                qmp(runner.monitor, "set_link", {"name": "net0", "up": True})
                archive.resume()
        output, _ = sender.communicate(timeout=45)
        print(output, end="")
        require(sender.returncode == 0 and f"Network cut saved failed job: {failed_id}" in output,
                "sender did not persist the network failure")
    require(not archive.stored(), "network cut should precede archive acceptance")

    interruption = "Process kill" if runner.host else "Guest power cut"
    with runner.start("claim") as sender:
        require(bool(select.select([sender.stdout], [], [], 30)[0]), "claim did not reach disk")
        line = sender.stdout.readline().strip()
        marker = "Claim persisted before transfer: "
        require(line.startswith(marker), f"missing claim marker: {line}")
        claim_id = line.removeprefix(marker)
        print(f"{interruption} after claim and before transfer: {claim_id}")
        runner.cut_power(sender)
    runner.reopen(claim_id)
    require(not archive.stored(), "claim cut should precede archive transfer")

    archive.interrupt("hold")
    with runner.start("hold", *endpoint) as sender:
        require(archive.at_boundary.wait(30), "acceptance test did not reach archive")
        accepted_id = archive.interrupted_id
        require(archive.stored() == {accepted_id: archive.expected[accepted_id]}, "acceptance was not stored")
        print(f"{interruption} after durable archive acceptance and before reply: {accepted_id}")
        runner.cut_power(sender)
    archive.resume()
    runner.reopen(accepted_id)

    runner.run("drain", *endpoint)
    runner.run("verify", failed_id, claim_id, accepted_id)
    require(archive.stored() == archive.expected, "archive count, ids or bytes differ")
    requests = Counter(archive.expected.keys())
    requests.update([failed_id, accepted_id])
    require(archive.requests == requests, "wrong archive requests by id")
    require(not archive.errors, "; ".join(archive.errors))
    print("T5 PASS: archive has 1000 unique ids, 1000 matching objects and 1002 requests")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", action="store_true", help="use process kills and close a socket instead of cutting the guest")
    args = parser.parse_args()
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="t5.", dir=BUILD) as tmp:
        work = Path(tmp)
        compiler = ["g++", "-pthread"] if args.host else ["q++", "-Vgcc_ntox86_64", "-D_QNX_SOURCE"]
        print("Build T5 for " + ("host" if args.host else "guest"), flush=True)
        subprocess.run(
            compiler + ["-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-I", str(OUTBOX), str(OUTBOX / "tests/t5.cpp"),
                        str(OUTBOX / "disk_outbox.cpp"), "-o", str(work / "t5")]
            + ([] if args.host else ["-lsocket"]),
            check=True,
        )
        runner = Runner(work, args.host)
        with Archive(work, fixtures(work)) as archive:
            service = threading.Thread(target=archive.serve_forever, daemon=True)
            service.start()
            try:
                runner.boot()
                run_t5(runner, archive)
            finally:
                archive.release.set()
                archive.shutdown()
                service.join()
                runner.down()


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        sys.exit(f"T5 FAIL: {error}")
