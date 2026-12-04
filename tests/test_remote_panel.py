"""Panel sterowania w tailnecie: budzenie rozmów Claude z Remote Control — i dwie niezależne strony w Tailnet."""
import json
import subprocess
import urllib.error
import urllib.request

import pytest

from tests.test_materials import env  # noqa: F401  (fixture)

OWNER = "student@example.com"


@pytest.fixture()
def panel(env, monkeypatch):  # noqa: F811
    """Lokalny serwer panelu (bez Tailscale) z udawanym Claude: zapisuje, co by otworzył."""
    from studyflow import claude_tools, remote_panel, tailnet
    env.update(lambda d: d["subjects"].append({"id": "arch", "name": "Stary", "archived": "Z1",
                                               "forms": [{"id": "ogolny", "name": "Ogólne"}]}))
    opened, running = [], set()

    def fake_console(cwd, title, args):
        opened.append((str(cwd), title, args))
        running.add(title)

    monkeypatch.setattr(claude_tools, "claude_exe", lambda: "claude")
    monkeypatch.setattr(claude_tools, "_open_console", fake_console)
    monkeypatch.setattr(claude_tools, "_process_cmdlines",
                        lambda: [f'claude --remote-control "{t}"' for t in running])
    monkeypatch.setattr(remote_panel, "_cache", {"t": 0.0, "running": set()})
    share = tailnet.Share("test", "tailnet_test_port", tailnet._panel_handler, "Panel")
    share.owner = OWNER
    port = share._start_server(env.root)
    try:
        yield f"127.0.0.1:{port}", opened, running
    finally:
        share._stop_server()


def _req(host, path, body=None, login=OWNER, origin=None, ctype="application/json"):
    headers = {"Host": host}
    if login:
        headers["Tailscale-User-Login"] = login
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = ctype
        headers["Origin"] = origin if origin is not None else f"https://{host}"
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://{host}{path}", data=data, headers=headers)) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def test_only_tailscale_owner_gets_in(panel):
    host, _, _ = panel
    assert _req(host, "/")[0] == 200
    for login in (None, "ktos.inny@example.com"):  # przeglądarka lokalna / inny użytkownik tailnetu
        code, body = _req(host, "/", login=login)
        assert code == 403 and "właściciela" in body
        assert _req(host, "/api/list", login=login)[0] == 403
        assert _req(host, "/api/wake", {"subject": "fiz", "kind": "ogolny"}, login=login)[0] == 403


def test_wake_rejects_cross_site_and_non_json(panel):
    host, opened, _ = panel
    assert _req(host, "/api/wake", {"subject": "fiz", "kind": "ogolny"}, origin="https://zla-strona.example")[0] == 403
    assert _req(host, "/api/wake", {"subject": "fiz", "kind": "ogolny"}, ctype="text/plain")[0] == 403
    assert opened == []


def test_list_and_wake_subject_form_and_root(panel, env):  # noqa: F811
    host, opened, _ = panel
    code, body = _req(host, "/api/list")
    d = json.loads(body)
    assert code == 200 and [s["id"] for s in d["subjects"]] == ["fiz"]  # archiwum ukryte
    fiz = d["subjects"][0]
    assert fiz["session"] == "Fizyka - cały przedmiot" and not fiz["running"]
    assert [f["id"] for f in fiz["forms"]] and not any(f["running"] for f in fiz["forms"])
    form = fiz["forms"][0]["id"]

    code, body = _req(host, "/api/wake", {"subject": "fiz", "kind": form})
    r = json.loads(body)
    assert code == 200 and not r["already"] and r["name"] == fiz["forms"][0]["session"]
    assert opened[-1][0] == str(env.class_dir("fiz", form)) and opened[-1][2] == ["--remote-control", r["name"]]

    assert json.loads(_req(host, "/api/wake", {"subject": "fiz", "kind": form})[1])["already"]  # bez drugiego okna
    assert len(opened) == 1

    r = json.loads(_req(host, "/api/wake", {"subject": "fiz"})[1])  # cały przedmiot
    assert r["name"] == "Fizyka - cały przedmiot" and opened[-1][0] == str(env.subject_dir("fiz"))
    r = json.loads(_req(host, "/api/wake", {})[1])  # cała nauka
    assert opened[-1][0] == str(env.root) and len(opened) == 3

    d = json.loads(_req(host, "/api/list?fresh=1")[1])
    assert d["root"]["running"] and d["subjects"][0]["running"] and d["subjects"][0]["forms"][0]["running"]


def test_wake_validates_ids(panel):
    host, opened, _ = panel
    for body in ({"subject": "nie-ma"}, {"subject": "fiz", "kind": "nie-ma"}, {"subject": "../.."}):
        code, text = _req(host, "/api/wake", body)
        assert code == 400, body
    assert opened == []


