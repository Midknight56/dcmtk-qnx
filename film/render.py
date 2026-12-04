"""Cut the timed terminal recording and live page capture into the film."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess

from PIL import Image, ImageDraw, ImageFont
import pyte

from check import (
    CAPTION_BOX, CARD_NOTE, CLIPS, FPS, OUTPUT, SIZE, STILLS, VIEW_FPS,
    blocked, captions_srt, cast_events, digest, extract,
)


# The hospital look: white page, navy text, hospital blue accent, teal for good results.
# Terminals stay black with light text, and so does the image viewer.
BG = "#ffffff"
PANEL = "#f2f6fb"
WHITE = "#0f2747"
MUTED = "#46607d"
BLUE = "#0067b1"
GREEN = "#007a73"
TERMINAL_BG = "#000000"
TERMINAL_TEXT = "#e8eef5"
FONTS = Path("/usr/share/fonts/truetype/dejavu")
TITLES = {
    "01-order": "Choose a worklist order",
    "02-confirm": "Review the image fields",
    "03-archive": "Receive the confirmed image",
    "04-recovery": "Send after the archive returns",
    "05-suggestion": "Correct the picture suggestion",
    "06-gate": "Every check passed",
}


def font(style, size):
    return ImageFont.truetype(str(FONTS / f"DejaVu{style}.ttf"), size)


def text(draw, x, y, value, face, color=WHITE):
    if blocked(value) or x + face.getlength(value) > SIZE[0] - 80:
        raise ValueError(f"Invalid screen text: {value}")
    draw.text((x, y), value, font=face, fill=color)


def base(stem):
    image = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, SIZE[0], 10), fill=BLUE)
    text(draw, 100, 43, "DCMTK SCAN STATION", font("Sans-Bold", 24), BLUE)
    text(draw, 97, 79, TITLES[stem], font("Sans-Bold", 53))
    x, y, width, height = CAPTION_BOX
    draw.rectangle((x, y, x + width, y + height), fill=PANEL)
    draw.rectangle((x, y, x + 10, y + height), fill=BLUE)
    text(draw, x + 38, y + 23, CLIPS[stem][0], font("Sans-Bold", 34))
    return image


def gate_card(image, rows):
    draw = ImageDraw.Draw(image)
    text(draw, 100, 167, f"Fresh clone of 820f8d3  /  3 December 2026  /  timings on a {CARD_NOTE}", font("Sans", 28), MUTED)
    columns = (100, 335, 1040, 1680)
    for x, label in zip(columns, ("ROW", "CHECK", "EVIDENCE", "RESULT")):
        text(draw, x, 236, label, font("Sans-Bold", 25), MUTED)
    face = font("Sans", 26)
    step = min(54, (930 - 286) // max(len(rows), 1))
    for index, row in enumerate(rows):
        y = 286 + index * step
        draw.rectangle((90, y, 1820, y + step - 6), fill=PANEL if index % 2 == 0 else BG)
        for x, value in zip(columns, row):
            text(draw, x, y + 4, value, face, GREEN if value == "PASS" else WHITE)


def terminal_frames(path, start, count, size, compact):
    header, events = cast_events(path)
    screen = pyte.Screen(header["width"], header["height"])
    stream = pyte.Stream(screen)
    index = 0
    face = font("SansMono", 17 if compact else 30)
    line_height = 25 if compact else 32
    last = None
    for frame in range(count):
        when = start + frame / FPS
        while index < len(events) and events[index][0] <= when:
            stream.feed(events[index][2])
            index += 1
        state = tuple(screen.display)
        if state != last:
            panel = Image.new("RGB", size, TERMINAL_BG)
            draw = ImageDraw.Draw(panel)
            for row, value in enumerate(state):
                draw.text((24, 24 + row * line_height), value.rstrip(), font=face, fill=TERMINAL_TEXT)
            last = state
        yield panel


def browser_frames(path, duration, size):
    width, height = size
    with subprocess.Popen(
        ["ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-i", str(path),
         "-vf", f"fps={FPS},scale={width}:{height}", "-pix_fmt", "rgb24",
         "-f", "rawvideo", "-threads", "1", "-"],
        stdout=subprocess.PIPE,
    ) as decoder:
        for _ in range(duration * FPS):
            data = decoder.stdout.read(width * height * 3)
            if len(data) != width * height * 3:
                raise ValueError("Live viewer capture ended early")
            yield Image.frombytes("RGB", size, data)
        for _ in iter(lambda: decoder.stdout.read(1024 * 1024), b""):
            pass
        if decoder.wait() != 0:
            raise ValueError("Live viewer capture could not be decoded")


def encode(path, frames):
    with subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pixel_format", "rgb24",
         "-video_size", f"{SIZE[0]}x{SIZE[1]}", "-framerate", str(FPS), "-i", "-",
         "-an", "-c:v", "libx264", "-threads", "3", "-preset", "fast", "-qp", "8",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)],
        stdin=subprocess.PIPE,
    ) as encoder:
        for frame in frames:
            encoder.stdin.write(frame)
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise ValueError(f"Could not encode {path.name}")


def compose(stem, spans, output, capture, duration):
    layout = base(stem)
    if not spans:
        gate_card(layout, capture["gate"])
        yield from (layout.tobytes(),) * (duration * FPS)
        return

    panels = []
    for span in spans:
        x, y, width, height = span["box"]
        path = output / span["file"]
        if span["kind"] == "terminal":
            frames = terminal_frames(path, span["start"], duration * FPS, (width, height), len(spans) == 2)
        else:
            frames = browser_frames(path, duration, (width, height))
        panels.append((frames, (x, y)))

    for contents in zip(*(frames for frames, _ in panels), strict=True):
        image = layout.copy()
        for panel, (_, position) in zip(contents, panels):
            image.paste(panel, position)
        yield image.tobytes()


def source(name, kind, start, box):
    return {"file": name, "kind": kind, "start": start, "box": box}


def prompt_offset(path):
    _, events = cast_events(path)
    terminal = ""
    for when, _, content in events:
        terminal += content
        if "QNX> " in terminal:
            return when
    raise ValueError("QNX prompt missing from the terminal recording")


def render(work, output):
    output.mkdir(parents=True, exist_ok=True)
    capture = json.loads((work / "capture.json").read_text(encoding="utf-8"))
    raw_files = ("station.cast", "recovery.cast", "suggestion.cast", "arrival-source.mp4", "recovery-source.mp4")
    station, recovery, suggestion, arrival, restored = raw_files
    for name in (station, recovery, suggestion):
        shutil.copyfile(work / name, output / name)
    for name, directory, stem in ((arrival, "arrival", "03-archive"), (restored, "recovery", "04-recovery")):
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-framerate", str(VIEW_FPS), "-i",
             str(work / directory / "%04d.png"), "-t", str(sum(CLIPS[stem][1])),
             "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2:color=0xffffff",
             "-an", "-c:v", "libx264", "-threads", "2", "-qp", "8", "-pix_fmt", "yuv420p", str(output / name)],
            check=True, timeout=90,
        )

    begin = prompt_offset(output / station)
    clips = {
        "01-order": [source(station, "terminal", begin, [100, 157, 1720, 766])],
        "02-confirm": [source(station, "terminal", begin + sum(CLIPS["01-order"][1]), [100, 157, 1720, 766])],
        "03-archive": [source(arrival, "browser", 0, [100, 157, 1720, 766])],
        "04-recovery": [
            source(recovery, "terminal", prompt_offset(output / recovery) + capture["recovery_offset"],
                   [100, 155, 884, 768]),
            source(restored, "browser", 0, [1000, 155, 820, 714]),
        ],
        "05-suggestion": [source(suggestion, "terminal", prompt_offset(output / suggestion), [100, 157, 1720, 766])],
        "06-gate": [],
    }

    for stem, (_, holds) in CLIPS.items():
        clip = output / f"{stem}.mp4"
        encode(clip, compose(stem, clips[stem], output, capture, sum(holds)))
        if stem in STILLS:
            extract(clip, STILLS[stem], output / f"{stem}.png")
        print(f"Rendered {clip.name}", flush=True)

    manifest = {
        "captures": {name: digest(output / name) for name in raw_files},
        "clips": {
            stem: {"sources": spans, "sha256": digest(output / f"{stem}.mp4")}
            for stem, spans in clips.items()
        },
    }
    (output / "sources.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output / "captions.srt").write_text(captions_srt(), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    render(args.work, args.output)
