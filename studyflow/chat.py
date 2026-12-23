"""Rozmowa z Claude wewnątrz StudyFlow (dymki zamiast okna terminala).

Pod spodem oficjalny `claude -p` (Claude Code zalogowany kontem użytkownika), uruchomiony bez okna:

    claude -p --input-format stream-json --output-format stream-json --verbose --include-partial-messages
           --permission-mode acceptEdits --allowedTools <czytanie, edycja w folderze zajęć, internet, zapytaj>
           --mcp-config <mostek pytań> [--append-system-prompt <dane StudyFlow + prompt bazowy — wg Ustawienia → Claude>]
           (--session-id <uuid> | --resume <uuid>) --name "<Przedmiot - Forma>"

Jeden proces na otwartą rozmowę; wiadomości ucznia idą liniami JSON przez stdin. Po 15 min ciszy proces się
zamyka, a następna wiadomość wznawia tę samą rozmowę (`--resume`, Claude pamięta wszystko).

Pytania Claude do ucznia („Za ile dni masz kartkówkę?”) idą przez narzędzie MCP `zapytaj` (chat_mcp.py):
mostek woła /api/chat/<id>/ask, panel pokazuje kartę z przyciskami, odpowiedź wraca do Claude.

Sprawdzone na Claude Code 2.1 (spike przed wdrożeniem): wiele wiadomości w jednym procesie (event `result`
kończy każdą turę, `system/init` przychodzi na początku każdej), `--resume` z zachowaniem pamięci rozmowy,
narzędzie MCP blokujące do odpowiedzi ucznia (MCP_TOOL_TIMEOUT), Claude sam ładuje narzędzie przez ToolSearch.

Rozmowy (bez procesu) leżą w `.studyflow/czaty/<id>.json`.

Wygląd „obok siebie” / „sama konsola” (terminal.py): zamiast `claude -p` działa Claude Code w prawdziwym CMD
w panelu. Wtedy dymki powstają z zapisu rozmowy Claude Code (handle_transcript), a send() wkleja wiadomość do CMD.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import notes
from .claude_tools import _open_console, base_prompt_args, claude_exe, class_title, clean_env
from .config import PACKAGE_DIR
from .media import NO_WINDOW
from .store import get_store, new_id
from .workspace import ensure_class

log = logging.getLogger("studyflow.chat")

CHATS_DIR = Path(".studyflow") / "czaty"
IDLE_CLOSE_S = 15 * 60
ASK_POLL_S = 25
RECAP_CHARS = 12000   # tyle dotychczasowej rozmowy dostaje Claude, gdy jego własny zapis zniknął
CHAT_TOOLS = "Read,Write,Edit,Glob,Grep,WebSearch,WebFetch,ToolSearch,mcp__studyflow__zapytaj"
DENIED_TOOLS = "Bash,AskUserQuestion"

server_port: int | None = None   # port panelu (ustawiany z pierwszego zapytania do API czatu)
_chats: dict[str, "Chat"] = {}
_lock = threading.RLock()


def session_saved(session: str) -> bool:
    """Czy Claude Code ma zapisaną rozmowę o tym id (~/.claude/projects/<folder>/<id>.jsonl)."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    try:
        return any(base.glob(f"*/{session}.jsonl"))
    except (OSError, ValueError):
        return False


def chats_dir() -> Path:
    return get_store().root / CHATS_DIR


