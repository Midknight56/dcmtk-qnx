"""Create the film orders without changing the station check orders."""

from pathlib import Path
import subprocess
import sys


def write_worklist(directory):
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, str(root / "data/write-worklist.py"), str(directory)], check=True)
    names = {"PHANTOM001": "PHANTOM^RESOLUTION", "PHANTOM002": "PHANTOM^CALIBRATION"}
    for order, name in names.items():
        subprocess.run(
            ["dcmodify", "--no-backup", "--modify", f"(0010,0010)={name}",
             str(directory / "WORKLIST" / f"{order}.wl")],
            check=True,
        )


if __name__ == "__main__":
    write_worklist(Path(sys.argv[1]))
