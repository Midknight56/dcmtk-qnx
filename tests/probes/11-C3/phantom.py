import struct
import sys
from pathlib import Path


SIZE = 64
pixels = bytearray()
for y in range(SIZE):
    for x in range(SIZE):
        if (x - 24) ** 2 + (y - 23) ** 2 <= 6 ** 2:
            shade = 220
        elif (x - 40) ** 2 + (y - 39) ** 2 <= 8 ** 2:
            shade = 65
        elif (x - 32) ** 2 + (y - 32) ** 2 <= 26 ** 2:
            shade = 135
        else:
            shade = 25
        pixels.extend((shade, shade, shade))

# Each row is already aligned to four bytes.
offset = 54
header = struct.pack("<2sIHHI", b"BM", offset + len(pixels), 0, 0, offset)
info = struct.pack("<IiiHHIIiiII", 40, SIZE, SIZE, 1, 24, 0, len(pixels), 0, 0, 0, 0)
Path(sys.argv[1]).write_bytes(header + info + pixels)
