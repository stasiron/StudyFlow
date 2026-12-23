"""Czat z Claude w aplikacji: zdarzenia stream-json, pytania do ucznia, zapis rozmów i mostek MCP."""
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from studyflow import chat, chat_mcp

# Próbki w kształcie zdarzeń `claude -p --output-format stream-json --verbose --include-partial-messages`
# (Claude Code 2.1, nagrane w spike'u; skrócone do pól, z których korzystamy).
INIT = {"type": "system", "subtype": "init", "session_id": "11111111-2222-3333-4444-555555555555",
        "tools": ["Read", "mcp__studyflow__zapytaj"], "model": "claude-opus-5-5"}


def _stream(mid, index, text):
    return [
        {"type": "stream_event", "event": {"type": "message_start", "message": {"id": mid, "role": "assistant"}}},
        {"type": "stream_event", "event": {"type": "content_block_start", "index": index,
                                           "content_block": {"type": "text", "text": ""}}},
        *({"type": "stream_event", "event": {"type": "content_block_delta", "index": index,
                                             "delta": {"type": "text_delta", "text": chunk}}}
          for chunk in (text[: len(text) // 2], text[len(text) // 2:])),
        {"type": "stream_event", "event": {"type": "content_block_stop", "index": index}},
    ]


def _assistant(mid, *content):
    return {"type": "assistant", "message": {"id": mid, "role": "assistant", "content": list(content)}}


RESULT = {"type": "result", "subtype": "success", "is_error": False, "result": "…", "total_cost_usd": 0.0123,
          "permission_denials": []}


@pytest.fixture()
def c(proj):
    chat._chats.clear()
    yield chat.create("fiz", "ogolny")
    chat._chats.clear()


def test_turn_builds_text_tools_and_finishes(c):
    seen = []
    c.subs.append(type("Q", (), {"put_nowait": lambda self, ev: seen.append(ev)})())
    c.state = "thinking"
    events = [INIT, *_stream("msg_1", 0, "Zaraz sprawdzę materiały."),
              _assistant("msg_1", {"type": "text", "text": "Zaraz sprawdzę materiały."}),
              _assistant("msg_1", {"type": "tool_use", "id": "tu_1", "name": "Read",
                                   "input": {"file_path": "C:/x/transkrypcje/wyklad_03.md"}}),
              _assistant("msg_1", {"type": "tool_use", "id": "tu_2", "name": "ToolSearch", "input": {"query": "x"}}),
              {"type": "user", "message": {"role": "user", "content": [
                  {"type": "tool_result", "tool_use_id": "tu_1", "content": "…"}]}},
              *_stream("msg_2", 0, "Na wykładzie było **prawo Ohma**."),
              _assistant("msg_2", {"type": "text", "text": "Na wykładzie było **prawo Ohma**."}),
              RESULT]
    for ev in events:
        c.handle(ev)

    assert c.started and c.session == INIT["session_id"]
    m = c.messages[-1]
    assert m["role"] == "assistant" and m["done"]
    kinds = [p["type"] for p in m["parts"]]
    assert kinds == ["text", "tool", "text"]  # bez dubla z eventu `assistant` i bez ToolSearch
    assert m["parts"][0]["text"] == "Zaraz sprawdzę materiały."
    assert m["parts"][1] == {"type": "tool", "id": "tu_1", "name": "Read",
                             "target": "C:/x/transkrypcje/wyklad_03.md", "status": "done"}
    assert m["parts"][2]["text"] == "Na wykładzie było **prawo Ohma**."
    assert c.state == "idle" and c.cost == pytest.approx(0.0123)
    assert any(ev["type"] == "state" and ev["state"] == "idle" for ev in seen)
    assert c.path().is_file()


def test_text_without_deltas_and_error_result(c):
    c.state = "thinking"
    c.handle(INIT)
    c.handle(_assistant("m", {"type": "text", "text": "Krótko."}))
    c.handle({**RESULT, "is_error": True, "result": "Przekroczono limit",
              "permission_denials": [{"tool_name": "Bash"}]})
    m = c.messages[-1]
    assert m["parts"] == [{"type": "text", "text": "Krótko."}]
    assert m["error"] == "Przekroczono limit"
    assert "Bash" in m["note"]


def test_ask_answer_and_send_during_ask(c):
    aid = c.ask("Za ile dni masz kartkówkę?", ["Jutro", "Za tydzień"], False)
    assert c.state == "asking"
    part = c.messages[-1]["parts"][-1]
    assert part["type"] == "ask" and part["options"] == ["Jutro", "Za tydzień"] and part["answer"] is None
    assert c.wait_answer(aid, timeout=0.01) == {"pending": True}

    threading.Timer(0.05, lambda: c.answer(aid, "Jutro")).start()
    assert c.wait_answer(aid, timeout=5) == {"answer": "Jutro"}
    assert part["answer"] == "Jutro" and c.state == "thinking"
    with pytest.raises(ValueError):
        c.answer(aid, "jeszcze raz")

    aid2 = c.ask("Jak się czujesz z tematem?", ["Dobrze", "Słabo"], False)
    c.send("raczej słabo")  # wiadomość w trakcie pytania = odpowiedź na nie (bez procesu Claude)
    assert c.wait_answer(aid2, timeout=0) == {"answer": "raczej słabo"}

    aid3 = c.ask("Od czego zaczynamy?", ["Teoria", "Zadania"], False)
    c.stop()
    assert c.wait_answer(aid3, timeout=0) == {"cancelled": True}
    assert c.state == "idle" and c.messages[-1]["note"] == "zatrzymano"


def test_send_rejected_while_thinking(c):
    c.state = "thinking"
    with pytest.raises(RuntimeError):
        c.send("halo")
    with pytest.raises(ValueError):
        c.send("   ")


def test_save_load_marks_interrupted(c):
    c.title = "Prawo Ohma"
    c.messages = [{"id": "u", "role": "user", "text": "Co to prawo Ohma?", "ts": 1},
                  {"id": "a", "role": "assistant", "done": False, "ts": 2, "parts": [
                      {"type": "text", "text": "To…"},
                      {"type": "ask", "ask_id": "q", "question": "?", "options": [], "multi": False, "answer": None}]}]
    c.started = True
    c.save()
    chat._chats.clear()

    d = chat.get(c.id)
    assert d is not c and d.title == "Prawo Ohma" and d.session == c.session and d.started
    a = d.messages[1]
    assert a["done"] and a["note"] == "przerwano"
    assert a["parts"][1]["cancelled"] and a["parts"][1]["answer"] == ""

    rows = chat.list_chats("fiz", "ogolny")
    assert [r["id"] for r in rows] == [c.id] and rows[0]["count"] == 1
    assert chat.list_chats("fiz", "inna") == []
    assert chat.get("../evil") is None

    assert chat.delete(c.id)
    assert chat.list_chats() == []
    assert (proj_root(d) / ".studyflow" / "kosz" / "czaty" / f"{c.id}.json").is_file()


def proj_root(_c):
    from studyflow.store import get_store
    return get_store().root


def test_create_rejects_unknown_class(proj):
    with pytest.raises(ValueError):
        chat.create("fiz", "nie-ma")


def test_chat_gets_only_data_and_optional_base_prompt(proj, monkeypatch):
    """Rozmowa dostaje tylko dane StudyFlow (gdzie zapisywać lekcje, wygląd, język) — każde do wyłączenia —
    i prompt bazowy, jeśli go wpiszesz. Bez informacji o przedmiocie."""
    from studyflow import claude_tools
    monkeypatch.setattr(chat, "server_port", 8765)
    c = chat.create("fiz", "ogolny")
    p = c._cmd("claude")[c._cmd("claude").index("--append-system-prompt") + 1]
    assert "lessons/NNNN-nazwa.html" in p and "_assets/lekcja.css" in p and "Język nauki: polski" in p
    assert "Fizyka" not in p and "\n" not in p and not any(ch in p for ch in '%^"!')

    proj.update(lambda d: d["settings"].update(claude_lang_info=False))
    assert "Język nauki" not in claude_tools.context_text("fiz")
    proj.update(lambda d: d["settings"].update(claude_site_info=False))
    assert "--append-system-prompt" not in c._cmd("claude")  # wszystko wyłączone → zwykły Claude

    proj.update(lambda d: d["settings"].update(chat_base_prompt='Mów "krótko"!\n100% po polsku'))
    cmd = c._cmd("claude")
    assert cmd[cmd.index("--append-system-prompt") + 1] == "Mów krótko 100 po polsku"  # jedna bezpieczna linia


def test_lang_info_respects_subject_and_pl_only(proj):
    from studyflow import claude_tools
    from studyflow.store import PL_ONLY_RULE
    assert PL_ONLY_RULE not in claude_tools.lang_info("fiz")
    proj.update(lambda d: d["settings"].update(terminology="pl-only"))
    assert PL_ONLY_RULE in claude_tools.lang_info("fiz")
    proj.update(lambda d: d["subjects"][0].update(terminology="en"))  # przedmiot może mieć własne ustawienie
    assert "angielskie terminy" in claude_tools.lang_info("fiz")


def test_command_new_then_resume(c, monkeypatch):
    monkeypatch.setattr(chat, "server_port", 8765)
    cmd = c._cmd("claude")
    assert cmd[cmd.index("--session-id") + 1] == c.session and "--resume" not in cmd
    assert "Bash" in cmd[cmd.index("--disallowedTools") + 1]
    cfg = json.loads((chat.chats_dir() / f"{c.id}.mcp.json").read_text(encoding="utf-8"))
    env = cfg["mcpServers"]["studyflow"]["env"]
    assert env["STUDYFLOW_ASK_URL"].endswith(f":8765/api/chat/{c.id}/ask") and env["STUDYFLOW_ASK_TOKEN"] == c.token
    assert chat.check_token(c, c.token) and not chat.check_token(c, "zly") and not chat.check_token(c, None)
    monkeypatch.setattr(chat, "session_saved", lambda s: True)
    c.started = True
    cmd = c._cmd("claude")
    assert cmd[cmd.index("--resume") + 1] == c.session and "--session-id" not in cmd


FAKE_CLAUDE = r'''
import json, sys
sid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
for line in sys.stdin:
    text = json.loads(line)["message"]["content"][0]["text"]
    out = [{"type": "system", "subtype": "init", "session_id": sid},
           {"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m"}}},
           {"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                              "delta": {"type": "text_delta", "text": "Echo: " + text}}},
           {"type": "result", "is_error": False, "total_cost_usd": 0.001}]
    for ev in out:
        print(json.dumps(ev, ensure_ascii=False), flush=True)
'''


def test_real_process_roundtrip(c, monkeypatch, tmp_path):
    """Pełna ścieżka: proces bez okna, wiadomość przez stdin, odpowiedź z stdout, zamknięcie przy stop()."""
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLAUDE, encoding="utf-8")
    monkeypatch.setattr(chat, "server_port", 8765)
    monkeypatch.setattr(chat, "claude_exe", lambda: "claude")
    monkeypatch.setattr(chat.Chat, "_cmd", lambda self, exe: [sys.executable, str(script)])

    c.send("Cześć, zażółć gęślą jaźń")
    deadline = time.monotonic() + 15
    while c.state != "idle" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert c.state == "idle"
    assert c.messages[-1]["parts"][0]["text"] == "Echo: Cześć, zażółć gęślą jaźń"
    assert c.title == "Cześć, zażółć gęślą jaźń" and c.started
    proc = c.proc
    assert proc and proc.poll() is None  # proces czeka na kolejne wiadomości
    c.stop()
    proc.wait(timeout=10)
    assert c.proc is None


# ---------------------------------------------------------------- mostek MCP
def test_mcp_initialize_and_list():
    r = chat_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18", "capabilities": {}}})
    assert r["result"]["protocolVersion"] == "2025-06-18" and "tools" in r["result"]["capabilities"]
    assert chat_mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    tools = chat_mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    assert [t["name"] for t in tools] == ["zapytaj"] and tools[0]["inputSchema"]["required"] == ["pytanie"]
    assert chat_mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "nope"})["error"]["code"] == -32601
    bad = chat_mcp.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "inne"}})
    assert bad["error"]["code"] == -32602


