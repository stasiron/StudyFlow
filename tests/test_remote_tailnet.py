import asyncio
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest


@pytest.fixture()
def env(tmp_path, monkeypatch):
    from studyflow import config, store

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    monkeypatch.setattr(config, "_config", None)
    monkeypatch.setattr(config, "_loaded_mtime", 0.0)
    from studyflow import backup
    monkeypatch.setattr(backup, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    cfg = config.load_config()
    cfg.data_dir = str(tmp_path / "Nauka")
    config.save_config(cfg)
    config.ensure_projects()
    config.set_active_project(config.load_config().projects[0]["id"])
    store.reset_store()
    yield store.get_store()
    config.set_active_project(None)
    store.reset_store()


# ---------------------------------------------------------------- start bez tokenów
def _claude_calls(monkeypatch) -> list:
    """Zapisuje każde uruchomienie procesu z `claude` w poleceniu (inne procesy działają normalnie)."""
    calls = []
    real_popen, real_run = subprocess.Popen, subprocess.run

    def is_claude(cmd):
        parts = cmd if isinstance(cmd, (list, tuple)) else [cmd]
        return any("claude" in str(p).lower() for p in parts)

    def popen(cmd, *a, **kw):
        if is_claude(cmd):
            calls.append(cmd)
            raise AssertionError(f"uruchomiono Claude: {cmd}")
        return real_popen(cmd, *a, **kw)

    def run(cmd, *a, **kw):
        if is_claude(cmd):
            calls.append(cmd)
            raise AssertionError(f"uruchomiono Claude: {cmd}")
        return real_run(cmd, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(subprocess, "run", run)
    return calls


def _run_app_startup():
    from studyflow import app

    async def go():
        async with app.lifespan(app.app):
            await asyncio.sleep(0.2)
            for t in threading.enumerate():
                if t.name == "autostart":
                    t.join(10)

    asyncio.run(go())


def test_app_startup_never_runs_claude(env, monkeypatch):
    """Otwarcie projektu (domyślne ustawienia) nie uruchamia Claude, więc nie zużywa tokenów."""
    from studyflow import engine
    monkeypatch.setattr(engine, "refresh_status", lambda: None)
    calls = _claude_calls(monkeypatch)
    _run_app_startup()
    assert calls == []


def test_autostart_skips_when_session_already_running(env, monkeypatch):
    from studyflow import claude_tools
    opened = []
    monkeypatch.setattr(claude_tools, "claude_exe", lambda: "claude")
    monkeypatch.setattr(claude_tools, "_open_console", lambda cwd, title, args: opened.append(args))
    name = claude_tools.session_name()
    assert name.startswith("StudyFlow - ")

    monkeypatch.setattr(claude_tools, "_process_cmdlines", lambda: [f'cmd /k claude --remote-control "{name}"'])
    assert claude_tools.autostart("chat")["already"]
    assert opened == []

    monkeypatch.setattr(claude_tools, "_process_cmdlines", lambda: ["cmd /k something else"])
    claude_tools.autostart("chat")
    claude_tools.autostart("server")
    chat = ["--remote-control", name]
    if sys.platform == "win32":  # wznawia ostatnią rozmowę, a gdy jej nie ma — nowa
        chat = ["--continue", *chat, "||", "claude", *chat]
    assert opened == [chat, ["remote-control", "--name", name, "--permission-mode", "acceptEdits"]]
    assert claude_tools.autostart("") is None  # wyłączone → nic


def test_lesson_prompt_only_via_explicit_request():
    """Polecenia do Claude w tle wysyłają tylko: endpoint „Zrób lekcje” i auto-lekcje po kliknięciu „Komplet”
    na zajęciach (automation.py — też świadoma decyzja użytkownika, można je wyłączyć w Ustawieniach)."""
    from pathlib import Path
    src = (Path(__file__).parent.parent / "studyflow").rglob("*.py")
    # definicje (claude_tools, gemini_tools) i wybór dostawcy projektu (ai.py) same niczego nie wysyłają
    defs = {"claude_tools.py", "gemini_tools.py", "ai.py"}
    users = [p.name for p in src if "lesson_job(" in p.read_text(encoding="utf-8") and p.name not in defs]
    assert sorted(users) == ["app.py", "automation.py"]


# ---------------------------------------------------------------- serwer strony w tailnecie
def test_allowed_paths():
    from studyflow.tailnet import allowed
    assert allowed("index.html")
    assert allowed("przedmioty/fiz/wyklad/materialy/slajdy.pdf")
    assert not allowed("studyflow.json")
    assert not allowed("studyflow.broken-2026-01-01.json")
    assert not allowed(".studyflow/logs/x.log")
    assert not allowed(".claude/skills/studyflow-teach/SKILL.md")
    assert not allowed("przedmioty/fiz/wyklad/materialy/.tekst/a.md")
    assert not allowed("_wrzuc_nagrania/a.mp3")
    assert not allowed("przedmioty/../studyflow.json")


def test_site_server_serves_only_public_files(tmp_path):
    from studyflow import tailnet
    (tmp_path / "index.html").write_text("<title>Nauka</title>", encoding="utf-8")
    (tmp_path / "studyflow.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".studyflow").mkdir()
    (tmp_path / ".studyflow" / "x.log").write_text("log", encoding="utf-8")
    sub = tmp_path / "przedmioty" / "fiz"
    sub.mkdir(parents=True)
    (sub / "index.html").write_text("<title>Fizyka</title>", encoding="utf-8")
    (sub / "notatki.txt").write_text("zażółć", encoding="utf-8")
    port = tailnet._start_server(tmp_path)
    base = f"http://127.0.0.1:{port}/"
    try:
        assert b"Nauka" in urllib.request.urlopen(base).read()
        r = urllib.request.urlopen(base + "przedmioty/fiz/notatki.txt")
        assert "charset=utf-8" in r.headers["Content-Type"] and r.read().decode() == "zażółć"
        assert b"Fizyka" in urllib.request.urlopen(base + "przedmioty/fiz/").read()
        for bad in ("studyflow.json", ".studyflow/x.log", "przedmioty/", "przedmioty/%2e%2e/studyflow.json"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + bad)
            assert e.value.code == 404, bad

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **kw):
                return None
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.build_opener(NoRedirect).open(base + "przedmioty/fiz")
        assert e.value.code == 301 and e.value.headers["Location"] == "fiz/"  # względne
    finally:
        tailnet._stop_server()


def test_explain_admin_error():
    from studyflow.tailnet import explain
    msg, fix = explain("sending serve config: 401 Unauthorized: must be a Windows local admin to serve a path")
    assert "administratora" in msg and fix == "tailscale serve reset"


def test_restart_takes_address_down_then_up(tmp_path, monkeypatch):
    """„Przeładuj” zdejmuje stary adres i lokalny serwer, potem stawia wszystko od nowa (nowy lokalny port)."""
    from studyflow import tailnet
    (tmp_path / "index.html").write_text("<title>Nauka</title>", encoding="utf-8")
    calls = []

    def fake_ts(*args, timeout=25):
        calls.append(args)
        if args[:2] == ("status", "--json"):
            out = '{"BackendState": "Running", "Self": {"DNSName": "komp.tail.ts.net."}}'
        else:
            out = ""
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr(tailnet, "_ts", fake_ts)
    monkeypatch.setattr(tailnet, "project_port", lambda pid, key="tailnet_port": 8443)
    try:
        st = tailnet.start(tmp_path, "p")
        assert st["active"] and st["url"] == "https://komp.tail.ts.net:8443/"
        calls.clear()
        st = tailnet.restart(tmp_path, "p")
        assert st["active"] and not st["busy"] and st["url"] == "https://komp.tail.ts.net:8443/"
        assert calls[0] == ("serve", "--https=8443", "off")
        assert calls[-1][:3] == ("serve", "--bg", "--https=8443")
        new_local = tailnet.site._server.server_address[1]
        assert calls[-1][3] == f"http://127.0.0.1:{new_local}"
        assert b"Nauka" in urllib.request.urlopen(f"http://127.0.0.1:{new_local}/").read()
    finally:
        tailnet.stop()
