#!/usr/bin/env bash
set -euo pipefail
# Use this repository's own guest manager first.
PATH="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
guide=codelab/markdown/send-dicom-from-qnx/send-dicom-from-qnx.md
if [[ ! -f "$guide" ]]; then
    printf 'FAIL: Codelab guide is missing.\n' >&2
    exit 1
fi

lab="$HOME/build/dcmtk-qnx/11-m"
mkdir -p -- "$lab"
export CODELAB_WORK_PARENT="$lab"
export CODELAB_GUEST=dcmtk-11-m-1
exec 9>"$lab/check.lock"
flock -n 9 || { printf 'FAIL: A codelab check is already running.\n' >&2; exit 1; }
if systemctl is-active --quiet "qvm-$CODELAB_GUEST.service"; then
    printf 'FAIL: The codelab guest is already in use.\n' >&2
    exit 1
fi

export CODELAB_GUEST_LOG="$lab/guest-start.log"
rm -f -- "$CODELAB_GUEST_LOG"
cleanup_guest() {
    local result=$?
    if [[ -f "$CODELAB_GUEST_LOG" ]]; then
        qvm down "$CODELAB_GUEST" >/dev/null 2>&1 || result=1
        if systemctl is-active --quiet "qvm-$CODELAB_GUEST.service"; then
            printf 'FAIL: The test guest is still running.\n' >&2
            result=1
        else
            printf 'Test guest stopped.\n'
        fi
    fi
    exit "$result"
}
trap cleanup_guest EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

start_test_guest() {
    if ! qvm up "$CODELAB_GUEST" > "$CODELAB_GUEST_LOG" 2>&1; then
        printf 'FAIL: Test guest could not start. See %s.\n' "$CODELAB_GUEST_LOG" >&2
        return 1
    fi
    qvm ssh "$CODELAB_GUEST" true
    QSTI_PORT=$(qvm info "$CODELAB_GUEST" | sed -n 's/^ssh_port=\([0-9]*\) .*/\1/p')
    test -n "$QSTI_PORT"
    # The test image uses its documented default credentials.
    SSHPASS=qnxuser
}
export -f start_test_guest

python3 - "$guide" <<'PY'
from pathlib import Path
import re
import subprocess
import sys
import tempfile

guide = Path(sys.argv[1]).read_text(encoding="utf-8")
blocks = re.findall(r"^(?:(<!-- fresh guest -->)\n\n)?```(bash|text)\n(.*?)^```$", guide, re.M | re.S)
kinds = [kind for _, kind, _ in blocks]
if len(blocks) < 12 or kinds != ["bash", "text"] * (len(blocks) // 2):
    sys.exit("FAIL: Each command block must have a matching output block.")
if sum(bool(marker) for marker, _, _ in blocks) != 1 or any(
    marker and kind != "bash" for marker, kind, _ in blocks
):
    sys.exit("FAIL: Mark the first guest command block.")

with tempfile.TemporaryDirectory(prefix="codelab-check.") as directory:
    folder = Path(directory)
    runner = folder / "steps.sh"
    commands = ["#!/usr/bin/env bash", "set -eo pipefail"]
    for index, ((marker, _, command), (_, _, expected)) in enumerate(zip(blocks[::2], blocks[1::2]), 1):
        output = folder / f"step{index}.log"
        lines = expected.splitlines()
        if not lines or any(not line for line in lines):
            sys.exit(f"FAIL: Step {index} has an empty expected output line.")
        expectation = folder / f"step{index}.expected"
        expectation.write_text(expected, encoding="utf-8")
        commands.append(f"printf 'Step {index}\\n'")
        if marker:
            commands.append("start_test_guest")
        commands.extend([
            f"trap 'cat \"{output}\" >&2; printf \"FAIL: Step {index} command exited with an error.\\n\" >&2' ERR",
            "{",
            command,
            f"}} > '{output}' 2>&1",
            "trap - ERR",
            f"cat '{output}'",
            "while IFS= read -r line; do",
            f"    grep -Fxq -- \"$line\" '{output}' || {{",
            f"        printf 'FAIL: Step {index} is missing: %s\\n' \"$line\" >&2",
            "        exit 1",
            "    }",
            f"done < '{expectation}'",
        ])
    runner.write_text("\n".join(commands) + "\n", encoding="utf-8")
    result = subprocess.run(["bash", str(runner)], stdin=subprocess.DEVNULL)
    if result.returncode:
        sys.exit(result.returncode)
print("PASS: All codelab output lines matched.")
PY
