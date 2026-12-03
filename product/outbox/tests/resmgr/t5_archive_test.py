"""Check the T5 archive with a real DICOM sender on the host."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import t5


def sender(archive, obj):
    return ["storescu", "-ll", "fatal", "-R", "-to", "3", "-ta", "5", "-td", "5",
            "-aet", "SCANSTATION", "-aec", "ARCHIVE",
            "127.0.0.1", str(archive.server_address[1]), str(obj)]


def cut(archive, mode, obj, stored):
    archive.arm(mode)
    with subprocess.Popen(sender(archive, obj), stderr=subprocess.PIPE) as process:
        try:
            t5.require(archive.boundary.wait(5), f"did not reach the {mode} boundary")
            t5.require(process.poll() is None, f"{mode} sender already exited")
            t5.verify_archive(archive, stored)
        finally:
            archive.release.set()
        process.communicate(timeout=10)
        t5.require(process.returncode != 0, f"{mode} sender received success")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plant-fault", action="store_true")
    args = parser.parse_args()
    uid = "2.25.1832277004615787123.100000"
    original = t5.image(uid, 0)
    t5.BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=t5.BUILD) as tmp:
        work = Path(tmp)
        obj = work / "input.dcm"
        with t5.Archive(work, {uid: original}) as archive:
            service = threading.Thread(target=archive.serve_forever)
            service.start()
            try:
                if args.plant_fault:
                    print("Planted fault: changed one dataset byte before the store", flush=True)
                    obj.write_bytes(original[:-1] + b"\1")
                    result = subprocess.run(sender(archive, obj), timeout=15)
                    t5.require(result.returncode == 0, "archive did not accept a DICOM store")
                    t5.verify_archive(archive, {uid: original})
                    print("UNEXPECTED PASS: archive comparison missed the planted fault")
                    return
                obj.write_bytes(original)
                cut(archive, "claim", obj, {})
                cut(archive, "network", obj, {})
                cut(archive, "reply", obj, {uid: original})
                result = subprocess.run(sender(archive, obj), timeout=15)
                t5.require(result.returncode == 0, "archive did not accept the retry")
                t5.verify_archive(archive, {uid: original})
                t5.require(archive.requests == {uid: 2}, "archive did not receive both stores")
            finally:
                archive.shutdown()
                service.join()
    print("PASS: three archive cut points, two DICOM stores, one instance ID, matching dataset bytes")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL: {error}")
