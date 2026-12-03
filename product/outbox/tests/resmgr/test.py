"""Exercise the outbox device and check the images at the demo archive."""

import errno
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BUILD = Path.home() / "build/dcmtk-qnx/sol-e"
MACHINE = "dcmtk-ge-1"
REMOTE = "/data/outbox-resmgr"
DEVICE = "/dev/dicom/outbox"
IDS = tuple(f"2.25.1832277004615787123.{n}" for n in range(200001, 200006))

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from t5 import image


def run(*args, check=True, **kwargs):
    return subprocess.run(args, check=check, text=True, **kwargs)


def guest(command, root=False, **kwargs):
    return run("qvm", "sudo" if root else "ssh", MACHINE, command, **kwargs)


def wait_for(check, message, limit=45):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.25)
    raise RuntimeError(message)


def start_guest():
    active = subprocess.run(["systemctl", "is-active", "--quiet", f"qvm-{MACHINE}.service"])
    if active.returncode == 0:
        raise RuntimeError(f"Guest is already active: {MACHINE}")
    for attempt in range(16):
        result = subprocess.run(["qvm", "up", MACHINE, "--mem", "2G", "--cpus", "2"],
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if result.returncode == 0:
            print("Fresh guest ready")
            return
        if "limit reached" not in result.stdout:
            if "already running" not in result.stdout:
                run("qvm", "down", MACHINE, stdout=subprocess.DEVNULL)
            raise RuntimeError("Guest startup did not complete")
        if attempt < 15:
            print("Waiting for a guest slot")
            time.sleep(120)
    raise RuntimeError("Guest slot stayed busy for 30 minutes")


def fixtures(folder):
    tags = json.dumps({"00100010": "Fixture^Test"})

    def write(name, uid, object_name, tag_text=tags):
        record = {"id": uid, "file_path": f"{REMOTE}/{object_name}", "tag_text": tag_text}
        (folder / name).write_text(json.dumps(record) + "\n", encoding="utf-8")

    for index, uid in enumerate(IDS):
        (folder / f"image{index}.dcm").write_bytes(image(uid, index))
        write(f"job{index}", uid, f"image{index}.dcm")
    (folder / "different.dcm").write_bytes(image(IDS[0], 99))
    run("dcmodify", "-nb", "-i", "(0010,0020)=OUTBOXFIXTURE",
        "-i", "(0020,000D)=2.25.1832277004615787123.300001",
        "-i", "(0020,000E)=2.25.1832277004615787123.300002",
        *(str(path) for path in sorted(folder.glob("*.dcm"))))
    write("different", IDS[0], "different.dcm")
    write("different-tags", IDS[0], "image0.dcm", '{"00100010":"Fixture^Other"}')
    write("wrong-id", IDS[3], "image0.dcm")
    write("bad-tags", IDS[3], "image3.dcm", '{"00100010":123}')
    (folder / "incomplete").write_bytes((folder / "job3").read_bytes()[:-1])
    # This write spans more than the first message buffer.
    tags_with_space = '{"00100010":' + " " * 12000 + '"Fixture^Test"}'
    write("job3", IDS[3], "image3.dcm", tags_with_space)


def start_daemon(hold=False, archive_title="ARCHIVE"):
    cmd = (f"cd {REMOTE}; DCMDICTPATH={REMOTE}/dicom.dic "
           f"./dicom-outboxd --queue {REMOTE}/queue --storescu {REMOTE}/storescu "
           f"--plain 10.0.2.2 4242 {archive_title}")
    if hold:
        cmd += " --queue-only"
    # The daemon publishes its own PID so the kill targets the server process.
    guest(f"{cmd} </dev/null >daemon.log 2>&1 &", root=True)
    try:
        wait_for(lambda: guest(f"test -c {DEVICE}", capture_output=True, check=False).returncode == 0,
                 "Outbox device did not appear", 10)
    except RuntimeError:
        guest(f"cat {REMOTE}/daemon.log", root=True)
        raise


def kill_daemon():
    result = guest(f"cat {REMOTE}/daemon.log", capture_output=True)
    markers = [line.removeprefix("Outbox ready, pid ") for line in result.stdout.splitlines()
               if line.startswith("Outbox ready, pid ")]
    if len(markers) != 1 or not markers[0].isdigit() or int(markers[0]) <= 1:
        raise RuntimeError("Missing daemon process ID")
    guest(f"kill -KILL {int(markers[0])}", root=True)
    wait_for(lambda: guest(f"test ! -c {DEVICE}", capture_output=True, check=False).returncode == 0,
             "Outbox device stayed registered", 10)


def submit(name, error=0, root=False):
    guest(f"cd {REMOTE} && ./client {shlex.quote(name)} {error}", root=root)


def status():
    result = guest(f"dd if={DEVICE} bs=7 2>/dev/null", capture_output=True)
    return [tuple(line.split()) for line in result.stdout.splitlines()]


def archive(path):
    with urllib.request.urlopen("http://127.0.0.1:8042/" + path, timeout=5) as response:
        return json.load(response)


def check_delivery(ids):
    delivered = []
    for key in archive("instances"):
        record = archive(f"instances/{key}")
        if record["MainDicomTags"]["SOPInstanceUID"] in IDS:
            delivered.append(key)
    if len(delivered) != len(ids):
        raise RuntimeError(f"Expected {len(ids)} archive records, found {len(delivered)}")
    found = {}
    for key in delivered:
        tags = archive(f"instances/{key}/simplified-tags")
        uid = tags["SOPInstanceUID"]
        if tags["PatientName"] != "Fixture^Test":
            raise RuntimeError(f"Archive tags differ for {uid}")
        with urllib.request.urlopen(f"http://127.0.0.1:8042/instances/{key}/frames/0/raw",
                                    timeout=5) as response:
            found[uid] = response.read()
    expected = {uid: IDS.index(uid).to_bytes(4, "little") for uid in ids}
    if found != expected:
        raise RuntimeError("Archive instance ids or pixel bytes differ")


def exercise():
    start_daemon(hold=True)
    for index in range(3):
        submit(f"job{index}")
    submit("job0")
    submit("different", errno.EEXIST)
    submit("different-tags", errno.EEXIST)
    submit("wrong-id", errno.EINVAL)
    submit("bad-tags", errno.EINVAL)
    submit("incomplete", errno.EINVAL)
    submit("job3", errno.EACCES, root=True)
    if status() != [(uid, "queued", "0") for uid in IDS[:3]]:
        raise RuntimeError("Expected three unique queued jobs with zero attempts")
    check_delivery(())
    print("Three queued jobs. Repeat kept one job. Conflicts, invalid writes and other writer refused.")

    kill_daemon()
    start_daemon()
    wait_for(lambda: status() == [(uid, "sent", "1") for uid in IDS[:3]],
             "Expected three sent jobs with one attempt each")
    check_delivery(IDS[:3])
    print("Three sent jobs. Archive has three matching images.")

    kill_daemon()
    start_daemon(hold=True)
    submit("job3")
    sent = [(uid, "sent", "1") for uid in IDS[:3]]
    if status() != sent + [(IDS[3], "queued", "0")]:
        raise RuntimeError("Expected a durable fourth job before the kill")
    check_delivery(IDS[:3])
    kill_daemon()
    start_daemon()
    wait_for(lambda: status() == sent + [(IDS[3], "sent", "1")],
             "Fourth job did not reach sent with one attempt after restart")
    check_delivery(IDS[:4])
    print("Fourth write survived a daemon kill before sending. Archive has four matching images.")

    kill_daemon()
    start_daemon(archive_title="WRONGARCHIVE")
    submit("job4")
    sent += [(IDS[3], "sent", "1")]
    wait_for(lambda: status() == sent + [(IDS[4], "failed", "1")],
             "Archive refusal did not leave a failed job", 10)
    check_delivery(IDS[:4])
    kill_daemon()
    start_daemon()
    wait_for(lambda: status() == sent + [(IDS[4], "sent", "2")],
             "Failed job did not reach sent after the retry")
    check_delivery(IDS)
    print("Archive refusal saved a failed job. Retry sent it and archive has five matching images.")


def main():
    package = ROOT / "product/outbox/resmgr"
    build_script = package / "build.sh"
    has_daemon = build_script.is_file()
    dcmtk = Path(os.environ.get("DCMTK_BUILD_DIR", str(BUILD.parent / "dcmtk-port-c/build")))
    storescu = dcmtk / "bin/storescu"
    if not storescu.is_file():
        raise RuntimeError("Set DCMTK_BUILD_DIR to a guest build with storescu")
    cache = (dcmtk / "CMakeCache.txt").read_text()
    source = next((line.split("=", 1)[1] for line in cache.splitlines()
                   if line.startswith("DCMTK_SOURCE_DIR:STATIC=")), "")
    dictionary = Path(source) / "dcmdata/data/dicom.dic"
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="resmgr.", dir=BUILD) as tmp:
        work = Path(tmp)
        fixtures(work)
        if has_daemon:
            run("bash", str(build_script), str(work / "dicom-outboxd"))
        run("q++", "-Vgcc_ntox86_64", "-D_QNX_SOURCE", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O2",
            str(HERE / "client.cpp"), "-o", str(work / "client"))
        archive_owned = False
        guest_owned = False
        try:
            start_guest()
            guest_owned = True
            run("bash", str(ROOT / "scripts/demo-up.sh"), stdout=subprocess.DEVNULL)
            archive_owned = True
            guest(f"mkdir -m 755 {REMOTE} && chown qnxuser {REMOTE}", root=True)
            run("qvm", "put", MACHINE, *(str(f) for f in sorted(work.iterdir())), str(storescu), str(dictionary),
                REMOTE + "/")
            guest(f"chmod 755 {REMOTE}/storescu {REMOTE}/client")
            if not has_daemon:
                submit("job0")
                raise RuntimeError("dicom-outboxd build script is missing")
            guest(f"chmod 755 {REMOTE}/dicom-outboxd")
            exercise()
        finally:
            try:
                if guest_owned:
                    run("qvm", "down", MACHINE, stdout=subprocess.DEVNULL)
                    active = subprocess.run(["systemctl", "is-active", "--quiet", f"qvm-{MACHINE}.service"])
                    if active.returncode == 0:
                        raise RuntimeError("Guest is still running after cleanup")
                    print("Guest is down")
            finally:
                if archive_owned:
                    run("bash", str(ROOT / "scripts/demo-down.sh"))
        print("Outbox device test passed")


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        sys.exit(f"Outbox device test failed: {error}")
