"""Lay out the captured session as a silent film."""

import argparse
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

from check import BANNED, CAPTION_BOX, CLIPS, FPS, OUTPUT, SIZE, STILLS, captions_srt, extract


BG = "#0a141e"
PANEL = "#122434"
EDGE = "#294356"
WHITE = "#f4f7f9"
MUTED = "#b8c8d4"
GREEN = "#78e9bb"
AMBER = "#ffcc80"
FONTS = Path("/usr/share/fonts/truetype/dejavu")


def font(style, size):
    return ImageFont.truetype(str(FONTS / f"DejaVu{style}.ttf"), size)


class Canvas:
    def __init__(self, stem, title, stage):
        self.image = Image.new("RGB", SIZE, BG)
        self.draw = ImageDraw.Draw(self.image)
        self.text(100, 54, "DCMTK SCAN STATION", 28, GREEN, "Sans-Bold")
        self.text(97, 110, title, 64, WHITE, "Sans-Bold")
        self.text(100, 197, stage, 28, MUTED)
        self.draw.line((100, 253, 1820, 253), fill=EDGE, width=2)
        x, y, width, height = CAPTION_BOX
        self.draw.rounded_rectangle((x, y, x + width, y + height), 12, fill=PANEL)
        self.text(x + 30, y + 23, CLIPS[stem][0], 34, WHITE, "Sans-Bold")

    def text(self, x, y, value, size, color=WHITE, style="Sans"):
        if BANNED.search(value):
            raise ValueError("blocked screen text")
        face = font(style, size)
        if x + face.getlength(value) > 1815 or y + size + 7 > SIZE[1]:
            raise ValueError(f"screen text overflows: {value}")
        self.draw.text((x, y), value, font=face, fill=color)

    def box(self, x, y, width, height):
        self.draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL, outline=EDGE, width=2)

    def console(self, title, lines, width=1720):
        self.box(100, 300, width, 580)
        self.text(138, 332, title, 28, GREEN, "Sans-Bold")
        self.draw.line((138, 390, 100 + width - 38, 390), fill=EDGE, width=2)
        for index, line in enumerate(lines):
            color = GREEN if line.startswith(("Selected", "Confirmed", "Submitted", ">")) else WHITE
            if font("SansMono", 31).getlength(line) > width - 76:
                raise ValueError(f"console line too wide: {line}")
            self.text(138, 422 + index * 62, line, 31, color, "SansMono")

    def cards(self, cards):
        for index, (label, value, detail, color) in enumerate(cards):
            x = 100 + index * 580
            self.box(x, 332, 560, 508)
            self.text(x + 34, 380, label, 28, MUTED, "Sans-Bold")
            self.text(x + 34, 478, value, 64, color, "Sans-Bold")
            self.text(x + 34, 615, detail, 30)


def matches(lines, *prefixes):
    return [next(line for line in lines if line.startswith(prefix)) for prefix in prefixes]


