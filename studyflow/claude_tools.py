"""Integracja z Claude Code (oficjalny `claude` CLI zalogowany kontem użytkownika).

- open_terminal: okno konsoli z `claude --remote-control "<nazwa>"` w folderze zajęć —
  piszesz ręcznie, ta sama rozmowa jest widoczna w aplikacji Claude na telefonie.
- open_remote_server: okno z `claude remote-control` w folderze danych — z telefonu
  zaczynasz wiele rozmów naraz.
- lesson_job: `claude -p` w tle, w folderze zajęć, z samym poleceniem skilla (domyślnie `/teach`) — bez
  promptu StudyFlow. Prompt bazowy (Ustawienia → Claude) dokleja się tylko, gdy go wpiszesz.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from functools import lru_cache
from pathlib import Path

from . import jobs, notes
from .media import NO_WINDOW
from .config import active_project
from .store import LANGS, PL_ONLY_RULE, TERMINOLOGY, get_store
from .site import COURSE_FILE
from .workspace import ensure_class

log = logging.getLogger("studyflow.claude")

LESSON_TOOLS = "Read,Write,Edit,Glob,Grep,WebSearch,WebFetch"
DEFAULT_LESSON_COMMAND = "/teach"

# Dane dla Claude (lekcje i rozmowa): gdzie zapisywać, żeby lekcja była w panelu i na stronie nauki, i jak ma
# wyglądać. Absolutne minimum — bez pedagogiki i bez informacji o przedmiocie. Widoczne w Ustawienia → Claude.
# Bez cudzysłowów, %, ^ i ! (idzie jedną linią przez cmd.exe), dlatego atrybuty HTML bez cudzysłowów.
STUDYFLOW_INFO = """StudyFlow — gdzie zapisywać, żeby było widać w panelu i na stronie nauki:
- Bieżący folder to folder tych zajęć. Lekcje: lessons/NNNN-nazwa.html (NNNN = kolejny numer, np. 0003). Ściągi: reference/nazwa.html. Postępy: learning-records/, notatki: NOTES.md.
- Panel i strona biorą nazwę lekcji z <title>, a datę zajęć (do grupowania po dniach) z <meta name=studyflow-source content=RRRR-MM-DD>.
- Wygląd StudyFlow: w <head> <link rel=stylesheet href=../../../../_assets/lekcja.css>, treść w <main>, na górze <header class=lesson-head> z <div class=kicker> i <h1>. Ramki: div.goal, div.key, div.warn, div.ask (nagłówek w <span class=box-title>). Wzory: KaTeX z CDN + ../../../../_assets/math.js. Ćwiczenia: ../../../../_assets/quiz.js (div.quiz > div.q data-answer=nr od 0 > p.q-prompt, div.q-options z przyciskami, div.q-explain), check.js (div.check data-answer data-tol), checklist.js (ol.checklist data-id).
- Plan kursu (opcjonalnie): kurs.json = {title, lessons: [{n, title, goal, file, done}]} — file to nazwa pliku z lessons/ albo null; panel pokazuje go jako spis lekcji.
- Notatki ucznia (fakty: termin zaliczenia, zakres, cele): KONTEKST.md — czytaj, nie zmieniaj.
- Nie zmieniaj index.html, kurs.js, _assets/ ani studyflow.json — StudyFlow je przebudowuje."""

# Tylko dla „Zrób lekcję” (claude -p w tle) = szybka lekcja: zero pytań, zawsze lekcja. Pytać może tylko rozmowa.
# Dodawane zawsze, niezależnie od przełączników w Ustawienia → Claude.
LESSON_HEADLESS_RULE = ("To jest szybka lekcja w tle: NIE zadawaj uczniowi żadnych pytań i nie czekaj na odpowiedzi — "
                        "nikt ich nie przeczyta. Zawsze zrób i zapisz lekcję w lessons/, nieważne czego brakuje "
                        "(cel, termin zaliczenia, pliki): przyjmij rozsądne założenia i krótko wypisz je w lekcji. "
                        "Bez nowego pliku w lessons/ zadanie jest nieudane.")


@lru_cache(maxsize=1)
def claude_exe() -> str | None:
    """Polecenie `claude`. Instalator dopisuje je do PATH, ale już uruchomiony StudyFlow widzi stary PATH —
    dlatego sprawdzamy też miejsca, w które instalują je instalator (~/.local/bin) i npm."""
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    names = ("claude.exe", "claude.cmd") if sys.platform == "win32" else ("claude",)
    for folder in (home / ".local" / "bin", appdata / "npm"):
        for name in names:
            if (folder / name).exists():
                return str(folder / name)
    return None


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


def status(refresh: bool = False) -> dict:
    """Czy Claude Code jest zainstalowany. `claude --version` tylko wypisuje numer wersji — nie łączy się
    z modelem i nie zużywa tokenów; wynik i tak trzymamy 10 minut, żeby nie uruchamiać procesu co 30 s."""
    global _status_cache
    if _status_cache and not refresh and time.monotonic() - _status_cache[0] < 600:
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


# ---------------------------------------------------------------- nazwy w linii poleceń
# Konsola to `cmd /k claude …` (albo `wt … cmd /k …`), a na Windows `claude` bywa też claude.cmd — wtedy argumenty
# czyta cmd.exe. Nazwy przedmiotów, form i projektu wpisuje użytkownik (albo przychodzą ze studyflow.json w folderze
# projektu), więc do linii poleceń idą tylko bezpieczne znaki: & | < > ^ % ! " ; ( ) i nowe linie cmd.exe lub wt
# wzięłyby za polecenia, a wiodący „-” claude wziąłby za opcję.
_SAFE_PUNCT = set(" .:+#@-_")
_SAFE_LETTERS = {"Lu", "Ll", "Lt", "Nd"}  # bez Lm itp.: Windows zamienia niektóre na " przy kodowaniu ANSI
_CMD_META = re.compile(r'[&|<>^%!";\r\n]')


def safe_name(text: str, fallback: str = "StudyFlow") -> str:
    """Nazwa do linii poleceń: litery, cyfry, spacje i . : + # @ - _ (inne znaki → „-”), bez wiodącego „-”."""
    out = "".join(ch if ch in _SAFE_PUNCT or (ch.isalnum() and (ch.isascii() or unicodedata.category(ch) in
                                                                  _SAFE_LETTERS)) else "-" for ch in text or "")
    out = " ".join(out.split()).lstrip("-.: ")
    return out[:120].rstrip() or fallback


