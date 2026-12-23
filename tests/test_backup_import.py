"""Eksport → import: nic nie ginie, daty zostają, pamięć aplikacji nie cofa przywrócenia."""
import json
import os
import sys
import zipfile

import pytest

from studyflow import backup, chat, study_time

T = 1_760_000_000.5
PAGE = "przedmioty/fiz/ogolny/lessons/l.html"


@pytest.fixture()
def full(proj, tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    monkeypatch.setattr(chat, "session_saved", lambda s: False)
    chat._chats.clear()
    study_time.reset_cache()
    d = proj.class_dir("fiz", "ogolny")
    for rel in ("materialy/a.pdf", "materialy/film.mp4", "materialy/nagranie.mp3", "nagrania/w.m4a", "lessons/l.html"):
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(rel.encode())
        os.utime(d / rel, (T, T))
    (d / "materialy" / "Puste laby").mkdir()
    yield proj
    chat._chats.clear()
    study_time.reset_cache()


def names(path):
    with zipfile.ZipFile(path) as z:
        return set(z.namelist())


def test_only_class_recordings_are_optional(full):
    n = names(backup.folder() / backup.make_backup(full)["name"])
    m = "przedmioty/fiz/ogolny/materialy/"
    assert {m + "film.mp4", m + "nagranie.mp3", m + "Puste laby/"} <= n
    assert "przedmioty/fiz/ogolny/nagrania/w.m4a" not in n


def test_export_import_roundtrip(full, tmp_path):
    out = backup.export_full(full, tmp_path / "Pobrane")
    assert out["skipped"] == []
    zp = tmp_path / "Pobrane" / out["name"]
    info = backup.inspect_zip(zp)
    assert info["name"] == "Moje studia" and info["subjects"] == 1
    dest = tmp_path / "nowy" / "proj"
    res = backup.import_zip(zp, dest)
    assert res["failed"] == [] and res["restored"] == out["files"]
    for p in full.root.rglob("*"):
        rel = p.relative_to(full.root)
        if p.is_file() and rel.parts[:2] not in ((".studyflow", "tmp"), (".studyflow", "logs")):
            assert (dest / rel).read_bytes() == p.read_bytes(), rel
            assert abs((dest / rel).stat().st_mtime - p.stat().st_mtime) < 0.01, rel
    assert (dest / "przedmioty/fiz/ogolny/materialy/Puste laby").is_dir()
    assert not list(dest.rglob("*.tmp"))


def test_import_refuses_nonempty_folder_and_other_zips(full, tmp_path):
    zp = tmp_path / backup.export_full(full, tmp_path)["name"]
    busy = tmp_path / "zajety"
    busy.mkdir()
    (busy / "moje.txt").write_text("x")
    with pytest.raises(ValueError, match="pusty"):
        backup.import_zip(zp, busy)
    assert [p.name for p in busy.iterdir()] == ["moje.txt"]
    site = tmp_path / "strona.zip"
    with zipfile.ZipFile(site, "w") as z:
        z.writestr("index.html", "x")
    bad = tmp_path / "zly.zip"
    bad.write_bytes(b"to nie zip")
    for p in (site, bad, tmp_path / "nie-ma.zip"):
        with pytest.raises(ValueError):
            backup.import_zip(p, tmp_path / "cel")
    assert not (tmp_path / "cel").exists()


def test_import_stays_inside_folder_and_drops_missing_receive_folder(tmp_path):
    zp = tmp_path / "k.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("studyflow.json", json.dumps({"subjects": [], "settings": {"receive_folder": str(tmp_path / "brak")}}))
        z.writestr("../ucieczka.txt", "x")
    backup.import_zip(zp, tmp_path / "cel")
    assert not (tmp_path / "ucieczka.txt").exists()
    assert json.loads((tmp_path / "cel/studyflow.json").read_text(encoding="utf-8"))["settings"]["receive_folder"] == ""


def test_restore_reloads_memory_and_keeps_dates(full):
    study_time.add(full.root, PAGE, 100)
    c = chat.create("fiz", "ogolny")
    c.title = "stary"
    c.save()
    name = backup.make_backup(full, "test")["name"]
    study_time.add(full.root, PAGE, 50)
    c.title = "nowy"
    c.save()
    full.update(lambda d: d["subjects"].clear())
    out = backup.restore(full, name)
    assert out["failed"] == []
    assert full.subject("fiz")  # ten sam Store, nie tylko nowy
    assert study_time.summary(full)["total"] == 100
    study_time.add(full.root, PAGE, 10)
    assert study_time.summary(full)["total"] == 110
    assert chat.get(c.id).title == "stary"
    c.save()  # odłączona rozmowa nie nadpisuje przywróconej
    assert json.loads(c.path().read_text(encoding="utf-8"))["title"] == "stary"
    assert abs((full.class_dir("fiz", "ogolny") / "materialy/a.pdf").stat().st_mtime - T) < 0.01


def test_restore_of_older_backup_uses_zip_dates(full):
    old = backup.folder() / "2026-01-01_120000_reczna.zip"
    old.parent.mkdir(parents=True, exist_ok=True)
    a = full.class_dir("fiz", "ogolny") / "materialy/a.pdf"
    with zipfile.ZipFile(old, "w") as z:
        z.write(a, a.relative_to(full.root).as_posix())
    os.utime(a)
    backup.restore(full, old.name)
    assert abs(a.stat().st_mtime - T) <= 2  # ZIP zapisuje co 2 s


def test_very_old_file_does_not_break_backup(full):
    a = full.class_dir("fiz", "ogolny") / "materialy/a.pdf"
    os.utime(a, (100_000_000, 100_000_000))
    out = backup.make_backup(full, "test")
    assert out["skipped"] == [] and a.relative_to(full.root).as_posix() in names(backup.folder() / out["name"])


@pytest.mark.skipif(sys.platform != "win32", reason="blokady plików jak w Windows")
def test_locked_file_is_reported(full):
    import ctypes
    a = full.class_dir("fiz", "ogolny") / "materialy/a.pdf"
    create = ctypes.windll.kernel32.CreateFileW
    create.restype = ctypes.c_void_p
    hnd = create(str(a), 0x80000000, 0, None, 3, 0, None)
    try:
        out = backup.make_backup(full, "test")
    finally:
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(hnd))
    rel = a.relative_to(full.root).as_posix()
    assert out["skipped"] == [rel]
    assert backup.read_meta(backup.folder() / out["name"])["skipped"] == [rel]


