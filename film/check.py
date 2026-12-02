"""Check the film bundle and the text shown in it."""

import argparse
from decimal import Decimal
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
FPS = 30
CLIPS = {
    "01-order": ("Pick a chart order from the worklist.", (4, 4)),
    "02-confirm": ("Review, correct and confirm the image fields.", (5, 5)),
    "03-archive": ("The archive receives the confirmed image.", (5, 7)),
    "04-recovery": ("The queued image arrives once when the archive returns.", (5, 4, 5)),
    "05-gate": ("All eleven checks pass on a fresh clone.", (14,)),
}
STILLS = {"01-order": 4, "03-archive": 5, "05-gate": 0}
BANNED = re.compile(
    r"qemu|orthanc|wireshark|tshark|horos|osirix|weasis|simulated|fake|sample|test\s+(image|data|rig)|\b(?:lane|worker|lead)\b",
    re.I,
)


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


def pixels(image):
    return media("ffmpeg", "-v", "error", "-threads", 1, "-i", image,
                 "-frames:v", 1, "-pix_fmt", "rgb24", "-f", "md5", "-")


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
    if sum(durations.values()) >= 180:
        raise ValueError("film must be under 180 s")
    return durations


def inspect_frames(output, durations, work):
    from PIL import Image

    frame, strip = work / "frame.png", work / "caption.png"
    seen_order = False
    checked = 0
    for stem, (caption, holds) in CLIPS.items():
        clip = output / f"{stem}.mp4"
        starts = {sum(holds[:n]) for n in range(len(holds))}
        seconds = set(range(0, durations[stem], 2)) | starts | {durations[stem] - 1}
        if stem in STILLS:
            seconds.add(STILLS[stem])
        for second in sorted(seconds):
            extract(clip, second, frame)
            visible = read_text(frame, 11)
            match = BANNED.search(visible)
            if match:
                raise ValueError(f"blocked word {match[0]!r} in {clip.name} at {second} s")
            with Image.open(frame) as image:
                x, y, width, height = CAPTION_BOX
                image.crop((x, y, x + width, y + height)).save(strip)
            screen_caption = read_text(strip, 7)
            if screen_caption != caption:
                raise ValueError(f"caption differs in {clip.name} at {second} s: {screen_caption!r}")
            if stem == "01-order" and second < 10 and "Selected PHANTOM002" in visible:
                if not seen_order:
                    print(f"PASS selected worklist order visible at {second} s")
                seen_order = True
            if STILLS.get(stem) == second:
                still = output / f"{stem}.png"
                with Image.open(still) as image:
                    if image.format != "PNG" or image.size != SIZE:
                        raise ValueError(f"{still.name} is not a 1080p PNG")
                if pixels(still) != pixels(frame):
                    raise ValueError(f"{still.name} pixels differ from the clip")
            checked += 1
    if not seen_order:
        raise ValueError("selected worklist order not visible in the first 10 s")
    return checked


def check(output):
    durations = inspect_media(output)
    if (output / "captions.srt").read_text(encoding="utf-8") != captions_srt():
        raise ValueError("caption text or timing differs from the clip plan")
    if len(list(output.glob("*.png"))) != len(STILLS):
        raise ValueError("expected exactly three stills")
    with tempfile.TemporaryDirectory(prefix="film-check.") as temp:
        frames = inspect_frames(output, durations, Path(temp))
    print(f"PASS {frames} frames read. Onscreen captions match. No blocked words.")
    print(f"PASS {len(CLIPS)} silent clips and {len(STILLS)} matching stills. Total {sum(durations.values())} s.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    try:
        check(args.output)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL film: {error}")
