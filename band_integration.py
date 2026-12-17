"""Verified local CLI integration for Band AI desktop (band.ai).

Uses the official `band` CLI (`band daemon status` and `band room send`)
when installed and configured via BAND_CHAT_ID. Never simulates a connection.
"""

import os
import shutil
import subprocess
from pathlib import Path

DEFAULT_BAND_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Band" / "band.exe"


def _find_band_exe() -> str | None:
    custom = os.getenv("BAND_CLI_PATH", "").strip()
    if custom and Path(custom).is_file():
        return custom
    if DEFAULT_BAND_EXE.is_file():
        return str(DEFAULT_BAND_EXE)
    return shutil.which("band")


def get_band_status() -> dict:
    """Inspect real Band AI CLI + daemon + BAND_CHAT_ID state without faking."""
    exe = _find_band_exe()
    chat_id = os.getenv("BAND_CHAT_ID", "").strip()
    if not exe:
        return {
            "configured": False,
            "cli_found": False,
            "daemon_running": False,
            "status": "not_installed",
            "message": "Band CLI (band.exe) not found on this machine.",
        }

    daemon_running = False
    daemon_msg = ""
    try:
        proc = subprocess.run([exe, "daemon", "status"], capture_output=True, text=True, timeout=5)
        daemon_msg = (proc.stdout or proc.stderr or "").strip()
        daemon_running = proc.returncode == 0 and "running" in daemon_msg.lower()
    except Exception as e:
        daemon_msg = str(e)

    if not daemon_running:
        return {
            "configured": False,
            "cli_found": True,
            "daemon_running": False,
            "status": "daemon_stopped",
            "message": daemon_msg or "Band daemon is not running.",
        }

    if not chat_id:
        return {
            "configured": False,
            "cli_found": True,
            "daemon_running": True,
            "status": "not_configured",
            "message": "Band daemon is running; set BAND_CHAT_ID in .env to enable automated room notifications.",
        }

    return {
        "configured": True,
        "cli_found": True,
        "daemon_running": True,
        "status": "connected",
        "chat_id": chat_id,
        "message": daemon_msg,
    }


def is_band_configured() -> bool:
    """Return True only when Band CLI, daemon, and BAND_CHAT_ID are all verified."""
    return bool(get_band_status().get("configured"))


def notify_band_ai(event_type: str, payload: dict) -> dict:
    """Send an incident briefing or feedback event to a configured Band room via `band room send`."""
    status = get_band_status()
    if not status.get("configured"):
        return {
            "status": status.get("status", "not_configured"),
            "event_type": event_type,
            "message": status.get("message", "Band AI is not configured."),
        }

    exe = _find_band_exe()
    chat_id = os.getenv("BAND_CHAT_ID", "").strip()
    mention = os.getenv("BAND_MENTION", "").strip()
    summary = f"[{event_type}] {payload.get('alert', '')[:200]}"
    cmd = [exe, "room", "send", chat_id]
    if mention:
        cmd.extend(["--mention", mention])
    cmd.append(summary)

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if proc.returncode == 0:
            return {"status": "sent", "event_type": event_type, "chat_id": chat_id}
        return {
            "status": "error",
            "event_type": event_type,
            "message": (proc.stderr or proc.stdout or "band room send failed").strip(),
        }
    except Exception as e:
        return {"status": "error", "event_type": event_type, "message": str(e)}
