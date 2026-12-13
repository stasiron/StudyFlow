"""Notatki ucznia (KONTEKST.md): zapis z rozmowy, „Dołącz notatki”, szybka lekcja i przejście rozmowy do CMD."""
import json

import pytest

from studyflow import chat, notes


@pytest.fixture()
def c(proj):
    chat._chats.clear()
    yield chat.create("fiz", "ogolny")
    chat._chats.clear()


def test_add_replaces_same_heading_and_appends_free_notes(proj):
    notes.add("fiz", "ogolny", "Kiedy egzamin?", "28 stycznia")
    notes.add("fiz", "ogolny", "Jaki kalkulator?", "prosty")
    notes.add("fiz", "ogolny", "Kiedy egzamin?", "4 lutego")  # zmiana terminu — nowsza wygrywa
    notes.add("fiz", "ogolny", "Notatka z rozmowy", "A")
    notes.add("fiz", "ogolny", "Notatka z rozmowy", "B")       # wolne notatki się nie zastępują
    text = notes.read("fiz", "ogolny")
    assert text.startswith("# Notatki dla Claude")
    assert "4 lutego" in text and "28 stycznia" not in text and text.count("## Kiedy egzamin?") == 1
    assert text.index("Kiedy egzamin?") < text.index("Jaki kalkulator?")  # zostaje na swoim miejscu
    assert text.count("## Notatka z rozmowy") == 2
    assert "nie zmieniaj" in notes.for_claude("fiz", "ogolny") and "prosty" in notes.for_claude("fiz", "ogolny")
    notes.write("fiz", "ogolny", "")
    assert notes.read("fiz", "ogolny") == "" and notes.for_claude("fiz", "ogolny") == ""


def test_remembered_answer_goes_to_notes_quiz_answer_does_not(c):
    aid = c.ask("Kiedy masz egzamin?", ["W styczniu", "W lutym"], False, remember=True)
    c.answer(aid, "W lutym")
    quiz = c.ask("Ile to 2+2?", ["3", "4"], False)
    c.answer(quiz, "4")
    text = notes.read("fiz", "ogolny")
    assert "## Kiedy masz egzamin?\nW lutym" in text and "2+2" not in text
    parts = [p for m in c.messages for p in m.get("parts", []) if p["type"] == "ask"]
    assert parts[0].get("pinned") and not parts[1].get("pinned")

    c.pin(ask_id=quiz)  # 📌 ręcznie
    assert "## Ile to 2+2?\n4" in notes.read("fiz", "ogolny")
    with pytest.raises(ValueError):
        c.pin(mid="nie-ma")


def test_headings_in_body_are_demoted_and_match_ignores_case_and_spaces(proj):
    notes.add("fiz", "ogolny", "Notatka z rozmowy", "## Wzory\nv = λ·f\n# Duży\n#hashtag zostaje")
    notes.add("fiz", "ogolny", "Wzory", "inne")
    text = notes.read("fiz", "ogolny")
    assert "### Wzory\nv = λ·f" in text and "### Duży" in text and "#hashtag zostaje" in text
    assert "## Wzory\ninne" in text  # osobny wpis, przypięta notatka nietknięta
    notes.write("fiz", "ogolny", text.replace("## Wzory\ninne", "## wzory  \ninne"))  # ręczna edycja
    notes.add("fiz", "ogolny", "Wzory", "nowe")
    text = notes.read("fiz", "ogolny")
    assert "nowe" in text and "inne" not in text and "v = λ·f" in text


def test_pin_claude_message(c):
    c.messages.append({"id": "m1", "role": "assistant", "done": True, "ts": 1,
                       "parts": [{"type": "text", "text": "Egzamin: 3 zadania + teoria."}]})
    c.pin(mid="m1")
    assert "## Notatka z rozmowy\nEgzamin: 3 zadania + teoria." in notes.read("fiz", "ogolny")
    assert c.messages[-1]["pinned"]


def test_notes_sent_once_and_only_when_enabled(c):
    assert c._with_notes("cześć") == "cześć"  # brak notatek
    notes.add("fiz", "ogolny", "Kiedy egzamin?", "28 stycznia")
    first = c._with_notes("cześć")
    assert "28 stycznia" in first and first.endswith("Wiadomość ucznia:\ncześć")
    c.handle({"type": "result", "is_error": True, "result": "Błąd logowania"})  # tura się nie udała
    assert "28 stycznia" in c._with_notes("jeszcze raz")  # więc notatki idą ponownie
    c.handle({"type": "result", "is_error": False, "result": "ok"})
    assert c._with_notes("dalej") == "dalej"  # dostał je — Claude je pamięta
    notes.add("fiz", "ogolny", "Kiedy egzamin?", "4 lutego")
    assert "4 lutego" in c._with_notes("a teraz?")  # zmieniły się — idą jeszcze raz
    c.handle({"type": "result", "is_error": False, "result": "ok"})
    c.set_notes(False)
    assert c._with_notes("bez") == "bez"
    c.set_notes(True)
    assert "4 lutego" in c._with_notes("z")  # po ponownym włączeniu znowu
    chat._chats.clear()
    assert chat.get(c.id).notes is True


def test_to_cmd_resumes_same_session(c, monkeypatch):
    opened, saved = [], {"v": False}
    monkeypatch.setattr(chat, "_open_console", lambda cwd, title, args: opened.append((cwd, title, args)))
    monkeypatch.setattr(chat, "session_saved", lambda sid: saved["v"])
    c.to_cmd()  # rozmowa jeszcze nie zaczęta → nowa sesja o tym samym id
    assert not c.started  # w CMD nic nie napisano → aplikacja nie może zakładać, że sesja istnieje
    assert c._session_args() == ["--session-id", c.session]
    saved["v"] = True     # w CMD padła wiadomość — Claude Code zapisał rozmowę
    c.to_cmd()
    assert opened[0][2][:2] == ["--session-id", c.session] and opened[1][2][:2] == ["--resume", c.session]
    assert c._session_args() == ["--resume", c.session] and str(opened[0][0]).endswith("ogolny")
    assert "CMD" in c.messages[-1]["note"]


def test_lesson_job_gets_notes_on_stdin_and_no_questions_rule(proj, monkeypatch):
    from studyflow import claude_tools, jobs
    from studyflow.store import get_store
    notes.add("fiz", "ogolny", "Kiedy egzamin?", "28 stycznia")
    seen = {}

    def run_proc(job, cmd, cwd, env, on_line, stdin_text):
        seen["cmd"], seen["stdin"] = cmd, stdin_text
        (cwd / "lessons" / "0001-a.html").write_text("<title>A</title>", encoding="utf-8")
        on_line(json.dumps({"type": "result", "result": "ok"}))
        return 0
    monkeypatch.setattr(claude_tools, "claude_exe", lambda: "claude")
    monkeypatch.setattr(jobs, "_run_proc", run_proc)
    monkeypatch.setattr(jobs, "start_background", lambda job, fn: (fn(job), job)[1])
    monkeypatch.setattr("studyflow.site.rebuild", lambda *a, **k: None)
    get_store()  # projekt z fixture
    claude_tools.lesson_job("fiz", "ogolny", ["przedmioty/fiz/ogolny/transkrypcje/2026-12-02_wyklad.md"])
    assert seen["stdin"].startswith("/teach") and "28 stycznia" in seen["stdin"]
    assert "2026-12-02_wyklad.md" in seen["stdin"]  # wybrane nagranie trafia do Claude
    system = seen["cmd"][seen["cmd"].index("--append-system-prompt") + 1]
    assert "NIE zadawaj" in system and "KONTEKST.md" not in seen["cmd"][0]
