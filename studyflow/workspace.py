"""Struktura przestrzeni nauki w folderze danych (bez plików kontekstu dla Claude)."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from .config import PACKAGE_DIR
from .materials import MATERIALS_DIR
from .store import SUBJECTS_DIR, Store

log = logging.getLogger("studyflow.workspace")

CLASS_SUBDIRS = ("nagrania", "transkrypcje", MATERIALS_DIR, "lessons", "reference", "learning-records", "assets")
SKILL_NAME = "studyflow-teach"
SKILL_SRC = PACKAGE_DIR / "resources" / "skill" / SKILL_NAME
ASSETS_SRC = PACKAGE_DIR / "resources" / "site_assets"


def skill_text() -> str:
    """Instrukcje lekcji (bez nagłówka YAML) — wklejane do polecenia zadania „Claude: lekcje” w tle.

    Skill NIE jest instalowany w folderze nauki: zwykła rozmowa z Claude ma tam działać jak w każdym
    innym folderze, bez wiedzy o StudyFlow i z Twoimi własnymi skillami (np. /teach)."""
    text = (SKILL_SRC / "SKILL.md").read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[2]
    return text.strip()


# Pliki, które starsze wersje StudyFlow zapisywały w folderze nauki — usuwamy je, ale tylko gdy
# wciąż mają treść wygenerowaną przez aplikację (plik zmieniony ręcznie zostaje).
_LEGACY_ROOT_MARK = "# Folder nauki StudyFlow"
_LEGACY_CLASS_MARK = "To jest przestrzeń nauki StudyFlow"


def _remove_generated(path: Path, mark: str) -> None:
    try:
        if path.is_file() and mark in path.read_text(encoding="utf-8")[:400]:
            path.unlink()
    except OSError as e:
        log.warning("Nie usunięto starego %s: %s", path, e)


def _remove_legacy(store: Store) -> None:
    _remove_generated(store.root / "CLAUDE.md", _LEGACY_ROOT_MARK)
    skills = store.root / ".claude" / "skills"
    shutil.rmtree(skills / SKILL_NAME, ignore_errors=True)
    for d in (skills, store.root / ".claude"):  # puste foldery po skillu
        try:
            d.rmdir()
        except OSError:
            pass
    sdir = store.root / SUBJECTS_DIR
    if sdir.is_dir():
        for f in sdir.glob("*/*/CLAUDE.md"):
            _remove_generated(f, _LEGACY_CLASS_MARK)


def _sync_dir(src: Path, dst: Path, prune: bool = True) -> None:
    """dst = kopia src. Nadpisuje pliki w miejscu zamiast kasować cały folder — na Windows usunięty
    folder potrafi jeszcze chwilę „istnieć” (otwarty w Eksploratorze, indeksowany, synchronizowany
    przez OneDrive), a wtedy copytree do świeżo skasowanej ścieżki kończy się FileExistsError."""
    dst.mkdir(parents=True, exist_ok=True)
    wanted = {p.relative_to(src) for p in src.rglob("*")}
    for p in sorted(dst.rglob("*"), reverse=True) if prune else ():  # najpierw pliki, potem ich foldery
        if p.relative_to(dst) not in wanted:
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink(missing_ok=True)
    shutil.copytree(src, dst, dirs_exist_ok=True)


def ensure_root(store: Store) -> None:
    """Kopiuje wspólne style lekcji do folderu danych (aktualizowane przy każdym starcie).

    Błąd kopiowania nie blokuje startu aplikacji — zostaje poprzednia wersja plików, a powód trafia do logu."""
    _remove_legacy(store)
    try:
        _sync_dir(ASSETS_SRC, store.root / "_assets", prune=False)
    except OSError as e:
        log.warning("Nie zaktualizowano stylów lekcji (_assets): %s", e)
    for subj in store.snapshot()["subjects"]:
        for f in subj.get("forms") or []:
            if store.class_dir(subj["id"], f["id"]).exists():
                ensure_class(store, subj["id"], f["id"])


def ensure_class(store: Store, subject_id: str, kind: str) -> Path:
    folder = store.class_dir(subject_id, kind)
    for sub in CLASS_SUBDIRS:
        (folder / sub).mkdir(parents=True, exist_ok=True)
    return folder
