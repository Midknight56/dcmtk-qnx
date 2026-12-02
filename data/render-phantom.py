#!/usr/bin/env python3
"""Draw an original test chart and package it as a medical image."""

import argparse
import math
import struct
import subprocess
import tempfile
from pathlib import Path

INSTANCE_UID = "2.25.265310147353300431179965549997381426014"
STUDY_UID = "2.25.265310147353300431179965549997381426012"
SERIES_UID = "2.25.265310147353300431179965549997381426013"
PATIENT_NAME = "TEST^PHANTOM"
PATIENT_ID = "PHANTOM"
ORDER = "PHANTOM001"
SIZE = 256


def intensity(x, y):
    radius = math.hypot(x - 88, y - 150)
    if 48 <= radius <= 52:
        return 224
    if radius < 46:
        for cx, cy, brightness in ((74, 164, 238), (103, 164, 174), (88, 139, 98)):
            if math.hypot(x - cx, y - cy) < 10:
                return brightness
        return 54
    if 152 <= x < 224 and 105 <= y < 199:
        band = (y - 105) // 24
        if (x - 152) % (2 * (band + 2)) < band + 2:
            return 204
        return 40
    if 33 <= x < 225 and 47 <= y < 71:
        return 26 + (x - 33) // 24 * 31
    if x in (20, 235) or y in (20, 235):
        return 94
    return 18


def draw_bitmap(path):
    # The bitmap format stores rows from the bottom up.
    pixels = bytearray()
    for y in range(SIZE):
        for x in range(SIZE):
            pixels.extend((intensity(x, y),) * 3)
    offset = 54
    file_header = struct.pack("<2sIHHI", b"BM", offset + len(pixels), 0, 0, offset)
    info_header = struct.pack(
        "<IiiHHIIiiII", 40, SIZE, SIZE, 1, 24, 0, len(pixels), 2835, 2835, 0, 0
    )
    path.write_bytes(file_header + info_header + pixels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as directory:
        bitmap = Path(directory) / "phantom.bmp"
        draw_bitmap(bitmap)
        subprocess.run(
            [
                "img2dcm", "-i", "BMP",
                "-k", f"PatientName={PATIENT_NAME}",
                "-k", f"PatientID={PATIENT_ID}",
                "-k", f"AccessionNumber={ORDER}",
                "-k", f"StudyInstanceUID={STUDY_UID}",
                "-k", f"SeriesInstanceUID={SERIES_UID}",
                "-k", f"SOPInstanceUID={INSTANCE_UID}",
                "-k", "Modality=OT",
                "-k", "StudyDescription=Synthetic resolution chart",
                str(bitmap), str(args.output.resolve()),
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
