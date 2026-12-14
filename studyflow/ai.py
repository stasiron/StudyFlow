"""Kto robi lekcje i rozmawia w tym projekcie: Claude (Claude Code, claude_tools.py) albo Gemini (Antigravity CLI,
gemini_tools.py). Wybór jest w ustawieniach projektu (Ustawienia → AI, `ai_provider`).

Konwersja projektu (convert) porządkuje pliki pod wybranego dostawcę: lekcje, plan kursu, notatki, postępy,
materiały i nagrania mają wspólny format i zostają bez zmian. Zmieniają się tylko pliki zależne od dostawcy:
- Gemini: zasady StudyFlow w .agents/rules/studyflow.md w każdym folderze zajęć (gemini_tools.write_rules);
- Claude: pliki mostka pytań .studyflow/czaty/*.mcp.json (tworzone na nowo przy każdej rozmowie).
Rozmowy zostają na liście z polem `provider` — rozmowy drugiego dostawcy można tylko przeczytać.
"""
from __future__ import annotations

import logging

from . import claude_tools, gemini_tools
from .store import get_store

log = logging.getLogger("studyflow.ai")

PROVIDERS = {"claude": "Claude", "gemini": "Gemini"}


def provider() -> str:
    p = get_store().settings.get("ai_provider") or "claude"
    return p if p in PROVIDERS else "claude"


def name(p: str | None = None) -> str:
    return PROVIDERS.get(p or provider(), "Claude")


def lesson_job(*args, **kwargs):
    """„Zrób lekcję” (panel, rozmowa, auto-lekcje) u dostawcy tego projektu."""
    tools = gemini_tools if provider() == "gemini" else claude_tools
    return tools.lesson_job(*args, **kwargs)


def status(refresh: bool = False) -> dict:
    p = provider()
    st = gemini_tools.status(refresh) if p == "gemini" else claude_tools.status(refresh)
    return {**st, "provider": p, "name": name(p)}


def busy() -> list[str]:
    """Co blokuje konwersję: lekcja w toku, otwarty CMD albo rozmowa, która właśnie pracuje."""
    from . import chat, jobs, terminal  # noqa: PLC0415 — chat/terminal importują claude_tools

    out = []
    if any(j["kind"] == "lesson" and j["status"] in ("queued", "running") for j in jobs.list_jobs()):
        out.append("trwa robienie lekcji — poczekaj, aż się skończy")
    if terminal.open_count():
        out.append("otwarty jest CMD w oknie rozmowy — zamknij rozmowę")
    if any(c.state != "idle" for c in chat.live()):
        out.append("rozmowa właśnie pracuje — poczekaj albo ją zatrzymaj")
    return out


def convert(to: str) -> dict:
    """Projekt na Claude albo na Gemini. Idempotentne: drugi raz nic nie zmienia."""
    from . import chat  # noqa: PLC0415

    if to not in PROVIDERS:
        raise ValueError("Nieznany dostawca AI")
    blockers = busy()
    if blockers:
        raise RuntimeError("Nie teraz: " + "; ".join(blockers) + ".")
    store = get_store()
    chat.stop_all()  # bezczynne procesy `claude -p` (nic nie przerywamy — busy() sprawdziło stan)
    added = removed = 0
    warnings: list[str] = []
    if to == "gemini":
        for sid, kind in gemini_tools.class_dirs(store):
            p = store.class_dir(sid, kind) / gemini_tools.RULES_FILE
            existed = p.exists()
            if gemini_tools.write_rules(store, sid, kind) and not existed:
                added += 1
        removed += chat.remove_mcp_configs()
        if not gemini_tools.agy_exe():
            warnings.append("Nie znaleziono Antigravity CLI (`agy`) — zainstaluj go, zanim zrobisz lekcję.")
        cmd = claude_tools.lesson_command()
        if not gemini_tools.skill_found(cmd, store.root):
            warnings.append(f"Nie widzę skilla {cmd} w ~/.gemini/config/skills — skopiuj go z ~/.claude/skills.")
    else:
        for sid, kind in gemini_tools.class_dirs(store):
            removed += gemini_tools.remove_rules(store, sid, kind)
        for p in gemini_tools.stray_rules(store):
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
        if not claude_tools.claude_exe():
            warnings.append("Nie znaleziono Claude Code (`claude`) — zainstaluj go, zanim zrobisz lekcję.")

    def fn(d):
        d["settings"]["ai_provider"] = to

    store.update(fn)
    log.info("Projekt przełączony na %s (dodano %d, usunięto %d plików)", to, added, removed)
    return {"ok": True, "provider": to, "added": added, "removed": removed, "warnings": warnings}
