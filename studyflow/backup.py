"""Kopie zapasowe projektu (ZIP) — poza folderem aplikacji i poza folderem projektu.

Kiedy powstają:
- przy pierwszym uruchomieniu nowej wersji StudyFlow (zanim aplikacja cokolwiek zmieni w danych),
- raz na dobę, dopóki aplikacja działa,
- ręcznie (Ustawienia → Kopie zapasowe) i zawsze przed przywróceniem starszej kopii.

Co jest w kopii: plan, przedmioty, transkrypcje, lekcje, notatki, ustawienia projektu
(+ ustawienia aplikacji bez tokenu). Nagrania audio tylko, gdy włączono to w ustawieniach —
są duże, a ich oryginały zwykle zostają w telefonie/dyktafonie.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from . import __version__
from .config import CONFIG_FILE, active_project, backup_root
from .media import AUDIO_EXTS
from .store import Store, reset_store

log = logging.getLogger("studyflow.backup")

KEEP = 30                       # tyle najnowszych kopii zostaje
VERSION_FILE = ".studyflow/app_version"
META = "_kopia_studyflow.json"
SKIP_DIRS = {".studyflow/tmp", ".studyflow/logs", ".studyflow/kosz", ".studyflow/strona"}  # strona: odtwarzalna kopia do hostowania
_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})_(\d{6})_([\w.-]+)\.zip$")
_lock = threading.Lock()


def project_id() -> str:
    p = active_project()
    return p["id"] if p else "domyslny"


def folder(pid: str | None = None) -> Path:
    return backup_root() / (pid or project_id())


def _skip(rel: str, include_audio: bool) -> bool:
    if any(rel == d or rel.startswith(d + "/") for d in SKIP_DIRS):
        return True
    if rel.endswith(".tmp"):
        return True
    if not include_audio and Path(rel).suffix.lower() in AUDIO_EXTS:
        return True
    return False


def make_backup(store: Store, reason: str = "reczna", include_audio: bool | None = None) -> dict:
    if include_audio is None:
        include_audio = bool(store.settings.get("backup_recordings"))
    reason = re.sub(r"[^\w.-]+", "-", reason).strip("-") or "kopia"
    dest = folder()
    dest.mkdir(parents=True, exist_ok=True)
    with _lock:
        name = f"{datetime.now():%Y-%m-%d_%H%M%S}_{reason}.zip"
        tmp = dest / (name + ".tmp")
        files = 0
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for path in sorted(store.root.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(store.root).as_posix()
                if _skip(rel, include_audio):
                    continue
                audio = path.suffix.lower() in AUDIO_EXTS
                try:
                    z.write(path, rel, compress_type=zipfile.ZIP_STORED if audio else zipfile.ZIP_DEFLATED)
                    files += 1
                except OSError as e:  # plik zablokowany / zniknął w trakcie
                    log.warning("Pominięto w kopii %s: %s", rel, e)
            if CONFIG_FILE.exists():  # ustawienia aplikacji, bez tokenu
                try:
                    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                    cfg["hf_token"] = ""
                    z.writestr("_ustawienia_aplikacji/config.json", json.dumps(cfg, indent=2, ensure_ascii=False))
                except (OSError, json.JSONDecodeError):
                    pass
            z.writestr(META, json.dumps({"app_version": __version__, "project": project_id(), "folder": str(store.root),
                                         "created": datetime.now().isoformat(timespec="seconds"), "reason": reason,
                                         "files": files, "with_audio": include_audio}, indent=2, ensure_ascii=False))
        tmp.replace(dest / name)
        _prune(dest)
    log.info("Kopia zapasowa: %s (%d plików)", name, files)
    return info(dest / name)


def info(path: Path) -> dict:
    m = _NAME.match(path.name)
    created = datetime.strptime(m.group(1) + m.group(2), "%Y-%m-%d%H%M%S") if m else datetime.fromtimestamp(path.stat().st_mtime)
    return {"name": path.name, "size": path.stat().st_size, "created": created.isoformat(timespec="seconds"),
            "reason": m.group(3) if m else ""}


def list_backups(pid: str | None = None) -> list[dict]:
    d = folder(pid)
    if not d.exists():
        return []
    return sorted((info(p) for p in d.glob("*.zip")), key=lambda x: x["created"], reverse=True)


def _prune(dest: Path) -> None:
    zips = sorted(dest.glob("*.zip"), key=lambda p: p.name, reverse=True)
    for old in zips[KEEP:]:
        try:
            old.unlink()
        except OSError:
            pass


def restore(store: Store, name: str) -> dict:
    """Przywraca pliki z kopii (nadpisuje te same pliki; nowsze pliki spoza kopii zostają).
    Przed przywróceniem zawsze robi kopię obecnego stanu."""
    src = folder() / Path(name).name
    if not src.exists() or not _NAME.match(src.name):
        raise FileNotFoundError("Nie ma takiej kopii")
    safety = make_backup(store, "przed-przywroceniem")
    root = store.root.resolve()
    restored = 0
    with zipfile.ZipFile(src) as z:
        for m in z.infolist():
            if m.is_dir() or m.filename == META or m.filename.startswith("_ustawienia_aplikacji/"):
                continue
            target = (root / m.filename).resolve()
            if root not in target.parents:  # ochrona przed ścieżkami spoza projektu
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as fsrc, open(target, "wb") as fdst:
                fdst.write(fsrc.read())
            restored += 1
    reset_store()
    return {"restored": restored, "safety_backup": safety["name"]}


def on_startup(store: Store) -> dict | None:
    """Wywoływane przy starcie, ZANIM aplikacja odświeży pliki w projekcie."""
    vfile = store.root / VERSION_FILE
    old = vfile.read_text(encoding="utf-8").strip() if vfile.exists() else None
    made = None
    has_data = (store.root / "studyflow.json").exists()
    try:
        if has_data and old != __version__:
            made = make_backup(store, f"przed-wersja-{__version__}" if old else "pierwsza-kopia")
        elif has_data and _age(store) > timedelta(hours=20):
            made = make_backup(store, "codzienna")
    except Exception:  # noqa: BLE001 — kopia nie może zablokować startu
        log.exception("Nie udało się zrobić kopii zapasowej przy starcie")
    vfile.parent.mkdir(parents=True, exist_ok=True)
    vfile.write_text(__version__, encoding="utf-8")
    return made


def _age(store: Store) -> timedelta:
    items = list_backups()
    if not items:
        return timedelta(days=999)
    return datetime.now() - datetime.fromisoformat(items[0]["created"])


class DailyBackup:
    """Raz na dobę kopia, dopóki aplikacja jest otwarta."""

    def __init__(self, get_store):
        self._get_store = get_store
        self._thread: threading.Thread | None = None

    def start(self):
        if not self._thread:
            self._thread = threading.Thread(target=self._run, name="backup", daemon=True)
            self._thread.start()

    def _run(self):
        while True:
            time.sleep(3600)
            try:
                store = self._get_store()
                if _age(store) > timedelta(hours=24):
                    make_backup(store, "codzienna")
            except Exception:  # noqa: BLE001
                log.exception("Kopia codzienna nie powiodła się")
