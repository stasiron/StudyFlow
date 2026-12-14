"""Integracja z Gemini 4+ przez Antigravity CLI (`agy`, zalogowany kontem Google użytkownika).

Odpowiednik claude_tools.py dla projektów z Ustawienia → AI = Gemini (ai.py):
- lesson_job: `agy -p` w tle, w folderze zajęć, z poleceniem skilla (domyślnie `/teach`, skill w ~/.gemini/config/skills);
- write_rules: zasady StudyFlow (gdzie zapisywać lekcje, wygląd) w ukrytym .agents/rules/studyflow.md w folderze
  zajęć — `agy` nie ma flagi „dopisz do promptu systemowego”, a ten plik czyta sam (także w CMD w panelu);
- conversations: rozmowy `agy` (id i tytuł) — do wznawiania tej samej rozmowy w CMD (terminal.py).

Bez Remote Control i bez rozmowy w dymkach — przy Gemini rozmowa to sam CMD z `agy` w panelu.

Sprawdzone na agy 1.5.13 (przykłady zdarzeń w tests/fixtures/agy): prompt tylko jako argument (`-p=<tekst>`, stdin nie
działa); `.agents/rules/*.md` z `trigger: always_on` działa także w folderze bez .git; skill z ~/.gemini/config/skills
rozwija się w -p; polecenia powłoki w -p są odrzucane automatycznie i KOŃCZĄ turę — dlatego reguła TOOLS_RULE.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from . import jobs, notes
from .claude_tools import (LESSON_HEADLESS_RULE, _lessons_state, _wrote_lesson, class_title, clean_env, context_text,
                           lesson_input, lesson_mode, safe_name)
from .media import NO_WINDOW
from .store import SUBJECTS_DIR, Store, get_store
from .workspace import ensure_class

log = logging.getLogger("studyflow.gemini")

RULES_FILE = Path(".agents") / "rules" / "studyflow.md"
RULES_MARK = "<!-- StudyFlow: plik generowany automatycznie"
# `agy -p` nie umie zapytać o zgodę: polecenie powłoki zostaje odrzucone, a tura się kończy (zwykle bez lekcji)
TOOLS_RULE = ("Narzędzia: NIE używaj run_command ani innych poleceń powłoki — w StudyFlow są wyłączone, a próba "
              "przerywa pracę. Pliki czytaj view_file / list_dir / grep_search, zapisuj write_to_file / "
              "replace_file_content, w internecie szukaj search_web i czytaj strony read_url_content.")
# uprawnienia tylko na ten jeden przebieg (`--settings` niczego nie zapisuje): czytanie stron bez pytania
LESSON_SETTINGS = {"permissions": {"allow": ["read_url(*)"]}}
MAX_ARG_CHARS = 30_000  # linia poleceń Windows ma limit 32 767 znaków — prompt idzie argumentem
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_LIST_ROW = re.compile(rf"^({_UUID})\s+[\d.]+\s+\S+\s+\d{{4}}-\d\d-\d\d \d\d:\d\d\s+\S+\s*(.*)$")

_own_ids: set[str] = set()  # rozmowy `agy -p` z lekcji — nie mylić ich z rozmową w CMD


# ---------------------------------------------------------------- program
@lru_cache(maxsize=1)
def agy_exe() -> str | None:
    """`agy.exe` — instalator Antigravity kładzie go w %LOCALAPPDATA%\\agy\\bin (już uruchomiony StudyFlow
    może mieć stary PATH, więc sprawdzamy też to miejsce)."""
    found = shutil.which("agy")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    for p in (local / "agy" / "bin" / "agy.exe", Path.home() / ".local" / "bin" / "agy"):
        if p.is_file():
            return str(p)
    return None


_status_cache: tuple[float, dict] | None = None
_models_cache: tuple[float, list[dict]] | None = None


def status(refresh: bool = False) -> dict:
    """Czy `agy` jest zainstalowany (`agy --version` nie łączy się z modelem i nie zużywa limitu)."""
    global _status_cache
    if _status_cache and not refresh and time.monotonic() - _status_cache[0] < 600:
        return _status_cache[1]
    exe = agy_exe()
    if not exe:
        return {"installed": False}
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        out = {"installed": True, "version": r.stdout.strip(), "path": exe}
    except (OSError, subprocess.TimeoutExpired):
        out = {"installed": True, "version": "?", "path": exe}
    _status_cache = (time.monotonic(), out)
    return out


def parse_models(text: str) -> list[dict]:
    """Wyjście `agy models` (id<TAB>nazwa) → modele Gemini."""
    out = []
    for line in text.splitlines():
        mid, _, name = line.strip().partition("\t")
        if mid.startswith("gemini-") and re.fullmatch(r"[a-z0-9.\-]+", mid):
            out.append({"id": mid, "name": name.strip() or mid})
    return out


def models(refresh: bool = False) -> list[dict]:
    """Modele Gemini dostępne na koncie (`agy models` pyta serwer — wynik trzymamy godzinę)."""
    global _models_cache
    if _models_cache and not refresh and time.monotonic() - _models_cache[0] < 3600:
        return _models_cache[1]
    exe = agy_exe()
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "models"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return _models_cache[1] if _models_cache else []
    found = parse_models(r.stdout)
    if found:
        _models_cache = (time.monotonic(), found)
    return found


def model_args() -> list[str]:
    m = (get_store().settings.get("gemini_model") or "").strip()
    return ["--model", m] if m and re.fullmatch(r"[a-z0-9.\-]+", m) else []


# ---------------------------------------------------------------- zasady StudyFlow (.agents/rules/studyflow.md)
def rules_text(subject_id: str | None = None) -> str:
    """Zasady dla Gemini: dane StudyFlow (wg Ustawienia → AI) + prompt bazowy do rozmowy + narzędzia."""
    st = get_store().settings
    parts = [context_text(subject_id), (st.get("chat_base_prompt") or "").strip(), TOOLS_RULE]
    body = "\n\n".join(p for p in parts if p)
    return (f"---\ntrigger: always_on\n---\n\n{RULES_MARK} przez StudyFlow — zmiany nadpisze aplikacja; "
            f"swoje zasady dopisz w osobnym pliku obok. -->\n\n{body}\n")


def _ours(path: Path) -> bool:
    try:
        return RULES_MARK in path.read_text(encoding="utf-8")[:600]
    except OSError:
        return False


def write_rules(store: Store, subject_id: str, kind: str) -> Path | None:
    """Zapisuje (albo odświeża) zasady w folderze zajęć. Plik zmieniony ręcznie (bez znacznika) zostaje."""
    path = store.class_dir(subject_id, kind) / RULES_FILE
    text = rules_text(subject_id)
    try:
        if path.exists():
            if not _ours(path):
                log.warning("Pomijam %s — plik nie pochodzi od StudyFlow", path)
                return None
            if path.read_text(encoding="utf-8") == text:
                return path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    except OSError as e:
        log.warning("Nie zapisano zasad dla Gemini (%s): %s", path, e)
        return None
    return path


def remove_rules(store: Store, subject_id: str, kind: str) -> bool:
    """Usuwa zasady wygenerowane przez StudyFlow i puste foldery po nich (.agents/rules, .agents)."""
    folder = store.class_dir(subject_id, kind)
    path = folder / RULES_FILE
    if not (path.is_file() and _ours(path)):
        return False
    try:
        path.unlink()
    except OSError as e:
        log.warning("Nie usunięto %s: %s", path, e)
        return False
    for d in (path.parent, path.parent.parent):
        try:
            d.rmdir()
        except OSError:
            break
    return True


def class_dirs(store: Store) -> list[tuple[str, str]]:
    """(przedmiot, forma) wszystkich zajęć, które mają już folder (także w archiwum)."""
    out = []
    for s in store.snapshot()["subjects"]:
        for f in s.get("forms") or []:
            if store.class_dir(s["id"], f["id"]).is_dir():
                out.append((s["id"], f["id"]))
    return out


def stray_rules(store: Store) -> list[Path]:
    """Zasady StudyFlow w folderach, których nie ma już w planie (np. usunięta forma zajęć)."""
    base = store.root / SUBJECTS_DIR
    known = {store.class_dir(s, k) for s, k in class_dirs(store)}
    return [p for p in base.glob(f"*/*/{RULES_FILE.as_posix()}") if p.parents[2] not in known and _ours(p)] \
        if base.is_dir() else []


# ---------------------------------------------------------------- skill
def skill_found(command: str, folder: Path) -> bool:
    """Czy skill z `command` jest w ~/.gemini/config/skills albo w .agents/skills folderu zajęć."""
    name = command.lstrip("/").split()[0] if command.strip("/ ") else ""
    if not name or ":" in name:
        return True
    for base in (Path.home() / ".gemini" / "config" / "skills", folder / ".agents" / "skills",
                 Path.home() / ".agents" / "skills"):
        if (base / name / "SKILL.md").is_file():
            return True
    return False


# ---------------------------------------------------------------- rozmowy agy (CMD w panelu)
def parse_conversations(text: str) -> dict[str, str]:
    """Wyjście `agy conversations list` → {id: tytuł} („-” i „(untitled)” = bez tytułu)."""
    out = {}
    for line in text.splitlines():
        m = _LIST_ROW.match(line.strip())
        if m:
            title = m.group(2).strip()
            out[m.group(1)] = "" if title in ("-", "(untitled)") else title
    return out


def conversations() -> dict[str, str] | None:
    """Zapisane rozmowy `agy` ({id: tytuł}); None, gdy nie da się ich odczytać."""
    exe = agy_exe()
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "conversations", "list", "--limit", "0"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse_conversations(r.stdout) if r.returncode == 0 else None


def new_conversation(before: set[str] | None, after: dict[str, str] | None) -> tuple[str, str] | None:
    """Rozmowa, która powstała w CMD: jedyna nowa od startu, nie licząc lekcji w tle. Gdy nowych jest kilka
    (np. agy używany równolegle gdzie indziej), nie zgadujemy — następny start zacznie nową rozmowę."""
    if before is None or after is None:
        return None
    fresh = [cid for cid in after if cid not in before and cid not in _own_ids]
    return (fresh[0], after[fresh[0]]) if len(fresh) == 1 else None


# ---------------------------------------------------------------- lekcja w tle
def _target(info: dict) -> str:
    params = info.get("parameters") or {}
    for k in ("Path", "AbsolutePath", "TargetFile", "File", "DirectoryPath", "SearchPath", "query", "Query",
              "Url", "url", "Pattern", "CommandLine"):
        if isinstance(params.get(k), str) and params[k]:
            return params[k]
    return ""


MEDIA_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".bmp", ".tif", ".tiff"}


class EventReader:
    """Zdarzenia `agy --output-format stream-json` → dziennik zadania (job.log / job.stage) i wynik."""

    def __init__(self, job: jobs.Job):
        self.job = job
        self.final: dict = {}
        self.conversation = ""
        self._text: dict[int, str] = {}
        self.media: list[str] = []  # otwarte PDF-y i obrazy (agy wysyła je do API jako załączniki)

    def line(self, line: str):
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            if line.strip():
                self.job.log(line.rstrip())
            return
        kind = ev.get("event")
        if kind == "init":
            self.conversation = ev.get("conversation_id") or ""
            if self.conversation:
                _own_ids.add(self.conversation)
        elif kind == "step_update":
            self._step(ev.get("step_update") or {})
        elif kind == "result":
            self.final.update(ev.get("result") or {})
        jobs._changed()

    def _step(self, s: dict):
        job, state = self.job, s.get("state")
        if s.get("step_type") == "agent_response":
            i = s.get("step_index", -1)
            self._text[i] = self._text.get(i, "") + (s.get("text_delta") or "")
            if state == "DONE" and self._text.get(i, "").strip():
                txt = self._text.pop(i).strip()
                job.log("💬 " + txt)
                job.stage = txt.splitlines()[0][:140]
        elif s.get("step_type") == "tool":
            name = s.get("tool_name") or (s.get("tool_info") or {}).get("name") or "?"
            target = _target(s.get("tool_info") or {})
            if state == "ACTIVE":
                if target and Path(target).suffix.lower() in MEDIA_SUFFIXES and target not in self.media:
                    self.media.append(target)
                job.log(f"🔧 {name} {target}".rstrip())
                job.stage = f"{name} {Path(target).name if target else ''}".strip()[:140]
            elif state == "ERROR":
                err = ((s.get("tool_info") or {}).get("error") or {}).get("message") or "błąd"
                job.log(f"⚠ {name}: {' '.join(err.split())[:300]}")

    def error_text(self, code: int) -> str:
        """Błąd tury dla ucznia. API Gemini odrzuca niektóre PDF-y (np. eksport z PowerPointa 2010) — błąd
        przerywa całą lekcję, więc mówimy, które pliki właśnie były otwierane i co z nimi zrobić."""
        err = self.final.get("error") or f"Gemini zakończył się kodem {code}"
        if "media data" in err and self.media:
            names = ", ".join(Path(m).name for m in self.media[-3:])
            err = (f"Gemini nie przyjął jednego z plików materiałów ({names}). Zapisz go ponownie jako PDF "
                   "(np. Drukuj → Microsoft Print to PDF) albo przenieś poza materialy/, albo w „Dodatkowe życzenia” "
                   f"napisz, żeby go pominął. Szczegóły: {err}")
        return err

    def tokens(self) -> dict | None:
        u = self.final.get("usage") or {}
        if not u:
            return None
        return {"total": u.get("total_tokens"), "input": u.get("input_tokens"), "output": u.get("output_tokens"),
                "thinking": u.get("thinking_tokens"), "cached": u.get("cache_read_tokens")}


def lesson_prompt(subject_id: str, kind: str, transcripts: list[str], extra: str = "", feedback: str = "",
                  store: Store | None = None) -> str:
    """Całe polecenie dla `agy -p` (jeden argument): skill + transkrypcje + notatki + reguły lekcji w tle.
    Dane StudyFlow (gdzie zapisywać, wygląd) Gemini czyta z .agents/rules/studyflow.md."""
    store = store or get_store()
    blocks = [lesson_input(extra, feedback)]
    if transcripts:
        blocks.append("Transkrypcje, z których zrobić tę lekcję (wybrane przez ucznia):\n"
                      + "\n".join(f"- {store.root / t}" for t in transcripts))
    base = (store.settings.get("lesson_base_prompt") or "").strip()
    rules = "\n".join(x for x in (base, LESSON_HEADLESS_RULE, TOOLS_RULE) if x)
    ctx = notes.for_claude(subject_id, kind, store)
    if ctx and sum(map(len, blocks)) + len(ctx) + len(rules) > MAX_ARG_CHARS:
        ctx = f"Notatki ucznia są w pliku {notes.NOTES_FILE} w tym folderze — przeczytaj je."
    if ctx:
        blocks.append(ctx)
    blocks.append(rules)
    return "\n\n".join(blocks)[:MAX_ARG_CHARS]


def workspace_args(root) -> list[str]:
    """Folder projektu w obszarze roboczym agy: bez tego `agy -p` odmawia odczytu np. _assets/lekcja.css
    (folder zajęć jest 3 poziomy niżej) i kończy turę. Wzorce ścieżek w `permissions.allow` (read_file(C:\\x\\**))
    agy 1.5 nie dopasowuje — działa tylko `--add-dir`, ograniczony do tego projektu."""
    return ["--add-dir", str(root)] if root else []


def lesson_cmd(exe: str, prompt: str, root=None) -> list[str]:
    # `-p=<tekst>`: przy `-p <tekst>` tekst zaczynający się od „-” agy wziąłby za opcję
    return [exe, "--output-format", "stream-json", "--mode", "accept-edits", *model_args(), *workspace_args(root),
            "--settings", json.dumps(LESSON_SETTINGS), f"--print={prompt}"]


def denied_reason(denied: list[dict]) -> str:
    """Dlaczego agy przerwał turę — z `denied_actions` wyniku (np. {action: command} albo {action: read_file})."""
    if not denied:
        return ""
    if any(d.get("action") == "command" for d in denied):
        return " (próbował uruchomić polecenie powłoki — w StudyFlow jest wyłączone)"
    names = ", ".join(sorted({d.get("action") or d.get("display_name") or "?" for d in denied}))
    return f" (agy w tle nie pozwolił na: {names})"


def lesson_job(subject_id: str, kind: str, transcripts: list[str], extra: str = "",
               next_n: str | None = None, feedback: str = "", meta: dict | None = None) -> jobs.Job:
    from . import site  # noqa: PLC0415

    exe = agy_exe()
    if not exe:
        raise RuntimeError("Nie znaleziono Antigravity CLI (polecenie `agy`). Ustawienia → AI pokażą, jak go zainstalować.")
    store = get_store()
    folder = ensure_class(store, subject_id, kind)
    mode = lesson_mode(subject_id, kind, next_n)
    title = safe_name((f"Lekcja {next_n}: " if next_n else "Lekcja: ") + class_title(subject_id, kind))
    job = jobs._register(jobs.Job("lesson", title, {"subject": subject_id, "kind": kind, "mode": mode,
                                                     "transcripts": transcripts, "provider": "gemini",
                                                     **(meta or {})}))
    prompt = lesson_prompt(subject_id, kind, transcripts, extra, feedback, store)
    command = lesson_input(extra, feedback)

    def run(job: jobs.Job):
        write_rules(store, subject_id, kind)
        job.log("[polecenie]\n" + command + (f"\n(+ {len(transcripts)} wybranych transkrypcji)" if transcripts else ""))
        if not skill_found(command, folder):
            job.log(f"⚠ Nie widzę skilla {command.split()[0]} w ~/.gemini/config/skills — skopiuj go tam albo ustaw "
                    "inny w Ustawienia → AI.")
        job.progress = None
        job.set_stage("Gemini pracuje…")
        before = _lessons_state(folder)
        reader = EventReader(job)
        cmd = lesson_cmd(exe, prompt, store.root)
        code = jobs._run_proc(job, cmd, cwd=folder, env=clean_env(), on_line=reader.line)
        if job.status == "cancelled":
            return
        final = reader.final
        job.result = {"text": final.get("response", ""), "tokens": reader.tokens(), "turns": final.get("num_turns"),
                      "provider": "gemini"}
        if code != 0 or final.get("status") not in (None, "SUCCESS") or not final:
            raise RuntimeError(reader.error_text(code))
        denied = final.get("denied_actions") or []
        if denied:
            job.log(f"⚠ Odmówiono {len(denied)} działań: " + ", ".join(d.get("action", "?") for d in denied))
        if not _wrote_lesson(folder, before):
            said = " ".join((final.get("response") or "").split())
            why = denied_reason(denied)
            raise RuntimeError("Gemini nie zapisał lekcji" + why + (f". Napisał: {said[:400]}" if said else "."))

        def mark(d):
            for r in d["recordings"]:
                if r.get("transcript") in transcripts:
                    r["lessons_made"] = True

        store.update(mark)
        site.rebuild()

    return jobs.start_background(job, run)
