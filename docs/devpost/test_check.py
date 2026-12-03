"""Word list test for the Devpost draft check. Run: python3 docs/devpost/test_check.py"""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("draft_check", Path(__file__).with_name("check.py"))
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

# Product words describe the station and must pass.
allowed = [
    "An optional AI model on the host suggests a body part.",
    "The agent on the host replies with a suggestion.",
    "Two models were tried.",
]
# Tool and vendor names and process words must be refused. They are split so this file holds none whole.
banned = [
    "A " + "worker wrote it.",
    "Each " + "lane ran a gate.",
    "The " + "lead checked it.",
    "Made with " + "Co" + "dex.",
    "Made with " + "Cla" + "ude.",
    "Made with " + "Chat" + "G" + "PT.",
]
failed = [t for t in allowed if check.BANNED.search(t)] + [t for t in banned if not check.BANNED.search(t)]
for text in failed:
    print(f"FAIL: {text}")
if failed:
    raise SystemExit(f"{len(failed)} of {len(allowed) + len(banned)} cases wrong")
print(f"PASS: {len(allowed)} product sentences allowed, {len(banned)} tool or process sentences refused")
