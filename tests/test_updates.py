"""Aktualizacje: porównanie wersji, pytanie GitHuba (fałszywy serwer), suma SHA-256, kopia deweloperska."""
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from studyflow import __version__, config, updates, winapp

SETUP = b"MZ fake installer " * 1000


@pytest.fixture()
def server():
    """Lokalny „GitHub”: /latest (wydanie), /setup.exe, /sums.txt. Zawartość można podmieniać w testach."""
    files = {}
    hits = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append((self.path, self.headers.get("User-Agent")))
            body = files.get(self.path)
            if body is None:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def release(tag="v9.9.9", prerelease=False, sha=None, body="### Nowe\n- rzecz"):
        files["/latest"] = json.dumps({
            "tag_name": tag, "prerelease": prerelease, "draft": False, "body": body,
            "html_url": f"{base}/release", "published_at": "2026-12-01T10:00:00Z",
            "assets": [{"name": "StudyFlow-Setup.exe", "browser_download_url": f"{base}/setup.exe"},
                       {"name": "SHA256SUMS.txt", "browser_download_url": f"{base}/sums.txt"}]}).encode()
        files["/setup.exe"] = SETUP
        files["/sums.txt"] = f"{sha or hashlib.sha256(SETUP).hexdigest()}  StudyFlow-Setup.exe\n".encode()

    yield type("S", (), {"base": base, "files": files, "hits": hits, "release": staticmethod(release)})
    srv.shutdown()


@pytest.fixture()
def env(tmp_path, monkeypatch, server, proj):
    monkeypatch.setattr(config, "LOCAL_DIR", tmp_path / "local")
    monkeypatch.setenv("STUDYFLOW_UPDATE_URL", server.base + "/latest")
    monkeypatch.setattr(winapp, "SETUP_INFO", tmp_path / "installer.json")
    return tmp_path


def setup_copy(tmp_path):
    (tmp_path / "installer.json").write_text('{"version": "0.7.0"}', encoding="utf-8")


def test_parse_version_order():
    pv = updates.parse_version
    assert pv("v0.7.0") == (0, 7, 0, 1, "")
    assert pv("0.7.10") > pv("0.7.9") > pv("0.7") == pv("0.7.0")
    assert pv("0.7.1-test") < pv("0.7.1") and pv("0.7.1-test") > pv("0.7.0")
    assert pv("1.0.0rc1") < pv("1.0.0")
    assert updates.is_newer("9.0.0") and not updates.is_newer(__version__) and not updates.is_newer(None)


def test_expected_sha():
    sha = "a" * 64
    assert updates.expected_sha(f"{sha}  StudyFlow-Setup.exe\n{'b' * 64}  other.zip") == sha
    assert updates.expected_sha(f"{sha.upper()} *StudyFlow-Setup.exe") == sha
    assert updates.expected_sha("brak") is None


def test_check_finds_release_and_caches(env, server):
    server.release()
    st = updates.check()
    assert st["available"] and st["latest"] == "9.9.9" and "Nowe" in st["notes"]
    assert server.hits == [("/latest", "StudyFlow-updater")]  # ogólny User-Agent, bez danych użytkownika
    updates.check()  # w ciągu doby — z pliku, bez sieci
    assert len(server.hits) == 1
    updates.check(force=True)
    assert len(server.hits) == 2
    assert updates.status()["latest"] == "9.9.9"


def test_prerelease_and_no_releases_are_ignored(env, server):
    server.release(prerelease=True)
    assert not updates.check(force=True)["available"]
    server.files.clear()  # 404 — repozytorium bez wydań
    st = updates.check(force=True)
    assert not st["available"] and st["error"] == ""


def test_offline_keeps_last_known(env, server, monkeypatch):
    server.release()
    updates.check(force=True)
    monkeypatch.setenv("STUDYFLOW_UPDATE_URL", "http://127.0.0.1:9/latest")  # nic tam nie słucha
    st = updates.check(force=True)
    assert st["available"] and st["latest"] == "9.9.9" and "połączenia" in st["error"]


def test_only_https_or_localhost(env, monkeypatch):
    monkeypatch.setenv("STUDYFLOW_UPDATE_URL", "http://example.com/latest")
    assert "połączenia" in updates.check(force=True)["error"]


def test_dev_copy_gets_notice_only(env, server):
    server.release()
    st = updates.check(force=True)
    assert st["available"] and not st["setup"] and not st["can_install"]
    with pytest.raises(ValueError, match="ręcznie"):
        updates.install()


def test_download_verifies_sha(env, server):
    setup_copy(env)
    server.release()
    c = {**updates.check(force=True), **updates._read_cache()}
    seen = []
    exe = updates.download(c, seen.append)
    assert exe.read_bytes() == SETUP and exe.name == "StudyFlow-Setup-9.9.9.exe" and seen[-1] == 1.0

    server.release(sha="0" * 64)
    with pytest.raises(ValueError, match="sumę"):
        updates.download(c)
    assert not list(updates.download_dir().glob("StudyFlow-Setup*"))  # zły plik nie zostaje


def test_install_runs_setup_silently(env, server, monkeypatch):
    setup_copy(env)
    server.release()
    updates.check(force=True)
    ran = []
    monkeypatch.setattr(updates, "_run_setup", ran.append)
    monkeypatch.setattr(updates, "_install", {})
    st = updates.install()
    assert st["install"]["phase"] == "download"
    for _ in range(100):
        if updates._install.get("phase") != "download":
            break
        time.sleep(0.05)
    assert updates._install["phase"] == "starting" and ran and ran[0].read_bytes() == SETUP


def test_auto_setting(env):
    assert updates.status()["auto"]
    updates.set_auto(False)
    assert not updates.status()["auto"] and config.load_config().check_updates is False


def test_notes_shown_after_update(env, server, monkeypatch):
    """Po aktualizacji (wydanie == bieżąca wersja) „Co nowego” zostaje w Ustawieniach."""
    server.release(tag="v" + __version__, body="lista zmian")
    st = updates.check(force=True)
    assert not st["available"] and st["notes"] == "lista zmian"
