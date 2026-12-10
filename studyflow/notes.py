"""Notatki ucznia dla Claude: KONTEKST.md w folderze zajęć — uniwersalny dostawca danych.

Piszą tu StudyFlow (odpowiedzi z rozmów na pytania z „zapamiętaj”, przycisk 📌) i uczeń (edycja w panelu
albo ręcznie). Claude tylko czyta: „Zrób lekcję” dostaje plik zawsze, rozmowa — gdy zaznaczone „Dołącz notatki”.

Format — zwykły Markdown, jeden wpis = nagłówek `## ` (pytanie albo „Notatka z rozmowy”) i treść pod nim.
Ten sam nagłówek drugi raz = nowsza odpowiedź zastępuje starą (np. zmieniony termin egzaminu).
"""
from __future__ import annotations

import re
import threading
from datetime import date
from pathlib import Path

from .store import Store, get_store

NOTES_FILE = "KONTEKST.md"
FREE_NOTE = "Notatka z rozmowy"  # wpis bez pytania — kolejne się dopisują, nie zastępują
MAX_CHARS = 20000  # do Claude idzie najwyżej tyle (plik może być dłuższy — wtedy najnowsze wpisy)
_lock = threading.Lock()


def path(store: Store, sid: str, kind: str) -> Path:
    return store.class_dir(sid, kind) / NOTES_FILE


def _header(store: Store, sid: str, kind: str) -> str:
    subj = store.subject(sid) or {"name": sid}
    return (f"# Notatki dla Claude — {subj['name']} · {store.form_name(sid, kind)}\n\n"
            "Fakty o Tobie i kursie (termin zaliczenia, zakres, kalkulator, cele). Zapisuje je StudyFlow z Twoich "
            "odpowiedzi w rozmowach; możesz je poprawiać. Claude je czyta przy lekcjach i rozmowach.\n")


def read(sid: str, kind: str, store: Store | None = None) -> str:
    store = store or get_store()
    try:
        return path(store, sid, kind).read_text(encoding="utf-8")
    except OSError:
        return ""


def _save(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


def write(sid: str, kind: str, text: str, store: Store | None = None) -> None:
    store = store or get_store()
    p = path(store, sid, kind)
    text = text.replace("\r\n", "\n").strip()
    with _lock:
        if text:
            _save(p, text + "\n")
        else:
            p.unlink(missing_ok=True)


def _clean(s: str, limit: int) -> str:
    return " ".join(str(s or "").split())[:limit]


def _norm(heading: str) -> str:
    return " ".join(heading.split()).casefold()


def _demote(body: str) -> str:
    """`#`/`##` w treści (np. przypięta odpowiedź Claude) → `###`, żeby nie udawały nowego wpisu."""
    return re.sub(r"^#{1,2}(?=\s)", "###", body, flags=re.M)


def add(sid: str, kind: str, heading: str, body: str, source: str = "rozmowa", store: Store | None = None) -> None:
    """Dopisuje wpis; ten sam nagłówek już jest (bez względu na wielkość liter i spacje) → zastępuje go."""
    store = store or get_store()
    heading = _clean(heading, 300).lstrip("#").strip() or FREE_NOTE
    body = _demote(str(body or "").replace("\r\n", "\n").strip()[:4000])
    if not body:
        return
    entry = f"## {heading}\n{body}\n_{date.today().isoformat()} · {source}_\n"
    with _lock:
        p = path(store, sid, kind)
        old = p.read_text(encoding="utf-8") if p.is_file() else _header(store, sid, kind)
        heads = list(re.finditer(r"^## (.*)$", old, re.M))
        hit = next((i for i, m in enumerate(heads) if _norm(m.group(1)) == _norm(heading)), None)
        if heading != FREE_NOTE and hit is not None:
            end = heads[hit + 1].start() if hit + 1 < len(heads) else len(old)
            new = old[:heads[hit].start()] + entry + ("\n" if end < len(old) else "") + old[end:]
        else:
            new = old.rstrip("\n") + "\n\n" + entry
        _save(p, new.rstrip("\n") + "\n")


def for_claude(sid: str, kind: str, store: Store | None = None) -> str:
    """Blok tekstu dla Claude (stdin) — pusty, gdy notatek nie ma."""
    text = read(sid, kind, store).strip()
    if not text:
        return ""
    if len(text) > MAX_CHARS:
        text = "…\n" + text[-MAX_CHARS:]
    return (f"Notatki ucznia ({NOTES_FILE} w folderze zajęć — aktualne fakty, traktuj je jako prawdziwe; "
            f"nie zmieniaj tego pliku):\n{text}")