def _check_args(exe: str, args: list[str]) -> None:
    """Ostatnia linia obrony: żaden argument dla cmd.exe nie może zawierać jego znaków specjalnych
    (poza świadomym `||` w open_root_chat)."""
    for a in args:
        if a not in ("||", exe) and _CMD_META.search(a):
            raise RuntimeError(f"Niedozwolone znaki w poleceniu dla konsoli: {a[:60]!r}")


def _wt_escape(text: str) -> str:
    return text.replace(";", "\\;")  # wt dzieli polecenia na „;”


def _open_console(cwd: Path, title: str, args: list[str]) -> None:
    exe = claude_exe()
    if not exe:
        raise RuntimeError("Nie znaleziono Claude Code (polecenie `claude`). Zainstaluj: https://claude.com/claude-code")
    env = clean_env()
    if sys.platform == "win32":
        _check_args(exe, args)
        wt = shutil.which("wt")
        if wt:
            subprocess.Popen([wt, "-w", "new", "new-tab", "--title", _wt_escape(title), "-d", _wt_escape(str(cwd)),
                              "cmd", "/k", exe, *args], env=env)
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


GEMINI_NO_REMOTE = ("Ten projekt używa Gemini — rozmowy z telefonu (Remote Control) działają tylko z Claude. "
                    "Rozmawiaj w oknie rozmowy przy zajęciach.")


def _require_claude() -> None:
    """Remote Control i okna konsoli z `claude` tylko w projektach z Claude (Ustawienia → AI)."""
    if get_store().settings.get("ai_provider") == "gemini":
        raise RuntimeError(GEMINI_NO_REMOTE)


