"""Check the film bundle and the text shown in it."""

import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evidence/film"
SIZE = (1920, 1080)
CAPTION_BOX = (100, 943, 1720, 88)
FPS = 15
VIEW_FPS = 8
CLIPS = {
    "01-order": ("Pick a chart order from the worklist.", (10,)),
    "02-confirm": ("Review, correct and confirm the image fields.", (15,)),
    "03-archive": ("The archive receives the confirmed image.", (10,)),
    "04-recovery": ("The queued image arrives once when the archive returns.", (17,)),
    "05-suggestion": ("The model suggests CHEST. The operator corrects it to ABDOMEN.", (10,)),
    "06-gate": ("Every gate check passes on a fresh clone.", (10,)),
}
STILLS = {"01-order": 8, "03-archive": 8, "06-gate": 0}
BANNED = re.compile(
    r"q[e]mu|or[t]hanc|wire[s]hark|t[s]hark|ho[r]os|osi[r]ix|we[a]sis|chrom[i]um|play[w]right|asci[i]nema|ff[m]peg|"
    r"simulated|fake|sample|\b(?:test|lane|worker|lead)\b",
    re.I,
)
# Cards with a timing number say where it was measured. This note is the one place QEMU may appear.
CARD_NOTE = "QEMU test machine"


def blocked(value):
    return BANNED.search(re.sub(re.escape(CARD_NOTE), "", value, flags=re.I))


def media(tool, *args):
    return subprocess.check_output([tool, *map(str, args)], timeout=120)


def stamp(seconds):
    minutes, second = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02}:{minute:02}:{second:02},000"


def captions_srt():
    start = 0
    blocks = []
    for index, (caption, holds) in enumerate(CLIPS.values(), 1):
        end = start + sum(holds)
        blocks.append(f"{index}\n{stamp(start)} --> {stamp(end)}\n{caption}\n")
        start = end
    return "\n".join(blocks)


def extract(clip, second, image):
    media("ffmpeg", "-v", "error", "-y", "-ss", second, "-threads", 2, "-i", clip,
          "-frames:v", 1, "-threads", 1, image)


def read_text(image, mode):
    result = subprocess.check_output(
        ["tesseract", str(image), "stdout", "-l", "eng", "--psm", str(mode)],
        env={**os.environ, "OMP_THREAD_LIMIT": "1"}, stderr=subprocess.DEVNULL, timeout=30,
    )
    return " ".join(result.decode().split())


def inspect_media(output):
    durations = {}
    for stem, (_, holds) in CLIPS.items():
        clip = output / f"{stem}.mp4"
        if not clip.is_file():
            raise ValueError(f"missing {clip.name}")
        if clip.stat().st_size >= 20_000_000:
            raise ValueError(f"{clip.name} is at least 20 MB")
        streams = json.loads(media("ffprobe", "-v", "error", "-show_streams",
                                   "-of", "json", clip))["streams"]
        expected = ("video", "h264", *SIZE, f"{FPS}/1")
        fields = ("codec_type", "codec_name", "width", "height", "avg_frame_rate")
        if len(streams) != 1 or tuple(streams[0].get(key) for key in fields) != expected:
            raise ValueError(f"{clip.name} must contain one silent 1080p video stream")
        duration = Decimal(streams[0]["duration"])
        if duration != sum(holds) or int(streams[0]["nb_frames"]) != duration * FPS:
            raise ValueError(f"{clip.name} has the wrong duration or frame count")
        durations[stem] = int(duration)
        print(f"PASS {clip.name}, {duration:.0f} s, {clip.stat().st_size} bytes")
    if sum(durations.values()) >= 75:
        raise ValueError("film must be under 75 s")
    return durations


def digest(path):
    with path.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def cast_events(path):
    with path.open(encoding="utf-8") as recording:
        header = json.loads(recording.readline())
        events = [json.loads(line) for line in recording]
    if header["version"] != 2 or (header["width"], header["height"]) != (86, 23):
        raise ValueError(f"{path.name} has the wrong terminal size or format")
    if not events or events != sorted(events, key=lambda event: event[0]):
        raise ValueError(f"{path.name} has no ordered terminal events")
    return header, [event for event in events if event[1] == "o"]


