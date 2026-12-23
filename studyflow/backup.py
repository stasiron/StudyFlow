"""Kopie zapasowe projektu (ZIP) — poza folderem aplikacji i poza folderem projektu.

Kiedy powstają:
- przy pierwszym uruchomieniu nowej wersji StudyFlow (zanim aplikacja cokolwiek zmieni w danych),
- raz na dobę, dopóki aplikacja działa,
- ręcznie (Ustawienia → Kopie zapasowe) i zawsze przed przywróceniem starszej kopii.

Co jest w kopii: plan, przedmioty, transkrypcje, lekcje, notatki, ustawienia projektu
oraz materiały (+ ustawienia aplikacji bez tokenu). Nagrania zajęć tylko, gdy włączono to w ustawieniach —
są duże, a ich oryginały zwykle zostają w telefonie/dyktafonie. „Eksportuj wszystko” (Pobrane) ma je zawsze.
Pliki, których nie dało się odczytać, są wypisane w META i w wyniku (`skipped`) — kopia nie udaje pełnej.

Import (import_zip) rozpakowuje taki ZIP jako nowy projekt w pustym folderze — np. na nowym komputerze.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
import zipfile
import zlib
from datetime import datetime, timedelta
from pathlib import Path

from . import __version__, study_time
from .config import CONFIG_FILE, active_project, backup_root, default_downloads_dir
from .media import AUDIO_EXTS
from .store import DROP_DIR, INBOX_DIR, SUBJECTS_DIR, Store

log = logging.getLogger("studyflow.backup")

KEEP = 30                       # tyle najnowszych kopii zostaje
VERSION_FILE = ".studyflow/app_version"
META = "_kopia_studyflow.json"
APP_CONFIG = "_ustawienia_aplikacji/config.json"
SKIP_DIRS = {".studyflow/tmp", ".studyflow/logs", ".studyflow/kosz", ".studyflow/strona"}  # strona: odtwarzalna kopia do hostowania
_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})_(\d{6})_([\w.-]+)\.zip$")
_lock = threading.Lock()


def project_id() -> str:
    p = active_project()
    return p["id"] if p else "domyslny"


def folder(pid: str | None = None) -> Path:
    return backup_root() / (pid or project_id())


def _is_recording(rel: str) -> bool:
    """Nagranie zajęć (nagrania/, inbox, folder do wrzucania). Audio i wideo w materiałach to nie nagrania."""
    parts = rel.split("/")
    if Path(rel).suffix.lower() not in AUDIO_EXTS:
        return False
    return parts[0] in (INBOX_DIR, DROP_DIR) or (len(parts) >= 5 and parts[0] == SUBJECTS_DIR and parts[3] == "nagrania")


def _skip(rel: str, include_audio: bool) -> bool:
    if any(rel == d or rel.startswith(d + "/") for d in SKIP_DIRS):
        return True
    if rel.endswith(".tmp") or rel.startswith(".studyflow/czaty/") and rel.endswith(".mcp.json"):
        return True  # .mcp.json: jednorazowe tokeny mostka rozmów
    return not include_audio and _is_recording(rel)


def _add_file(z: zipfile.ZipFile, path: Path, rel: str, stored: bool) -> float | None:
    """Dodaje plik do ZIP-a i zwraca jego datę modyfikacji; None, gdy pliku nie da się odczytać (np. zablokowany).
    Błąd zapisu samego ZIP-a (np. pełny dysk) leci dalej — wtedy cała kopia jest nieudana."""
    try:
        zi = zipfile.ZipInfo.from_file(path, rel, strict_timestamps=False)  # daty spoza 1980–2107 ZIP przycina
        mtime = path.stat().st_mtime
        src = open(path, "rb")  # noqa: SIM115
    except OSError as e:
        log.warning("Pominięto w kopii %s: %s", rel, e)
        return None
    zi.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
    broken = None
    with src, z.open(zi, "w") as dst:
        while True:
            try:
                chunk = src.read(1 << 20)
            except OSError as e:
                broken = e
                break
            if not chunk:
                break
            dst.write(chunk)
    if broken:  # urwany w połowie: nie zostawiamy w kopii uciętego pliku
        log.warning("Pominięto w kopii %s: %s", rel, broken)
        z.filelist.remove(zi)
        z.NameToInfo.pop(rel, None)
        return None
    return mtime


def make_backup(store: Store, reason: str = "reczna", include_audio: bool | None = None,
                dest: Path | None = None) -> dict:
    """dest: inny folder niż kopie projektu (eksport do Pobranych) — wtedy bez usuwania najstarszych."""
    if include_audio is None:
        include_audio = bool(store.settings.get("backup_recordings"))
    reason = re.sub(r"[^\w.-]+", "-", reason).strip("-") or "kopia"
    own, dest = dest is None, dest or folder()
    dest.mkdir(parents=True, exist_ok=True)
    proj = active_project() or {}
    with _lock:
        name = f"{datetime.now():%Y-%m-%d_%H%M%S}_{reason}.zip"
        tmp = dest / (name + ".tmp")
        mtimes: dict[str, float] = {}
        skipped: list[str] = []
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for path in sorted(store.root.rglob("*")):
                    rel = path.relative_to(store.root).as_posix()
                    if _skip(rel, include_audio):
                        continue
                    if path.is_dir():
                        try:
                            if not any(path.iterdir()):  # pusty folder (np. przygotowany w materiałach)
                                z.writestr(rel + "/", b"")
                        except OSError:
                            skipped.append(rel + "/")
                        continue
                    if not path.is_file():
                        continue
                    mtime = _add_file(z, path, rel, path.suffix.lower() in AUDIO_EXTS)
                    if mtime is not None:
                        mtimes[rel] = mtime
                    elif path.exists():  # nie: zniknął w trakcie
                        skipped.append(rel)
                if CONFIG_FILE.exists():  # ustawienia aplikacji, bez tokenu
                    try:
                        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                        cfg["hf_token"] = ""
                        z.writestr(APP_CONFIG, json.dumps(cfg, indent=2, ensure_ascii=False))
                    except (OSError, json.JSONDecodeError):
                        pass
                z.writestr(META, json.dumps({
                    "app_version": __version__, "project": project_id(), "project_name": proj.get("name", ""),
                    "folder": str(store.root), "created": datetime.now().isoformat(timespec="seconds"),
                    "reason": reason, "files": len(mtimes), "with_audio": include_audio, "skipped": skipped,
                    "mtimes": mtimes}, indent=2, ensure_ascii=False))
            tmp.replace(dest / name)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        if own:
            _prune(dest)
    log.info("Kopia zapasowa: %s (%d plików, pominięte: %d)", name, len(mtimes), len(skipped))
    return {**info(dest / name), "files": len(mtimes), "skipped": skipped}


def export_full(store: Store, target_dir: Path | None = None) -> dict:
    """„Eksportuj wszystko”: jeden ZIP z całym projektem razem z nagraniami, w Pobranych."""
    target_dir = target_dir or default_downloads_dir()
    out = make_backup(store, f"StudyFlow-{project_id()}", include_audio=True, dest=target_dir)
    return {**out, "path": str(target_dir / out["name"])}


def read_meta(path: Path) -> dict:
    try:
        with zipfile.ZipFile(path) as z:
            meta = json.loads(z.read(META))
        return meta if isinstance(meta, dict) else {}
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return {}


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


def _extract(z: zipfile.ZipFile, root: Path) -> tuple[int, list[str]]:
    """Rozpakowuje pliki projektu z ich datami (wg nich materiały i lekcje trafiają pod dni zajęć).
    Każdy plik najpierw obok, potem podmiana — błąd w połowie nie niszczy dotychczasowego. → (ile, nieudane)."""
    root = root.resolve()
    try:
        meta = json.loads(z.read(META))
        mtimes = meta.get("mtimes") or {}
    except (KeyError, ValueError, AttributeError):  # starsza kopia: daty z samego ZIP-a
        mtimes = {}
    restored, failed = 0, []
    for m in z.infolist():
        if m.filename in (META, APP_CONFIG):
            continue
        target = (root / m.filename).resolve()
        if root not in target.parents:  # ochrona przed ścieżkami spoza projektu
            continue
        tmp = target.with_name(target.name + ".tmp")
        try:
            if m.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as fsrc, open(tmp, "wb") as fdst:
                shutil.copyfileobj(fsrc, fdst, 1 << 20)
            try:
                mtime = mtimes.get(m.filename) or datetime(*m.date_time).timestamp()
                os.utime(tmp, (mtime, mtime))
            except (ValueError, OverflowError, TypeError, OSError):
                pass
            tmp.replace(target)
            restored += 1
        except (OSError, zipfile.BadZipFile, zlib.error, EOFError) as e:
            log.warning("Nie przywrócono %s: %s", m.filename, e)
            failed.append(m.filename)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
    return restored, failed


def restore(store: Store, name: str) -> dict:
    """Przywraca pliki z kopii (nadpisuje te same pliki; nowsze pliki spoza kopii zostają).
    Przed przywróceniem zawsze robi kopię obecnego stanu. Dane trzymane w pamięci (plan, czas nauki, rozmowy)
    są potem wczytywane od nowa — inaczej następny zapis cofnąłby przywrócenie."""
    from . import chat  # noqa: PLC0415 — chat importuje pół aplikacji
    src = folder() / Path(name).name
    if not src.exists() or not _NAME.match(src.name):
        raise FileNotFoundError("Nie ma takiej kopii")
    chat.forget_all()
    safety = make_backup(store, "przed-przywroceniem")
    with zipfile.ZipFile(src) as z, store.reloading(), study_time.reloading():
        restored, failed = _extract(z, store.root)
    chat.forget_all()  # rozmowy otwarte w trakcie
    return {"restored": restored, "failed": failed, "safety_backup": safety["name"]}


# ---------------------------------------------------------------- import z pliku
def inspect_zip(path: Path) -> dict:
    """Co jest w pliku kopii/eksportu (do pokazania przed importem). ValueError, gdy to nie kopia StudyFlow."""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "studyflow.json" not in names:
                raise ValueError("To nie jest kopia StudyFlow (brak studyflow.json). "
                                 "ZIP z „Eksportuj układ stron” ma tylko strony — nie da się go zaimportować.")
            data = json.loads(z.read("studyflow.json"))
            if not isinstance(data, dict):
                raise ValueError("Plik kopii jest uszkodzony (studyflow.json).")
            size = sum(m.file_size for m in z.infolist())
            meta = json.loads(z.read(META)) if META in names else {}
            name = meta.get("project_name") or ""
            if not name and APP_CONFIG in names:  # starsze kopie
                projects = json.loads(z.read(APP_CONFIG)).get("projects") or []
                name = next((p.get("name", "") for p in projects if p.get("id") == meta.get("project")), "")
    except (OSError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, json.JSONDecodeError,
            UnicodeDecodeError, AttributeError) as e:
        raise ValueError(f"Nie da się odczytać tego pliku: {e}") from None
    recs = [r.get("file") for r in data.get("recordings") or []]
    return {"path": str(path), "name": name or "Zaimportowany projekt", "created": meta.get("created", ""),
            "size": size, "subjects": len(data.get("subjects") or []), "recordings": len(recs),
            "recordings_missing": sum(1 for r in recs if r not in names), "skipped": meta.get("skipped") or []}


def import_zip(path: Path, dest: Path) -> dict:
    """Kopia albo eksport → nowy folder projektu. Tylko do pustego (albo nieistniejącego) folderu, więc nigdy
    nie nadpisuje danych; po nieudanym imporcie nic w nim nie zostaje."""
    meta = inspect_zip(path)
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise ValueError("Wybierz pusty albo nowy folder — import niczego nie nadpisuje.")
    existed = dest.exists()
    dest.mkdir(parents=True, exist_ok=True)
    try:
        if shutil.disk_usage(dest).free < meta["size"] + (100 << 20):
            raise ValueError("Za mało miejsca na dysku na ten import.")
        with zipfile.ZipFile(path) as z:
            restored, failed = _extract(z, dest)
        f = dest / "studyflow.json"
        if "studyflow.json" in failed or not f.exists():
            raise ValueError("Import się nie udał: nie zapisano danych projektu.")
        data = json.loads(f.read_text(encoding="utf-8"))
        recv = (data.get("settings") or {}).get("receive_folder")
        if recv and not Path(recv).expanduser().exists():  # folder z poprzedniego komputera → Pobrane
            data["settings"]["receive_folder"] = ""
            f.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)  # był pusty: wszystko w nim jest z tego importu
        if existed:
            dest.mkdir(parents=True, exist_ok=True)
        raise
    return {"restored": restored, "failed": failed}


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