def class_title(subject_id: str, kind: str) -> str:
    subj = get_store().subject(subject_id) or {"name": subject_id}
    form = safe_name(get_store().form_name(subject_id, kind), kind)
    return safe_name(f"{safe_name(subj['name'], subject_id)} - {form}")  # zwykły myślnik: bezpieczny w cmd.exe


def open_terminal(subject_id: str, kind: str) -> dict:
    _require_claude()
    store = get_store()
    folder = ensure_class(store, subject_id, kind)
    title = class_title(subject_id, kind)
    _open_console(folder, title, ["--remote-control", title])
    return {"ok": True, "cwd": str(folder), "name": title}


def subject_title(subject_id: str) -> str:
    subj = get_store().subject(subject_id) or {"name": subject_id}
    return safe_name(f"{safe_name(subj['name'], subject_id)} - cały przedmiot")


def open_subject_terminal(subject_id: str) -> dict:
    """Rozmowa z Remote Control w folderze przedmiotu (wszystkie formy zajęć naraz) — z panelu sterowania."""
    _require_claude()
    store = get_store()
    if not store.subject(subject_id):
        raise RuntimeError("Nie ma takiego przedmiotu")
    folder = store.subject_dir(subject_id)
    folder.mkdir(parents=True, exist_ok=True)
    title = subject_title(subject_id)
    _open_console(folder, title, ["--remote-control", title])
    return {"ok": True, "cwd": str(folder), "name": title}


def session_name() -> str:
    """Nazwa rozmowy/serwera Remote Control tego projektu (widoczna w aplikacji Claude na telefonie)."""
    proj = active_project()
    return safe_name(f"StudyFlow - {safe_name(proj['name'], 'projekt')}") if proj else "StudyFlow"


def open_remote_server() -> dict:
    """Serwer Remote Control w folderze nauki: z telefonu zaczynasz dowolnie wiele nowych rozmów."""
    _require_claude()
    store = get_store()
    name = session_name()
    _open_console(store.root, name + " (Remote)", ["remote-control", "--name", name,
                                                   "--permission-mode", "acceptEdits"])
    return {"ok": True, "cwd": str(store.root), "name": name}


def open_root_chat() -> dict:
    """Rozmowa z Claude w folderze nauki (wszystkie przedmioty) z włączonym Remote Control.

    Wznawia ostatnią rozmowę z tego folderu (`--continue`), a gdy jej nie ma — zaczyna nową."""
    _require_claude()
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


def _runs(cmdline: str, name: str) -> bool:
    """Czy w poleceniu jest rozmowa/serwer Remote Control dokładnie o tej nazwie
    („Fizyka - cały przedmiot” nie pasuje do „Fizyka - cały przedmiot 2”)."""
    if "remote-control" not in cmdline:
        return False
    n = re.escape(name)
    return re.search(rf'(?:--remote-control|--name)\s+(?:"{n}"|{n}(?=\s|$))', cmdline) is not None


def running_sessions(names: list[str]) -> set[str]:
    """Które z podanych rozmów Remote Control już działają — jedno odczytanie listy procesów dla wszystkich."""
    try:
        lines = _process_cmdlines()
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {n for n in names if any(_runs(c, n) for c in lines)}


def remote_running(name: str) -> bool:
    """Czy rozmowa/serwer Remote Control o tej nazwie już działa (np. z poprzedniego otwarcia aplikacji)."""
    return bool(running_sessions([name]))


def autostart(mode: str) -> dict | None:
    """Wywoływane przy starcie okna projektu, gdy użytkownik to włączył w ustawieniach.

    Samo uruchomienie rozmowy nie wysyła niczego do modelu — tokeny zużywa dopiero Twoja wiadomość."""
    if mode not in ("chat", "server") or not claude_exe() or get_store().settings.get("ai_provider") == "gemini":
        return None
    name = session_name()
    if remote_running(name):
        log.info("Remote Control „%s” już działa — nie otwieram drugiego", name)
        return {"ok": True, "already": True, "name": name}
    return open_root_chat() if mode == "chat" else open_remote_server()