def inspect_sources(output, durations):
    path = output / "sources.json"
    if not path.is_file():
        raise ValueError("first 10 s lack live capture evidence (sources.json missing)")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    sources = {
        "01-order": [("station.cast", "terminal")],
        "02-confirm": [("station.cast", "terminal")],
        "03-archive": [("arrival-source.mp4", "browser")],
        "04-recovery": [("recovery.cast", "terminal"), ("recovery-source.mp4", "browser")],
        "05-suggestion": [("suggestion.cast", "terminal")],
        "06-gate": [],
    }
    terminal_markers = {
        "station.cast": ("QNX> ", "uname -a", "Selected PHANTOM002", "PatientName=PHANTOM^CALIBRATION",
                         "Confirmed tags", "Submitted "),
        "recovery.cast": ("QNX> ", "./scanstation status", " failed ", " sent "),
        "suggestion.cast": ("QNX> ", "BodyPartExamined (picture)=CHEST", "Proposal rejected",
                            "BodyPartExamined=ABDOMEN", "Confirmed tags", "Submitted "),
    }
    if set(manifest["clips"]) != set(CLIPS):
        raise ValueError("capture list differs from the clip plan")
    capture_names = {name for spans in sources.values() for name, _ in spans}
    if set(manifest["captures"]) != capture_names:
        raise ValueError("source recording list differs from the clip plan")

    duration_by_capture = {}
    for name, want in manifest["captures"].items():
        capture = output / name
        if digest(capture) != want:
            raise ValueError(f"source recording digest differs for {name}")
        if name.endswith(".cast"):
            _, events = cast_events(capture)
            recorded = "".join(event[2] for event in events)
            cursor = 0
            for marker in terminal_markers[name]:
                index = recorded.find(marker, cursor)
                if index < 0:
                    raise ValueError(f"{name} is missing guest output")
                cursor = index + len(marker)
            duration_by_capture[name] = events[-1][0]
        else:
            streams = json.loads(media("ffprobe", "-v", "error", "-show_streams", "-of", "json", capture))["streams"]
            if len(streams) != 1 or streams[0].get("avg_frame_rate") != f"{VIEW_FPS}/1":
                raise ValueError(f"{name} is missing the steady browser capture")
            duration_by_capture[name] = float(streams[0]["duration"])

    for stem, wanted in sources.items():
        item = manifest["clips"][stem]
        spans = item["sources"]
        if [(span["file"], span["kind"]) for span in spans] != wanted:
            raise ValueError(f"{stem} lacks its live capture")
        if digest(output / f"{stem}.mp4") != item["sha256"]:
            raise ValueError(f"{stem} differs from the recorded cut")
        for span in spans:
            start = span["start"]
            x, y, width, height = span["box"]
            if start < 0 or start + durations[stem] > duration_by_capture[span["file"]]:
                raise ValueError(f"{stem} runs outside the live capture")
            if min(x, y, width, height) < 1 or x + width > SIZE[0] or y + height > CAPTION_BOX[1]:
                raise ValueError(f"{stem} has an invalid live picture area")

    if durations["01-order"] < 10:
        raise ValueError("first 10 s lack live terminal coverage")
    print("PASS first 10 s covered by the timed guest recording. Five live clips have original captures.")


