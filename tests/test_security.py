"""Bezpieczeństwo panelu: strony nauki na osobnym originie (H1), pliki wykonywalne w materiałach,
nazwy przedmiotów w linii poleceń konsoli (M1)."""
import http.client
import socket
import threading
import time

import pytest

from studyflow import app as A
from studyflow import claude_tools, materials


# ---------------------------------------------------------------- reguły dostępu (bez serwera)
def H(host, origin=None, site=None):
    h = {"host": host}
    if origin:
        h["origin"] = origin
    if site:
        h["sec-fetch-site"] = site
    return h


P, C = "127.0.0.1:5000", "localhost:5000"


@pytest.mark.parametrize("method,path,headers,expected", [
    # panel i jego API — tylko z originu panelu
    ("GET", "/", H(P), None),
    ("POST", "/api/settings", H(P, "http://127.0.0.1:5000", "same-origin"), None),
    ("POST", "/api/settings", H(P), None),  # bez Origin: okno, mostek MCP, `--quit`
    ("POST", "/api/settings", H(P, "http://localhost:5000"), 403),  # skrypt z lekcji
    ("POST", "/api/settings", H(P, "http://127.0.0.1:6000"), 403),  # inny port = inna strona
    ("POST", "/api/settings", H(P, "https://evil.example"), 403),
    ("POST", "/api/settings", H(P, "null"), 403),
    ("GET", "/api/state", H(P, site="cross-site"), 403),
    ("GET", "/api/state", H(P, site="same-site"), 403),
    ("GET", "/api/state", H("evil.example:5000"), 403),  # DNS rebinding
    ("GET", "/api/state", H(""), 403),
    # origin stron nauki: tylko /nauka i zgłoszenie czasu nauki
    ("GET", "/nauka/index.html", H(C), None),
    ("POST", "/api/settings", H(C, "http://localhost:5000"), 403),
    ("POST", "/api/settings", H(C), 403),
    ("GET", "/api/state", H(C), 403),
    ("GET", "/static/panel.js", H(C), 403),
    ("POST", "/api/study-time", H(C, "http://localhost:5000"), None),
    ("POST", "/api/study-time", H(C), None),
    ("POST", "/api/study-time", H(C, "https://evil.example"), 403),
    ("GET", "/nauka/x.html", H("evil.example:5000"), 403),
])
def test_access_check(method, path, headers, expected):
    out = A.access_check(method, path, "", headers)
    assert (out[0] if out else None) == expected


def test_nauka_on_panel_origin_redirects_to_content_origin():
    assert A.access_check("GET", "/nauka/a b.html", "x=1", H(P)) == (307, "http://localhost:5000/nauka/a b.html?x=1")
    assert A.access_check("POST", "/nauka/a.html", "", H(P))[0] == 403
    assert A.access_check("GET", "/", "", H(C)) == (307, "http://127.0.0.1:5000/")


def test_frame_script_injected_before_body_end():
    out = A.inject_frame_script(b"<html><body><p>x</p></BODY></html>")
    assert out.index(b"postMessage") < out.index(b"</BODY>")
    assert A.inject_frame_script(b"<p>bez body</p>").endswith(b"</script>")


