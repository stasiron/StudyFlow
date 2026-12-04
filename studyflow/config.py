"""Konfiguracja aplikacji (per komputer) i ścieżki.

Dwa poziomy:
- AppConfig — zapisany w folderze aplikacji użytkownika (%APPDATA%/StudyFlow/config.json):
  gdzie jest folder danych, token Hugging Face, port. Nie trafia do folderu danych,
  bo ten można komuś przekazać / synchronizować.
- Dane nauki (plan, przedmioty, nagrania) — w folderze danych, plik studyflow.json (store.py).
"""
from __future__ import annotations

import json
import os
import sys
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "StudyFlow"
PACKAGE_DIR = Path(__file__).resolve().parent


def _user_config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_NAME


def _user_local_dir() -> Path:
    """Miejsce na duże rzeczy (silnik, modele) — nie synchronizowane."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_NAME


CONFIG_DIR = Path(os.environ.get("STUDYFLOW_CONFIG_DIR", _user_config_dir()))
LOCAL_DIR = Path(os.environ.get("STUDYFLOW_LOCAL_DIR", _user_local_dir()))
ENGINE_DIR = LOCAL_DIR / "engine"
MODELS_DIR = LOCAL_DIR / "models"
CONFIG_FILE = CONFIG_DIR / "config.json"


UV_PYTHON_DIR = LOCAL_DIR / "python"    # Python pobrany przez uv dla kopii z instalatora (aplikacja i silnik mowy)
UV_CACHE_DIR = LOCAL_DIR / "uv-cache"


def apply_uv_env() -> None:
    """Kopia z instalatora trzyma Pythona i pamięć podręczną uv u siebie (%LOCALAPPDATA%\\StudyFlow), żeby
    deinstalator mógł je usunąć. Te same ustawienia ma instalator przy `uv sync`. Kopia z ZIP-a / git clone
    zostaje przy domyślnych miejscach uv."""
    if (PACKAGE_DIR.parent / "installer.json").exists():
        os.environ.setdefault("UV_PYTHON_INSTALL_DIR", str(UV_PYTHON_DIR))
        os.environ.setdefault("UV_CACHE_DIR", str(UV_CACHE_DIR))


def default_data_dir() -> Path:
    docs = Path.home() / "Documents"
    if not docs.exists():
        docs = Path.home()
    return docs / "Nauka"


def default_downloads_dir() -> Path:
    return Path.home() / "Downloads"


@dataclass
class AppConfig:
    data_dir: str = field(default_factory=lambda: str(default_data_dir()))  # projekt domyślny (starsze wersje)
    hf_token: str = ""
    port: int = 8765
    # niezależne projekty nauki: {id, name, path, color, last_opened}
    projects: list = field(default_factory=list)
    backup_dir: str = ""  # puste = %APPDATA%/StudyFlow/kopie
    check_updates: bool = True  # raz dziennie pytaj GitHuba o nową wersję (updates.py)

    @property
    def data_path(self) -> Path:
        proj = active_project()
        return Path(proj["path"] if proj else self.data_dir).expanduser()

    def project(self, pid: str) -> dict | None:
        return next((p for p in self.projects if p["id"] == pid), None)

    def public(self) -> dict:
        d = asdict(self)
        d["hf_token"] = "•••" + self.hf_token[-4:] if self.hf_token else ""
        d["hf_token_set"] = bool(self.hf_token)
        return d


_lock = threading.Lock()
_config: AppConfig | None = None
_loaded_mtime = 0.0


def _mtime() -> float:
    try:
        return CONFIG_FILE.stat().st_mtime
    except OSError:
        return 0.0


def load_config() -> AppConfig:
    """Konfiguracja jest współdzielona przez okna kilku projektów (osobne procesy),
    więc wczytujemy ją ponownie, gdy inny proces ją zmienił."""
    global _config, _loaded_mtime
    with _lock:
        if _config is None or _mtime() != _loaded_mtime:
            _loaded_mtime = _mtime()
            cfg = AppConfig()
            raw = _read_config_file()
            for k, v in raw.items():
                if k in _FIELDS:
                    setattr(cfg, k, v)
            # pola nieznane tej wersji (zapisane przez nowszą) wracają do pliku przy zapisie — inaczej powrót
            # do starszej wersji i z powrotem kasowałby ustawienia
            cfg._unknown = {k: v for k, v in raw.items() if k not in _FIELDS}
            _config = cfg
        return _config


_FIELDS = {f.name for f in fields(AppConfig)}


def _backup_file() -> Path:
    return CONFIG_FILE.with_name("config.bak.json")


def _read_config_file() -> dict:
    """config.json, a gdy jest uszkodzony — ostatnia dobra kopia (config.bak.json). Uszkodzony plik zostaje
    obok jako config.broken-<data>.json, żeby żaden późniejszy zapis (np. pusta lista projektów) go nie zatarł."""
    if not CONFIG_FILE.exists():
        return {}
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except (OSError, ValueError):
        pass
    try:
        from datetime import date  # noqa: PLC0415
        broken = CONFIG_FILE.with_name(f"config.broken-{date.today()}.json")
        if not broken.exists():
            broken.write_bytes(CONFIG_FILE.read_bytes())
    except OSError:
        pass
    try:
        raw = json.loads(_backup_file().read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _slug(text: str) -> str:
    import re  # noqa: PLC0415
    import unicodedata  # noqa: PLC0415
    text = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L"))
    text = re.sub(r"[^a-z0-9]+", "-", text.encode("ascii", "ignore").decode("ascii").lower()).strip("-")
    return text or "projekt"


PROJECT_COLORS = ["#4f5fe0", "#2e9d6a", "#c2861a", "#8a55c9", "#d9534f", "#1f8fa8", "#c4487f"]
_active_id: str | None = None


def set_active_project(pid: str | None) -> None:
    global _active_id
    _active_id = pid


def active_project() -> dict | None:
    if not _active_id or _config is None:
        return None
    return next((p for p in _config.projects if p["id"] == _active_id), None)


def ensure_projects() -> AppConfig:
    """Starsze wersje miały jeden folder danych — zamieniamy go w pierwszy projekt."""
    cfg = load_config()
    if not cfg.projects:
        cfg.projects.append({"id": _slug(Path(cfg.data_dir).name), "name": "Moje studia", "path": cfg.data_dir,
                             "color": PROJECT_COLORS[0], "last_opened": ""})
        save_config(cfg)
    return cfg


def add_project(name: str, path: str) -> dict:
    cfg = load_config()
    path = str(Path(path).expanduser())
    for p in cfg.projects:
        if Path(p["path"]).expanduser() == Path(path):
            return p
    base, pid, i = _slug(name), _slug(name), 2
    while cfg.project(pid):
        pid, i = f"{base}-{i}", i + 1
    proj = {"id": pid, "name": name.strip() or pid, "path": path,
            "color": PROJECT_COLORS[len(cfg.projects) % len(PROJECT_COLORS)], "last_opened": ""}
    cfg.projects.append(proj)
    save_config(cfg)
    return proj


def remove_project(pid: str) -> None:
    """Usuwa projekt tylko z listy — pliki zostają na dysku."""
    cfg = load_config()
    cfg.projects = [p for p in cfg.projects if p["id"] != pid]
    save_config(cfg)


def backup_root() -> Path:
    cfg = load_config()
    return Path(cfg.backup_dir).expanduser() if cfg.backup_dir else CONFIG_DIR / "kopie"


def save_config(cfg: AppConfig) -> None:
    global _config, _loaded_mtime
    with _lock:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        # poprzednia dobra wersja pliku → config.bak.json (z niej wczytamy listę projektów, gdyby config.json
        # się uszkodził, np. przy wyłączeniu prądu w trakcie zapisu)
        try:
            prev = CONFIG_FILE.read_text(encoding="utf-8")
            if isinstance(json.loads(prev), dict):
                _backup_file().write_text(prev, encoding="utf-8")
        except (OSError, ValueError):
            pass
        data = {**getattr(cfg, "_unknown", {}), **asdict(cfg)}
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(CONFIG_FILE)
        _config = cfg
        _loaded_mtime = _mtime()
