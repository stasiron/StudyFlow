"""Start: `python -m studyflow` (albo StudyFlow.bat). Otwiera panel w przeglądarce."""
from __future__ import annotations

import argparse
import logging
import socket
import threading
import time
import webbrowser

import uvicorn

from .config import load_config


def _port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    ap = argparse.ArgumentParser(prog="studyflow")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    port = args.port or load_config().port
    url = f"http://127.0.0.1:{port}/"
    if _port_busy(port):
        # aplikacja już działa — tylko otwieramy panel
        print(f"StudyFlow już działa: {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    if not args.no_browser:
        threading.Thread(target=lambda: (time.sleep(1.5), webbrowser.open(url)), daemon=True).start()
    print(f"StudyFlow: {url}  (zamknij to okno, żeby wyłączyć aplikację)")
    uvicorn.run("studyflow.app:app", host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
