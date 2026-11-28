"""Integracja z Claude Code (oficjalny `claude` CLI zalogowany kontem użytkownika).

- open_terminal: okno konsoli z `claude --remote-control "<nazwa>"` w folderze zajęć —
  piszesz ręcznie, ta sama rozmowa jest widoczna w aplikacji Claude na telefonie.
- open_remote_server: okno z `claude remote-control` w folderze danych — z telefonu
  zaczynasz wiele rozmów naraz.
- lesson_job: `claude -p` w tle, który robi lekcje skillem studyflow-teach.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path

from . import jobs, materials
from .media import NO_WINDOW
from .config import active_project
from .store import LANGS, TERMINOLOGY, get_store
from .workspace import SKILL_NAME, ensure_class, skill_path

log = logging.getLogger("studyflow.claude")

LESSON_TOOLS = "Read,Write,Edit,Glob,Grep,WebSearch,WebFetch,Skill"


@lru_cache(maxsize=1)
def claude_exe() -> str | None:
    return shutil.which("claude")


def clean_env() -> dict:
    """Środowisko dla `claude`. Jeśli StudyFlow uruchomiono z wnętrza innej sesji Claude
    (np. z aplikacji desktopowej), usuwamy jej zmienne — inaczej nowy `claude` uznałby się
    za jej podsesję i pytał o zgody tamtą sesję."""
    env = os.environ.copy()
    if "CLAUDECODE" in env or "CLAUDE_CODE_CHILD_SESSION" in env:
        for k in list(env):
            if k.startswith(("CLAUDE_CODE_", "CLAUDE_AGENT_SDK", "CLAUDE_PREVIEW")) or k in (
                    "CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "ANTHROPIC_BASE_URL"):
                env.pop(k, None)
    return env


_status_cache: tuple[float, dict] | None = None


def status() -> dict:
    """Czy Claude Code jest zainstalowany. `claude --version` tylko wypisuje numer wersji — nie łączy się
    z modelem i nie zużywa tokenów; wynik i tak trzymamy 10 minut, żeby nie uruchamiać procesu co 30 s."""
    global _status_cache
    if _status_cache and time.monotonic() - _status_cache[0] < 600:
        return _status_cache[1]
    exe = claude_exe()
    if not exe:
        return {"installed": False}
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        out = {"installed": True, "version": r.stdout.strip(), "path": exe}
    except (OSError, subprocess.TimeoutExpired):
        out = {"installed": True, "version": "?", "path": exe}
    _status_cache = (time.monotonic(), out)
    return out


def _open_console(cwd: Path, title: str, args: list[str]) -> None:
    exe = claude_exe()
    if not exe:
        raise RuntimeError("Nie znaleziono Claude Code (polecenie `claude`). Zainstaluj: https://claude.com/claude-code")
    env = clean_env()
    if sys.platform == "win32":
        wt = shutil.which("wt")
        if wt:
            subprocess.Popen([wt, "-w", "new", "new-tab", "--title", title, "-d", str(cwd), "cmd", "/k", exe, *args],
                             env=env)
        else:
            subprocess.Popen(["cmd", "/k", exe, *args], cwd=str(cwd), env=env,
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
    elif sys.platform == "darwin":
        line = " ".join(_sh(a) for a in ["cd", str(cwd)]) + " && " + " ".join(_sh(a) for a in [exe, *args])
        subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script {json.dumps(line)}'])
    else:
        term = shutil.which("x-terminal-emulator") or shutil.which("gnome-terminal") or shutil.which("konsole")
        if not term:
            raise RuntimeError("Nie znaleziono terminala")
        subprocess.Popen([term, "-e", exe, *args], cwd=str(cwd), env=env)


def _sh(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def class_title(subject_id: str, kind: str) -> str:
    subj = get_store().subject(subject_id) or {"name": subject_id}
    return f"{subj['name']} - {get_store().form_name(subject_id, kind)}"  # zwykły myślnik: bezpieczny w cmd.exe


def open_terminal(subject_id: str, kind: str) -> dict:
    store = get_store()
    folder = ensure_class(store, subject_id, kind)
    title = class_title(subject_id, kind)
    _open_console(folder, title, ["--remote-control", title])
    return {"ok": True, "cwd": str(folder), "name": title}


def session_name() -> str:
    """Nazwa rozmowy/serwera Remote Control tego projektu (widoczna w aplikacji Claude na telefonie)."""
    proj = active_project()
    return f"StudyFlow - {proj['name']}" if proj else "StudyFlow"  # zwykły myślnik: bezpieczny w cmd.exe


def open_remote_server() -> dict:
    """Serwer Remote Control w folderze nauki: z telefonu zaczynasz dowolnie wiele nowych rozmów."""
    store = get_store()
    name = session_name()
    _open_console(store.root, name + " (Remote)", ["remote-control", "--name", name,
                                                   "--permission-mode", "acceptEdits"])
    return {"ok": True, "cwd": str(store.root), "name": name}


def open_root_chat() -> dict:
    """Rozmowa z Claude w folderze nauki (wszystkie przedmioty) z włączonym Remote Control.

    Wznawia ostatnią rozmowę z tego folderu (`--continue`), a gdy jej nie ma — zaczyna nową."""
    store = get_store()
    name = session_name()
    args = ["--remote-control", name]
    if sys.platform == "win32":  # `||` interpretuje cmd.exe, w którym startuje konsola
        args = ["--continue", *args, "||", claude_exe() or "claude", *args]
    _open_console(store.root, name, args)
    return {"ok": True, "cwd": str(store.root), "name": name}


AUTOSTART_MODES = ("", "chat", "server")


def _process_cmdlines() -> list[str]:
    if sys.platform == "win32":
        ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "Get-CimInstance Win32_Process -Filter \"Name='cmd.exe' OR Name='claude.exe' OR Name='node.exe'\" "
              "| ForEach-Object { $_.CommandLine }")
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps]
    else:
        cmd = ["ps", "-eo", "args"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                       creationflags=NO_WINDOW)
    return r.stdout.splitlines()


def remote_running(name: str) -> bool:
    """Czy rozmowa/serwer Remote Control o tej nazwie już działa (np. z poprzedniego otwarcia aplikacji)."""
    try:
        return any("remote-control" in c and name in c for c in _process_cmdlines())
    except (OSError, subprocess.TimeoutExpired):
        return False


def autostart(mode: str) -> dict | None:
    """Wywoływane przy starcie okna projektu, gdy użytkownik to włączył w ustawieniach.

    Samo uruchomienie rozmowy nie wysyła niczego do modelu — tokeny zużywa dopiero Twoja wiadomość."""
    if mode not in ("chat", "server") or not claude_exe():
        return None
    name = session_name()
    if remote_running(name):
        log.info("Remote Control „%s” już działa — nie otwieram drugiego", name)
        return {"ok": True, "already": True, "name": name}
    return open_root_chat() if mode == "chat" else open_remote_server()


def lesson_prompt(subject_id: str, kind: str, transcripts: list[str], extra: str) -> str:
    store = get_store()
    subj = store.subject(subject_id) or {"name": subject_id}
    lang = store.effective_lang(subject_id)
    folder = store.class_dir(subject_id, kind)
    tlist = "\n".join(f"- {store.root / t}" for t in transcripts) or \
        "- (brak — tym razem oprzyj lekcje na materiałach poniżej)"
    mats = materials.list_materials(store, subject_id, kind)
    mlist = "\n".join(
        f"- {store.root / m['path']}" + (f"  (tekst: {store.root / m['text_path']})" if m["text_path"] else "")
        for m in mats) or "- (brak)"
    return (
        f"/{SKILL_NAME} Przygotuj lekcje z zajęć: {subj['name']} – {get_store().form_name(subject_id, kind)}.\n\n"
        f"Przestrzeń nauki (pracuj tylko w niej): {folder}\n"
        f"Instrukcje skilla (gdyby polecenie /{SKILL_NAME} nie zadziałało, przeczytaj ten plik): {skill_path(store)}\n"
        f"Transkrypcje do opracowania:\n{tlist}\n\n"
        f"Materiały wrzucone przez studenta (folder materialy/, najnowsze pierwsze) — przejrzyj je i wykorzystaj "
        f"te, które dotyczą opracowywanych zajęć:\n{mlist}\n\n"
        f"Język zajęć: {LANGS[lang['class_language']]}; język lekcji: {LANGS[lang['study_language']]}; "
        f"terminologia: {TERMINOLOGY[lang['terminology']]}.\n"
        "Pracujesz bez rozmowy z użytkownikiem (tryb w tle): nie zadawaj pytań — jeśli MISSION.md jest pusty, "
        "zapisz roboczą misję wynikającą z przedmiotu i zaznacz w NOTES.md, że użytkownik ma ją potwierdzić. "
        "Na końcu wypisz listę utworzonych plików.\n"
        + (f"\nDodatkowe życzenia użytkownika: {extra.strip()}\n" if extra.strip() else "")
    )


def lesson_job(subject_id: str, kind: str, transcripts: list[str], extra: str = "") -> jobs.Job:
    from . import site  # noqa: PLC0415

    exe = claude_exe()
    if not exe:
        raise RuntimeError("Nie znaleziono Claude Code (polecenie `claude`).")
    store = get_store()
    ensure_class(store, subject_id, kind)
    title = "Lekcje: " + class_title(subject_id, kind)
    job = jobs._register(jobs.Job("lesson", title, {"subject": subject_id, "kind": kind,
                                                     "transcripts": transcripts}))
    prompt = lesson_prompt(subject_id, kind, transcripts, extra)

    def run(job: jobs.Job):
        # polecenie idzie przez stdin: na Windows `claude` to claude.CMD, a cmd.exe ucina
        # argumenty wieloliniowe
        cmd = [exe, "-p", "--permission-mode", "acceptEdits", "--allowedTools", LESSON_TOOLS,
               "--output-format", "stream-json", "--verbose", "--name", title]
        job.log("[polecenie]\n" + prompt)
        job.progress = None
        job.stage = "Claude pracuje…"
        final: dict = {}

        def on_line(line: str):
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                job.log(line)
                return
            t = ev.get("type")
            if t == "assistant":
                for c in ev.get("message", {}).get("content", []):
                    if c.get("type") == "text" and c.get("text", "").strip():
                        txt = c["text"].strip()
                        job.log("💬 " + txt)
                        job.stage = txt.splitlines()[0][:140]
                    elif c.get("type") == "tool_use":
                        inp = c.get("input", {})
                        target = inp.get("file_path") or inp.get("pattern") or inp.get("query") or inp.get("url") or ""
                        job.log(f"🔧 {c.get('name')} {target}")
                        job.stage = f"{c.get('name')} {Path(target).name if target else ''}".strip()
            elif t == "result":
                final.update(ev)
            jobs._changed()

        code = jobs._run_proc(job, cmd, cwd=store.root, env=clean_env(), on_line=on_line, stdin_text=prompt)
        if job.status == "cancelled":
            return
        job.result = {"text": final.get("result", ""), "cost_usd": final.get("total_cost_usd"),
                      "turns": final.get("num_turns")}
        if code != 0 or final.get("is_error") or not final:
            raise RuntimeError(final.get("result") or f"Claude zakończył się kodem {code}")
        denied = final.get("permission_denials") or []
        if denied:
            job.log(f"⚠ Odmówiono {len(denied)} narzędzi: " + ", ".join(d.get("tool_name", "?") for d in denied))

        def mark(d):
            for r in d["recordings"]:
                if r.get("transcript") in transcripts:
                    r["lessons_made"] = True

        store.update(mark)
        site.rebuild()

    return jobs.start_background(job, run)
