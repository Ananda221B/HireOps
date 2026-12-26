"""Silent double-click desktop launcher for HireOps (no console window, single-instance safe)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
HEALTH_URL = "http://127.0.0.1:8000/api/health"
APP_URL = "http://127.0.0.1:8000"
DATA_DIR = ROOT_DIR / "data"
PID_FILE = DATA_DIR / "server.pid"
LOG_FILE = DATA_DIR / "server.log"


def _is_server_alive(timeout: float = 0.8) -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _start_backend() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    pythonw = ROOT_DIR / ".venv" / "Scripts" / "pythonw.exe"
    python_exe = pythonw if pythonw.is_file() else (ROOT_DIR / ".venv" / "Scripts" / "python.exe")

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    log_fh = LOG_FILE.open("a", encoding="utf-8")
    proc = subprocess.Popen(
        [
            str(python_exe),
            "-m",
            "uvicorn",
            "src.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(ROOT_DIR),
        stdout=log_fh,
        stderr=log_fh,
        creationflags=creation_flags,
        close_fds=True,
    )
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")


def _find_app_browser() -> Path | None:
    """Prefer Chrome or Edge in standalone --app window mode for a clean native desktop feel."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def _open_app_window() -> None:
    browser = _find_app_browser()
    if browser is not None:
        subprocess.Popen(
            [
                str(browser),
                f"--app={APP_URL}",
                "--window-size=1420,900",
            ],
            close_fds=True,
        )
    else:
        webbrowser.open(APP_URL)


def main() -> None:
    if not _is_server_alive():
        _start_backend()
        for _ in range(40):  # Wait up to ~12 seconds for Uvicorn startup
            if _is_server_alive(timeout=0.5):
                break
            time.sleep(0.3)

    _open_app_window()


if __name__ == "__main__":
    main()