# ---------------------------------------------------------------- rozmowa
class Chat:
    def __init__(self, subject: str, kind: str, cid: str | None = None):
        self.id = cid or new_id()
        self.subject = subject
        self.kind = kind
        self.title = ""
        self.created = time.time()
        self.updated = self.created
        self.session = str(uuid.uuid4())   # id rozmowy w Claude Code (--session-id / --resume)
        self.started = False               # czy Claude Code ma już tę rozmowę zapisaną
        self.messages: list[dict] = []
        self.cost = 0.0
        self.notes = True                  # „Dołącz notatki” (KONTEKST.md) — przy zmianie notatek idą do Claude
        self.notes_sent = ""               # skrót notatek, które Claude już dostał w tej sesji (żeby nie powtarzać)
        self.notes_pending = ""            # skrót notatek w bieżącej turze — „wysłane” dopiero po udanej odpowiedzi
        self.recap = False                 # nowa sesja starej rozmowy → pierwsza wiadomość idzie z jej przebiegiem
        self.gone = False                  # rozmowa odłączona (przywrócono kopię) — nie wolno jej już zapisać
        # stan w pamięci
        self.state = "idle"                # idle | thinking | asking
        self.proc: subprocess.Popen | None = None
        self.token = ""
        self.asks: dict[str, dict] = {}
        self.subs: list[queue.Queue] = []
        self.last_active = time.monotonic()
        self.stderr: list[str] = []
        self.cur: dict | None = None       # bieżąca odpowiedź Claude (wiadomość w self.messages)
        self._streamed: dict[str, str] = {}  # id wiadomości API → tekst z delt (żeby nie dublować)
        self._blocks: dict[str, dict] = {}   # "msgid:index" → część odpowiedzi
        self._msg_id = ""
        self.term = None                   # terminal.Term, gdy rozmowa jest w CMD w panelu (Wygląd rozmowy)
        self._seen: set[str] = set()       # uuid linii zapisu Claude Code już pokazanych w dymkach
        self._term_sent: dict[str, str] = {}  # tekst wklejony do CMD (z notatkami) → to, co uczeń napisał w czacie
        self.lock = threading.RLock()

    # ---------- zapis
    def path(self) -> Path:
        return chats_dir() / f"{self.id}.json"

    def to_dict(self, full: bool = True) -> dict:
        d = {"id": self.id, "subject": self.subject, "kind": self.kind, "title": self.title or "Nowa rozmowa",
             "created": self.created, "updated": self.updated, "state": self.state,
             "count": sum(1 for m in self.messages if m["role"] == "user"), "cost": round(self.cost, 4),
             "notes": self.notes}
        if full:
            d["messages"] = self.messages
        return d

    def save(self):
        if self.gone:
            return
        with self.lock:
            data = {**self.to_dict(), "session": self.session, "started": self.started, "notes_sent": self.notes_sent}
            data.pop("state", None)
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)

    @classmethod
    def load(cls, p: Path) -> "Chat":
        d = json.loads(p.read_text(encoding="utf-8"))
        c = cls(d["subject"], d["kind"], d["id"])
        c.title, c.created, c.updated = d.get("title", ""), d.get("created", c.created), d.get("updated", c.updated)
        c.session, c.started = d.get("session") or c.session, bool(d.get("started"))
        c.messages, c.cost = d.get("messages", []), float(d.get("cost") or 0)
        c.notes, c.notes_sent = d.get("notes", True) is not False, d.get("notes_sent", "")
        for m in c.messages:  # odpowiedź przerwana zamknięciem aplikacji
            if m["role"] == "assistant" and not m.get("done"):
                m["done"] = True
                m.setdefault("note", "przerwano")
            for part in m.get("parts", []):
                if part["type"] == "ask" and part.get("answer") is None:
                    part["answer"] = ""
                    part["cancelled"] = True
        if c.title == "Nowa rozmowa":
            c.title = ""
        return c

    # ---------- zdarzenia do panelu (SSE)
    def emit(self, ev: dict):
        for q in list(self.subs):
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass

    def emit_msg(self, m: dict):
        self.emit({"type": "msg", "msg": m})

    def set_state(self, st: str):
        self.state = st
        self.emit({"type": "state", "state": st, "title": self.title or "Nowa rozmowa"})

    # ---------- proces Claude
    def _mcp_config(self) -> Path:
        self.token = secrets.token_urlsafe(24)
        cfg = {"mcpServers": {"studyflow": {
            "type": "stdio", "command": sys.executable, "args": ["-m", "studyflow.chat_mcp"],
            "env": {"STUDYFLOW_ASK_URL": f"http://127.0.0.1:{server_port}/api/chat/{self.id}/ask",
                    "STUDYFLOW_ASK_TOKEN": self.token, "PYTHONPATH": str(PACKAGE_DIR.parent),
                    "PYTHONIOENCODING": "utf-8"}}}}
        p = chats_dir() / f"{self.id}.mcp.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cfg), encoding="utf-8")
        return p

    def _cmd(self, exe: str) -> list[str]:
        cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
               "--include-partial-messages", "--permission-mode", "acceptEdits",
               "--allowedTools", CHAT_TOOLS, "--disallowedTools", DENIED_TOOLS,
               "--mcp-config", str(self._mcp_config()), "--strict-mcp-config",
               *base_prompt_args("chat_base_prompt", self.subject),
               "--name", class_title(self.subject, self.kind)]
        cmd += self._session_args()
        return cmd

    def _session_args(self) -> list[str]:
        """--resume tylko dla rozmowy, którą Claude Code ma zapisaną (np. zaczętej w CMD); inaczej nowa o tym id.
        Samo `started` nie wystarcza: na nowym komputerze (import, przywrócona kopia) zapisu Claude Code nie ma
        i `--resume` kończy się błędem. Wtedy Claude dostaje przebieg rozmowy z pierwszą wiadomością (_recap)."""
        if session_saved(self.session):
            self.recap = False
            return ["--resume", self.session]
        self.started = False
        self.recap = bool(self._history())
        if self.recap:
            self.notes_sent = ""  # nowa sesja nie zna notatek
        return ["--session-id", self.session]

    def _history(self) -> list[str]:
        """Dotychczasowa rozmowa jako tekst; pusta, dopóki Claude nic nie odpowiedział."""
        out, answered = [], False
        for m in self.messages:
            if m["role"] == "user":
                text = m.get("text", "")
            else:
                text = "\n".join(p["text"] if p.get("type") == "text" else f"[pytanie: {p['question']} → {p.get('answer') or 'bez odpowiedzi'}]"
                                 for p in m.get("parts", []) if p.get("type") in ("text", "ask")).strip()
                answered = answered or bool(text)
            if text.strip():
                out.append(f"{'Uczeń' if m['role'] == 'user' else 'Ty'}: {text.strip()}")
        return out if answered else []

    def _recap(self, text: str) -> str:
        lines = self._history()
        if lines and lines[-1] == f"Uczeń: {text}":  # bieżąca wiadomość jest już w dymkach
            lines.pop()
        body = "\n\n".join(lines)
        if len(body) > RECAP_CHARS:
            body = "(początek pominięty)\n…" + body[-RECAP_CHARS:]
        return f"Dotychczasowy przebieg tej rozmowy (kontynuujesz ją w nowej sesji):\n\n{body}"

    def _ensure_proc(self):
        if self.proc and self.proc.poll() is None:
            return
        exe = claude_exe()
        if not exe:
            raise RuntimeError("Nie znaleziono Claude Code (polecenie `claude`). Ustawienia → Claude pokażą, jak go zainstalować.")
        if not server_port:
            raise RuntimeError("Panel StudyFlow nie zna jeszcze swojego portu — odśwież okno.")
        folder = ensure_class(get_store(), self.subject, self.kind)
        env = clean_env()
        env["MCP_TOOL_TIMEOUT"] = str(2 * 3600 * 1000)  # pytanie do ucznia może czekać
        self.stderr = []
        self.proc = subprocess.Popen(
            self._cmd(exe), cwd=str(folder), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=NO_WINDOW)
        proc = self.proc
        threading.Thread(target=self._read_out, args=(proc,), name=f"chat-{self.id}", daemon=True).start()
        threading.Thread(target=self._read_err, args=(proc,), name=f"chat-err-{self.id}", daemon=True).start()
        log.info("Rozmowa %s: start Claude (%s)", self.id, "wznowienie" if self.started else "nowa")

    def _read_err(self, proc: subprocess.Popen):
        assert proc.stderr
        for line in proc.stderr:
            if line.strip():
                self.stderr = (self.stderr + [line.rstrip()])[-30:]

    def _read_out(self, proc: subprocess.Popen):
        assert proc.stdout
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            try:
                with self.lock:
                    self.handle(ev)
            except Exception:  # noqa: BLE001
                log.exception("Zdarzenie rozmowy")
        code = proc.wait()
        with self.lock:
            if self.proc is not proc:  # zatrzymany przez ucznia (stop) albo zastąpiony nowym
                return
            self.proc = None
            self.notes_pending = ""
            if self.state != "idle":
                err = next((x for x in reversed(self.stderr) if x.strip()), "") if code else ""
                self._finish_cur(error=f"Claude przerwał pracę{f' (kod {code})' if code else ''}. {err}".strip())
                self.set_state("idle")
                self.save()

    # ---------- obsługa zdarzeń stream-json (patrz test_chat.py — prawdziwe próbki)
    def _part(self, part: dict) -> dict:
        if self.cur is None:
            self.cur = {"id": new_id(), "role": "assistant", "parts": [], "ts": time.time(), "done": False}
            self.messages.append(self.cur)
        self.cur["parts"].append(part)
        return part

    def handle(self, ev: dict):
        t = ev.get("type")
        if t == "system" and ev.get("subtype") == "init":
            if ev.get("session_id"):
                self.session = ev["session_id"]
            self.started = True
        elif t == "stream_event":
            e = ev.get("event") or {}
            et = e.get("type")
            if et == "message_start":
                self._msg_id = (e.get("message") or {}).get("id", "")
            elif et == "content_block_start":
                blk = e.get("content_block") or {}
                if blk.get("type") == "text":
                    key = f"{self._msg_id}:{e.get('index')}"
                    self._blocks[key] = self._part({"type": "text", "text": blk.get("text", "")})
            elif et == "content_block_delta":
                d = e.get("delta") or {}
                if d.get("type") == "text_delta":
                    key = f"{self._msg_id}:{e.get('index')}"
                    part = self._blocks.get(key) or self._blocks.setdefault(key, self._part({"type": "text", "text": ""}))
                    part["text"] += d.get("text", "")
                    mid = self._msg_id
                    self._streamed[mid] = self._streamed.get(mid, "") + d.get("text", "")
                    self.emit_msg(self.cur)
        elif t == "assistant":
            msg = ev.get("message") or {}
            mid = msg.get("id", "")
            for c in msg.get("content", []):
                if c.get("type") == "text" and c.get("text", "").strip():
                    if c["text"] not in self._streamed.get(mid, ""):  # bez delt (np. starsza wersja Claude Code)
                        self._part({"type": "text", "text": c["text"]})
                        self._streamed[mid] = self._streamed.get(mid, "") + c["text"]
                elif c.get("type") == "tool_use":
                    self._tool_part(c)
            if self.cur:
                self.emit_msg(self.cur)
        elif t == "user":
            for c in (ev.get("message") or {}).get("content", []) or []:
                if isinstance(c, dict) and c.get("type") == "tool_result" and self.cur:
                    for part in self.cur["parts"]:
                        if part.get("type") == "tool" and part.get("id") == c.get("tool_use_id"):
                            part["status"] = "error" if c.get("is_error") else "done"
            if self.cur:
                self.emit_msg(self.cur)
        elif t == "result":
            self.cost += float(ev.get("total_cost_usd") or 0)
            err = ev.get("result") if ev.get("is_error") else None
            denied = ev.get("permission_denials") or []
            note = None
            if denied:
                names = sorted({d.get("tool_name", "?") for d in denied})
                note = "Claude nie mógł użyć: " + ", ".join(names)
            if not err and self.notes_pending:  # Claude naprawdę dostał notatki
                self.notes_sent = self.notes_pending
            self.notes_pending = ""
            if not err:
                self.recap = False
            self._finish_cur(error=err, note=note)
            self.updated = time.time()
            self.set_state("idle")
            self.save()

    def _tool_part(self, c: dict):
        name = c.get("name", "")
        if name in ("mcp__studyflow__zapytaj", "ToolSearch"):
            return  # pytanie pokazuje karta (ask), ToolSearch to szczegół techniczny
        inp = c.get("input") or {}
        target = inp.get("file_path") or inp.get("path") or inp.get("pattern") or inp.get("query") \
            or inp.get("url") or inp.get("command") or ""
        self._part({"type": "tool", "id": c.get("id"), "name": name, "target": str(target)[:300], "status": "running"})

    # ---------- Claude w CMD (terminal.py): zapis rozmowy Claude Code → dymki
    def handle_transcript(self, d: dict):
        """Linia ~/.claude/projects/…/<sesja>.jsonl. Pomija wątki pomocnicze (subagenty) i wpisy techniczne."""
        if d.get("isSidechain") or d.get("isMeta") or d.get("type") not in ("user", "assistant"):
            return
        if d.get("isCompactSummary") or d.get("isVisibleInTranscriptOnly"):
            return  # streszczenie po /compact (albo samoczynnym skróceniu kontekstu) to nie wiadomość ucznia
        with self.lock:
            uid = d.get("uuid") or ""
            if uid:
                if uid in self._seen:
                    return
                self._seen.add(uid)
            msg = d.get("message") or {}
            if d["type"] == "user":
                self._transcript_user(msg.get("content"))
            else:
                self._transcript_assistant(msg)

    def _transcript_user(self, content):
        texts = []
        if isinstance(content, str):
            texts.append(content)
        for c in content if isinstance(content, list) else []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_result" and self.cur:
                for part in self.cur["parts"]:
                    if part.get("type") == "tool" and part.get("id") == c.get("tool_use_id"):
                        part["status"] = "error" if c.get("is_error") else "done"
                self.emit_msg(self.cur)
            elif c.get("type") == "text":
                texts.append(c.get("text", ""))
        text = _cli_text("\n".join(texts)).strip()
        if not text:
            return
        if text.startswith("[Request interrupted"):  # Esc w CMD albo „Zatrzymaj”
            self._finish_cur(note="zatrzymano")
            self.set_state("idle")
            self.save()
            return
        self._finish_cur()  # poprzednia odpowiedź bez końca tury (np. przerwana)
        self.started = True
        self.updated = time.time()
        self.last_active = time.monotonic()
        own, mid = self._own_text(text)
        if not (mid and any(m.get("id") == mid for m in self.messages)):  # z czatu: dymek już jest
            m = {"id": new_id(), "role": "user", "text": own[:20000], "ts": time.time()}
            self.messages.append(m)
            if not self.title:
                self.title = m["text"].splitlines()[0][:70]
            self.emit_msg(m)
        self.set_state("thinking")
        self.save()

    def _own_text(self, text: str) -> tuple[str, str | None]:
        """Wiadomość z czatu wklejona do CMD (może być z notatkami) → (tekst ucznia, id jego dymka). Porównanie bez
        białych znaków — Claude Code zapisuje wklejkę po swojemu (końce linii, spacje)."""
        flat = " ".join(text.split())
        for sent, (own, mid, _prev) in list(self._term_sent.items()):
            if flat == " ".join(sent.split()) or flat.endswith(" ".join(own.split())) and flat.startswith(" ".join(sent.split()[:3])):
                del self._term_sent[sent]
                return own, mid
        return text, None

    def _term_queue(self, text: str) -> str:
        """Wiadomość z czatu do Claude w CMD (wołane z blokadą): dymek od razu, tekst do wklejenia (z notatkami)."""
        if self.term.phase != "claude":  # Claude wystartuje dopiero z tą wiadomością
            self._session_args()
        sent = self._with_notes(text)
        self.recap = False
        prev_notes = self.notes_sent
        if self.notes_pending:  # cofane w term_send_failed, gdy wiadomość nie dotrze
            self.notes_sent, self.notes_pending = self.notes_pending, ""
        m = {"id": new_id(), "role": "user", "text": text, "ts": time.time()}
        self.messages.append(m)  # bieżąca odpowiedź Claude (self.cur) zostaje — Claude dokończy ją przed tą
        self._term_sent[sent.strip()] = (text, m["id"], prev_notes)
        if not self.title:
            self.title = text.splitlines()[0][:70]
        self.updated = time.time()
        self.last_active = time.monotonic()
        self.emit_msg(m)
        self.set_state("thinking")
        self.save()
        return sent

    def term_send_failed(self, sent: str, why: str):
        """Wiadomość z czatu nie dotarła do Claude w CMD: komunikat w rozmowie, notatki pójdą z następną."""
        with self.lock:
            entry = self._term_sent.pop(sent.strip(), None)
            if entry:
                self.notes_sent = entry[2]
            self._finish_cur(error=f"Ta wiadomość nie dotarła do Claude w CMD. {why}".strip())
            self.set_state("idle")
            self.save()

    def _transcript_assistant(self, msg: dict):
        shown = False
        for c in msg.get("content") or []:
            if c.get("type") == "text" and c.get("text", "").strip():
                self._part({"type": "text", "text": c["text"]})
                shown = True
            elif c.get("type") == "tool_use":
                self._tool_part(c)
                shown = True
        if not shown:
            return  # samo „myślenie” — jego stop_reason nie kończy jeszcze tury
        self.emit_msg(self.cur)
        if msg.get("stop_reason") in ("end_turn", "stop_sequence", "max_tokens", "refusal"):
            self._finish_cur()
            self.updated = time.time()
            self.set_state("idle")
            self.save()
        elif self.state == "idle":
            self.set_state("thinking")

    def term_claude_closed(self):
        """Claude w CMD się zamknął (albo panel go zamknął): niedokończona odpowiedź zostaje przerwana."""
        with self.lock:
            for _own, _mid, prev in self._term_sent.values():  # wklejone, ale Claude ich nie przyjął
                self.notes_sent = prev
                break
            self._term_sent.clear()
            for a in self.asks.values():
                if a["answer"] is None:
                    a["cancelled"] = True
                    a["part"]["answer"] = ""
                    a["part"]["cancelled"] = True
                    a["event"].set()
            if self.state != "idle":
                self._finish_cur(note="przerwano")
                self.set_state("idle")
                self.save()

    def interrupt(self):
        """„Zatrzymaj”: w CMD to Esc (Claude przerywa, rozmowa trwa), w zwykłym czacie zamknięcie procesu."""
        if self.term is not None and self.term.phase == "claude":
            with self.lock:
                for a in self.asks.values():
                    if a["answer"] is None:
                        a["cancelled"] = True
                        a["part"]["answer"] = ""
                        a["part"]["cancelled"] = True
                        a["event"].set()
            self.term.interrupt()
        else:
            self.stop()

    def _finish_cur(self, error: str | None = None, note: str | None = None):
        if self.cur is None:
            if not error:
                return
            self._part({"type": "text", "text": ""})
        self.cur["done"] = True
        for part in self.cur["parts"]:
            if part.get("type") == "tool" and part.get("status") == "running":
                part["status"] = "done"
        if error:
            self.cur["error"] = str(error)[:600]
        if note:
            self.cur["note"] = note
        self.emit_msg(self.cur)
        self.cur = None
        self._streamed.clear()
        self._blocks.clear()

    # ---------- akcje ucznia
    def send(self, text: str):
        text = text.strip()
        if not text:
            raise ValueError("Pusta wiadomość")
        with self.lock:
            pending = [a for a in self.asks.values() if a.get("answer") is None]
            if pending:  # wiadomość w trakcie pytania = odpowiedź na nie
                self.answer(pending[-1]["id"], text)
                return
            term = self.term
            if term is not None:
                sent = self._term_queue(text)
        if term is not None:  # Claude w CMD w panelu: wklejamy tam, bez blokady Chat (kolejność blokad Term → Chat)
            try:
                term.send_message(sent, lambda why: self.term_send_failed(sent, why))
            except RuntimeError as e:
                self.term_send_failed(sent, str(e))
            return
        with self.lock:
            if self.state != "idle":
                raise RuntimeError("Claude jeszcze odpowiada — poczekaj albo kliknij „Zatrzymaj”.")
            self._ensure_proc()
            m = {"id": new_id(), "role": "user", "text": text, "ts": time.time()}
            self.messages.append(m)
            if not self.title:
                self.title = text.splitlines()[0][:70]
            self.updated = time.time()
            self.last_active = time.monotonic()
            self.cur = None
            self.emit_msg(m)
            self.set_state("thinking")
            line = json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "text", "text": self._with_notes(text)}]}}, ensure_ascii=False)
            try:
                assert self.proc and self.proc.stdin
                self.proc.stdin.write(line + "\n")
                self.proc.stdin.flush()
            except (OSError, AssertionError) as e:
                self.notes_pending = ""
                self.set_state("idle")
                raise RuntimeError(f"Nie udało się wysłać wiadomości do Claude: {e}") from None
            self.save()

    def _with_notes(self, text: str) -> str:
        """Wiadomość do Claude z notatkami ucznia na początku — tylko gdy zaznaczone i zmieniły się od ostatniego
        wysłania w tej sesji (Claude pamięta poprzednie). W oknie rozmowy uczeń widzi samą swoją wiadomość."""
        head = [self._recap(text)] if self.recap else []
        ctx = notes.for_claude(self.subject, self.kind) if self.notes else ""
        digest = hashlib.sha1(ctx.encode()).hexdigest()[:16] if ctx else ""
        if ctx and digest != self.notes_sent:
            self.notes_pending = digest
            head.insert(0, ctx)
        if not head:
            return text
        return "\n\n---\n".join([*head, f"Wiadomość ucznia:\n{text}"])

    def set_notes(self, on: bool):
        with self.lock:
            self.notes = bool(on)
            if not self.notes:
                self.notes_sent = ""  # po ponownym włączeniu notatki pójdą jeszcze raz
            self.save()

    def ask(self, question: str, options: list[str], multi: bool, remember: bool = False) -> str:
        """Wywoływane przez mostek MCP: nowe pytanie do ucznia (karta w czacie). remember — odpowiedź to fakt
        o uczniu/kursie (termin, zakres…): trafi do notatek KONTEKST.md."""
        with self.lock:
            aid = new_id()
            part = self._part({"type": "ask", "ask_id": aid, "question": question[:500],
                               "options": [o[:120] for o in options][:6], "multi": bool(multi), "answer": None,
                               "remember": bool(remember)})
            self.asks[aid] = {"id": aid, "part": part, "answer": None, "event": threading.Event()}
            self.last_active = time.monotonic()
            self.emit_msg(self.cur)
            self.set_state("asking")
            self.save()
            return aid

    def wait_answer(self, aid: str, timeout: float = ASK_POLL_S) -> dict:
        a = self.asks.get(aid)
        if not a:
            return {"cancelled": True}
        a["event"].wait(timeout)
        if a.get("cancelled"):
            return {"cancelled": True}
        if a["answer"] is not None:
            return {"answer": a["answer"]}
        return {"pending": True}

    def answer(self, aid: str, text: str):
        with self.lock:
            a = self.asks.get(aid)
            if not a or a["answer"] is not None:
                raise ValueError("To pytanie jest już zamknięte")
            a["answer"] = a["part"]["answer"] = text.strip()[:2000]
            if a["part"].get("remember") and a["answer"]:
                self._save_note(a["part"]["question"], a["answer"])
                a["part"]["pinned"] = True
            a["event"].set()
            self.last_active = time.monotonic()
            if self.cur:
                self.emit_msg(self.cur)
            self.set_state("thinking")
            self.save()

    def _save_note(self, heading: str, body: str):
        try:
            notes.add(self.subject, self.kind, heading, body, f"rozmowa „{self.title or 'bez tytułu'}”")
        except OSError:
            log.exception("Zapis notatki z rozmowy %s", self.id)

    def pin(self, ask_id: str = "", mid: str = "") -> None:
        """📌 do notatek: odpowiedź na pytanie z karty albo cała wypowiedź Claude."""
        with self.lock:
            for m in self.messages:
                for part in m.get("parts", []):
                    if ask_id and part.get("type") == "ask" and part.get("ask_id") == ask_id:
                        if not part.get("answer"):
                            raise ValueError("Na to pytanie nie ma odpowiedzi")
                        self._save_note(part["question"], part["answer"])
                        part["pinned"] = True
                        self.emit_msg(m)
                        self.save()
                        return
                if mid and m.get("id") == mid and m["role"] == "assistant":
                    text = "\n\n".join(p["text"].strip() for p in m.get("parts", []) if p.get("type") == "text"
                                        and p["text"].strip())
                    if not text:
                        raise ValueError("Ta wiadomość nie ma tekstu")
                    self._save_note("Notatka z rozmowy", text)
                    m["pinned"] = True
                    self.emit_msg(m)
                    self.save()
                    return
        raise ValueError("Nie ma takiej wiadomości")

    def to_cmd(self) -> dict:
        """Ta sama rozmowa (sesja Claude Code) w oknie konsoli: `claude --resume <id>` w folderze zajęć.
        Proces w aplikacji się zamyka; wrócić tu można zawsze — Claude pamięta też część z CMD."""
        self.stop()
        folder = ensure_class(get_store(), self.subject, self.kind)
        with self.lock:
            # bez `started = True`: gdy w CMD nic nie napiszesz, Claude Code nie zapisze rozmowy — _session_args
            # sprawdzi to przy następnej wiadomości w aplikacji
            _open_console(folder, class_title(self.subject, self.kind),
                          [*self._session_args(), "--permission-mode", "acceptEdits"])
            self.messages.append({"id": new_id(), "role": "assistant", "parts": [], "ts": time.time(), "done": True,
                                  "note": "Rozmowa przeniesiona do okna CMD. Możesz tu wrócić — Claude pamięta całość, "
                                          "ale wiadomości z CMD nie pojawią się w tym oknie. Nie pisz w obu naraz."})
            self.emit_msg(self.messages[-1])
            self.updated = time.time()
            self.save()
        return {"ok": True, "cwd": str(folder)}

    def stop(self):
        with self.lock:
            for a in self.asks.values():
                if a["answer"] is None:
                    a["cancelled"] = True
                    a["part"]["answer"] = ""
                    a["part"]["cancelled"] = True
                    a["event"].set()
            proc, self.proc = self.proc, None
            if self.cur:
                self._finish_cur(note="zatrzymano")
            self.set_state("idle")
            self.save()
        if proc and proc.poll() is None:
            _kill(proc)

    def close_idle(self):
        with self.lock:
            if self.proc and self.state == "idle" and time.monotonic() - self.last_active > IDLE_CLOSE_S:
                proc, self.proc = self.proc, None
            else:
                return
        log.info("Rozmowa %s: zamykam bezczynny proces Claude", self.id)
        try:
            assert proc.stdin
            proc.stdin.close()
            proc.wait(timeout=10)
        except (OSError, AssertionError, subprocess.TimeoutExpired):
            _kill(proc)