def lesson_mode(subject_id: str, kind: str, next_n: str | None) -> str:
    """plan — pierwszy raz: plan kursu + lekcja 1; extend — nowe zajęcia dopisane do planu;
    next — jedna kolejna lekcja z planu, po feedbacku z poprzedniej."""
    if next_n:
        return "next"
    folder = get_store().class_dir(subject_id, kind)
    return "extend" if (folder / COURSE_FILE).is_file() else "plan"


def flat_prompt(text: str) -> str:
    """Prompt w jednej linii, bez znaków specjalnych cmd.exe — na Windows `claude` to claude.cmd, a cmd.exe ucina
    argumenty wieloliniowe i rozwija %ZMIENNE% (dotyczy --append-system-prompt)."""
    flat = " ".join(ln.strip() for ln in (text or "").splitlines() if ln.strip())
    for ch in '%^"!':
        flat = flat.replace(ch, "")
    # bez spacji subprocess nie ujmie argumentu w cudzysłów, a wtedy cmd.exe wykonałby np. „a&calc”
    if " " not in flat and "\t" not in flat:
        flat = re.sub(r"[&|<>]", "", flat)
    return flat


def lang_info(subject_id: str | None = None) -> str:
    """Język nauki i terminologia (z ustawień przedmiotu albo globalnych) — jako dane, bez instrukcji."""
    lang = get_store().effective_lang(subject_id)
    text = (f"Język nauki: {LANGS.get(lang['study_language'], lang['study_language'])}; "
            f"terminy: {TERMINOLOGY.get(lang['terminology'], lang['terminology'])}.")
    return text + (" " + PL_ONLY_RULE if lang["terminology"] == "pl-only" else "")


def context_text(subject_id: str | None = None) -> str:
    """Dane StudyFlow dla Claude według przełączników w Ustawienia → Claude (oba domyślnie włączone)."""
    st = get_store().settings
    parts = []
    if st.get("claude_site_info", True):
        parts.append(STUDYFLOW_INFO)
    if st.get("claude_lang_info", True):
        parts.append(lang_info(subject_id))
    return "\n".join(parts)


def base_prompt_args(key: str, subject_id: str | None = None, always: str = "") -> list[str]:
    """`--append-system-prompt`: dane StudyFlow (context_text) + prompt bazowy z ustawień (lesson_base_prompt /
    chat_base_prompt, domyślnie pusty) + `always` (niezależnie od ustawień). Gdy wszystko puste — nic nie dodajemy."""
    text = flat_prompt("\n".join((context_text(subject_id), get_store().settings.get(key) or "", always)))
    return ["--append-system-prompt", text] if text else []


def lesson_command() -> str:
    """Polecenie skilla, który robi lekcję (Ustawienia → Claude), domyślnie /teach."""
    cmd = (get_store().settings.get("lesson_command") or "").strip() or DEFAULT_LESSON_COMMAND
    return cmd if cmd.startswith("/") else "/" + cmd


def skill_found(command: str, folder: Path) -> bool:
    """Czy skill z `command` jest w ~/.claude albo w folderze zajęć (skilli z wtyczek tu nie sprawdzamy)."""
    name = command.lstrip("/").split()[0] if command.strip("/ ") else ""
    if not name or ":" in name:
        return True
    for base in (Path.home() / ".claude", folder / ".claude"):
        if (base / "skills" / name / "SKILL.md").is_file() or (base / "commands" / f"{name}.md").is_file():
            return True
    return False


def lesson_input(extra: str = "", feedback: str = "") -> str:
    """Co dostaje `claude -p`: samo polecenie skilla + to, co sam(a) wpisałeś (feedback, życzenia)."""
    args = " ".join(t.strip() for t in (feedback, extra) if t and t.strip())
    return f"{lesson_command()} {args}".strip()


def _lessons_state(folder: Path) -> dict[str, float]:
    """Lekcje w lessons/ i ich czasy zmiany — zdjęcie przed pracą Claude, do porównania po niej."""
    try:
        return {p.name: p.stat().st_mtime for p in (folder / "lessons").glob("*.html")}
    except OSError:
        return {}


