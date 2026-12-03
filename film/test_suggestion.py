"""Check the suggestion cut without a guest or browser."""

from io import StringIO
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import unittest
from unittest.mock import patch

import check
import render


class SuggestionCut(unittest.TestCase):
    def test_clip_plan_and_dry_composition(self):
        self.assertEqual(list(check.CLIPS)[-2:], ["05-suggestion", "06-gate"])
        self.assertEqual(sum(sum(holds) for _, holds in check.CLIPS.values()), 72)
        self.assertIn("00:00:52,000 --> 00:01:02,000\nThe model suggests CHEST.",
                      check.captions_srt())

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            recording = work / "suggestion.cast"
            recording.write_text(
                '{"version":2,"width":86,"height":23}\n'
                '[0.2,"o","QNX> "]\n'
                '[2.0,"o","BodyPartExamined (picture)=CHEST\\r\\n"]\n'
                '[6.0,"o","BodyPartExamined=ABDOMEN\\r\\n"]\n',
                encoding="utf-8",
            )
            self.assertEqual(render.prompt_offset(recording), 0.2)
            span = render.source(recording.name, "terminal", 6, [100, 157, 1720, 766])
            frame = next(render.compose("05-suggestion", [span], work, {}, 1))
            self.assertEqual(len(frame), 1920 * 1080 * 3)
            self.assertNotEqual(frame, render.base("05-suggestion").tobytes())

    def test_source_check_requires_the_corrected_review(self):
        recordings = {
            "station.cast": "QNX> uname -a Selected PHANTOM002 PatientName=PHANTOM^CALIBRATION Confirmed tags Submitted ",
            "recovery.cast": "QNX> ./scanstation status failed  sent ",
            "suggestion.cast": "QNX> BodyPartExamined (picture)=CHEST Proposal rejected BodyPartExamined=ABDOMEN "
                               "Confirmed tags Submitted ",
        }
        sources = {
            "01-order": [("station.cast", "terminal")],
            "02-confirm": [("station.cast", "terminal")],
            "03-archive": [("arrival-source.mp4", "browser")],
            "04-recovery": [("recovery.cast", "terminal"), ("recovery-source.mp4", "browser")],
            "05-suggestion": [("suggestion.cast", "terminal")],
            "06-gate": [],
        }
        durations = dict(zip(sources, (10, 15, 10, 17, 10, 10), strict=True))
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            manifest = {"captures": {}, "clips": {}}

            def write_cast(name, content):
                path = work / name
                path.write_text('{"version":2,"width":86,"height":23}\n' +
                                json.dumps([0, "o", content]) + '\n[35,"o","exit"]\n',
                                encoding="utf-8")
                manifest["captures"][name] = check.digest(path)

            for name, content in recordings.items():
                write_cast(name, content)
            for stem, spans in sources.items():
                clip = work / f"{stem}.mp4"
                clip.touch()
                manifest["clips"][stem] = {
                    "sha256": check.digest(clip),
                    "sources": [render.source(name, kind, 0, [100, 157, 1720, 766]) for name, kind in spans],
                }
                for name, kind in spans:
                    if kind == "browser":
                        (work / name).touch()
                        manifest["captures"][name] = check.digest(work / name)
            media = json.dumps({"streams": [{"avg_frame_rate": "8/1", "duration": "35"}]})
            with patch.object(check, "media", return_value=media), patch("sys.stdout", new_callable=StringIO):
                path = work / "sources.json"
                path.write_text(json.dumps(manifest), encoding="utf-8")
                check.inspect_sources(work, durations)
                write_cast("suggestion.cast", recordings["suggestion.cast"].replace("BodyPartExamined=ABDOMEN", ""))
                path.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "suggestion.cast is missing guest output"):
                    check.inspect_sources(work, durations)

    @unittest.skipUnless(os.environ.get("FILM_TAGGER_MODEL"), "model path is unset")
    def test_real_model_accepts_only_the_picture_payload(self):
        from capture import abdomen_picture, model_listener

        class Station:
            @staticmethod
            def wait_for(probe, message):
                from time import monotonic, sleep
                deadline = monotonic() + 10
                while not probe():
                    if monotonic() >= deadline:
                        raise RuntimeError(message)
                    sleep(0.05)

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            picture = abdomen_picture(work)
            data = picture.read_bytes()
            with model_listener(work, Station, picture) as (port, receipt):
                for payload, reply in ((data, b"CHEST\n"), (data + b"extra", b"")):
                    with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
                        connection.sendall(struct.pack("!I", len(payload)) + payload)
                        with connection.makefile("rb") as stream:
                            self.assertEqual(stream.read(), reply)
                self.assertEqual(receipt.read_text().splitlines(), ["bitmap", "unexpected payload"])


if __name__ == "__main__":
    unittest.main()
