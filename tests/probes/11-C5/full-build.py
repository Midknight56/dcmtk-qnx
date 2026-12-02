import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def run_step(command, *, cwd, env, log_path, deadline):
    started = time.monotonic()
    with log_path.open("w") as log:
        process = subprocess.Popen(
            command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            status = process.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            status = 124
    return status, time.monotonic() - started


def main():
    work_dir = Path.home() / "check-11"
    build_dir = work_dir / "full"
    env = dict(os.environ, CC="gcc", CXX="g++")
    deadline = time.monotonic() + 3600
    commands = (
        (
            "configure", work_dir,
            ["cmake", "-G", "Unix Makefiles", "-S", "dcmtk", "-B", "full",
             "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=OFF"],
        ),
        ("build", build_dir, ["make", "-j8"]),
    )
    for name, cwd, command in commands:
        status, elapsed = run_step(
            command, cwd=cwd, env=env, log_path=work_dir / f"full-{name}.log",
            deadline=deadline,
        )
        print(f"{name}_seconds={elapsed:.3f}", flush=True)
        print(f"{name}_exit={status}", flush=True)
        if status:
            return status
    return 0


if __name__ == "__main__":
    sys.exit(main())
