"""Gracefully stop the background HireOps local server."""

from __future__ import annotations

import os
import signal
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PID_FILE = ROOT_DIR / "data" / "server.pid"


def main() -> None:
    try:
        req = urllib.request.Request("http://127.0.0.1:8000/api/system/shutdown", method="POST")
        urllib.request.urlopen(req, timeout=2.0)
    except Exception:
        if PID_FILE.is_file():
            try:
                pid = int(PID_FILE.read_text(encoding="utf-8").strip())
                os.kill(pid, signal.SIGTERM)
            except Exception:
                pass
    finally:
        if PID_FILE.is_file():
            try:
                PID_FILE.unlink()
            except Exception:
                pass


if __name__ == "__main__":
    main()