@pytest.fixture()
def fake_app():
    """Fałszywe API StudyFlow: /ask zwraca id, /wait najpierw „pending”, potem odpowiedź ucznia."""
    calls = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
            calls.append((self.path, self.headers.get("X-StudyFlow-Token"), body))
            if self.headers.get("X-StudyFlow-Token") != "tok":
                self.send_response(403)
                self.end_headers()
                return
            waits = sum(1 for p, _, _ in calls if p.endswith("/wait"))
            out = {"ask": "a1"} if self.path.endswith("/ask") else \
                ({"pending": True} if waits < 2 else {"answer": "Za 3 dni"})
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/api/chat/c1/ask", calls
    srv.shutdown()


def test_mcp_tools_call_waits_for_answer(fake_app, monkeypatch):
    url, calls = fake_app
    monkeypatch.setenv("STUDYFLOW_ASK_URL", url)
    monkeypatch.setenv("STUDYFLOW_ASK_TOKEN", "tok")
    r = chat_mcp.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {
        "name": "zapytaj", "arguments": {"pytanie": "Kiedy kartkówka?", "odpowiedzi": ["Jutro", " ", "Za 3 dni"]}}})
    assert r["result"]["content"][0]["text"] == "Uczeń odpowiedział: Za 3 dni"
    assert calls[0][2] == {"question": "Kiedy kartkówka?", "options": ["Jutro", "Za 3 dni"], "multi": False,
                           "remember": False}
    assert [p for p, _, _ in calls] == ["/api/chat/c1/ask", "/api/chat/c1/ask/a1/wait", "/api/chat/c1/ask/a1/wait"]


