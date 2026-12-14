"""Prawdziwy CMD w oknie rozmowy (Ustawienia → Claude → Wygląd rozmowy: „obok siebie” albo „sama konsola”).

Pseudokonsola Windows (ConPTY przez pywinpty) z Claude Code w folderze zajęć — ta sama rozmowa (sesja) co w czacie.
Piszesz w niej natywnie, jak w zwykłym CMD; po /exit zostaje cmd.exe w tym folderze. Panel (xterm.js) dostaje wyjście
przez SSE, a klawisze wysyła POST-ami.

Czat po lewej czyta zapis rozmowy Claude Code (~/.claude/projects/<folder>/<sesja>.jsonl) i pokazuje go w dymkach
(Chat.handle_transcript). Wiadomość wpisana w czacie trafia do tego samego Claude jako wklejony tekst + Enter.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import chat, gemini_tools
from .claude_tools import base_prompt_args, claude_exe, class_title, clean_env
from .media import NO_WINDOW
from .store import get_store
from .workspace import ensure_class

log = logging.getLogger("studyflow.terminal")

BUFFER_CHARS = 400_000     # tyle wyjścia pamiętamy, żeby po odświeżeniu panelu odtworzyć ekran
TAIL_POLL_S = 0.4
READY_QUIET_S = 0.8        # Claude gotowy na wklejenie: coś już wypisał i od tej chwili jest cisza
READY_TIMEOUT_S = 20
IDLE_CLOSE_S = chat.IDLE_CLOSE_S  # nikt nie patrzy i nic się nie dzieje → CMD z Claude się zamyka (wróci po otwarciu)
SCREEN_CHARS = 20_000      # tyle wyjścia od startu Claude / ostatniego klawisza sprawdzamy pod kątem okienek startowych

# Okienka Claude Code przy starcie, w które nie wolno wklejać wiadomości (Enter by je zatwierdził): zaufanie
# do folderu, logowanie, wybór motywu. Porównanie bez spacji — ConPTY zamienia spacje na ruchy kursora.
_DIALOGS = re.compile(r"trustthisfolder|trustthefilesinthisfolder|projectyoucreatedoroneyoutrust|"
                      r"selectloginmethod|choosethetextstyle")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")


def _screen_text(raw: str) -> str:
    """Wyjście konsoli bez sekwencji sterujących i bez białych znaków, małymi literami."""
    return re.sub(r"\s+", "", _ANSI.sub(" ", raw)).lower()


def dialog_pending(raw: str) -> bool:
    return bool(_DIALOGS.search(_screen_text(raw)))

try:
    import winpty  # type: ignore[import-not-found]
except ImportError:  # inne systemy albo brak pakietu — zostaje zwykły czat
    winpty = None

_terms: dict[str, "Term"] = {}
_lock = threading.Lock()


def available() -> bool:
    return winpty is not None and sys.platform == "win32"


def _exe_for_pty(exe: str) -> tuple[str, bool]:
    """Program do uruchomienia bez cmd.exe. npm instaluje `claude.cmd`, który tylko woła prawdziwy claude.exe
    z node_modules — uruchamiamy go wprost, bo przez cmd.exe znaki < > & w prompcie systemowym byłyby poleceniami.
    Zwraca (program, czy_bezpieczny_dla_dowolnych_argumentów)."""
    p = Path(exe)
    if p.suffix.lower() in (".cmd", ".bat"):
        inner = p.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if inner.is_file():
            return str(inner), True
        return exe, False
    return exe, True


class Term:
    def __init__(self, c: chat.Chat):
        self.chat = c
        self.proc = None                 # winpty.PtyProcess
        self.phase = ""                  # "claude" | "cmd" | "" (zakończony)
        self.buf = ""
        self.subs: list[queue.Queue] = []
        self.size = (30, 100)            # (wiersze, kolumny)
        self.last_out = 0.0
        self.started_at = 0.0
        self.last_active = time.monotonic()  # ostatnie wyjście, klawisz albo koniec podglądu w panelu
        self.booted = False              # Claude po starcie narysował okno i ucichł — dalej wklejamy od razu
        self.screen = ""                 # wyjście od startu Claude albo od ostatniego klawisza (okienka startowe)
        self.lock = threading.RLock()
        self._paste_lock = threading.Lock()
        self._tail_stop = threading.Event()
        self._tail: threading.Thread | None = None
        self._known: set[str] | None = None  # Gemini: rozmowy agy sprzed startu nowej rozmowy w CMD

    # ---------- wyjście do panelu
    def _out(self, data: str):
        with self.lock:
            self.buf = (self.buf + data)[-BUFFER_CHARS:]
            self.screen = (self.screen + data)[-SCREEN_CHARS:]
            self.last_out = self.last_active = time.monotonic()
            for q in list(self.subs):
                try:
                    q.put_nowait({"type": "out", "data": data})
                except queue.Full:
                    pass

    def _event(self, ev: dict):
        for q in list(self.subs):
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass

    def alive(self) -> bool:
        return bool(self.proc) and self.proc.isalive()

    # ---------- procesy
    def start(self, rows: int | None = None, cols: int | None = None):
        """Claude Code w pseudokonsoli (jeśli jeszcze nie działa). Proces rozmowy w tle (claude -p) się zamyka —
        jedna sesja nie może mieć dwóch Claude naraz."""
        if not available():
            raise RuntimeError("Wbudowany CMD działa tylko na Windows (brak pakietu pywinpty).")
        if rows and cols:
            self.size = (max(5, int(rows)), max(20, int(cols)))
        with self.lock:
            if self.alive():
                self.resize(*self.size)
                return
            self._spawn_claude()

    def _spawn_claude(self):
        """Wołane z self.lock. Kolejność blokad zawsze Term → Chat (Chat.send nie trzyma swojej, wołając Term)."""
        if not available():
            raise RuntimeError("Wbudowany CMD działa tylko na Windows (brak pakietu pywinpty).")
        c = self.chat
        why = c.read_only()
        if why:
            raise RuntimeError(why)
        if c.provider == "gemini":
            self._spawn_gemini()
            return
        exe = claude_exe()
        if not exe:
            raise RuntimeError("Nie znaleziono Claude Code (polecenie `claude`). Ustawienia → Claude pokażą, jak go zainstalować.")
        if not chat.server_port:
            raise RuntimeError("Panel StudyFlow nie zna jeszcze swojego portu — odśwież okno.")
        if c.proc:
            c.stop()
        folder = ensure_class(get_store(), c.subject, c.kind)
        prog, safe = _exe_for_pty(exe)
        # Jak czat `claude -p`: bez Bash i tylko mostek StudyFlow z MCP. AskUserQuestion zostaje — w CMD
        # odpowiada się na nie natywnie.
        args = [*c._session_args(), "--permission-mode", "acceptEdits", "--allowedTools", chat.CHAT_TOOLS,
                "--disallowedTools", "Bash", "--mcp-config", str(c._mcp_config()), "--strict-mcp-config",
                "--name", class_title(c.subject, c.kind)]
        if safe:
            args += base_prompt_args("chat_base_prompt", c.subject)
        else:  # przez claude.cmd prompt systemowy z < > & nie przejdzie bezpiecznie — wtedy bez niego
            log.warning("Rozmowa %s: Claude Code przez %s — CMD bez promptu bazowego StudyFlow", c.id, Path(exe).name)
        env = clean_env()
        env["MCP_TOOL_TIMEOUT"] = str(2 * 3600 * 1000)
        self.started_at = time.monotonic()
        self.booted, self.screen = False, ""
        try:
            self._spawn([prog, *args], folder, env, "claude")
        except Exception as e:  # noqa: BLE001 — pywinpty zgłasza różne wyjątki
            log.exception("Start Claude w CMD")
            raise RuntimeError(f"Nie udało się uruchomić CMD z Claude: {e}") from None
        self._start_tail()
        log.info("Rozmowa %s: Claude w CMD (%s)", c.id, "wznowienie" if "--resume" in args else "nowa")

    def _spawn_gemini(self):
        """Antigravity CLI (`agy`) z modelem Gemini w pseudokonsoli. Zasady StudyFlow czyta sam z
        .agents/rules/studyflow.md; bez MCP i bez dymków (zapisu rozmowy agy — bazy SQLite — nie czytamy).
        Faza zostaje "claude" (= AI pracuje w CMD) — tak samo działa Esc, /exit i „Uruchom”."""
        c = self.chat
        exe = gemini_tools.agy_exe()
        if not exe:
            raise RuntimeError("Nie znaleziono Antigravity CLI (polecenie `agy`). Ustawienia → AI pokażą, jak go zainstalować.")
        store = get_store()
        folder = ensure_class(store, c.subject, c.kind)
        gemini_tools.write_rules(store, c.subject, c.kind)
        self.resolve_conversation()
        args = ["--mode", "accept-edits", *gemini_tools.model_args(), *gemini_tools.workspace_args(store.root)]
        if c.started and c.session:
            args = ["--conversation", c.session, *args]
            self._known = None
        else:  # nowa rozmowa: jej id poznamy po fakcie (resolve_conversation)
            self._known = set(gemini_tools.conversations() or {}) or None
        self.started_at = time.monotonic()
        self.booted, self.screen = False, ""
        try:
            self._spawn([exe, *args], folder, clean_env(), "claude")
        except Exception as e:  # noqa: BLE001 — pywinpty zgłasza różne wyjątki
            log.exception("Start Gemini w CMD")
            raise RuntimeError(f"Nie udało się uruchomić CMD z Gemini: {e}") from None
        log.info("Rozmowa %s: Gemini w CMD (%s)", c.id, "wznowienie" if "--conversation" in args else "nowa")

    def resolve_conversation(self):
        """Gemini: id nowej rozmowy agy z tego CMD (jedyna nowa od startu) → chat.session, żeby następne
        uruchomienie wróciło do niej (`--conversation`). Tytuł rozmowy bierzemy od agy."""
        c = self.chat
        if c.provider != "gemini" or self._known is None:
            return
        found = gemini_tools.new_conversation(self._known, gemini_tools.conversations())
        if not found:
            return
        cid, title = found
        self._known = None
        with c.lock:
            c.session, c.started = cid, True
            if title and not c.title:
                c.title = title[:70]
            c.updated = time.time()
            c.save()
        log.info("Rozmowa %s: rozmowa agy %s", c.id, cid)

    def _spawn(self, argv: list[str], cwd: Path, env: dict, phase: str):
        rows, cols = self.size
        if self.buf:  # nowa pseudokonsola rysuje od lewego górnego rogu: stary ekran zostaje w historii nad nią
            self._out("\r\n" * rows + "\x1b[H")
        proc = winpty.PtyProcess.spawn(argv, cwd=str(cwd), env=env, dimensions=(rows, cols))
        self.proc, self.phase = proc, phase
        threading.Thread(target=self._read, args=(proc, phase, cwd, env), name=f"term-{self.chat.id}",
                         daemon=True).start()
        self._event({"type": "phase", "phase": phase})

    def _read(self, proc, phase: str, cwd: Path, env: dict):
        while True:
            try:
                data = proc.read(8192)
            except EOFError:
                break
            except Exception:  # noqa: BLE001
                log.exception("Odczyt CMD")
                break
            if data:
                self._out(data)
        with self.lock:
            if self.proc is not proc:  # zamknięty przez nas (restart, stop)
                return
        if phase == "claude":  # poza blokadą Term — Chat bierze swoją
            self.resolve_conversation()
            self.chat.term_claude_closed()
        with self.lock:
            if self.proc is not proc:
                return
            if phase == "claude":
                how = ("Przycisk „Uruchom Gemini”" if self.chat.provider == "gemini"
                       else "Wiadomość z czatu albo przycisk „Uruchom Claude”")
                who = "Gemini" if self.chat.provider == "gemini" else "Claude"
                self._out(f"\r\n\x1b[90m[{who} zakończył pracę — to zwykły CMD w folderze zajęć. "
                          f"{how} wróci do tej samej rozmowy.]\x1b[0m\r\n")
                try:
                    self._spawn(["cmd.exe", "/k", "chcp 65001 >nul"], cwd, env, "cmd")
                    return
                except Exception:  # noqa: BLE001
                    log.exception("Start cmd.exe po Claude")
            self.proc, self.phase = None, ""
            self._event({"type": "phase", "phase": ""})

    def write(self, data: str):
        with self.lock:
            if not self.alive():
                raise RuntimeError("CMD jest zamknięty")
            self.proc.write(data)
            self.last_active = time.monotonic()

    def type(self, data: str):
        """Klawisze z panelu: uczeń sam coś robi w CMD (np. odpowiedział w okienku startowym Claude)."""
        with self.lock:
            self.write(data)
            self.screen = ""

    def resize(self, rows: int, cols: int):
        self.size = (max(5, int(rows)), max(20, int(cols)))
        with self.lock:
            if self.alive():
                self.proc.setwinsize(*self.size)

    def restart_claude(self):
        """„Uruchom Claude”: zamyka to, co działa w panelu (np. cmd po /exit), i startuje Claude z tą rozmową."""
        with self.lock:
            self._kill()
            self._spawn_claude()

    def send_message(self, text: str, on_fail=None):
        """Wiadomość z okna czatu: wklejona do Claude w CMD (bracketed paste — wiele linii to jedna wiadomość) + Enter.
        on_fail(powód) — gdy nie dotarła (CMD się zamknął, Claude czeka w okienku startowym)."""
        with self.lock:
            if self.phase != "claude" or not self.alive():
                self.restart_claude()
        threading.Thread(target=self._paste_when_ready, args=(text, on_fail), daemon=True).start()

    def _wait_booted(self):
        """Świeżo uruchomiony Claude musi najpierw narysować okno: coś wypisał i od tej chwili jest cisza. Potem
        wklejamy od razu — Claude w trakcie odpowiedzi sam kolejkuje wiadomość (a jego animacja nie milknie)."""
        deadline = time.monotonic() + READY_TIMEOUT_S
        while not self.booted and time.monotonic() < deadline:
            if self.last_out > self.started_at and time.monotonic() - self.last_out > READY_QUIET_S:
                break
            time.sleep(0.1)
        self.booted = True

    def _paste_when_ready(self, text: str, on_fail=None):
        with self._paste_lock:  # dwie wiadomości naraz nie mogą się przeplatać
            self._wait_booted()
            try:
                with self.lock:
                    if self.phase == "claude" and dialog_pending(self.screen):
                        raise RuntimeError("Claude w CMD czeka na Twoją odpowiedź w okienku (np. czy ufasz temu "
                                           "folderowi). Odpowiedz w CMD i wyślij wiadomość jeszcze raz.")
                    self.write("\x1b[200~" + text.replace("\r\n", "\n") + "\x1b[201~")
                time.sleep(0.15)
                self.write("\r")
            except (RuntimeError, OSError) as e:
                log.warning("Wklejenie wiadomości do CMD: %s", e)
                if on_fail:
                    try:
                        on_fail(str(e) if isinstance(e, RuntimeError) else "CMD nie przyjął wiadomości.")
                    except Exception:  # noqa: BLE001
                        log.exception("Zgłoszenie nieudanej wiadomości")

    def interrupt(self):
        """„Zatrzymaj” w czacie = Esc w Claude Code (przerywa bieżącą odpowiedź, rozmowa zostaje)."""
        try:
            if self.phase == "claude" and self.alive():
                self.write("\x1b")
        except (RuntimeError, OSError):  # Claude właśnie się zamknął
            pass

    def idle(self) -> bool:
        """Nikt nie ogląda tego CMD i od dawna nic się w nim nie dzieje (pracujący Claude ciągle coś rysuje)."""
        return not self.subs and time.monotonic() - self.last_active > IDLE_CLOSE_S

    def _kill(self):
        proc, self.proc, self.phase = self.proc, None, ""
        if proc and proc.isalive():
            try:  # claude → node, mostek MCP: całe drzewo
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15,
                               creationflags=NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired):
                pass
            try:
                proc.terminate(force=True)
            except Exception:  # noqa: BLE001
                pass

    def stop(self):
        with self.lock:
            self._kill()
        self._tail_stop.set()
        self.resolve_conversation()
        self.chat.term_claude_closed()
        self._event({"type": "phase", "phase": ""})

    # ---------- zapis rozmowy Claude Code → dymki w czacie
    def _start_tail(self):
        if self._tail and self._tail.is_alive():
            return
        self._tail_stop.clear()
        self._tail = threading.Thread(target=self._tail_loop, name=f"term-tail-{self.chat.id}", daemon=True)
        self._tail.start()

    def _tail_loop(self):
        """Dopisuje do czatu to, co przybywa w zapisie rozmowy. Plik, który już był przed startem, czytamy od
        bieżącego końca (jego historia jest w dymkach); nowa sesja — od początku, gdy tylko powstanie."""
        path = transcript_path(self.chat.session)
        pos = path.stat().st_size if path else 0
        while not self._tail_stop.wait(TAIL_POLL_S):
            if path is None:
                path = transcript_path(self.chat.session)
                if path is None:
                    continue
            try:
                size = path.stat().st_size
                if size <= pos:
                    pos = min(pos, size)
                    continue
                with path.open("rb") as f:
                    f.seek(pos)
                    chunk = f.read(size - pos)
            except OSError:
                continue
            end = chunk.rfind(b"\n")
            if end < 0:
                continue
            pos += end + 1
            for line in chunk[:end].splitlines():
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                try:
                    self.chat.handle_transcript(ev)
                except Exception:  # noqa: BLE001
                    log.exception("Zapis rozmowy z CMD")


def transcript_path(session: str) -> Path | None:
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    try:
        return next(iter(base.glob(f"*/{session}.jsonl")), None)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- rejestr
def get(c: chat.Chat, create: bool = True) -> Term | None:
    with _lock:
        t = _terms.get(c.id)
        if t is None and create:
            t = _terms[c.id] = Term(c)
            c.term = t
        return t


def stop(cid: str):
    with _lock:
        t = _terms.pop(cid, None)
    if t:
        t.chat.term = None  # wiadomości z czatu znów idą do `claude -p`
        t.stop()


def stop_all():
    for cid in list(_terms):
        stop(cid)


def open_count() -> int:
    """Ile CMD w oknach rozmów jeszcze działa (konwersja projektu czeka, aż się zamkną)."""
    return sum(1 for t in list(_terms.values()) if t.alive())


def close_idle():
    """Co minutę (chat._reaper): bezczynne CMD się zamykają; pusta, porzucona rozmowa znika z listy."""
    for cid, t in list(_terms.items()):
        if t.idle():
            log.info("Rozmowa %s: zamykam bezczynny CMD z Claude", cid)
            stop(cid)
            chat.discard_empty(cid)


def subscribe(t: Term) -> tuple[queue.Queue, dict]:
    """Nowy podgląd: kolejka i zapamiętany ekran razem (pod blokadą), więc nic nie przepada i nic się nie powtarza."""
    q: queue.Queue = queue.Queue(maxsize=5000)
    with t.lock:
        t.subs.append(q)
        return q, {"type": "replay", "data": t.buf, "phase": t.phase}


def unsubscribe(t: Term, q: queue.Queue):
    with t.lock:
        if q in t.subs:
            t.subs.remove(q)
        t.last_active = time.monotonic()