def test_failed_backup_leaves_no_partial_file(full, monkeypatch):
    def boom(*a):
        raise OSError("dysk pełny")
    monkeypatch.setattr(backup, "_add_file", boom)
    with pytest.raises(OSError):
        backup.make_backup(full, "test")
    assert list(backup.folder().iterdir()) == []


def test_chat_without_claude_session_continues_with_history(full, monkeypatch):
    c = chat.create("fiz", "ogolny")
    c.started, c.notes = True, False
    c.messages = [{"id": "1", "role": "user", "text": "Co to opór?"},
                  {"id": "2", "role": "assistant", "done": True, "parts": [{"type": "text", "text": "R = U/I"}]}]
    assert c._session_args() == ["--session-id", c.session]
    c.messages.append({"id": "3", "role": "user", "text": "A moc?"})
    sent = c._with_notes("A moc?")
    assert "Uczeń: Co to opór?" in sent and "Ty: R = U/I" in sent and sent.endswith("Wiadomość ucznia:\nA moc?")
    assert sent.count("A moc?") == 1
    c.handle({"type": "result", "is_error": False, "result": "ok"})
    assert c._with_notes("dalej") == "dalej"
    monkeypatch.setattr(chat, "session_saved", lambda s: True)
    assert c._session_args() == ["--resume", c.session]


def test_chat_list_ignores_bridge_config(full):
    c = chat.create("fiz", "ogolny")
    c.save()
    (chat.chats_dir() / f"{c.id}.mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")
    assert [x["id"] for x in chat.list_chats()] == [c.id]
    assert not any(n.endswith(".mcp.json") for n in names(backup.folder() / backup.make_backup(full)["name"]))


def test_launcher_import_creates_new_project(full, tmp_path, monkeypatch):
    from studyflow import __main__ as main
    from studyflow import config
    from studyflow.__main__ import LauncherApi
    monkeypatch.setattr(main, "_refresh_jump_list", lambda: None)  # nie ruszaj prawdziwego paska zadań
    zp = tmp_path / backup.export_full(full, tmp_path)["name"]
    api = LauncherApi()
    assert api.inspect_import(str(zp))["name"] == "Moje studia"
    assert "error" in api.inspect_import(str(tmp_path / "brak.zip"))
    assert "error" in api.import_project(str(zp), "Kopia", str(full.root))  # zajęty folder
    r = api.import_project(str(zp), "Kopia", str(tmp_path / "Kopia"))
    assert r["project"]["name"] == "Kopia" and len(config.load_config().projects) == 2
