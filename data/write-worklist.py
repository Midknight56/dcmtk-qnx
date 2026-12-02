#!/usr/bin/env python3
"""Create two fictitious orders for the demo worklist."""

import argparse
import subprocess
from pathlib import Path


ORDERS = (
    ("PHANTOM001", "TEST^PHANTOM", "PHANTOM", "265310147353300431179965549997381426012",
     "090000", "Resolution chart"),
    ("PHANTOM002", "TEST^CALIBRATION", "CALIBRATION", "265310147353300431179965549997381426022",
     "093000", "Calibration chart"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    folder = args.directory / "WORKLIST"
    folder.mkdir(parents=True)
    (folder / "lockfile").touch()
    for order, patient, patient_id, study, schedule, description in ORDERS:
        dump = f"""\
(0008,0050) SH [{order}]
(0010,0010) PN [{patient}]
(0010,0020) LO [{patient_id}]
(0010,0030) DA
(0010,0040) CS
(0020,000d) UI [2.25.{study}]
(0032,1060) LO [{description}]
(0040,0100) SQ
(fffe,e000) -
(0008,0060) CS [OT]
(0040,0001) AE [SCANSTATION]
(0040,0002) DA [20261204]
(0040,0003) TM [{schedule}]
(0040,0006) PN
(0040,0007) LO [{description}]
(0040,0009) SH [{order}]
(fffe,e00d) -
(fffe,e0dd) -
(0040,1001) SH [{order}]
(0040,1003) SH [ROUTINE]
"""
        source = args.directory / f"{order}.dump"
        source.write_text(dump, encoding="ascii")
        subprocess.run(
            ["dump2dcm", "--write-xfer-little", str(source), str(folder / f"{order}.wl")],
            check=True,
        )
        source.unlink()


if __name__ == "__main__":
    main()