def scenes(work):
    data = json.loads((work / "capture.json").read_text(encoding="utf-8"))
    lines = data["transcript"]
    orders = matches(lines, "1 PHANTOM001 ", "2 PHANTOM002 ", "Enter order number")
    selected, proposed_name, proposed_study = matches(lines, "Selected ", "PatientName=", "StudyDescription=")
    correction = lines[lines.index("Proposal rejected"):]
    edited = matches(correction, "PatientName=", "StudyDescription=", "Confirmed tags")
    submitted, = matches(lines, "Submitted ")
    short_first = data["first"][-16:]
    short_second = data["second"][-16:]

    stem = "01-order"
    page = Canvas(stem, "Choose a worklist order", "Scan station console")
    page.console("Orders returned", [*orders, "> 2"])
    yield stem, page
    page = Canvas(stem, "Order selected", "Scan station console")
    page.console("Order selection", [*orders, "> 2", selected])
    yield stem, page

    stem = "02-confirm"
    page = Canvas(stem, "Review the proposed fields", "Scan station console")
    page.console("Field proposal", [selected, proposed_name, proposed_study,
                                    "Enter confirm, reject or cancel:", "> reject"])
    yield stem, page
    page = Canvas(stem, "Confirm the corrected fields", "Scan station console")
    page.console("Operator confirmation", ["Proposal rejected", *edited[:2], "> confirm", edited[2]])
    yield stem, page

    stem = "03-archive"
    page = Canvas(stem, "Send the confirmed image", "Scan station console")
    page.console("Image submitted to the outbox", [edited[2], submitted, f"Image ID ends in {short_first}"])
    yield stem, page
    page = Canvas(stem, "The image is in the archive", "Archive readback")
    page.box(100, 300, 1020, 580)
    tags = data["fields"]
    fields = [
        ("Order", tags["AccessionNumber"]),
        ("Name", tags["PatientName"]),
        ("Study", tags["StudyDescription"]),
        ("Image ID ending", short_first),
        ("Archive count", f"{data['archive_before']} image"),
    ]
    for i, (label, value) in enumerate(fields):
        y = 341 + i * 100
        page.text(140, y, label, 27, MUTED)
        page.text(140, y + 33, value, 38, GREEN if i == 4 else WHITE, "Sans-Bold")
    page.box(1145, 300, 675, 580)
    size = (int(tags["Columns"]), int(tags["Rows"]))
    chart = Image.frombytes("RGB", size, (work / "chart.rgb").read_bytes())
    page.image.paste(chart.resize((452, 452), Image.Resampling.NEAREST), (1256, 330))
    page.text(1256, 803, f"Archive pixels  /  {size[0]} by {size[1]}", 29, MUTED)
    yield stem, page

    stem = "04-recovery"
    page = Canvas(stem, "The archive goes offline", f"Next image ID ends in {short_second}")
    page.cards([
        ("ARCHIVE", "Offline", "Archive listener stopped", AMBER),
        ("STATION", "Submitted", "Image handed to the outbox", GREEN),
        ("OUTBOX", "Waiting", "One image waiting to retry", AMBER),
    ])
    yield stem, page
    page = Canvas(stem, "The archive comes back", f"Same image ID ends in {short_second}")
    page.cards([
        ("ARCHIVE", "Online", "Same archive reopened", GREEN),
        ("OUTBOX", "Sent", f"{data['attempts']} send attempts", GREEN),
        ("STORED IMAGES", str(data["archive_after"]), f"Previously {data['archive_before']}", WHITE),
    ])
    yield stem, page
    page = Canvas(stem, "One new archive receipt", f"Same image ID ends in {short_second}")
    page.cards([
        ("NEW RECEIPTS", str(data["new_receipts"]), "For the queued image", GREEN),
        ("IMAGE FIELDS", "Match", "Same confirmed order and fields", GREEN),
        ("IMAGE PIXELS", "Match", "Same chart as the capture", GREEN),
    ])
    yield stem, page

    stem = "05-gate"
    page = Canvas(stem, "Eleven checks passed", "Lane verification  /  2 December 2026")
    for x, label in [(100, "ROW"), (335, "CHECK"), (1040, "EVIDENCE"), (1680, "RESULT")]:
        page.text(x, 280, label, 25, MUTED, "Sans-Bold")
    for index, row in enumerate(data["gate"]):
        y = 324 + index * 50
        page.draw.rectangle((90, y, 1820, y + 45), fill=PANEL if index % 2 == 0 else BG)
        for x, value in zip((100, 335, 1040, 1680), row):
            page.text(x, y + 4, value, 29, GREEN if value == "PASS" else WHITE)
    yield stem, page


def render(work, output):
    output.mkdir(parents=True, exist_ok=True)
    frames = {stem: [] for stem in CLIPS}
    for stem, page in scenes(work):
        frame = work / f"{stem}.{len(frames[stem])}.png"
        page.image.save(frame)
        frames[stem].append(frame)
    for stem, (_, holds) in CLIPS.items():
        manifest = work / f"{stem}.concat"
        entries = [f"file {frame.name}\nduration {hold}\n"
                   for frame, hold in zip(frames[stem], holds, strict=True)]
        manifest.write_text("".join(entries) + f"file {frames[stem][-1].name}\n", encoding="ascii")
        clip = output / f"{stem}.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "1", "-i", str(manifest),
             "-t", str(sum(holds)), "-vf", f"fps={FPS}", "-an", "-c:v", "libx264", "-threads", "3",
             "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(clip)],
            check=True, timeout=120,
        )
        if stem in STILLS:
            extract(clip, STILLS[stem], output / f"{stem}.png")
    (output / "captions.srt").write_text(captions_srt(), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    render(args.work, args.output)
