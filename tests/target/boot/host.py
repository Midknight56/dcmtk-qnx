"""Check the boot script with local stand ins for the guest commands."""

import os
from pathlib import Path
import signal
import stat
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "product/outbox/boot/outbox-start.sh"


def executable(path, script):
    path.write_text("#!/bin/sh\nset -eu\n" + script, encoding="utf-8")
    path.chmod(0o755)


def run():
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        commands = work / "bin"
        commands.mkdir()
        home = work / "outbox"
        home.mkdir()
        trace = work / "steps"
        pid_file = work / "pid"
        env = dict(os.environ, PATH=f"{commands}:{os.environ['PATH']}", TRACE=str(trace),
                   PID_FILE=str(pid_file), BOOT_UID="0", WAIT_STATUS="0")
        executable(commands / "id", 'printf "%s\\n" "$BOOT_UID"\n')
        executable(commands / "chown", 'printf "owner %s %s\\n" "$1" "$2" >> "$TRACE"\n')
        executable(commands / "waitfor", '''
test "$1" = /dev/dicom/outbox && test "$2" = 15
while [ ! -s "$PID_FILE" ]; do sleep 0.05; done
printf 'wait\n' >> "$TRACE"
exit "$WAIT_STATUS"
''')
        executable(home / "storescu", "exit 0\n")
        (home / "dicom.dic").touch()
        executable(home / "dicom-outboxd", '''
test "$DCMDICTPATH" = "${0%/*}/dicom.dic"
for arg; do printf '%s ' "$arg"; done >> "$TRACE"
printf '\n' >> "$TRACE"
printf '%s\n' "$$" > "$PID_FILE"
exec sleep 120
''')
        command = ["sh", str(SCRIPT), str(home), "--plain", "127.0.0.1", "4242", "ARCHIVE"]

        def start(**settings):
            return subprocess.run(command, env=dict(env, **settings), text=True,
                                  capture_output=True, timeout=10)

        denied = start(BOOT_UID="1000")
        assert denied.returncode != 0 and "root" in denied.stderr, denied.stderr.strip()
        assert not (home / "queue").exists()
        try:
            ready = start()
            assert ready.returncode == 0, ready.stderr.strip()
            assert stat.S_IMODE((home / "queue").stat().st_mode) == 0o700
            assert trace.read_text().splitlines() == [
                f"owner qnxuser {home}/queue",
                f"--queue {home}/queue --storescu {home}/storescu --plain 127.0.0.1 4242 ARCHIVE ",
                "wait",
            ]
        finally:
            if pid_file.exists():
                os.kill(int(pid_file.read_text()), signal.SIGTERM)
                pid_file.unlink()

        unavailable = start(WAIT_STATUS="1")
        assert unavailable.returncode != 0 and "/dev/dicom/outbox" in unavailable.stderr
        try:
            os.kill(int(pid_file.read_text()), 0)
        except ProcessLookupError:
            pass
        else:
            raise AssertionError("Boot script left its process running after the readiness check")

        (home / "queue").rmdir()
        target = work / "other"
        target.mkdir(mode=0o755)
        (home / "queue").symlink_to(target)
        refused = start()
        assert refused.returncode != 0 and "queue" in refused.stderr
        assert stat.S_IMODE(target.stat().st_mode) == 0o755
        print("PASS private queue, daemon arguments, device wait and failed start cleanup")


if __name__ == "__main__":
    run()
