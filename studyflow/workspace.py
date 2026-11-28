"""Struktura przestrzeni nauki w folderze danych + pliki kontekstu dla Claude."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from .config import PACKAGE_DIR
from .materials import MATERIALS_DIR, TEXT_DIR
from .store import LANGS, SUBJECTS_DIR, TERMINOLOGY, Store

log = logging.getLogger("studyflow.workspace")

CLASS_SUBDIRS = ("nagrania", "transkrypcje", MATERIALS_DIR, "lessons", "reference", "learning-records", "assets")
SKILL_NAME = "studyflow-teach"
SKILL_SRC = PACKAGE_DIR / "resources" / "skill" / SKILL_NAME
ASSETS_SRC = PACKAGE_DIR / "resources" / "site_assets"


def skill_path(store: Store) -> Path:
    return store.root / ".claude" / "skills" / SKILL_NAME / "SKILL.md"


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
    """Kopiuje skill i wspólne style do folderu danych (aktualizowane przy każdym starcie).

    Błąd kopiowania nie blokuje startu aplikacji — zostaje poprzednia wersja plików, a powód trafia do logu."""
    try:
        _sync_dir(SKILL_SRC, store.root / ".claude" / "skills" / SKILL_NAME)
    except OSError as e:
        log.warning("Nie zaktualizowano skilla %s: %s", SKILL_NAME, e)
    try:
        _sync_dir(ASSETS_SRC, store.root / "_assets", prune=False)
    except OSError as e:
        log.warning("Nie zaktualizowano stylów lekcji (_assets): %s", e)

    st = store.settings
    (store.root / "CLAUDE.md").write_text(
        ROOT_CLAUDE.format(
            study=LANGS.get(st["study_language"], st["study_language"]),
            term=TERMINOLOGY.get(st["terminology"], st["terminology"]),
            cls=LANGS.get(st["class_language"], st["class_language"]),
        ),
        encoding="utf-8",
    )
    for subj in store.snapshot()["subjects"]:
        for f in subj.get("forms") or []:
            if store.class_dir(subj["id"], f["id"]).exists():
                ensure_class(store, subj["id"], f["id"])


def ensure_class(store: Store, subject_id: str, kind: str) -> Path:
    folder = store.class_dir(subject_id, kind)
    for sub in CLASS_SUBDIRS:
        (folder / sub).mkdir(parents=True, exist_ok=True)
    subj = store.subject(subject_id) or {"name": subject_id, "glossary": ""}
    lang = store.effective_lang(subject_id)
    (folder / "CLAUDE.md").write_text(
        CLASS_CLAUDE.format(
            subject=subj["name"],
            kind=store.form_name(subject_id, kind),
            cls=LANGS.get(lang["class_language"], lang["class_language"]),
            study=LANGS.get(lang["study_language"], lang["study_language"]),
            term=TERMINOLOGY.get(lang["terminology"], lang["terminology"]),
            skill=f"../../../.claude/skills/{SKILL_NAME}/SKILL.md",
            materials=MATERIALS_DIR, text_dir=TEXT_DIR,
            glossary=(subj.get("glossary") or "").strip() or "(brak — uzupełnij w StudyFlow → Plan zajęć → przedmiot)",
        ),
        encoding="utf-8",
    )
    return folder


ROOT_CLAUDE = """# Folder nauki StudyFlow

Ten folder jest zarządzany przez aplikację StudyFlow. Struktura:

- `index.html` — strona główna (generowana przez StudyFlow, nie edytuj ręcznie)
- `{subjects_dir}/<przedmiot>/<typ>/` — przestrzeń nauki dla przedmiotu i typu zajęć
  (wyklad, cwiczenia, laboratorium, ogolny). Każda ma własny `CLAUDE.md`.
- `_assets/lekcja.css` — wspólny styl wszystkich lekcji.

Ustawienia języka (domyślne): zajęcia — {{cls}}; nauka — {{study}}; terminologia — {{term}}.

Gdy użytkownik prosi o lekcję, notatki lub powtórkę, używaj skilla `/{skill}`
(plik `.claude/skills/{skill}/SKILL.md`). Nie zmieniaj plików `index.html` ani `studyflow.json`
— StudyFlow sam odbuduje strony, gdy pojawią się nowe lekcje.
""".format(subjects_dir=SUBJECTS_DIR, skill=SKILL_NAME)

CLASS_CLAUDE = """# {subject} — {kind}

To jest przestrzeń nauki StudyFlow dla przedmiotu **{subject}**, zajęcia: **{kind}**.

- Język zajęć (nagrań): {cls}
- Język nauki (lekcji): {study}
- Terminologia: {term}

Pliki:
- `transkrypcje/*.md` — transkrypcje nagrań (WhisperX, z podziałem na mówców). Nazwa zaczyna się od daty.
- `{materials}/` — materiały wrzucone przez użytkownika (slajdy, PDF-y, zdjęcia tablicy, notatki, zadania).
  Czytaj je razem z transkrypcjami. Tekst z plików .docx/.pptx/.xlsx/.odt/.odp jest w `{materials}/{text_dir}/*.md`.
- `lessons/`, `reference/`, `learning-records/`, `assets/`, `MISSION.md`, `NOTES.md`, `RESOURCES.md` — przestrzeń nauki.

Instrukcje tworzenia lekcji: `{skill}` (skill `/studyflow-teach`). Postępuj według nich zawsze,
gdy użytkownik prosi o lekcję, powtórkę, quiz albo notatki z zajęć.

Słowniczek / słowa kluczowe przedmiotu podane przez użytkownika:
{glossary}
"""
