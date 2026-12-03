"""Check that picture proposals reach the archive only after confirmation."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import signal
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading

import t6


BUILD = Path.home() / "build/dcmtk-qnx/11-k"
MACHINE = "dcmtk-ge-1"
REMOTE = "/data/scanstation-tagger"
PREVIEW = "BodyPartExamined (picture)="
MODEL = os.environ.get("TAGGER_MODEL")


@contextmanager
def forward(port):
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        control = Path(folder) / "forward"
        try:
            t6.run("qvm", "ssh", MACHINE, "-o", "ExitOnForwardFailure=yes",
                   "-M", "-S", str(control), "-fNT",
                   "-R", f"127.0.0.1:{port}:127.0.0.1:{port}")
            yield
        finally:
            if control.exists():
                t6.run("qvm", "ssh", MACHINE, "-S", str(control), "-O", "exit")


@contextmanager
def serve_fixture():
    replies = iter((b"CHEST\n", b"CHEST\n", b"UNKNOWN\n", b"", b"CHEST\nKNEE\n", b"CHEST\n"))
    received = []

    class Handler(socketserver.StreamRequestHandler):
        timeout = 5

        def handle(self):
            length, = struct.unpack("!I", self.rfile.read(4))
            received.append(self.rfile.read(length))
            self.wfile.write(next(replies))

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_address[1], received
        finally:
            server.shutdown()
            thread.join()


def capture(worklist, tagger, bitmap, name, actions):
    script = bitmap.parent / f"{name}.txt"
    script.write_text("1\n" + actions, encoding="ascii")
    t6.run("qvm", "put", MACHINE, str(script), REMOTE + "/")
    output = f"{REMOTE}/{name}.dcm"
    result = t6.guest(
        f"cd {REMOTE} && SCANSTATION_TAGGER_PORT={tagger} DCMDICTPATH={REMOTE}/dicom.dic "
        f"./scanstation capture {t6.GUEST_HOST} {worklist} SCANSTATION WORKLIST "
        f"{bitmap.name} {output} < {script.name}",
        capture_output=True,
    )
    return result.stdout, output


def archive_tags(http):
    return [t6.archive(http, f"instances/{key}/simplified-tags")
            for key in t6.archive(http, "instances")]


def archived_body_part(http, transcript, output, part):
    match = re.search(r"^Submitted ([0-9.]+)$", transcript, re.MULTILINE)
    t6.require(match is not None, f"Capture was not submitted: {transcript}")
    uid = match[1]
    t6.guest(f"test -s {output}")
    found = []

    def arrived():
        found[:] = [tags for tags in archive_tags(http) if tags["SOPInstanceUID"] == uid]
        return bool(found)

    t6.wait_for(arrived, f"Image did not reach the archive: {uid}")
    t6.require(found[0].get("BodyPartExamined") == part,
               f"Expected archive body part {part!r}, got {found[0].get('BodyPartExamined')!r}")


def exercise(ports, bitmap):
    worklist, _, http = ports
    with serve_fixture() as (port, received), forward(port):
        transcript, output = capture(worklist, port, bitmap, "suggested_cancel", "cancel\n")
        t6.require(PREVIEW + "CHEST\n" in transcript, "Valid picture proposal was not shown")
        t6.require("PatientName=" in transcript and "StudyDescription=" in transcript,
                   "Worklist proposal was not shown")
        t6.guest(f"test ! -e {output}")
        t6.require("Cancelled" in transcript and not archive_tags(http), "Cancelled proposal was saved")
        t6.require(not t6.guest(f"{REMOTE}/scanstation status", capture_output=True).stdout,
                   "Cancelled proposal was queued")
        print("PASS: Visible suggestion could be cancelled without a file or job")

        transcript, output = capture(worklist, port, bitmap, "suggested_confirm", "confirm\n")
        t6.require(PREVIEW + "CHEST\n" in transcript, "Valid picture proposal was not shown")
        archived_body_part(http, transcript, output, "CHEST")
        print("PASS: Confirmed CHEST reached the archive")

        for name in ("unknown", "empty", "malformed"):
            transcript, output = capture(worklist, port, bitmap, name, "confirm\n")
            t6.require("BodyPartExamined" not in transcript and "UNKNOWN" not in transcript and
                       "CHEST" not in transcript and "KNEE" not in transcript,
                       f"{name} reply leaked into the review: {transcript}")
            archived_body_part(http, transcript, output, None)
        print("PASS: Unknown, empty and malformed replies had no suggestion or archive tag")

        transcript, output = capture(
            worklist, port, bitmap, "suggested_edit", "reject\nTEST^PHANTOM\nConfirmed study\nWRIST\nconfirm\n",
        )
        t6.require(PREVIEW + "CHEST\n" in transcript and
                   "BodyPartExamined=WRIST\n" in transcript and transcript.count(PREVIEW) == 1,
                   "Reject did not replace the displayed suggestion")
        archived_body_part(http, transcript, output, "WRIST")
        t6.require(received == [bitmap.read_bytes()] * 6, "Model requests differed from the input bitmap")
        t6.require(len(archive_tags(http)) == 5, "Expected one image for each confirmed capture")
        print("PASS: Reject kept the operator's WRIST value and discarded CHEST")

    if MODEL:
        exercise_model(worklist, http, bitmap.parent)


def exercise_model(worklist, http, work):
    sys.path.insert(0, str(t6.ROOT / "product/tagger"))
    from samples import write_samples
    from serve import LocalModel, make_server

    pictures = write_samples(work)
    model = LocalModel(Path(MODEL))
    before = len(archive_tags(http))
    right = 0
    with make_server(0, model) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        port = server.server_address[1]
        try:
            with forward(port):
                for picture, expected in pictures:
                    t6.run("qvm", "put", MACHINE, str(picture), REMOTE + "/")
                    transcript, output = capture(worklist, port, picture, picture.stem, "cancel\n")
                    proposed = next((line[len(PREVIEW):] for line in transcript.splitlines()
                                     if line.startswith(PREVIEW)), "")
                    t6.require("Cancelled" in transcript, "Model run did not cancel")
                    t6.guest(f"test ! -e {output}")
                    right += proposed == expected
                    print(f"Picture {picture.name}: expected {expected}, suggested {proposed or '(none)'}")
        finally:
            server.shutdown()
            thread.join()
    t6.require(len(archive_tags(http)) == before, "Model sample reached the archive")
    print(f"Model score: {right}/{len(pictures)}")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    t6.BUILD = BUILD
    t6.MACHINE = MACHINE
    t6.REMOTE = REMOTE
    t6.exercise = exercise
    try:
        t6.main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        sys.exit(f"Tagger test failed: {error}")
