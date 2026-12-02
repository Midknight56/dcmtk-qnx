"""Prove the film check rejects one blocked word on one video frame."""

from pathlib import Path
import shutil
import subprocess
import sys

from check import FPS, OUTPUT


def plant(work):
    bundle = work / "bundle"
    shutil.copytree(OUTPUT, bundle)
    clip = bundle / "01-order.mp4"
    replacement = work / "replacement.mp4"
    overlay = (
        "drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
        "text=WORKER:fontsize=60:fontcolor=white:box=1:boxcolor=black:"
        f"x=180:y=810:enable='eq(n,{2 * FPS})'"
    )
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-threads", "2", "-i", str(clip),
         "-vf", overlay, "-an", "-c:v", "libx264", "-threads", "3", "-crf", "16", str(replacement)],
        check=True, timeout=120,
    )
    replacement.replace(clip)
    result = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).with_name("check.py")), "--output", str(bundle)],
        capture_output=True, text=True, timeout=180,
    )
    print(result.stdout, end="")
    print(result.stderr, end="")
    expected = "FAIL film: blocked word 'WORKER' in 01-order.mp4 at 2 s"
    if result.returncode != 1 or expected not in result.stderr:
        sys.exit("FAIL planted word did not cause the expected rejection")
    print("PASS the checker rejected the copy. The delivered clip was untouched.")


if __name__ == "__main__":
    plant(Path(sys.argv[1]))