def test_mcp_bad_token_and_no_url(fake_app):
    url, _ = fake_app
    assert "Nie udało się zapytać" in chat_mcp.ask({"pytanie": "?"}, url, "zly")
    assert "brak połączenia" in chat_mcp.ask({"pytanie": "?"}, "", "")


def test_lesson_is_only_the_skill(proj):
    """„Zrób lekcję” wysyła sam skill (domyślnie /teach) + to, co wpisał użytkownik; prompt bazowy tylko z ustawień."""
    from studyflow import claude_tools
    assert claude_tools.lesson_input() == "/teach"
    assert claude_tools.lesson_input("więcej zadań", "quiz 3/5") == "/teach quiz 3/5 więcej zadań"
    proj.update(lambda d: d["settings"].update(claude_site_info=False, claude_lang_info=False))
    assert claude_tools.base_prompt_args("lesson_base_prompt", "fiz") == []
    proj.update(lambda d: d["settings"].update(lesson_command="moj-skill", lesson_base_prompt="Krótko."))
    assert claude_tools.lesson_input() == "/moj-skill"
    assert claude_tools.base_prompt_args("lesson_base_prompt", "fiz") == ["--append-system-prompt", "Krótko."]


# ---------------------------------------------------------------- Claude w CMD w panelu (terminal.py)
def _tr(kind, content, uid, stop=None, **extra):
    msg = {"role": kind, "content": content}
    if kind == "assistant":
        msg.update(id="msg_" + uid, stop_reason=stop)
    return {"type": kind, "uuid": uid, "message": msg, **extra}