def _cli_text(text: str) -> str:
    """Wpis ucznia z Claude Code: `/skill argumenty` zamiast znaczników polecenia; wyniki poleceń lokalnych
    (/help, ! w CMD) pomijamy — widać je w CMD."""
    if re.search(r"<(local-command-(stdout|stderr|caveat)|bash-(input|stdout|stderr))>", text):
        return ""
    m = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
    if m:
        args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
        return f"{m.group(1).strip()} {args.group(1).strip() if args else ''}".strip()
    return text


def _kill(proc: subprocess.Popen):
    """Kończy `claude` razem z procesami potomnymi (claude.cmd → node, mostek MCP)."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15,
                           creationflags=NO_WINDOW)
        else:
            proc.terminate()
    except (OSError, subprocess.TimeoutExpired):
        try:
            proc.kill()
        except OSError:
            pass


# ---------------------------------------------------------------- rejestr rozmów
def get(cid: str) -> Chat | None:
    with _lock:
        c = _chats.get(cid)
        if c:
            return c
        p = chats_dir() / f"{cid}.json"
        if not p.is_file() or not cid.isalnum():
            return None
        try:
            c = Chat.load(p)
        except (OSError, ValueError, KeyError):
            log.exception("Nieczytelna rozmowa %s", p)
            return None
        _chats[cid] = c
        return c


def create(subject: str, kind: str) -> Chat:
    store = get_store()
    if not store.has_form(subject, kind):
        raise ValueError("Nie ma takich zajęć")
    c = Chat(subject, kind)
    with _lock:
        _chats[c.id] = c
    return c


def list_chats(subject: str | None = None, kind: str | None = None) -> list[dict]:
    out = []
    d = chats_dir()
    for p in d.glob("*.json") if d.exists() else []:
        if p.name.endswith(".mcp.json"):  # konfiguracja mostka, nie rozmowa
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if subject and raw.get("subject") != subject or kind and raw.get("kind") != kind:
            continue
        live = _chats.get(raw.get("id", ""))
        out.append({"id": raw["id"], "subject": raw.get("subject"), "kind": raw.get("kind"),
                    "title": raw.get("title") or "Nowa rozmowa", "updated": raw.get("updated", 0),
                    "count": sum(1 for m in raw.get("messages", []) if m.get("role") == "user"),
                    "state": live.state if live else "idle"})
    return sorted(out, key=lambda x: -x["updated"])


def delete(cid: str) -> bool:
    """Rozmowa znika z listy (plik do kosza StudyFlow); w Claude Code zostaje jej historia."""
    c = get(cid)
    if not c:
        return False
    c.stop()
    with _lock:
        _chats.pop(cid, None)
    trash = get_store().root / ".studyflow" / "kosz" / "czaty"
    trash.mkdir(parents=True, exist_ok=True)
    if c.path().exists():
        c.path().replace(trash / c.path().name)
    (chats_dir() / f"{cid}.mcp.json").unlink(missing_ok=True)
    return True


def discard_empty(cid: str) -> bool:
    """Rozmowa otwarta i porzucona bez żadnej wiadomości (np. „Nowa” w widoku CMD) znika bez śladu."""
    c = _chats.get(cid)
    if not c or c.messages or c.proc or c.subs or c.term is not None or session_saved(c.session):
        return False
    with _lock:
        _chats.pop(cid, None)
    c.path().unlink(missing_ok=True)
    (chats_dir() / f"{cid}.mcp.json").unlink(missing_ok=True)
    return True


def stop_all():
    for c in list(_chats.values()):
        if c.proc:
            c.stop()


def busy() -> bool:
    """Czy Claude właśnie odpowiada albo czeka na odpowiedź w którejś rozmowie."""
    return any(c.state != "idle" for c in list(_chats.values()))


def forget_all():
    """Zamyka rozmowy i zapomina je — następne otwarcie czyta je z dysku (po przywróceniu kopii)."""
    from . import terminal  # noqa: PLC0415 — terminal importuje chat
    terminal.stop_all()
    with _lock:
        live = list(_chats.values())
        _chats.clear()
    for c in live:
        if c.proc or c.cur:
            c.stop()
        c.gone = True


def _reaper():
    from . import terminal  # noqa: PLC0415 — terminal importuje chat
    while True:
        time.sleep(60)
        for c in list(_chats.values()):
            try:
                c.close_idle()
            except Exception:  # noqa: BLE001
                log.exception("Zamykanie rozmowy")
        try:
            terminal.close_idle()
        except Exception:  # noqa: BLE001
            log.exception("Zamykanie CMD")


threading.Thread(target=_reaper, name="chat-reaper", daemon=True).start()


def subscribe(c: Chat) -> queue.Queue:
    q: queue.Queue = queue.Queue(maxsize=2000)
    c.subs.append(q)
    return q


def unsubscribe(c: Chat, q: queue.Queue):
    if q in c.subs:
        c.subs.remove(q)


def check_token(c: Chat, token: str | None) -> bool:
    return bool(c.token) and secrets.compare_digest(c.token, token or "")


def snapshot(c: Chat) -> dict[str, Any]:
    with c.lock:
        return json.loads(json.dumps(c.to_dict()))
