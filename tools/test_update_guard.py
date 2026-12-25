"""Offline: a local source build never auto-replaces itself with the official installer.

Never touches the real update folder: updater paths are pointed at a temp dir; network is mocked.
usage: python tools\\test_update_guard.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

import updater  # noqa: E402

base = Path(tempfile.mkdtemp(prefix="openhop-update-guard-"))
upd = base / "update"
upd.mkdir(parents=True)
updater.UPDATE_DIR = upd
updater.STAGED_EXE = upd / "openhop-new.exe"
updater.STAGED_META = upd / "staged.json"
updater.JUST_UPDATED = upd / "just_updated.json"
updater.LAST_CHECK = upd / "last_check.json"
updater.ORIGINAL_CHECK = upd / "last_update_check.json"
updater.LOG_FILE = base / "update.log"

passed = failed = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS {name}")
    else:
        failed += 1
        print(f"FAIL {name} {detail}")


class Reply:
    def __init__(self, payload: dict):
        self.body = json.dumps(payload).encode("utf-8")

    def read(self, n=-1):
        return self.body[:n] if n and n > 0 else self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


INFO = {"version": "9.9.9", "url": "https://openhop.cfd/download/openhop.exe",
        "sha256": "a" * 64, "size": 1000, "sig": "00" * 64}
downloaded = []


def fake_get(url, timeout):
    downloaded.append(url)
    return Reply(INFO)


check("local build mode is on by default", updater.CUSTOM_BUILD is True)
check("blocked unless opt-in env is set", updater._official_updates_blocked() is True)

# 1. check(): signed newer version is ignored and nothing is downloaded/staged
updater._state.update({"checked": 0, "latest": "", "available": False, "ready": False, "error": "", "busy": False})
updater._own_sha = ""
with patch.object(updater, "_get", fake_get), patch.object(updater, "signature_ok", lambda info: True):
    s = updater.check(download=True)
check("signed official update is reported as not available", s.get("available") is False and s.get("ready") is False, str(s))
check("no download attempted for local build", downloaded == ["https://openhop.cfd/latest.json"] and not updater.STAGED_EXE.exists(), str(downloaded))
log = updater.LOG_FILE.read_text(encoding="utf-8") if updater.LOG_FILE.exists() else ""
check("ignored update is logged", "official update 9.9.9 ignored" in log, log)

# 2. install_on_start(): never installs even if an official exe was already staged
updater.STAGED_EXE.write_bytes(b"official-exe")
updater.STAGED_META.write_text(json.dumps({"version": "9.9.9", "sha256": "a" * 64, "size": 13}), encoding="utf-8")
check("staged official file is hidden from state()", updater.state().get("ready") is False and updater.state().get("available") is False, str(updater.state()))
check("install_on_start refuses local build", updater.install_on_start(["--updated"]) is False)

# 3. install() refuses and explains why instead of replacing the exe
os.environ.pop("OPENHOP_ALLOW_OFFICIAL_UPDATE", None)
with patch.object(updater, "frozen", lambda: True):
    ok, msg = updater.install(["--updated"])
check("install() refuses local build", ok is False and "local source" in msg.lower(), f"{ok} {msg}")

# 4. opt-in env restores official behaviour (available reported; manual install still needs staged checks)
os.environ["OPENHOP_ALLOW_OFFICIAL_UPDATE"] = "1"
check("opt-in env unblocks updater", updater._official_updates_blocked() is False)
updater._state.update({"checked": 0, "latest": "", "available": False, "ready": False, "error": "", "busy": False})
with patch.object(updater, "_get", fake_get), patch.object(updater, "signature_ok", lambda info: True):
    s2 = updater.check(download=False)
check("opt-in reports the official update as available", s2.get("available") is True and s2.get("latest") == "9.9.9", str(s2))
os.environ.pop("OPENHOP_ALLOW_OFFICIAL_UPDATE", None)

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
