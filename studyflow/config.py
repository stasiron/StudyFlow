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
from dataclasses import asdict, dataclass, field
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


def default_data_dir() -> Path:
    docs = Path.home() / "Documents"
    if not docs.exists():
        docs = Path.home()
    return docs / "Nauka"


def default_downloads_dir() -> Path:
    return Path.home() / "Downloads"


@dataclass
class AppConfig:
    data_dir: str = field(default_factory=lambda: str(default_data_dir()))
    hf_token: str = ""
    port: int = 8765

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir).expanduser()

    def public(self) -> dict:
        d = asdict(self)
        d["hf_token"] = "•••" + self.hf_token[-4:] if self.hf_token else ""
        d["hf_token_set"] = bool(self.hf_token)
        return d


_lock = threading.Lock()
_config: AppConfig | None = None


def load_config() -> AppConfig:
    global _config
    with _lock:
        if _config is None:
            cfg = AppConfig()
            if CONFIG_FILE.exists():
                try:
                    raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                    for k, v in raw.items():
                        if hasattr(cfg, k):
                            setattr(cfg, k, v)
                except (OSError, json.JSONDecodeError):
                    pass
            _config = cfg
        return _config


def save_config(cfg: AppConfig) -> None:
    global _config
    with _lock:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(cfg), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(CONFIG_FILE)
        _config = cfg