def _wrote_lesson(folder: Path, before: dict[str, float]) -> bool:
    """Czy w lessons/ jest nowa lekcja albo zmieniona treść którejś (ściąga w reference/ się nie liczy)."""
    return any(before.get(name) != mtime for name, mtime in _lessons_state(folder).items())


def lesson_job(subject_id: str, kind: str, transcripts: list[str], extra: str = "",
               next_n: str | None = None, feedback: str = "", meta: dict | None = None) -> jobs.Job:
    from . import site  # noqa: PLC0415

    exe = claude_exe()
    if not exe:
        raise RuntimeError("Nie znaleziono Claude Code (polecenie `claude`).")
    store = get_store()
    folder = ensure_class(store, subject_id, kind)
    mode = lesson_mode(subject_id, kind, next_n)
    # next_n pochodzi z kurs.json (pisze go Claude) — też przez safe_name, bo tytuł idzie do `claude --name`
    title = safe_name((f"Lekcja {next_n}: " if next_n else "Lekcja: ") + class_title(subject_id, kind))
    job = jobs._register(jobs.Job("lesson", title, {"subject": subject_id, "kind": kind, "mode": mode,
                                                     "transcripts": transcripts, **(meta or {})}))
    prompt = lesson_input(extra, feedback)
    # przez stdin (linia poleceń cmd.exe ma limit ~8 tys. znaków): wybrane nagrania i notatki ucznia
    blocks = [prompt]
    if transcripts:
        blocks.append("Transkrypcje, z których zrobić tę lekcję (wybrane przez ucznia):\n"
                      + "\n".join(f"- {store.root / t}" for t in transcripts))
    context = notes.for_claude(subject_id, kind, store)
    if context:
        blocks.append(context)
    stdin_text = "\n\n".join(blocks)

    def run(job: jobs.Job):
        # polecenie idzie przez stdin: na Windows `claude` to claude.CMD, a cmd.exe ucina
        # argumenty wieloliniowe
        cmd = [exe, "-p", "--permission-mode", "acceptEdits", "--allowedTools", LESSON_TOOLS,
               "--output-format", "stream-json", "--verbose", "--name", title, *base_prompt_args("lesson_base_prompt", subject_id, LESSON_HEADLESS_RULE)]
        job.log("[polecenie]\n" + prompt
                + (f"\n(+ {len(transcripts)} wybranych transkrypcji)" if transcripts else "")
                + (f"\n(+ notatki ucznia z {notes.NOTES_FILE})" if context else ""))
        if not skill_found(prompt, folder):
            job.log(f"⚠ Nie widzę skilla {prompt.split()[0]} w ~/.claude/skills — jeśli go nie masz, ustaw inny "
                    "w Ustawienia → Claude.")
        job.progress = None
        job.set_stage("Claude pracuje…")
        before = _lessons_state(folder)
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

        code = jobs._run_proc(job, cmd, cwd=folder, env=clean_env(), on_line=on_line, stdin_text=stdin_text)
        if job.status == "cancelled":
            return
        job.result = {"text": final.get("result", ""), "cost_usd": final.get("total_cost_usd"),
                      "turns": final.get("num_turns")}
        if code != 0 or final.get("is_error") or not final:
            raise RuntimeError(final.get("result") or f"Claude zakończył się kodem {code}")
        denied = final.get("permission_denials") or []
        if denied:
            job.log(f"⚠ Odmówiono {len(denied)} narzędzi: " + ", ".join(d.get("tool_name", "?") for d in denied))
        if not _wrote_lesson(folder, before):
            # Claude skończył bez lekcji (np. samymi pytaniami) — to nie sukces; nagranie zostaje „nowe”
            said = " ".join((final.get("result") or "").split())
            raise RuntimeError("Claude nie zapisał lekcji" + (f". Napisał: {said[:400]}" if said else "."))

        def mark(d):
            for r in d["recordings"]:
                if r.get("transcript") in transcripts:
                    r["lessons_made"] = True

        store.update(mark)
        site.rebuild()

    return jobs.start_background(job, run)
