"""Aktualizacje: raz dziennie pyta GitHuba o najnowsze wydanie, a na życzenie pobiera i uruchamia nowy instalator.

- Pytanie idzie tylko do `api.github.com` (publiczne wydania repozytorium), z ogólnym User-Agentem — bez danych
  o użytkowniku. Wynik leży w %LOCALAPPDATA%\\StudyFlow\\update.json, więc kilka okien projektów nie pyta osobno.
- Instalacja: `StudyFlow-Setup.exe` z wydania, suma SHA-256 sprawdzana z `SHA256SUMS.txt` tego samego wydania,
  potem `Setup.exe /SILENT`. Instalator sam łagodnie zamyka aplikację (`--quit`) i uruchamia ją z `--updated`.
- Kopia z ZIP-a / git clone (bez installer.json) dostaje tylko informację i link do wydania.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from . import __version__, config, winapp

log = logging.getLogger("studyflow.updates")

REPO = "stasiron/StudyFlow"
ASSET = "StudyFlow-Setup.exe"
SUMS = "SHA256SUMS.txt"
INTERVAL = 24 * 3600
USER_AGENT = "StudyFlow-updater"
TIMEOUT = 20


def api_url() -> str:
    # STUDYFLOW_UPDATE_URL — tylko do testów (lokalny serwer z wydaniem „0.7.1-test”)
    return os.environ.get("STUDYFLOW_UPDATE_URL") or f"https://api.github.com/repos/{REPO}/releases/latest"


def cache_file() -> Path:
    return config.LOCAL_DIR / "update.json"


def download_dir() -> Path:
    return config.LOCAL_DIR / "aktualizacje"


# ------------------------------------------------------------------ wersje

def parse_version(v: str) -> tuple:
    """„v0.7.1” → (0, 7, 1, 1, ""); wersja z dopiskiem („0.7.1-test”, „0.8.0rc1”) jest niższa od czystej."""
    m = re.match(r"\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(.*)", v or "")
    if not m:
        return (0, 0, 0, 0, v or "")
    rest = m.group(4).lstrip("-.+")
    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0), 0 if rest else 1, rest)


def is_newer(latest: str | None, current: str = __version__) -> bool:
    return bool(latest) and parse_version(latest) > parse_version(current)


# ------------------------------------------------------------------ sieć

def _allowed(url: str) -> bool:
    """Tylko https; zwykłe http wyłącznie do lokalnego serwera testowego."""
    u = urlparse(url)
    return u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost"))


def _open(url: str, accept: str = "*/*"):
    if not _allowed(url):
        raise ValueError(f"Niedozwolony adres: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    return urllib.request.urlopen(req, timeout=TIMEOUT)  # noqa: S310 — schemat sprawdzony wyżej


def _fetch(url: str, accept: str = "*/*") -> bytes:
    with _open(url, accept) as r:
        return r.read()


# ------------------------------------------------------------------ stan

_lock = threading.Lock()
_install: dict = {}  # {"phase": download|verify|starting|error, "progress": 0..1, "error": "..."}


def _read_cache() -> dict:
    try:
        d = json.loads(cache_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_cache(d: dict) -> None:
    try:
        cache_file().parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cache_file())
    except OSError as e:
        log.info("Zapis update.json: %s", e)


def auto_enabled() -> bool:
    return getattr(config.load_config(), "check_updates", True) is not False


def set_auto(on: bool) -> None:
    cfg = config.load_config()
    cfg.check_updates = bool(on)
    config.save_config(cfg)


def status(cache: dict | None = None) -> dict:
    """Stan dla panelu — bez sieci (z pliku)."""
    c = _read_cache() if cache is None else cache
    latest = c.get("latest")
    available = is_newer(latest)
    setup = winapp.installed_by_setup()
    return {
        "current": __version__,
        "latest": latest,
        "available": available,
        "notes": c.get("notes", "") if available or latest == __version__ else "",  # po aktualizacji: „co nowego”
        "url": c.get("url") or f"https://github.com/{REPO}/releases",
        "published": c.get("published", ""),
        "checked_at": c.get("checked_at", 0),
        "error": c.get("error", ""),
        "setup": setup,
        "can_install": available and setup and bool(c.get("setup_url")) and bool(c.get("sums_url")),
        "auto": auto_enabled(),
        "install": dict(_install),
    }


def check(force: bool = False) -> dict:
    """Pyta GitHuba o najnowsze wydanie (najwyżej raz na dobę, chyba że force)."""
    cache = _read_cache()
    if not force and time.time() - cache.get("checked_at", 0) < INTERVAL and cache.get("current") == __version__:
        return status(cache)
    new = {"checked_at": time.time(), "current": __version__, "error": ""}
    try:
        rel = json.loads(_fetch(api_url(), "application/vnd.github+json"))
        if rel.get("draft") or rel.get("prerelease"):
            raise LookupError
        assets = {a.get("name"): a.get("browser_download_url") for a in rel.get("assets") or []}
        new.update(latest=str(rel.get("tag_name", "")).lstrip("v") or None, notes=rel.get("body") or "",
                   url=rel.get("html_url") or "", published=rel.get("published_at") or "",
                   setup_url=assets.get(ASSET), sums_url=assets.get(SUMS))
    except LookupError:
        new["latest"] = None  # brak zwykłego wydania (np. tylko testowe)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            new["latest"] = None  # repozytorium nie ma jeszcze wydań
        else:
            new = {**cache, "checked_at": time.time(), "error": f"GitHub odpowiedział {e.code}"}
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.info("Sprawdzanie aktualizacji: %s", e)
        new = {**cache, "checked_at": time.time(), "error": "Brak połączenia z GitHubem — spróbuję później"}
    if new.get("latest") and new["latest"] == cache.get("notified"):
        new["notified"] = cache["notified"]
    _write_cache(new)
    return status(new)


# ------------------------------------------------------------------ instalacja

def expected_sha(sums: str, name: str = ASSET) -> str | None:
    """Linia `<sha256>  StudyFlow-Setup.exe` (format sha256sum; gwiazdka przed nazwą też przejdzie)."""
    for line in sums.splitlines():
        m = re.match(r"\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if m and m.group(2) == name:
            return m.group(1).lower()
    return None


def download(c: dict, progress=None) -> Path:
    """Pobiera instalator z wydania i sprawdza sumę. Zwraca ścieżkę gotowego pliku."""
    sha = expected_sha(_fetch(c["sums_url"]).decode("utf-8", "replace"))
    if not sha:
        raise ValueError(f"W {SUMS} brak sumy dla {ASSET}")
    folder = download_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("StudyFlow-Setup*"):
        old.unlink(missing_ok=True)
    part = folder / f"StudyFlow-Setup-{c['latest']}.part"
    h = hashlib.sha256()
    with _open(c["setup_url"]) as r, part.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(256 * 1024):
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    if h.hexdigest() != sha:
        part.unlink(missing_ok=True)
        raise ValueError("Pobrany instalator ma złą sumę kontrolną — nie uruchamiam go. Spróbuj ponownie później.")
    exe = part.with_suffix(".exe")
    part.replace(exe)
    return exe


def _run_setup(exe: Path) -> None:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(exe), "/SILENT", "/SP-", "/NORESTART", f"/LOG={download_dir() / 'instalacja.log'}"],
                     close_fds=True, creationflags=flags)


def install() -> dict:
    """Start aktualizacji w tle. Panel śledzi `status()["install"]`."""
    c = _read_cache()
    st = status(c)
    if not st["available"]:
        raise ValueError("Masz już najnowszą wersję")
    if not st["can_install"]:
        raise ValueError("Tę kopię StudyFlow aktualizujesz ręcznie — pobierz instalator ze strony wydania")
    with _lock:
        if _install.get("phase") in ("download", "verify", "starting"):
            return status(c)
        _install.clear()
        _install.update(phase="download", progress=0.0)

    def run():
        try:
            exe = download(c, lambda p: _install.update(progress=round(p, 3)))
            _install.update(phase="starting", progress=1.0)
            _run_setup(exe)
        except Exception as e:  # noqa: BLE001
            log.warning("Aktualizacja: %s", e)
            _install.update(phase="error", error=str(e) if isinstance(e, ValueError) else
                            "Nie udało się pobrać instalatora — sprawdź połączenie z internetem i spróbuj ponownie.")

    threading.Thread(target=run, name="update", daemon=True).start()
    return status(c)


# ------------------------------------------------------------------ w tle

def _notify_once(st: dict) -> None:
    cache = _read_cache()
    if not st["available"] or cache.get("notified") == st["latest"]:
        return
    cache["notified"] = st["latest"]
    _write_cache(cache)
    try:
        from . import notify  # noqa: PLC0415
        proj = config.active_project()
        notify.send(f"Jest nowa wersja StudyFlow {st['latest']}",
                    "Zobacz, co nowego, i zaktualizuj jednym kliknięciem." if st["can_install"]
                    else "Zobacz, co nowego.",
                    notify.open_url(proj["id"] if proj else None, "ustawienia/o-programie"), "Pokaż")
    except Exception:  # noqa: BLE001
        log.exception("Powiadomienie o aktualizacji")


def background(stop: threading.Event | None = None, first_delay: float = 60, every: float = 3 * 3600) -> threading.Thread:
    """Po minucie od startu i potem co kilka godzin: jeśli minęła doba od ostatniego pytania, pyta GitHuba."""
    stop = stop or threading.Event()

    def loop():
        delay = first_delay
        while not stop.wait(delay):
            delay = every
            if not auto_enabled():
                continue
            try:
                _notify_once(check())
            except Exception:  # noqa: BLE001
                log.exception("Sprawdzanie aktualizacji")

    t = threading.Thread(target=loop, name="updates", daemon=True)
    t.start()
    return t
