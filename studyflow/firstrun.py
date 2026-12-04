"""Opcje wybrane w instalatorze (StudyFlow-Setup.exe) — stosowane raz, przy pierwszym otwarciu projektu.

Instalator zapisuje w folderze programu `installer.json`, np.:
    {"version": "0.7.0", "desktop": true, "autostart": true, "whisper": "cuda"}
- `autostart` → skrót w Autostarcie dla pierwszego otwartego projektu (okno startuje schowane w zasobniku),
- `whisper`   → instalacja silnika rozpoznawania mowy (cuda | cpu), a po niej pobranie modelu.
Co już zastosowano, pamięta `%LOCALAPPDATA%\\StudyFlow\\instalator.json` — każda opcja działa tylko raz,
więc wyłączenie autostartu albo przerwanie instalacji silnika w Ustawieniach nie wraca po restarcie.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import config, winapp

log = logging.getLogger("studyflow.firstrun")

CPU_MODEL = "medium"  # bez karty NVIDIA: dobry kompromis jakości i czasu (README: medium / small)


def applied_file() -> Path:
    return config.LOCAL_DIR / "instalator.json"


def _applied() -> dict:
    try:
        return json.loads(applied_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _mark(key: str) -> None:
    d = _applied()
    d[key] = True
    applied_file().parent.mkdir(parents=True, exist_ok=True)
    applied_file().write_text(json.dumps(d), encoding="utf-8")


def pending(key: str) -> object:
    """Wartość opcji z instalatora, jeśli jeszcze jej nie zastosowano (inaczej None)."""
    info = winapp.setup_info() or {}
    if not info.get(key) or _applied().get(key):
        return None
    return info[key]


def apply_autostart(pid: str) -> bool:
    if not pending("autostart"):
        return False
    _mark("autostart")
    try:
        winapp.set_autostart(pid)
    except OSError:
        log.exception("Autostart z instalatora")
        return False
    log.info("Autostart z instalatora: projekt %s", pid)
    return True


def apply_whisper(store) -> str | None:
    """Silnik mowy wybrany w instalatorze. Zwraca id zadania instalacji (albo None, gdy nic nie trzeba)."""
    from . import engine, jobs  # noqa: PLC0415 — ciężkie importy tylko w oknie projektu

    variant = pending("whisper")
    if not variant:
        return None
    _mark("whisper")
    if variant not in ("cuda", "cpu"):
        variant = "cuda" if engine.has_nvidia() else "cpu"
    if variant == "cpu":
        store.update(lambda d: d["settings"]["engine"].__setitem__("model", CPU_MODEL))
    model = store.settings["engine"]["model"]

    if engine.read_status().get("installed"):
        if model not in engine.downloaded_models():
            return jobs.download_model(model, False).id
        return None
    if any(j["kind"] == "engine" and j["status"] in ("queued", "running") for j in jobs.list_jobs()):
        return None

    def then_model(job):
        if job.kind == "engine" and job.meta.get("firstrun") and job.status == "done" \
                and model not in engine.downloaded_models():
            jobs.download_model(model, False)

    jobs.on_finish(then_model)
    job = jobs.install_engine(variant)
    job.meta["firstrun"] = True
    log.info("Silnik mowy z instalatora: %s, model %s", variant, model)
    return job.id
