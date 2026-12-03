"""Run the outbox cut test with a DICOM archive on the WSL host."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import select
import signal
import socket
from socketserver import BaseRequestHandler, TCPServer
import sqlite3
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time


COUNT = 1000
MACHINE = "dcmtk-g2"
DEVICE = "/dev/dicom/outbox"
REMOTE = "/data/outbox-t5"
OUTBOX = Path(__file__).resolve().parents[1]
ROOT = OUTBOX.parents[1]
BUILD = Path.home() / "build/dcmtk-qnx/t5"
DCMTK_ROOT = BUILD



def guest_limit():
    """How many test guests this PC may run at once. GUEST_LIMIT, default 2."""
    value = os.environ.get("GUEST_LIMIT", "2")
    if not value.isdigit() or not 1 <= int(value) <= 99:
        raise SystemExit("Set GUEST_LIMIT to a number from 1 to 99.")
    return int(value)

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


def dataset(file_bytes):
    # The DICOM file header is local to the file and never sent in C-STORE.
    require(file_bytes[128:140] == b"DICM\x02\x00\x00\x00UL\x04\x00",
            "fixture is missing its file header")
    meta_size, = struct.unpack_from("<I", file_bytes, 140)
    return file_bytes[144 + meta_size:]


def fixtures(work):
    expected = {}
    folder = work / "input"
    folder.mkdir()
    manifest = []
    for index in range(COUNT):
        uid = f"2.25.1832277004615787123.{100000 + index}"
        expected[uid] = image(uid, index)
        name = f"input/{uid}.dcm"
        (work / name).write_bytes(expected[uid])
        manifest.append(json.dumps({"id": uid, "file_path": f"{REMOTE}/{name}",
                                    "tag_text": '{"00100010":"Fixture^Test"}'}))
    (work / "jobs").write_text("\n".join(manifest) + "\n", encoding="utf-8")
    with tarfile.open(work / "input.tar", "w") as bundle:
        bundle.add(folder, arcname="input")
        bundle.add(work / "jobs", arcname="jobs")
    return expected


def read_exact(connection, length):
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            return None
        data.extend(chunk)
    return bytes(data)


def read_pdu(connection):
    header = read_exact(connection, 6)
    if header is None:
        return None
    size, = struct.unpack(">I", header[2:])
    require(size <= 1024 * 1024, "oversized DICOM message")
    payload = read_exact(connection, size)
    return None if payload is None else header + payload


class ArchiveHandler(BaseRequestHandler):
    def handle(self):
        archive = self.server
        mode = archive.next_cut
        archive.next_cut = None
        try:
            with socket.create_connection(archive.backend, timeout=5) as backend:
                client = self.request
                client.settimeout(5)
                next_peer = {client: backend, backend: client}
                while True:
                    readable, _, _ = select.select(next_peer, [], [], 20)
                    require(readable, "DICOM connection became idle")
                    for source in readable:
                        pdu = read_pdu(source)
                        if pdu is None:
                            return
                        kind = pdu[0]
                        # Stop after the sender starts, before forwarding the association.
                        if mode == "claim" and source is client and kind == 1:
                            archive.pause()
                            return
                        # Stop after association, before forwarding the store request.
                        if mode == "network" and source is client and kind == 4:
                            archive.pause()
                            return
                        if source is backend and kind == 4:
                            # This receiver sends one response to the single store on
                            # this association. Commit its file before forwarding it.
                            archive.record_store()
                            if mode == "reply":
                                archive.pause()
                                return
                        next_peer[source].sendall(pdu)
        except (OSError, RuntimeError) as error:
            archive.errors.append(str(error))


class Archive(TCPServer):
    def __init__(self, work, expected):
        super().__init__(("127.0.0.1", 0), ArchiveHandler, bind_and_activate=False)
        self.db = work / "archive.db"
        self.expected = expected
        self.incoming = work / "incoming"
        self.incoming.mkdir()
        self.process = None
        self.boundary = threading.Event()
        self.release = threading.Event()
        self.next_cut = None
        self.requests = Counter()
        self.errors = []
        try:
            self.server_bind()
            self.server_activate()
            with sqlite3.connect(self.db) as db:
                db.execute("CREATE TABLE images (uid TEXT PRIMARY KEY, data BLOB NOT NULL)")
            with socket.socket() as port:
                port.bind(("127.0.0.1", 0))
                self.backend = port.getsockname()
            with (work / "archive.log").open("w") as log:
                self.process = subprocess.Popen(
                    ["storescp", "-ll", "error", "-dhl", "+xe", "+B", "-F", "-aet", "ARCHIVE",
                     "-od", str(self.incoming), str(self.backend[1])],
                    stdout=log, stderr=log,
                )
            wait_for(self.ready, "archive listener did not open", limit=5)
        except BaseException:
            self.server_close()
            raise

    def ready(self):
        require(self.process.poll() is None, "archive process stopped")
        try:
            with socket.create_connection(self.backend, timeout=1):
                return True
        except ConnectionRefusedError:
            return False

    def server_close(self):
        super().server_close()
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()

    def pause(self):
        self.boundary.set()
        require(self.release.wait(60), "archive cut was never released")

    def arm(self, mode):
        self.release.clear()
        self.boundary.clear()
        self.next_cut = mode

    def record_store(self):
        files = list(self.incoming.iterdir())
        require(len(files) == 1, "store response must have exactly one archive file")
        path, = files
        uid = path.name.split(".", 1)[-1]
        require(uid in self.expected, f"unexpected archive instance ID {uid}")
        data = path.read_bytes()
        with sqlite3.connect(self.db) as db:
            db.execute("PRAGMA synchronous = FULL")
            db.execute("INSERT INTO images VALUES (?, ?) ON CONFLICT (uid) DO NOTHING", (uid, data))
            row = db.execute("SELECT data FROM images WHERE uid = ?", (uid,)).fetchone()
            require(row == (data,), f"archive ID conflict for {uid}")
        path.unlink()
        self.requests[uid] += 1

    def stored(self):
        with sqlite3.connect(self.db) as db:
            return dict(db.execute("SELECT uid, data FROM images"))


def verify_archive(archive, expected):
    require(not archive.errors, "archive error: " + ", ".join(archive.errors))
    actual = archive.stored()
    require(actual.keys() == expected.keys(), "archive instance count or IDs differ")
    for uid, original in expected.items():
        require(actual[uid] == dataset(original), f"archive dataset bytes differ for {uid}")


def wait_for(check, message, limit=30, interval=0.2):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(interval)
    raise RuntimeError(message)


def qmp(path, command, arguments):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(10)
        conn.connect(str(path))
        with conn.makefile("rwb") as stream:
            require("QMP" in json.loads(stream.readline()), "missing monitor greeting")
            for request in ({"execute": "qmp_capabilities"},
                            {"execute": command, "arguments": arguments}):
                stream.write(json.dumps(request).encode() + b"\n")
                stream.flush()
                while True:
                    reply = json.loads(stream.readline())
                    if "event" not in reply:
                        require("return" in reply, f"monitor rejected {command}: {reply}")
                        break


class Runner:
    def __init__(self, work, machine, port):
        self.work = work
        self.machine = machine
        self.port = port
        self.monitor = work / "monitor"
        self.owns_guest = False
        self.qvm_path = ROOT / "tools/qvm"
        script = self.qvm_path.read_bytes()
        if b"\r\n" in script:
            # Run the repository script even from a Windows checkout.
            self.qvm_path = work / "qvm"
            self.qvm_path.write_bytes(script.replace(b"\r\n", b"\n"))

    def qvm(self, *args, check=True):
        return subprocess.run(["bash", str(self.qvm_path), *args],
                              text=True, capture_output=True, check=check,
                              env={**os.environ, "QVM_TIMEOUT": "600"})

    def active(self):
        return {fields[0] for line in self.qvm("list").stdout.splitlines()[1:]
                if (fields := line.split()) and fields[1] == "active"}

    def boot(self, keep=False):

        def slot_available():
            active = self.active()
            require(self.machine not in active, "requested guest is already active")
            return sum(name.startswith(("dcmtk-", "iec-")) for name in active) < guest_limit()

        wait_for(slot_available, "both guest slots stayed busy", limit=1800, interval=5)
        self.monitor.unlink(missing_ok=True)
        cmd = ["up", self.machine, "--mem", "2G", "--cpus", "2"]
        if keep:
            cmd.append("--keep")
        result = self.qvm(*cmd, "--", "-qmp", f"unix:{self.monitor},server=on,wait=off",
                          check=False)
        self.owns_guest = result.returncode == 0 or (
            "already up" not in result.stderr and self.machine in self.active()
        )
        require(result.returncode == 0, f"guest startup did not complete, exit {result.returncode}")

    def guest(self, command, root=False, check=True):
        result = self.qvm("sudo" if root else "ssh", self.machine, command, check=False)
        if check:
            require(result.returncode == 0,
                    f"guest command {command} returned {result.returncode}: {result.stderr.strip()}")
        return result

    def prepare(self, storescu, dictionary):
        self.guest(f"mkdir -m 755 {REMOTE} && chown qnxuser {REMOTE}", root=True)
        self.qvm("put", self.machine, *(str(self.work / name) for name in
                 ("dicom-outboxd", "submit", "input.tar")), str(storescu),
                 str(dictionary), REMOTE + "/")
        self.guest(f"cd {REMOTE} && chmod 755 dicom-outboxd submit storescu && tar xf input.tar")

    def start(self, queue_only=False):
        cmd = (f"cd {REMOTE} && DCMDICTPATH={REMOTE}/dicom.dic "
               f"./dicom-outboxd --queue {REMOTE}/queue --storescu {REMOTE}/storescu "
               f"--plain 10.0.2.2 {self.port} ARCHIVE")
        if queue_only:
            cmd += " --queue-only"
        log = f"{REMOTE}/daemon.log"
        self.guest(f": >{log} && {{ ({cmd}) </dev/null >>{log} 2>&1 & }}", root=True)
        wait_for(self.daemon_pid, "outbox daemon did not become ready")

    def daemon_pid(self):
        result = self.guest(f"cat {REMOTE}/daemon.log", check=False)
        for line in result.stdout.splitlines():
            if line.startswith("Outbox ready, pid "):
                pid = int(line.rsplit(" ", 1)[-1])
                require(pid > 1, "invalid daemon process ID")
                return pid
        return None

    def stop(self, signal_name):
        pid = self.daemon_pid()
        require(pid, "outbox daemon process ID is missing")
        self.guest(f"kill -{signal_name} {pid}", root=True)
        wait_for(lambda: self.guest(f"test ! -c {DEVICE}", check=False).returncode == 0,
                 "outbox device remained registered")

    def submit(self, first, count):
        self.guest(f"cd {REMOTE} && ./submit jobs {first} {count}")

    def status(self):
        result = self.guest(f"dd if={DEVICE} bs=4096 2>/dev/null")
        jobs = {}
        for row in result.stdout.splitlines():
            uid, state, attempts = row.split()
            require(uid not in jobs, f"duplicate queue ID {uid}")
            jobs[uid] = (state, int(attempts))
        return jobs

    def expect(self, uid, state, attempts):
        wait_for(lambda: self.status().get(uid) == (state, attempts),
                 f"{uid} did not reach {state} with {attempts} attempts",
                 limit=90 if state == "sent" else 20)

    def link(self, up):
        qmp(self.monitor, "set_link", {"name": "net0", "up": up})

    def power_cut(self):
        self.qvm("cut", self.machine)

    def recover(self, uid):
        self.down()
        self.boot(keep=True)
        self.start(queue_only=True)
        self.expect(uid, "queued", 1)
        self.stop("TERM")
        self.start()
        self.expect(uid, "sent", 2)

    def down(self):
        if self.owns_guest:
            self.qvm("down", self.machine)
            require(self.machine not in self.active(), "guest is still active")
            self.owns_guest = False


def exercise(runner, archive, expected):
    killed, network, claim, reply = list(expected)[:4]
    runner.start(queue_only=True)
    runner.submit(0, 1)
    runner.expect(killed, "queued", 0)
    runner.stop("KILL")
    runner.start()
    runner.expect(killed, "sent", 1)
    print("Daemon kill after a durable device write. The job was sent after restart.")

    archive.arm("network")
    runner.submit(1, 1)
    require(archive.boundary.wait(30), "network cut did not reach the store request")
    runner.link(False)
    try:
        time.sleep(2)
        archive.release.set()
        require(network not in archive.stored(), "network cut came after archive acceptance")
    finally:
        runner.link(True)
    runner.expect(network, "failed", 1)
    runner.expect(network, "sent", 2)
    print("Network cut before archive acceptance. The job was sent on retry.")

    archive.arm("claim")
    runner.submit(2, 1)
    require(archive.boundary.wait(30), "claim cut did not reach the association request")
    runner.expect(claim, "sending", 1)
    require(claim not in archive.stored(), "claim cut came after archive acceptance")
    runner.power_cut()
    archive.release.set()
    runner.recover(claim)
    print("Power cut after a durable claim and before the transfer. The job was sent on retry.")

    archive.arm("reply")
    runner.submit(3, 1)
    require(archive.boundary.wait(30), "reply cut did not reach a stored image")
    runner.expect(reply, "sending", 1)
    require(archive.stored().get(reply) == dataset(expected[reply]),
            "reply cut needs matching bytes in the archive before power is cut")
    runner.power_cut()
    archive.release.set()
    runner.recover(reply)
    print("Power cut after archive acceptance and before the reply. Retry kept one stored instance.")

    runner.submit(4, COUNT - 4)
    attempts = {uid: ("sent", 1) for uid in expected}
    attempts.update({uid: ("sent", 2) for uid in (network, claim, reply)})
    wait_for(lambda: runner.status() == attempts, "queue IDs, states or attempts differ",
             limit=1800, interval=2)
    verify_archive(archive, expected)
    requests = Counter(expected.keys())
    requests.update([reply])
    require(archive.requests == requests, "archive store counts differ by instance ID")
    return (len(archive.stored()), sum(value[1] for value in attempts.values()),
            archive.requests.total(), len(runner.active()))


def build_guest(work):
    custom_build = os.environ.get("DCMTK_BUILD_DIR")
    dcmtk = Path(custom_build).resolve() if custom_build else DCMTK_ROOT / "x86_64"
    storescu = dcmtk / "bin/storescu"
    if not custom_build and not storescu.is_file():
        subprocess.run(["bash", str(ROOT / "scripts/build-cross.sh"), "--modules", "storescu"],
                       env={**os.environ, "DCMTK_BUILD_ROOT": str(DCMTK_ROOT)}, check=True)
    require(storescu.is_file(), "set DCMTK_BUILD_DIR to a guest build with storescu")
    cache = (dcmtk / "CMakeCache.txt").read_text()
    source = next((line.split("=", 1)[1] for line in cache.splitlines()
                   if line.startswith("DCMTK_SOURCE_DIR:STATIC=")), "")
    dictionary = Path(source) / "dcmdata/data/dicom.dic"
    require(dictionary.is_file(), "guest DICOM dictionary is missing")
    subprocess.run(["bash", str(OUTBOX / "resmgr/build.sh"), str(work / "dicom-outboxd")],
                   env={**os.environ, "DCMTK_BUILD_DIR": str(dcmtk)}, check=True)
    subprocess.run(["q++", "-Vgcc_ntox86_64", "-D_QNX_SOURCE", "-std=c++17", "-O2",
                    "-Wall", "-Wextra", "-Werror", str(OUTBOX / "tests/t5.cpp"),
                    "-o", str(work / "submit")], check=True)
    return storescu, dictionary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--machine", default=MACHINE)
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args()
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="t5.", dir=BUILD) as tmp:
        work = Path(tmp)
        tools = build_guest(work)
        if args.build_only:
            print("PASS: built the outbox daemon and device writer for the guest")
            return
        expected = fixtures(work)
        with Archive(work, expected) as archive:
            runner = Runner(work, args.machine, archive.server_address[1])
            service = threading.Thread(target=archive.serve_forever)
            service.start()
            try:
                runner.boot()
                runner.prepare(*tools)
                distinct, sends, stores, active = exercise(runner, archive, expected)
            finally:
                archive.release.set()
                try:
                    archive.shutdown()
                    service.join()
                finally:
                    runner.down()
        print(f"PASS: {COUNT} of {COUNT} objects through {DEVICE}, "
              f"{distinct} distinct IDs, matching bytes")
        print(f"{sends} send attempts, {stores} archive stores, "
              f"4 cuts, {active} active guests at verification")
        print("Test guest is down")


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        sys.exit(f"T5 FAIL: {error}")