def test_session_name_matching_is_exact():
    from studyflow.claude_tools import _runs
    assert _runs('claude.exe --remote-control "Fizyka - Laby"', "Fizyka - Laby")
    assert not _runs('claude.exe --remote-control "Fizyka - Laby"', "Fizyka")
    assert not _runs('claude --remote-control "Fizyka - cały przedmiot 2"', "Fizyka - cały przedmiot")
    assert _runs('claude remote-control --name "StudyFlow - Studia" --permission-mode acceptEdits', "StudyFlow - Studia")
    assert not _runs('notepad "Fizyka - Laby"', "Fizyka - Laby")


# ---------------------------------------------------------------- dwie strony w Tailnet
def _fake_ts(calls):
    def fake(*args, timeout=25):
        calls.append(args)
        out = ""
        if args[:2] == ("status", "--json"):
            out = json.dumps({"BackendState": "Running", "Self": {"DNSName": "komp.tail.ts.net.", "UserID": 7},
                              "User": {"7": {"LoginName": OWNER}}})
        return subprocess.CompletedProcess(args, 0, out, "")
    return fake


def test_two_shares_have_own_ports_and_state(env, tmp_path, monkeypatch):  # noqa: F811
    from studyflow import config, tailnet
    calls = []
    monkeypatch.setattr(tailnet, "_ts", _fake_ts(calls))
    pid = config.load_config().projects[0]["id"]
    try:
        site = tailnet.site.start(env.root, pid)
        pan = tailnet.panel.start(env.root, pid)
        assert site["active"] and pan["active"] and site["port"] != pan["port"]
        assert tailnet.panel.owner == OWNER  # panel wpuszcza tylko właściciela komputera
        proj = config.load_config().project(pid)
        assert (proj["tailnet_port"], proj["tailnet_panel_port"]) == (site["port"], pan["port"])  # stałe porty
        tailnet.panel.stop()
        assert tailnet.site.state()["active"] and not tailnet.panel.state()["active"]
        assert ("serve", f"--https={pan['port']}", "off") in calls
        assert ("serve", f"--https={site['port']}", "off") not in calls
    finally:
        tailnet.site.stop()
        tailnet.panel.stop()


def test_toggle_is_saved_and_autostart_starts_both(env, monkeypatch):  # noqa: F811
    from fastapi import HTTPException

    from studyflow import app as app_module
    from studyflow import tailnet
    started, stopped = [], []
    for name, share in tailnet.SHARES.items():
        monkeypatch.setattr(share, "start_async", lambda root, pid, n=name: started.append(n))
        monkeypatch.setattr(share, "start", lambda root, pid, n=name: started.append(n))
        monkeypatch.setattr(share, "stop", lambda n=name: stopped.append(n) or {"active": False})
    app_module.tailnet_toggle({"which": "panel", "on": True})
    assert env.settings["tailnet_panel"] and started == ["panel"]
    app_module.tailnet_toggle({"which": "site", "on": True})
    app_module.tailnet_toggle({"which": "panel", "on": False})
    assert env.settings["tailnet_site"] and not env.settings["tailnet_panel"] and stopped == ["panel"]
    with pytest.raises(HTTPException):
        app_module.tailnet_toggle({"which": "zle", "on": True})

    env.update(lambda d: d["settings"].update(tailnet_panel=True, tailnet_site=True, autostart_chat=""))
    started.clear()
    app_module._autostart(env)  # „reset aplikacji”: zapisane przełączniki włączają obie strony
    assert sorted(started) == ["panel", "site"]


def test_windows_autostart_shortcut(monkeypatch, tmp_path):
    from studyflow import winapp
    lnk = tmp_path / "Startup" / "StudyFlow.lnk"
    written = {}
    monkeypatch.setattr(winapp, "startup_shortcut", lambda: lnk)

    def fake_write(path, args=None, description="", app_id=""):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("lnk", encoding="utf-8")
        written["args"] = args
        return path

    monkeypatch.setattr(winapp, "write_shortcut", fake_write)
    monkeypatch.setattr(winapp, "read_shortcut", lambda p: {"target": "pythonw", "args": "-m studyflow " + " ".join(written["args"]), "app_id": winapp.APP_ID})
    monkeypatch.setattr(winapp, "IS_WINDOWS", True)
    monkeypatch.setattr(winapp, "_autostart_cache", {})
    winapp.set_autostart("studia")
    assert lnk.exists() and written["args"] == ["--project", "studia", "--hidden"]  # po zalogowaniu: schowane w zasobniku
    assert winapp.autostart_project() == "studia"
    winapp.set_autostart(None)
    assert not lnk.exists() and winapp.autostart_project() is None
