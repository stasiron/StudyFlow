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
    # cudzy proces bez okna (nie Notatnik: na Windows 11 notepad.exe tylko uruchamia aplikację ze Sklepu i od razu
    # się kończy — test bywał niestabilny, a okno Notatnika zostawało otwarte po każdym uruchomieniu testów)
    other = subprocess.Popen(["ping", "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        time.sleep(0.5)
        monkeypatch.setattr(main, "RUN_DIR", tmp_path)
        # plik po awarii StudyFlow: jego numer procesu ma teraz cudzy program, port już nikt nie słucha
        (tmp_path / "projekt.json").write_text(json.dumps({"port": 1, "pid": other.pid}), encoding="utf-8")
        (tmp_path / f"{main.LAUNCHER_ID}.pid").write_text(str(other.pid), encoding="utf-8")
        started = time.monotonic()
        assert main.quit_all(timeout=2) == 0
        assert time.monotonic() - started < 2  # nie czeka na cudzy proces
        assert other.poll() is None  # cudzy proces dalej działa
    finally:
        other.kill()
