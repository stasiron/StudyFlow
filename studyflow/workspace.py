"""Struktura przestrzeni nauki w folderze danych + pliki kontekstu dla Claude."""
from __future__ import annotations

import shutil
from pathlib import Path

from .config import PACKAGE_DIR
from .store import LANGS, SUBJECTS_DIR, TERMINOLOGY, Store

CLASS_SUBDIRS = ("nagrania", "transkrypcje", "lessons", "reference", "learning-records", "assets")
SKILL_NAME = "studyflow-teach"
SKILL_SRC = PACKAGE_DIR / "resources" / "skill" / SKILL_NAME
ASSETS_SRC = PACKAGE_DIR / "resources" / "site_assets"


def skill_path(store: Store) -> Path:
    return store.root / ".claude" / "skills" / SKILL_NAME / "SKILL.md"


def ensure_root(store: Store) -> None:
    """Kopiuje skill i wspólne style do folderu danych (aktualizowane przy każdym starcie)."""
    dst_skill = store.root / ".claude" / "skills" / SKILL_NAME
    if dst_skill.exists():
        shutil.rmtree(dst_skill)
    shutil.copytree(SKILL_SRC, dst_skill)

    assets = store.root / "_assets"
    assets.mkdir(exist_ok=True)
    for f in ASSETS_SRC.iterdir():
        shutil.copy2(f, assets / f.name)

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
- `lessons/`, `reference/`, `learning-records/`, `assets/`, `MISSION.md`, `NOTES.md`, `RESOURCES.md` — przestrzeń nauki.

Instrukcje tworzenia lekcji: `{skill}` (skill `/studyflow-teach`). Postępuj według nich zawsze,
gdy użytkownik prosi o lekcję, powtórkę, quiz albo notatki z zajęć.

Słowniczek / słowa kluczowe przedmiotu podane przez użytkownika:
{glossary}
"""
