"""Integracja z Windows: skróty z AppUserModelID i wpis w Aplikacjach (bez dotykania prawdziwego menu Start)."""
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="tylko Windows")

from studyflow import __version__, winapp  # noqa: E402

TEST_KEY = r"Software\StudyFlowTests\Uninstall\StudyFlow"
TEST_PROTO = r"Software\StudyFlowTests\Classes\studyflow"


@pytest.fixture
def fake_shell(tmp_path, monkeypatch):
    start, desk = tmp_path / "Start", tmp_path / "Desktop"
    desk.mkdir()
    monkeypatch.setattr(winapp, "start_menu_dir", lambda: start)
    monkeypatch.setattr(winapp, "desktop_dir", lambda: desk)
    monkeypatch.setattr(winapp, "UNINSTALL_KEY", TEST_KEY)
    monkeypatch.setattr(winapp, "PROTOCOL_KEY", TEST_PROTO)  # prawdziwy studyflow:// zostaje nietknięty
    monkeypatch.setattr(winapp, "set_jump_list", lambda projects: None)
    import winreg
    yield start, desk
    winapp.unregister_protocol()
    for k in (TEST_KEY, r"Software\StudyFlowTests\Uninstall", r"Software\StudyFlowTests\Classes", r"Software\StudyFlowTests"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
        except OSError:
            pass


def test_shortcut_has_app_id_and_relaunches_studyflow(tmp_path):
    lnk = winapp.write_shortcut(tmp_path / "StudyFlow.lnk", ["--project", "abc"])
    info = winapp.read_shortcut(lnk)
    assert info["app_id"] == winapp.APP_ID
    assert info["target"].lower().endswith("pythonw.exe")
    assert info["args"] == "-m studyflow --project abc"
    assert winapp._is_ours(info)


def test_install_creates_start_menu_desktop_and_uninstall_entry(fake_shell):
    start, desk = fake_shell
    winapp.install()
    assert winapp.read_shortcut(start / "StudyFlow.lnk")["app_id"] == winapp.APP_ID
    assert winapp.read_shortcut(desk / "StudyFlow.lnk")["app_id"] == winapp.APP_ID
    reg = winapp.read_uninstall(TEST_KEY)
    assert reg["DisplayName"] == "StudyFlow" and reg["DisplayVersion"] == __version__
    assert reg["UninstallString"].endswith("-m studyflow --uninstall")

    winapp.uninstall()
    assert not (start / "StudyFlow.lnk").exists() and not (desk / "StudyFlow.lnk").exists()
    assert winapp.read_uninstall(TEST_KEY) is None


def test_old_desktop_shortcuts_get_app_id(fake_shell):
    _, desk = fake_shell
    old = winapp.write_shortcut(desk / "StudyFlow – Fizyka.lnk", ["--project", "fiz"], app_id="")
    assert winapp.read_shortcut(old)["app_id"] == ""
    winapp.ensure_registered()
    info = winapp.read_shortcut(old)
    assert info["app_id"] == winapp.APP_ID and info["args"] == "-m studyflow --project fiz"


def test_ensure_registered_keeps_other_working_copy(fake_shell, monkeypatch, tmp_path):
    """Menu Start wskazuje inną działającą kopię (np. z instalatora) — start wersji deweloperskiej jej nie przestawia."""
    start, _ = fake_shell
    other = tmp_path / "Programs" / "pythonw.exe"
    other.parent.mkdir()
    other.write_bytes(b"")
    real = winapp.gui_python
    monkeypatch.setattr(winapp, "gui_python", lambda: other)
    winapp.write_shortcut(start / "StudyFlow.lnk")
    monkeypatch.setattr(winapp, "gui_python", real)
    winapp.ensure_registered()
    assert winapp.read_shortcut(start / "StudyFlow.lnk")["target"] == str(other)
    other.unlink()                                   # tamta kopia zniknęła → skrót wraca do tej
    winapp.ensure_registered()
    assert winapp._is_ours(winapp.read_shortcut(start / "StudyFlow.lnk"))


def test_uninstall_keeps_other_copys_entry_and_protocol(fake_shell, monkeypatch):
    """Odinstalowanie jednej kopii nie wyrejestrowuje drugiej (deweloperska obok instalowanej)."""
    winapp.register_uninstall()
    winapp.register_protocol()
    monkeypatch.setattr(winapp, "APP_DIR", winapp.APP_DIR / "inna-kopia")
    monkeypatch.setattr(winapp, "gui_python", lambda: winapp.APP_DIR / ".venv" / "Scripts" / "pythonw.exe")
    winapp.uninstall()
    assert winapp.read_uninstall(TEST_KEY) is not None
    assert winapp.read_protocol()