def test_transcript_builds_turn(c):
    lines = [
        _tr("user", "Co było na wykładzie?", "u1"),
        _tr("assistant", [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "C:/x/w3.md"}}], "a1", "tool_use"),
        _tr("user", [{"type": "tool_result", "tool_use_id": "t1", "content": "…"}], "u2"),
        _tr("assistant", [{"type": "thinking", "thinking": "hm"}], "a2", "end_turn"),  # samo myślenie nie kończy tury
        _tr("assistant", [{"type": "text", "text": "Prawo Ohma."}], "a3", "end_turn"),
        _tr("assistant", [{"type": "text", "text": "pomocnik"}], "s1", "end_turn", isSidechain=True),
        {"type": "attachment", "uuid": "x1"},
    ]
    states = []
    for ev in lines:
        c.handle_transcript(ev)
        states.append(c.state)
    c.handle_transcript(lines[-3])  # ta sama linia drugi raz — bez dubla
    assert [m["role"] for m in c.messages] == ["user", "assistant"]
    assert c.messages[0]["text"] == "Co było na wykładzie?" and c.title == "Co było na wykładzie?"
    parts = c.messages[1]["parts"]
    assert parts[0]["name"] == "Read" and parts[0]["status"] == "done"
    assert parts[1] == {"type": "text", "text": "Prawo Ohma."} and len(parts) == 2
    assert states[3] == "thinking" and c.state == "idle" and c.messages[1]["done"]
    assert c.path().is_file()


