"""Zamykanie StudyFlow (instalator, aktualizacja, deinstalator) nie może zabić cudzego programu."""
import json
import os
import subprocess
import sys
import time

import pytest

from studyflow import __main__ as main


def test_own_process_recognised():
    assert main._is_studyflow(os.getpid())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows: numer procesu po awarii trafia do innego programu")
def test_stale_pid_of_other_program_is_not_killed(tmp_path, monkeypatch):
    other = subprocess.Popen(["notepad.exe"])
    try:
        time.sleep(0.5)
        monkeypatch.setattr(main, "RUN_DIR", tmp_path)
        # plik po awarii StudyFlow: jego numer procesu ma teraz Notatnik, port już nikt nie słucha
        (tmp_path / "projekt.json").write_text(json.dumps({"port": 1, "pid": other.pid}), encoding="utf-8")
        (tmp_path / f"{main.LAUNCHER_ID}.pid").write_text(str(other.pid), encoding="utf-8")
        started = time.monotonic()
        assert main.quit_all(timeout=2) == 0
        assert time.monotonic() - started < 2  # nie czeka na cudzy proces
        assert other.poll() is None  # Notatnik dalej działa
    finally:
        other.kill()
