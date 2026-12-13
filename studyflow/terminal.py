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
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import chat
from .claude_tools import base_prompt_args, claude_exe, class_title, clean_env
from .media import NO_WINDOW
from .store import get_store
from .workspace import ensure_class

log = logging.getLogger("studyflow.terminal")

BUFFER_CHARS = 400_000     # tyle wyjścia pamiętamy, żeby po odświeżeniu panelu odtworzyć ekran
TAIL_POLL_S = 0.4
READY_QUIET_S = 0.8        # Claude gotowy na wklejenie: coś już wypisał i od tej chwili jest cisza
READY_TIMEOUT_S = 20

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
        self.lock = threading.RLock()
        self._tail_stop = threading.Event()
        self._tail: threading.Thread | None = None

    # ---------- wyjście do panelu
    def _out(self, data: str):
        with self.lock:
            self.buf = (self.buf + data)[-BUFFER_CHARS:]
            self.last_out = time.monotonic()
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
        c = self.chat
        exe = claude_exe()
        if not exe:
            raise RuntimeError("Nie znaleziono Claude Code (polecenie `claude`). Ustawienia → Claude pokażą, jak go zainstalować.")
        if not chat.server_port:
            raise RuntimeError("Panel StudyFlow nie zna jeszcze swojego portu — odśwież okno.")
        if c.proc:
            c.stop()
        folder = ensure_class(get_store(), c.subject, c.kind)
        prog, safe = _exe_for_pty(exe)
        args = [*c._session_args(), "--permission-mode", "acceptEdits", "--allowedTools", chat.CHAT_TOOLS,
                "--mcp-config", str(c._mcp_config()), "--name", class_title(c.subject, c.kind)]
        if safe:  # przez claude.cmd prompt systemowy z < > & nie przejdzie bezpiecznie — wtedy bez niego
            args += base_prompt_args("chat_base_prompt", c.subject)
        env = clean_env()
        env["MCP_TOOL_TIMEOUT"] = str(2 * 3600 * 1000)
        self._spawn([prog, *args], folder, env, "claude")
        self.started_at = time.monotonic()
        self._start_tail()
        log.info("Rozmowa %s: Claude w CMD (%s)", c.id, "wznowienie" if "--resume" in args else "nowa")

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
            if phase == "claude":
                self.chat.term_claude_closed()
                self._out("\r\n\x1b[90m[Claude zakończył pracę — to zwykły CMD w folderze zajęć. "
                          "Wiadomość z czatu albo przycisk „Uruchom Claude” wróci do tej samej rozmowy.]\x1b[0m\r\n")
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

    def send_message(self, text: str):
        """Wiadomość z okna czatu: wklejona do Claude w CMD (bracketed paste — wiele linii to jedna wiadomość) + Enter."""
        with self.lock:
            if self.phase != "claude" or not self.alive():
                self.restart_claude()
        threading.Thread(target=self._paste_when_ready, args=(text,), daemon=True).start()

    def _paste_when_ready(self, text: str):
        deadline = time.monotonic() + READY_TIMEOUT_S
        while time.monotonic() < deadline:  # świeżo uruchomiony Claude musi najpierw narysować okno
            quiet = time.monotonic() - self.last_out
            if self.last_out > self.started_at and quiet > READY_QUIET_S:
                break
            time.sleep(0.1)
        try:
            self.write("\x1b[200~" + text.replace("\r\n", "\n") + "\x1b[201~")
            time.sleep(0.15)
            self.write("\r")
        except (RuntimeError, OSError) as e:
            log.warning("Wklejenie wiadomości do CMD: %s", e)

    def interrupt(self):
        """„Zatrzymaj” w czacie = Esc w Claude Code (przerywa bieżącą odpowiedź, rozmowa zostaje)."""
        if self.phase == "claude" and self.alive():
            self.write("\x1b")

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


def subscribe(t: Term) -> queue.Queue:
    q: queue.Queue = queue.Queue(maxsize=5000)
    t.subs.append(q)
    return q


def unsubscribe(t: Term, q: queue.Queue):
    if q in t.subs:
        t.subs.remove(q)
