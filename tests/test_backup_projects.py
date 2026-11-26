import json
import zipfile

import pytest


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """Osobny config i projekt w katalogu tymczasowym."""
    from studyflow import config, store

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    monkeypatch.setattr(config, "_config", None)
    monkeypatch.setattr(config, "_loaded_mtime", 0.0)
    from studyflow import backup
    monkeypatch.setattr(backup, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    cfg = config.load_config()
    cfg.data_dir = str(tmp_path / "Nauka")
    cfg.hf_token = "hf_sekret"
    config.save_config(cfg)
    config.ensure_projects()
    pid = config.load_config().projects[0]["id"]
    config.set_active_project(pid)
    store.reset_store()
    yield tmp_path, pid
    config.set_active_project(None)
    store.reset_store()


def test_migration_creates_first_project(env):
    from studyflow import config
    tmp, pid = env
    cfg = config.load_config()
    assert len(cfg.projects) == 1
    assert cfg.data_path == tmp / "Nauka"


def test_projects_are_independent(env):
    from studyflow import config
    tmp, pid = env
    p2 = config.add_project("Studia brata", str(tmp / "Brat"))
    config.set_active_project(p2["id"])
    assert config.load_config().data_path == tmp / "Brat"
    assert config.add_project("Duplikat", str(tmp / "Brat"))["id"] == p2["id"]  # ten sam folder = ten sam projekt
    config.remove_project(p2["id"])
    assert [p["id"] for p in config.load_config().projects] == [pid]


def test_backup_skips_audio_and_token_and_restores(env):
    from studyflow import backup
    from studyflow.store import get_store
    tmp, pid = env
    s = get_store()
    lesson = s.root / "przedmioty" / "fiz" / "wyklad" / "lessons" / "a.html"
    lesson.parent.mkdir(parents=True)
    lesson.write_text("v1", encoding="utf-8")
    audio = s.root / "przedmioty" / "fiz" / "wyklad" / "nagrania" / "x.m4a"
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"\0" * 100)

    b = backup.make_backup(s, "test")
    path = backup.folder() / b["name"]
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        assert "przedmioty/fiz/wyklad/lessons/a.html" in names
        assert "studyflow.json" in names
        assert not any(n.endswith(".m4a") for n in names)
        cfg = json.loads(z.read("_ustawienia_aplikacji/config.json"))
        assert cfg["hf_token"] == ""

    lesson.write_text("v2 — zepsute", encoding="utf-8")
    out = backup.restore(get_store(), b["name"])
    assert lesson.read_text(encoding="utf-8") == "v1"
    assert out["safety_backup"].endswith("przed-przywroceniem.zip")
    assert len(backup.list_backups()) == 2


def test_backup_on_new_version(env, monkeypatch):
    from studyflow import backup
    from studyflow.store import get_store
    s = get_store()
    (s.root / backup.VERSION_FILE).write_text("0.0.1", encoding="utf-8")
    made = backup.on_startup(s)
    assert made and made["reason"].startswith("przed-wersja-")
    assert backup.on_startup(s) is None  # ta sama wersja, świeża kopia → nic
