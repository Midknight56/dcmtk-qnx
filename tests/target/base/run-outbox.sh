#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
source "$root/tests/target/base/common.sh"
prepare_row t5
use_qnx_kit
watch_guest

# The outbox check owns its guest across power cuts. Give it this row's
# guest name and build folder before starting it.
python3 -B - "$root/product/outbox/tests/t5.py" "$machine" "$logs" <<'PY' | tee "$logs/checks.txt"
import importlib.util
from pathlib import Path
import signal
import subprocess
import sys

spec = importlib.util.spec_from_file_location("outbox_check", sys.argv[1])
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)
check.MACHINE = sys.argv[2]
check.BUILD = Path(sys.argv[3])
check.DCMTK_ROOT = check.BUILD
sys.argv = [sys.argv[1]]
sys.stdout.reconfigure(line_buffering=True)
signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
try:
    check.main()
except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
    sys.exit(f"T5 FAIL: {error}")
PY
