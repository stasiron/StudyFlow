"""Współpraca aplikacji z instalatorem: installer.json, opcje przy pierwszym starcie, --quit, autostart."""
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from studyflow import __main__ as main_mod
from studyflow import app, config, engine, firstrun, jobs, winapp


@pytest.fixture()
def setup_copy(tmp_path, monkeypatch):
    """Kopia „z instalatora”: installer.json obok pakietu, osobny LOCAL_DIR."""
    info = tmp_path / "installer.json"
    monkeypatch.setattr(winapp, "SETUP_INFO", info)
    monkeypatch.setattr(config, "LOCAL_DIR", tmp_path / "local")

    def write(**opts):
        info.write_text(json.dumps({"version": "0.7.0", **opts}), encoding="utf-8")
    return write


def test_setup_info(setup_copy, tmp_path):
    assert winapp.setup_info() is None and not winapp.installed_by_setup()
    setup_copy(desktop=True)
    assert winapp.installed_by_setup() and winapp.setup_info()["desktop"] is True
    (tmp_path / "installer.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"version": "1"}).encode())  # BOM z Inno
    assert winapp.setup_info() == {"version": "1"}
    (tmp_path / "installer.json").write_text("[1]", encoding="utf-8")
    assert winapp.setup_info() is None


def test_autostart_applied_once(setup_copy, monkeypatch):
    calls = []
    monkeypatch.setattr(winapp, "set_autostart", lambda pid: calls.append(pid))
    assert not firstrun.apply_autostart("p1")  # bez instalatora nic
    setup_copy(autostart=True)
    assert firstrun.apply_autostart("p1")
    assert not firstrun.apply_autostart("p2")  # tylko raz — wyłączenie w Ustawieniach nie wraca
    assert calls == ["p1"]


@pytest.fixture()
def fake_engine(monkeypatch):
    state = {"installed": False, "models": [], "started": [], "downloads": []}

    class J:
        def __init__(self, kind, **meta):
            self.id, self.kind, self.meta, self.status = f"j{len(state['started'])}", kind, meta, "running"

    def install(variant):
        j = J("engine", variant=variant)
        state["started"].append(j)
        return j

    def download(model, diarize):
        state["downloads"].append(model)
        return J("download", model=model)

    monkeypatch.setattr(engine, "read_status", lambda: {"installed": state["installed"]})
    monkeypatch.setattr(engine, "downloaded_models", lambda: state["models"])
    monkeypatch.setattr(engine, "has_nvidia", lambda: False)
    monkeypatch.setattr(jobs, "install_engine", install)
    monkeypatch.setattr(jobs, "download_model", download)
    monkeypatch.setattr(jobs, "list_jobs", lambda: [])
    monkeypatch.setattr(jobs, "_on_finish", [])
    return state


def test_whisper_cpu_installs_engine_then_medium(proj, setup_copy, fake_engine):
    setup_copy(whisper="cpu")
    jid = firstrun.apply_whisper(proj)
    assert jid and proj.settings["engine"]["model"] == "medium"
    job = fake_engine["started"][0]
    assert job.meta == {"variant": "cpu", "firstrun": True}
    job.status = "done"
    for fn in jobs._on_finish:
        fn(job)
    assert fake_engine["downloads"] == ["medium"]
    assert firstrun.apply_whisper(proj) is None  # drugi start: już nie


def test_whisper_engine_present_only_downloads_model(proj, setup_copy, fake_engine):
    fake_engine["installed"] = True
    setup_copy(whisper="cuda")
    firstrun.apply_whisper(proj)
    assert fake_engine["started"] == [] and fake_engine["downloads"] == ["large-v3"]


def test_whisper_not_chosen(proj, setup_copy, fake_engine):
    setup_copy(whisper=None)
    assert firstrun.apply_whisper(proj) is None and fake_engine["started"] == []


def test_uv_env_only_for_setup_copy(tmp_path, monkeypatch):
    for var in ("UV_PYTHON_INSTALL_DIR", "UV_CACHE_DIR"):  # setenv zapamiętuje stan sprzed testu (sprząta po nim)
        monkeypatch.setenv(var, "")
        monkeypatch.delenv(var)
    monkeypatch.setattr(config, "PACKAGE_DIR", tmp_path / "studyflow")
    config.apply_uv_env()
    import os
    assert "UV_PYTHON_INSTALL_DIR" not in os.environ
    (tmp_path / "installer.json").write_text("{}", encoding="utf-8")
    config.apply_uv_env()
    assert os.environ["UV_PYTHON_INSTALL_DIR"] == str(config.UV_PYTHON_DIR)
    assert os.environ["UV_CACHE_DIR"] == str(config.UV_CACHE_DIR)


def test_quit_endpoint_needs_header(monkeypatch):
    called = threading.Event()
    monkeypatch.setitem(app.window_hooks, "quit", called.set)

    class Req:
        def __init__(self, h):
            self.headers = h
    with pytest.raises(app.HTTPException):
        app.app_quit(Req({}))
    assert app.app_quit(Req({"X-StudyFlow-Quit": "1"})) == {"ok": True}
    assert called.wait(2)


def test_quit_all_asks_then_kills(tmp_path, monkeypatch):
    """Okno, które nie zamknie się samo, jest dobijane po czasie; prośba idzie z nagłówkiem."""
    got = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            got.append((self.path, self.headers.get("X-StudyFlow-Quit")))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    stubborn = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        run = tmp_path / "running"
        run.mkdir()
        (run / "p1.json").write_text(json.dumps({"port": srv.server_address[1], "pid": stubborn.pid}), encoding="utf-8")
        monkeypatch.setattr(main_mod, "RUN_DIR", run)
        assert main_mod._alive(stubborn.pid)
        assert main_mod.quit_all(timeout=0.5) == 1
        assert got == [("/api/app/quit", "1")]
        stubborn.wait(timeout=10)
        assert not main_mod._alive(stubborn.pid)
    finally:
        srv.shutdown()
        if stubborn.poll() is None:
            stubborn.kill()


def test_ensure_registered_setup_copy_drops_old_entry(setup_copy, monkeypatch):
    """Kopia z instalatora: nie zakłada skrótów ani wpisu, a stary wpis skryptu dla tego folderu usuwa."""
    setup_copy()
    removed, written = [], []
    monkeypatch.setattr(winapp, "upgrade_shortcuts", lambda folder: 0)
    monkeypatch.setattr(winapp, "desktop_dir", lambda: None)
    monkeypatch.setattr(winapp, "read_uninstall", lambda key=None: {"InstallLocation": str(winapp.APP_DIR)})
    monkeypatch.setattr(winapp, "unregister_uninstall", lambda key=None: removed.append(key))
    monkeypatch.setattr(winapp, "write_shortcut", lambda *a, **k: written.append(a))
    monkeypatch.setattr(winapp, "register_uninstall", lambda *a: written.append("reg"))
    monkeypatch.setattr(winapp, "register_protocol", lambda: written.append("proto"))
    winapp.ensure_registered()
    assert removed == [None] and written == []