def test_transcript_commands_and_interrupt(c):
    c.handle_transcript(_tr("user", "<command-message>teach</command-message>\n<command-name>/teach</command-name>\n"
                                    "<command-args>szybko</command-args>", "u1"))
    c.handle_transcript(_tr("user", "<local-command-stdout>pomoc</local-command-stdout>", "u2"))
    c.handle_transcript(_tr("user", [{"type": "text", "text": "instrukcje skilla"}], "u3", isMeta=True))
    assert [m.get("text") for m in c.messages] == ["/teach szybko"] and c.state == "thinking"
    c.handle_transcript(_tr("assistant", [{"type": "text", "text": "Zaczynam…"}], "a1", "tool_use"))
    c.handle_transcript(_tr("user", [{"type": "text", "text": "[Request interrupted by user]"}], "u4"))
    assert c.state == "idle" and c.messages[-1]["note"] == "zatrzymano"


def test_send_goes_to_term_with_notes(c, monkeypatch):
    sent = []
    c.term = type("T", (), {"send_message": lambda self, t, on_fail=None: sent.append(t), "phase": "claude",
                            "interrupt": lambda self: sent.append("ESC")})()
    monkeypatch.setattr(chat.notes, "for_claude", lambda s, k: "## Termin\nkolokwium 20 stycznia")
    c.send("Co będzie na kolokwium?")
    assert sent[0].startswith("## Termin") and sent[0].endswith("Co będzie na kolokwium?")
    assert [m["text"] for m in c.messages] == ["Co będzie na kolokwium?"] and c.notes_sent  # dymek od razu
    assert c.state == "thinking"
    c.handle_transcript(_tr("user", sent[0], "u1"))
    assert [m["text"] for m in c.messages] == ["Co będzie na kolokwium?"]  # Claude go przyjął: bez drugiego dymka
    c.send("A dalej?")
    assert sent[1] == "A dalej?"
    c.interrupt()
    assert sent[-1] == "ESC" and c.proc is None


def test_term_send_failure_shows_error_and_resends_notes(c, monkeypatch):
    fails = []
    c.term = type("T", (), {"send_message": lambda self, t, on_fail=None: fails.append((t, on_fail)), "phase": "claude"})()
    monkeypatch.setattr(chat.notes, "for_claude", lambda s, k: "## Termin\nkolokwium")
    c.send("Pierwsza")
    sent, on_fail = fails[0]
    assert c.notes_sent
    on_fail("Claude czeka w okienku.")
    assert c.notes_sent == "" and c.state == "idle"  # notatki pójdą z następną wiadomością
    assert c.messages[-1]["role"] == "assistant" and "nie dotarła" in c.messages[-1]["error"]
    c.send("Druga")
    assert fails[1][0].startswith("## Termin")

    def boom(self, t, on_fail=None):
        raise RuntimeError("Nie znaleziono Claude Code")
    c.term = type("T", (), {"send_message": boom, "phase": ""})()
    c.send("Trzecia")  # bez wyjątku: komunikat w rozmowie
    assert "Nie znaleziono Claude Code" in c.messages[-1]["error"]
    assert c.notes_sent  # notatki z „Druga” (nie odrzuconej) zostają wysłane


def test_transcript_skips_compact_summary(c):
    c.handle_transcript(_tr("user", "Cześć", "u1"))
    c.handle_transcript({**_tr("user", "This session is being continued from a previous conversation…", "u2"),
                         "isCompactSummary": True, "isVisibleInTranscriptOnly": True})
    assert [m["text"] for m in c.messages if m["role"] == "user"] == ["Cześć"]