def inspect_frames(output, durations, work):
    from PIL import Image

    frame, strip = work / "frame.png", work / "caption.png"
    wanted = {
        "01-order": ("uname -a", "Selected PHANTOM002"),
        "02-confirm": ("PHANTOM^CALIBRATION", "Proposal rejected", "Confirmed tags"),
        "03-archive": ("No images stored yet.", "Newest stored image", "PHANTOM002", "Refresh"),
        "04-recovery": ("failed", "sent", "Newest stored image"),
        "05-suggestion": ("CHEST", "ABDOMEN"),
        "06-gate": ("1,000 of 1,000 objects", "priority 8: 60.0 %", "0 status polls", "Other users refused", "QEMU test machine"),
    }
    caption_cache = {}
    checked = reads = 0
    for stem, (caption, _) in CLIPS.items():
        clip = output / f"{stem}.mp4"
        seen = set()
        text_cache = {}
        with subprocess.Popen(
            ["ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-i", str(clip),
             "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "-"],
            stdout=subprocess.PIPE,
        ) as decoder:
            for number in range(durations[stem] * FPS):
                data = decoder.stdout.read(SIZE[0] * SIZE[1] * 3)
                if len(data) != SIZE[0] * SIZE[1] * 3:
                    raise ValueError(f"{clip.name} ended at frame {number}")
                key = hashlib.blake2b(data, digest_size=16).digest()
                if key not in text_cache:
                    image = Image.frombytes("RGB", SIZE, data)
                    image.save(frame)
                    visible = read_text(frame, 11)
                    match = blocked(visible)
                    if match:
                        decoder.kill()
                        decoder.wait()
                        raise ValueError(f"blocked word {match[0]!r} in {clip.name} at frame {number}")
                    x, y, width, height = CAPTION_BOX
                    cropped = image.crop((x, y, x + width, y + height))
                    crop_key = hashlib.blake2b(cropped.tobytes(), digest_size=16).digest()
                    if crop_key not in caption_cache:
                        cropped.save(strip)
                        caption_cache[crop_key] = read_text(strip, 7)
                    screen_caption = caption_cache[crop_key]
                    if screen_caption != caption:
                        raise ValueError(f"caption differs in {clip.name} at frame {number}: {screen_caption!r}")
                    if stem == "05-suggestion":
                        # The caption names both values. Look for the values above it.
                        image.crop((0, 0, SIZE[0], y)).save(frame)
                        visible = read_text(frame, 11)
                    text_cache[key] = visible
                    reads += 1
                visible = re.sub(r"\bPHANTOM[O0]{2}2\b", "PHANTOM002", text_cache[key], flags=re.I)
                visible = re.sub(r"\bPHANTOM[^\w\s]CALIBRATION\b", "PHANTOM^CALIBRATION", visible)
                seen.update(marker for marker in wanted[stem] if marker.lower() in visible.lower())
                if stem in STILLS and number == STILLS[stem] * FPS:
                    still = output / f"{stem}.png"
                    with Image.open(still) as image:
                        if image.format != "PNG" or image.size != SIZE or image.convert("RGB").tobytes() != data:
                            raise ValueError(f"{still.name} pixels differ from the clip")
                checked += 1
            if decoder.stdout.read(1) or decoder.wait() != 0:
                raise ValueError(f"{clip.name} has extra frames or did not decode")
        if seen != set(wanted[stem]):
            raise ValueError(f"{clip.name} missing visible text: {', '.join(sorted(set(wanted[stem]) - seen))}")
        print(f"PASS {clip.name} screen text, caption and {durations[stem] * FPS} frames", flush=True)
    return checked, reads


def inspect_archive_still(output, manifest):
    _, top, _, height = manifest["clips"]["03-archive"]["sources"][0]["box"]
    result = subprocess.check_output(
        ["tesseract", str(output / "03-archive.png"), "stdout", "-l", "eng", "--psm", "11", "tsv"],
        env={**os.environ, "OMP_THREAD_LIMIT": "1"}, stderr=subprocess.DEVNULL, timeout=30,
    )
    for row in result.decode().splitlines():
        cells = row.split("\t")
        if cells[-1] == "Refresh" and int(cells[7]) + int(cells[9]) <= top + height - 12:
            print("PASS the archive still has room below the Refresh link.")
            return
    raise ValueError("03-archive.png has no fully visible Refresh link with space below it")


def check(output):
    if not (output / "sources.json").is_file():
        raise ValueError("first 10 s lack live capture evidence (sources.json missing)")
    durations = inspect_media(output)
    inspect_sources(output, durations)
    if (output / "captions.srt").read_text(encoding="utf-8") != captions_srt():
        raise ValueError("caption text or timing differs from the clip plan")
    if {path.stem for path in output.glob("*.png")} != set(STILLS):
        raise ValueError("expected exactly three named stills")
    inspect_archive_still(output, json.loads((output / "sources.json").read_text(encoding="utf-8")))
    with tempfile.TemporaryDirectory(prefix="film-check.") as temp:
        frames, reads = inspect_frames(output, durations, Path(temp))
    print(f"PASS all {frames} frames checked. Read {reads} distinct frames. No blocked words.")
    print(f"PASS {len(CLIPS)} silent clips and {len(STILLS)} matching stills. Total {sum(durations.values())} s.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    try:
        check(args.output)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL film: {error}")
