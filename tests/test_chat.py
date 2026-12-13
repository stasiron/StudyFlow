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


def test_console_data_start_sent_and_stats(c, monkeypatch, tmp_path):
    """Konsola pokazuje polecenie startu, dokładnie wysłany tekst (z notatkami) i czas tury."""
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLAUDE, encoding="utf-8")
    monkeypatch.setattr(chat, "server_port", 8765)
    monkeypatch.setattr(chat, "claude_exe", lambda: "claude")
    monkeypatch.setattr(chat.Chat, "_cmd", lambda self, exe: [sys.executable, str(script)])
    monkeypatch.setattr(chat.notes, "for_claude", lambda s, k: "## Termin\nkolokwium 20 stycznia")

    c.send("Co będzie na kolokwium?")
    first = c.messages[0]
    assert first["start"]["cmd"].startswith("claude ") and first["start"]["cwd"]
    assert first["sent"].startswith("## Termin") and first["sent"].endswith("Co będzie na kolokwium?")
    deadline = time.monotonic() + 15
    while c.state != "idle" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert c.messages[-1]["stats"]["cost"] == pytest.approx(0.001)
    assert "Echo: ## Termin" in c.messages[-1]["parts"][0]["text"]  # Claude dostał notatki

    c.send("A dalej?")  # ten sam proces, notatki bez zmian → bez startu i bez dopisku
    assert "start" not in c.messages[-1] and "sent" not in c.messages[-1]
    c.stop()


def test_show_cmd_shortens_long_args():
    shown = chat.show_cmd(["C:/x/claude.cmd", "-p", "--append-system-prompt", "x" * 500, "--name", "Fizyka - Wykład"])
    assert shown.startswith("claude -p --append-system-prompt ")
    assert "(+430 znaków)" in shown and '"Fizyka - Wykład"' in shown
