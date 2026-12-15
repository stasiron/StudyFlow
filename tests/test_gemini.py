"""Gemini przez Antigravity CLI (`agy`): zdarzenia lekcji, zasady w folderze zajęć, konwersja projektu, rozmowy."""
import json
from pathlib import Path

import pytest

from studyflow import ai, chat, gemini_tools, jobs, terminal

FIX = Path(__file__).parent / "fixtures" / "agy"


def _events(name: str) -> list[str]:
    return (FIX / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()


def _reader(name: str) -> gemini_tools.EventReader:
    r = gemini_tools.EventReader(jobs.Job("lesson", "test", {}))
    for line in _events(name):
        r.line(line)
    return r


# ---------------------------------------------------------------- zdarzenia `agy -p --output-format stream-json`
def test_simple_turn_text_and_tokens():
    r = _reader("prosta")
    assert r.final["status"] == "SUCCESS" and r.final["response"].strip() == "ok"
    assert r.conversation in gemini_tools._own_ids  # rozmowa lekcji nie zostanie wzięta za rozmowę z CMD
    assert r.tokens() == {"total": 12305, "input": 12273, "output": 32, "thinking": 30, "cached": 0}
    assert any(line.startswith("💬 ok") for line in r.job.lines)


def test_tools_and_streamed_text_in_log():
    r = _reader("skill_zapis")
    tools = [line for line in r.job.lines if line.startswith("🔧")]
    assert tools[0].startswith("🔧 read_file ") and tools[0].endswith("SKILL.md")
    assert tools[1].startswith("🔧 write_file ") and tools[1].endswith("wynik.txt")
    # delty jednej wypowiedzi sklejone w jedną linię dziennika
    assert any(line.startswith("💬 KALAFIOR BROKUL") and "wynik.txt" in line for line in r.job.lines)


def test_denied_shell_command_is_reported():
    r = _reader("odmowa_polecenia")
    assert r.final["denied_actions"] == [{"action": "command", "display_name": "Bash"}]
    assert any(line.startswith("⚠ run_command:") for line in r.job.lines)


def test_denied_reason_names_the_action():
    assert "polecenie powłoki" in gemini_tools.denied_reason([{"action": "command", "display_name": "Bash"}])
    assert gemini_tools.denied_reason([{"action": "read_file", "display_name": "ReadFile"}]) == \
        " (agy w tle nie pozwolił na: read_file)"
    assert gemini_tools.denied_reason([]) == ""


def test_rejected_media_names_opened_files():
    r = gemini_tools.EventReader(jobs.Job("lesson", "test", {}))
    for path in ("C:/z/materialy/notatki.md", "C:/z/materialy/Lab 1.pdf", "C:/z/materialy/tablica.jpeg"):
        r.line(json.dumps({"event": "step_update", "step_update": {
            "step_type": "tool", "state": "ACTIVE", "tool_name": "read_file",
            "tool_info": {"name": "read_file", "parameters": {"Path": path}}}}))
    r.line(json.dumps({"event": "result", "result": {"status": "ERROR", "error":
        "INVALID_ARGUMENT (code 400): Unable to process input: the file or media data is empty, corrupted, or malformed."}}))
    msg = r.error_text(0)
    assert "Lab 1.pdf, tablica.jpeg" in msg and "notatki.md" not in msg and "INVALID_ARGUMENT" in msg
    r.final["error"] = "quota exceeded"
    assert r.error_text(0) == "quota exceeded"


def test_non_json_lines_are_logged():
    r = gemini_tools.EventReader(jobs.Job("lesson", "test", {}))
    r.line("jetski: no output produced\n")
    assert r.job.lines[-1] == "jetski: no output produced"


# ---------------------------------------------------------------- polecenie lekcji
def test_lesson_prompt_and_command(proj):
    proj.update(lambda d: d["settings"].update(gemini_model="gemini-4-neon-high", lesson_base_prompt="Krótko."))
    prompt = gemini_tools.lesson_prompt("fiz", "ogolny", ["przedmioty/fiz/ogolny/transkrypcje/w1.md"], extra="o prądzie")
    assert prompt.startswith("/teach o prądzie")
    assert "w1.md" in prompt and "Krótko." in prompt
    assert gemini_tools.TOOLS_RULE in prompt and "NIE zadawaj uczniowi" in prompt
    cmd = gemini_tools.lesson_cmd("agy.exe", prompt, proj.root)
    assert cmd[:5] == ["agy.exe", "--output-format", "stream-json", "--mode", "accept-edits"]
    assert cmd[cmd.index("--model") + 1] == "gemini-4-neon-high"
    assert cmd[cmd.index("--add-dir") + 1] == str(proj.root)  # _assets/ projektu do odczytu
    assert json.loads(cmd[cmd.index("--settings") + 1]) == gemini_tools.LESSON_SETTINGS
    assert cmd[-1] == "--print=" + prompt  # jeden argument: prompt od „-” nie zostanie wzięty za opcję


def test_lesson_prompt_fits_command_line(proj):
    from studyflow import notes
    notes.write("fiz", "ogolny", "x" * 40_000, proj)
    prompt = gemini_tools.lesson_prompt("fiz", "ogolny", [])
    assert len(prompt) <= gemini_tools.MAX_ARG_CHARS
    assert notes.NOTES_FILE in prompt and gemini_tools.TOOLS_RULE in prompt


def test_model_name_is_validated(proj):
    proj.update(lambda d: d["settings"].update(gemini_model="x --dangerously-skip-permissions"))
    assert gemini_tools.model_args() == []


def test_parse_models_and_conversations():
    models = gemini_tools.parse_models("Fetching available models...\ngemini-4-neon-high\tGemini 4 Neon (High)\n"
                                       "claude-opus-5-5-low\tClaude Opus 5.5 (Low)\n")
    assert models == [{"id": "gemini-4-neon-high", "name": "Gemini 4 Neon (High)"}]
    listing = """Saved conversations: 3 (total 1.3 MB)

ID                                    SIZE      MODIFIED          STATUS  TITLE
607d53a4-5327-41fc-8081-ada9900fb58c  480.0 KB  2026-12-14 14:35  idle    Fizyka - prąd
24bd1fbb-bfc2-4dee-8ff6-15eb17618031  480.0 KB  2026-12-14 14:36  idle    -
65332305-01d0-44f9-9783-815b0cf65e20  416.0 KB  2026-12-14 14:36  idle    (untitled)
"""
    assert gemini_tools.parse_conversations(listing) == {
        "607d53a4-5327-41fc-8081-ada9900fb58c": "Fizyka - prąd",
        "24bd1fbb-bfc2-4dee-8ff6-15eb17618031": "",
        "65332305-01d0-44f9-9783-815b0cf65e20": ""}


def test_new_conversation_only_when_unambiguous():
    a, b, lesson = "a" * 8 + "-0000-0000-0000-" + "0" * 12, "b" * 8 + "-0000-0000-0000-" + "0" * 12, "lesson-id"
    gemini_tools._own_ids.add(lesson)
    assert gemini_tools.new_conversation({a}, {a: "", b: "Rozmowa", lesson: ""}) == (b, "Rozmowa")
    assert gemini_tools.new_conversation({a}, {a: ""}) is None
    assert gemini_tools.new_conversation(set(), {a: "", b: ""}) is None  # dwie nowe — nie zgadujemy
    assert gemini_tools.new_conversation(None, {b: ""}) is None


# ---------------------------------------------------------------- zasady w folderze zajęć
def test_rules_written_refreshed_and_removed(proj):
    folder = proj.class_dir("fiz", "ogolny")
    folder.mkdir(parents=True, exist_ok=True)
    path = gemini_tools.write_rules(proj, "fiz", "ogolny")
    text = path.read_text(encoding="utf-8")
    assert path == folder / ".agents" / "rules" / "studyflow.md"
    assert text.startswith("---\ntrigger: always_on\n---") and gemini_tools.RULES_MARK in text
    assert "lessons/NNNN-nazwa.html" in text and gemini_tools.TOOLS_RULE in text
    proj.update(lambda d: d["settings"].update(chat_base_prompt="Mów po imieniu."))
    assert "Mów po imieniu." in gemini_tools.write_rules(proj, "fiz", "ogolny").read_text(encoding="utf-8")
    assert gemini_tools.remove_rules(proj, "fiz", "ogolny")
    assert not (folder / ".agents").exists()  # puste foldery też znikają


def test_own_rules_file_is_never_touched(proj):
    path = proj.class_dir("fiz", "ogolny") / gemini_tools.RULES_FILE
    path.parent.mkdir(parents=True)
    path.write_text("moje zasady", encoding="utf-8")
    assert gemini_tools.write_rules(proj, "fiz", "ogolny") is None
    assert not gemini_tools.remove_rules(proj, "fiz", "ogolny")
    assert path.read_text(encoding="utf-8") == "moje zasady"


def test_rules_never_published():
    from studyflow import publish, tailnet
    assert not tailnet.allowed("przedmioty/fiz/ogolny/.agents/rules/studyflow.md")
    assert not publish._allowed(Path("przedmioty/fiz/ogolny/.agents/rules/studyflow.md"))


def test_skill_found_in_gemini_places(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert not gemini_tools.skill_found("/teach", tmp_path / "zajecia")
    (tmp_path / ".gemini" / "config" / "skills" / "teach").mkdir(parents=True)
    (tmp_path / ".gemini" / "config" / "skills" / "teach" / "SKILL.md").write_text("x", encoding="utf-8")
    assert gemini_tools.skill_found("/teach coś", tmp_path / "zajecia")


# ---------------------------------------------------------------- dostawca projektu i konwersja
@pytest.fixture()
def fresh(proj, monkeypatch):
    chat._chats.clear()
    monkeypatch.setattr(jobs, "_jobs", {})  # zadania z innych testów nie blokują konwersji
    yield proj
    chat._chats.clear()


def test_default_provider_is_claude(fresh):
    assert ai.provider() == "claude" and ai.name() == "Claude"


def test_convert_both_ways_is_idempotent(fresh, monkeypatch):
    monkeypatch.setattr(gemini_tools, "agy_exe", lambda: "agy.exe")
    folder = fresh.class_dir("fiz", "ogolny")
    (folder / "lessons").mkdir(parents=True)
    lesson = folder / "lessons" / "0001-prad.html"
    lesson.write_text("<title>Prąd</title>", encoding="utf-8")
    (folder / "KONTEKST.md").write_text("# notatki", encoding="utf-8")
    mcp = chat.chats_dir() / "abc.mcp.json"
    mcp.parent.mkdir(parents=True, exist_ok=True)
    mcp.write_text("{}", encoding="utf-8")

    out = ai.convert("gemini")
    assert out["provider"] == "gemini" and ai.provider() == "gemini"
    assert out["added"] == 1 and out["removed"] == 1 and not mcp.exists()
    assert (folder / gemini_tools.RULES_FILE).is_file()
    assert ai.convert("gemini")["added"] == 0  # drugi raz nic nie zmienia

    out = ai.convert("claude")
    assert out["provider"] == "claude" and out["removed"] == 1
    assert not (folder / ".agents").exists()
    assert lesson.read_text(encoding="utf-8") == "<title>Prąd</title>"  # wspólne pliki bez zmian
    assert (folder / "KONTEKST.md").is_file()


def test_convert_refused_while_busy(fresh, monkeypatch):
    monkeypatch.setattr(terminal, "open_count", lambda: 1)
    with pytest.raises(RuntimeError, match="CMD"):
        ai.convert("gemini")
    assert ai.provider() == "claude"
    with pytest.raises(ValueError):
        ai.convert("openai")


def test_lesson_job_goes_to_project_provider(fresh, monkeypatch):
    from studyflow import claude_tools
    calls = []
    monkeypatch.setattr(claude_tools, "lesson_job", lambda *a, **k: calls.append("claude"))
    monkeypatch.setattr(gemini_tools, "lesson_job", lambda *a, **k: calls.append("gemini"))
    ai.lesson_job("fiz", "ogolny", [])
    fresh.update(lambda d: d["settings"].update(ai_provider="gemini"))
    ai.lesson_job("fiz", "ogolny", [])
    assert calls == ["claude", "gemini"]


def test_remote_control_only_with_claude(fresh):
    from studyflow import claude_tools
    fresh.update(lambda d: d["settings"].update(ai_provider="gemini"))
    with pytest.raises(RuntimeError, match="Gemini"):
        claude_tools.open_terminal("fiz", "ogolny")
    with pytest.raises(RuntimeError, match="Gemini"):
        claude_tools.open_remote_server()
    assert claude_tools.autostart("chat") is None


# ---------------------------------------------------------------- rozmowy z polem provider
def test_chat_provider_saved_and_old_files_are_claude(fresh):
    fresh.update(lambda d: d["settings"].update(ai_provider="gemini"))
    c = chat.create("fiz", "ogolny")
    assert c.provider == "gemini" and c.session == "" and not c.started
    c.save()
    raw = json.loads(c.path().read_text(encoding="utf-8"))
    assert raw["provider"] == "gemini"
    raw.pop("provider")  # plik ze starszej wersji StudyFlow
    old = c.path().with_name("old1.json")
    old.write_text(json.dumps({**raw, "id": "old1", "session": "s-1", "started": True}), encoding="utf-8")
    loaded = chat.Chat.load(old)
    assert loaded.provider == "claude" and loaded.session == "s-1"
    assert {x["id"]: x["provider"] for x in chat.list_chats()} == {c.id: "gemini", "old1": "claude"}


def test_other_provider_chat_is_read_only(fresh):
    c = chat.create("fiz", "ogolny")  # rozmowa z Claude
    fresh.update(lambda d: d["settings"].update(ai_provider="gemini"))
    assert "Claude" in c.read_only()
    with pytest.raises(RuntimeError, match="tylko przeczytać"):
        c.send("cześć")
    with pytest.raises(RuntimeError):
        c.to_cmd()


def test_gemini_chat_needs_cmd(fresh):
    fresh.update(lambda d: d["settings"].update(ai_provider="gemini"))
    c = chat.create("fiz", "ogolny")
    with pytest.raises(RuntimeError, match="CMD"):
        c.send("cześć")


def test_gemini_cmd_resumes_resolved_conversation(fresh, monkeypatch):
    """Nowa rozmowa w CMD: id poznajemy po fakcie (jedyna nowa rozmowa agy); następny start ją wznawia."""
    fresh.update(lambda d: d["settings"].update(ai_provider="gemini", gemini_model="gemini-4-neon-low"))
    c = chat.create("fiz", "ogolny")
    t = terminal.Term(c)
    spawned = []
    listing = [{"old": ""}]
    monkeypatch.setattr(terminal, "available", lambda: True)
    monkeypatch.setattr(gemini_tools, "agy_exe", lambda: "agy.exe")
    monkeypatch.setattr(gemini_tools, "conversations", lambda: dict(listing[-1]))
    monkeypatch.setattr(terminal.Term, "_spawn", lambda self, argv, cwd, env, phase: spawned.append(argv))

    t._spawn_claude()
    assert spawned[-1] == ["agy.exe", "--mode", "accept-edits", "--model", "gemini-4-neon-low", "--add-dir", str(fresh.root)]
    assert (fresh.class_dir("fiz", "ogolny") / gemini_tools.RULES_FILE).is_file()

    listing.append({"old": "", "nowa-rozmowa": "Prąd stały"})
    t.resolve_conversation()
    assert c.session == "nowa-rozmowa" and c.started and c.title == "Prąd stały"

    t._spawn_claude()
    assert spawned[-1][:3] == ["agy.exe", "--conversation", "nowa-rozmowa"]


def test_discard_empty_keeps_started_gemini_chat(fresh):
    fresh.update(lambda d: d["settings"].update(ai_provider="gemini"))
    c = chat.create("fiz", "ogolny")
    c.session, c.started = "x", True
    assert not chat.discard_empty(c.id)
    c2 = chat.create("fiz", "ogolny")
    assert chat.discard_empty(c2.id)


def test_history_keeps_gemini_tokens(tmp_path):
    job = jobs.Job("lesson", "Lekcja: test", {"provider": "gemini"})
    job._history_file = jobs.history_file(tmp_path)
    job.status, job.result = "done", {"text": "długi tekst", "tokens": {"total": 125005}, "provider": "gemini"}
    jobs._save_history(job)
    rec = json.loads(job._history_file.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["result"] == {"tokens": {"total": 125005}, "provider": "gemini"}  # bez pełnego tekstu odpowiedzi
