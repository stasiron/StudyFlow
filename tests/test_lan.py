"""Strona nauki w sieci lokalnej: tylko odczyt, tylko z sieci lokalnej, tylko z kluczem z kodu QR."""
import http.client
import threading

import pytest

from studyflow import lan


@pytest.fixture()
def site(tmp_path):
    root = tmp_path / "Nauka"
    root.mkdir()
    (root / "index.html").write_text("<h1>Spis</h1>", encoding="utf-8")
    (root / "studyflow.json").write_text("{}", encoding="utf-8")
    share = lan.LanShare()
    server = share._bind("127.0.0.1", 0, root)
    port = server.server_address[1]
    share.token, share.host = "t" * 22, f"127.0.0.1:{port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield share, port
    server.shutdown()
    server.server_close()


def _get(port, path, host=None, cookie=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if cookie:
        headers["Cookie"] = cookie
    c.request("GET", path, headers=headers)
    r = c.getresponse()
    body = r.read()
    c.close()
    return r, body


def test_no_key_no_access(site):
    _, port = site
    r, _ = _get(port, "/index.html")
    assert r.status == 403


def test_wrong_key_rejected(site):
    _, port = site
    r, _ = _get(port, "/?k=zly-klucz")
    assert r.status == 403


def test_key_sets_cookie_and_hides_it(site):
    share, port = site
    r, _ = _get(port, f"/?k={share.token}")
    assert r.status == 303
    assert r.getheader("Location") == "/"
    cookie = r.getheader("Set-Cookie")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    r, body = _get(port, "/", cookie=cookie.split(";", 1)[0])
    assert r.status == 200 and b"Spis" in body
    assert r.getheader("Referrer-Policy") == "no-referrer"


def test_internal_files_hidden_even_with_key(site):
    share, port = site
    r, _ = _get(port, "/studyflow.json", cookie=f"{lan.COOKIE}={share.token}")
    assert r.status == 404


def test_foreign_host_header_rejected(site):
    """DNS rebinding: strona z internetu nie może przemianować adresu i czytać odpowiedzi."""
    share, port = site
    r, _ = _get(port, "/", host="evil.example:80", cookie=f"{lan.COOKIE}={share.token}")
    assert r.status == 403


def test_non_lan_client_rejected(site, monkeypatch):
    share, port = site
    monkeypatch.setattr(lan, "is_lan", lambda ip: False)
    r, _ = _get(port, "/", cookie=f"{lan.COOKIE}={share.token}")
    assert r.status == 403


@pytest.mark.parametrize("ip,ok", [
    ("192.168.1.20", True), ("10.0.0.5", True), ("172.20.1.1", True), ("127.0.0.1", True), ("169.254.3.4", True),
    ("fe80::1", True), ("::ffff:192.168.0.2", True),
    ("8.8.8.8", False), ("100.101.102.103", False), ("2a00:1450::1", False), ("nie-ip", False),
])
def test_is_lan(ip, ok):
    assert lan.is_lan(ip) is ok


def test_start_keeps_key_and_renew_changes_it(tmp_path, monkeypatch):
    from studyflow import config
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    monkeypatch.setattr(config, "_config", None)
    monkeypatch.setattr(config, "_loaded_mtime", 0.0)
    root = tmp_path / "Nauka"
    root.mkdir()
    pid = config.add_project("Test", str(root))["id"]
    monkeypatch.setattr(lan, "local_ip", lambda: "127.0.0.1")
    share = lan.LanShare()
    try:
        st = share.start(root, pid)
        assert st["active"] and st["url"].startswith("http://127.0.0.1:") and "?k=" in st["url"]
        first = st["url"]
        share.stop()
        assert share.start(root, pid)["url"] == first  # zakładka na telefonie dalej działa
        share.stop()
        assert share.start(root, pid, new_token=True)["url"] != first
    finally:
        share.stop()


def test_start_refuses_without_lan(tmp_path, monkeypatch):
    monkeypatch.setattr(lan, "local_ip", lambda: None)
    st = lan.LanShare().start(tmp_path, "x")
    assert not st["active"] and "sieci lokalnej" in st["error"]


def test_qr_endpoint_only_for_active_pages(monkeypatch):
    from fastapi import HTTPException

    from studyflow import app as appmod
    monkeypatch.setattr(appmod.lan.site, "state", lambda: {"url": ""})
    for which, code in (("local", 404), ("cokolwiek", 400)):
        with pytest.raises(HTTPException) as e:
            appmod.qr_code(which)
        assert e.value.status_code == code
    monkeypatch.setattr(appmod.lan.site, "state", lambda: {"url": "http://192.168.1.5:8600/?k=abc"})
    r = appmod.qr_code("local")
    assert r.media_type == "image/svg+xml"
    assert r.body.startswith(b"<svg") and b"xmlns" in r.body


def _cfg(tmp_path, monkeypatch):
    from studyflow import config
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    monkeypatch.setattr(config, "_config", None)
    monkeypatch.setattr(config, "_loaded_mtime", 0.0)
    root = tmp_path / "Nauka"
    root.mkdir()
    return root, config.add_project("Test", str(root))["id"]


def test_public_network_blocked_unless_confirmed(tmp_path, monkeypatch):
    """Sieć publiczna: zwykły HTTP nie włącza się sam — dopiero po świadomym „Włącz mimo to”."""
    root, pid = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(lan, "local_ip", lambda: "127.0.0.1")
    monkeypatch.setattr(lan, "network_category", lambda ip: "Public")
    share = lan.LanShare()
    try:
        st = share.start(root, pid)
        assert not st["active"] and st["public_blocked"] and "publiczn" in st["error"]
        assert share._server is None  # nic nie nasłuchuje
        st = share.start(root, pid, allow_public=True)
        assert st["active"] and st["network"] == "Public" and not st["public_blocked"]
    finally:
        share.stop()


def test_private_network_starts_without_question(tmp_path, monkeypatch):
    root, pid = _cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(lan, "local_ip", lambda: "127.0.0.1")
    monkeypatch.setattr(lan, "network_category", lambda ip: "Private")
    share = lan.LanShare()
    try:
        assert share.start(root, pid)["active"]
    finally:
        share.stop()


def test_network_change_stops_site(tmp_path, monkeypatch):
    """Przejście do innej sieci (np. z domu do kawiarni) wyłącza stronę."""
    root, pid = _cfg(tmp_path, monkeypatch)
    ip = {"now": "127.0.0.1"}
    monkeypatch.setattr(lan, "local_ip", lambda: ip["now"])
    monkeypatch.setattr(lan, "network_category", lambda ip: "Private")
    monkeypatch.setattr(lan, "WATCH_SECONDS", 0.05)
    share = lan.LanShare()
    try:
        assert share.start(root, pid)["active"]
        ip["now"] = "10.9.8.7"
        for _ in range(100):
            if not share.state()["active"]:
                break
            threading.Event().wait(0.05)
        st = share.state()
        assert not st["active"] and "zmienił sieć" in st["error"] and share._server is None
    finally:
        share.stop()


def test_network_category_rejects_bad_input():
    assert lan.network_category("1.2.3.4'; Remove-Item x; '") == ""