# ---------------------------------------------------------------- prawdziwy serwer (bez startu aplikacji)
@pytest.fixture()
def server(proj):
    import uvicorn
    lesson = proj.root / "lekcja.html"
    lesson.write_text("<!doctype html><title>L</title><body><script>fetch('/api/settings')</script></body>",
                      encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(A.app, host="127.0.0.1", port=port, lifespan="off", log_level="error"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield port
    srv.should_exit = True
    t.join(5)


def call(port, method, path, host, origin=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Host": f"{host}:{port}", "Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin
    c.request(method, path, body=body, headers=headers)
    r = c.getresponse()
    return r.status, r.read(), r.getheader("Location")


def test_server_separates_panel_and_lessons(server):
    port = server
    st, body, _ = call(port, "GET", "/nauka/lekcja.html", "localhost")
    assert st == 200 and b"postMessage" in body and b"fetch('/api/settings')" in body
    st, _, loc = call(port, "GET", "/nauka/lekcja.html", "127.0.0.1")
    assert st == 307 and loc == f"http://localhost:{port}/nauka/lekcja.html"
    assert call(port, "GET", "/nauka/lekcja.html", "evil.example")[0] == 403
    # skrypt z lekcji (origin localhost) nie dosięga API panelu — ani przez localhost, ani przez 127.0.0.1
    assert call(port, "POST", "/api/update", "localhost", f"http://localhost:{port}", b"{}")[0] == 403
    assert call(port, "POST", "/api/update", "127.0.0.1", f"http://localhost:{port}", b"{}")[0] == 403
    assert call(port, "POST", "/api/update", "127.0.0.1", f"http://127.0.0.1:{port}", b"{}")[0] == 200
    st, _, _ = call(port, "POST", "/api/study-time", "localhost", f"http://localhost:{port}",
                    b'{"path": "lekcja.html", "seconds": 5}')
    assert st == 200


def test_gemini_rules_not_on_study_site(server, proj):
    rules = proj.root / "przedmioty" / "fiz" / ".agents" / "rules" / "studyflow.md"
    rules.parent.mkdir(parents=True)
    rules.write_text("zasady", encoding="utf-8")
    assert call(server, "GET", "/nauka/przedmioty/fiz/.agents/rules/studyflow.md", "localhost")[0] == 404
    assert call(server, "GET", "/nauka/lekcja.html", "localhost")[0] == 200


# ---------------------------------------------------------------- materiały: bez uruchamiania programów
def test_materials_open_refuses_executables(proj, monkeypatch):
    opened = []
    monkeypatch.setattr(A, "_system_open", opened.append)
    monkeypatch.setattr(A, "schedule_rebuild", lambda *a, **k: None)
    kind = proj.forms("fiz")[0]["id"]
    base = materials.folder(proj, "fiz", kind)
    base.mkdir(parents=True)
    for name in ("zly.bat", "skrot.LNK", "skrypt.js", "notatki.pdf"):
        (base / name).write_bytes(b"x")
    for name in ("zly.bat", "skrot.LNK", "skrypt.js"):
        with pytest.raises(A.HTTPException) as e:
            A.materials_open("fiz", kind, {"name": name})
        assert e.value.status_code == 400
    A.materials_open("fiz", kind, {"name": "notatki.pdf"})
    assert [p.name for p in opened] == ["notatki.pdf"]


# ---------------------------------------------------------------- nazwy w linii poleceń (cmd.exe / wt)
@pytest.mark.parametrize("name,expected", [
    ("Fizyka", "Fizyka"),
    ("Łódź – Ćwiczenia", "Łódź - Ćwiczenia"),
    ("Programowanie C++", "Programowanie C++"),
    ("R&D", "R-D"),
    ('a" & calc & "', "a- - calc - -"),
    ("x;y|z<w>v^u%t!s", "x-y-z-w-v-u-t-s"),
    ("--dangerously-skip-permissions", "dangerously-skip-permissions"),
    ("aʺb", "a-b"),  # litera modyfikująca ʺ — Windows potrafi ją zamienić na "
    ("linia\nnowa", "linia-nowa"),
    ("&&&", "StudyFlow"),
])
def test_safe_name(name, expected):
    out = claude_tools.safe_name(name)
    assert out == expected
    assert not claude_tools._CMD_META.search(out)


def test_titles_are_safe(proj):
    proj.update(lambda d: d["subjects"].append({"id": "rd", "name": 'R&D" & calc', "forms": [
        {"id": "lab", "name": "Lab;x|y"}]}))
    for t in (claude_tools.class_title("rd", "lab"), claude_tools.subject_title("rd"), claude_tools.session_name()):
        assert not claude_tools._CMD_META.search(t), t
    assert claude_tools.class_title("rd", "lab") == "R-D- - calc - Lab-x-y"


def test_console_args_checked(monkeypatch):
    monkeypatch.setattr(claude_tools.sys, "platform", "win32")
    monkeypatch.setattr(claude_tools, "claude_exe", lambda: "claude")
    started = []
    monkeypatch.setattr(claude_tools.subprocess, "Popen", lambda *a, **k: started.append(a))
    monkeypatch.setattr(claude_tools.shutil, "which", lambda _n: None)
    monkeypatch.setattr(claude_tools.subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    with pytest.raises(RuntimeError):
        claude_tools._open_console(claude_tools.Path("."), "t", ["--remote-control", "a&calc"])
    claude_tools._open_console(claude_tools.Path("."), "t", ["--continue", "||", "claude", "--remote-control", "ok"])
    assert len(started) == 1


def test_flat_prompt_always_quoted():
    assert claude_tools.flat_prompt("a&calc") == "acalc"  # bez spacji nie byłoby cudzysłowu → bez & | < >
    assert claude_tools.flat_prompt("R&D i a<b") == "R&D i a<b"  # ze spacją idzie w cudzysłowie — bezpieczne
    assert claude_tools.flat_prompt('a "b" %PATH% ^!') == "a b PATH "
    assert claude_tools.flat_prompt("") == ""