def test_send_does_not_hold_chat_lock_while_calling_term(c):
    """Chat.send nie może trzymać blokady Chat, wołając Term (Term._read woła Chat pod blokadą Term → zakleszczenie)."""
    held = []

    def send_message(self, t, on_fail=None):
        res = []  # z innego wątku — RLock tego wątku i tak by „przeszedł”

        def probe():
            got = c.lock.acquire(timeout=1)
            res.append(got)
            if got:
                c.lock.release()
        th = threading.Thread(target=probe)
        th.start()
        th.join()
        held.append(not res[0])
    c.term = type("T", (), {"send_message": send_message, "phase": "claude"})()
    c.send("Hej")
    assert held == [False]


def test_terminal_dialog_detection():
    from studyflow import terminal
    raw = "\x1b[1mDo\x1b[1Cyou\x1b[1Ctrust\x1b[1Cthe\x1b[1Cfiles\x1b[1Cin\x1b[1Cthis\x1b[1Cfolder?\x1b[0m"
    assert terminal.dialog_pending(raw)
    assert terminal.dialog_pending("Is this a project you created or one you trust?")
    assert not terminal.dialog_pending("\x1b[2K> Cześć, w czym pomóc?")


def test_terminal_idle_close_and_atomic_replay(c, monkeypatch):
    from studyflow import terminal
    t = terminal.get(c)
    t.buf = "stary ekran"
    q, first = terminal.subscribe(t)
    assert first == {"type": "replay", "data": "stary ekran", "phase": ""} and not t.idle()
    t._out("nowe")
    assert q.get_nowait() == {"type": "out", "data": "nowe"} and q.empty()
    terminal.unsubscribe(t, q)
    assert not t.idle()  # dopiero co ktoś patrzył
    t.last_active -= terminal.IDLE_CLOSE_S + 1
    assert t.idle()
    monkeypatch.setattr(chat, "session_saved", lambda s: False)
    c.save()
    terminal.close_idle()
    assert c.term is None and terminal.get(c, create=False) is None
    assert chat.get(c.id) is None and not c.path().exists()  # pusta, porzucona rozmowa znika


FAKE_TUI = r'''
import json, os, sys, uuid
sid = sys.argv[sys.argv.index("--session-id") + 1]
d = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "projects", "proj")
os.makedirs(d, exist_ok=True)
log = os.path.join(d, sid + ".jsonl")
print("Fake Claude gotowy", flush=True)
for line in sys.stdin:
    text = line.replace("\x1b[200~", "").replace("\x1b[201~", "").strip()
    if not text:
        continue
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "uuid": str(uuid.uuid4()), "message": {"role": "user", "content": text}}) + "\n")
        f.write(json.dumps({"type": "assistant", "uuid": str(uuid.uuid4()), "message": {
            "id": "m", "role": "assistant", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "Echo: " + text}]}}) + "\n")
    print("Echo: " + text, flush=True)
'''


@pytest.mark.skipif(sys.platform != "win32", reason="ConPTY tylko na Windows")
def test_term_roundtrip_real_pty(c, monkeypatch, tmp_path):
    """Pełna ścieżka: pseudokonsola z (udawanym) Claude, wiadomość z czatu wklejona do CMD, dymki z zapisu rozmowy."""
    from studyflow import terminal
    if not terminal.available():
        pytest.skip("brak pywinpty")
    script = tmp_path / "fake_tui.py"
    script.write_text(FAKE_TUI, encoding="utf-8")
    shim = tmp_path / "claude.cmd"
    shim.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cc"))
    monkeypatch.setattr(chat, "server_port", 8765)
    monkeypatch.setattr(terminal, "claude_exe", lambda: str(shim))
    monkeypatch.setattr(terminal, "READY_QUIET_S", 0.3)

    t = terminal.get(c)
    try:
        t.start(24, 100)
        assert t.phase == "claude" and c.term is t
        c.send("Cześć, zażółć gęślą jaźń")
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not (c.messages and c.messages[-1].get("done")):
            time.sleep(0.1)
        assert [m["role"] for m in c.messages] == ["user", "assistant"]
        assert c.messages[0]["text"] == "Cześć, zażółć gęślą jaźń"
        assert c.messages[1]["parts"][0]["text"] == "Echo: Cześć, zażółć gęślą jaźń" and c.state == "idle"
        assert "Echo: Cześć" in t.buf  # to samo widać w CMD
    finally:
        terminal.stop(c.id)
    assert c.term is None and not t.alive()
