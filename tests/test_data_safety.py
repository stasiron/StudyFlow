"""Dane użytkownika przetrwają aktualizację, powrót do starszej wersji i deinstalację."""
import json

import pytest


@pytest.fixture()
def cfgdir(tmp_path, monkeypatch):
    from studyflow import config

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    monkeypatch.setattr(config, "_config", None)
    monkeypatch.setattr(config, "_loaded_mtime", 0.0)
    (tmp_path / "cfg").mkdir()
    return tmp_path / "cfg"


def _reload(monkeypatch):
    from studyflow import config
    monkeypatch.setattr(config, "_config", None)
    return config.load_config()


def test_unknown_config_keys_survive_save(cfgdir, monkeypatch):
    """Ustawienie zapisane przez nowszą wersję nie znika, gdy starsza (ta) zapisze konfigurację."""
    from studyflow import config
    (cfgdir / "config.json").write_text(json.dumps({
        "projects": [{"id": "a", "name": "A", "path": "C:/A", "color": "#000", "last_opened": ""}],
        "future_option": {"x": 1},
    }), encoding="utf-8")
    cfg = config.load_config()
    cfg.hf_token = "abc"
    config.save_config(cfg)
    raw = json.loads((cfgdir / "config.json").read_text(encoding="utf-8"))
    assert raw["future_option"] == {"x": 1}
    assert raw["hf_token"] == "abc"
    assert raw["projects"][0]["id"] == "a"


def test_broken_config_falls_back_to_backup(cfgdir, monkeypatch):
    """Uszkodzony config.json: lista projektów wraca z ostatniej dobrej kopii, a uszkodzony plik zostaje obok."""
    from studyflow import config
    cfg = config.load_config()
    cfg.projects = [{"id": "a", "name": "A", "path": "C:/A", "color": "#000", "last_opened": ""}]
    config.save_config(cfg)
    config.save_config(cfg)  # drugi zapis → config.bak.json z dobrą wersją
    assert (cfgdir / "config.bak.json").exists()
    (cfgdir / "config.json").write_text('{"projects": [', encoding="utf-8")  # np. prąd zgasł w trakcie zapisu
    cfg = _reload(monkeypatch)
    assert [p["id"] for p in cfg.projects] == ["a"]
    assert list(cfgdir.glob("config.broken-*.json"))
    config.ensure_projects()  # nie nadpisuje listy domyślnym projektem
    assert [p["id"] for p in _reload(monkeypatch).projects] == ["a"]


def test_newer_data_file_kept_before_older_app_writes(tmp_path):
    """studyflow.json zapisany przez nowszą wersję: starsza najpierw zostawia kopię."""
    from studyflow import store
    root = tmp_path / "proj"
    root.mkdir()
    newer = store.DATA_VERSION + 1
    (root / "studyflow.json").write_text(json.dumps({"version": newer, "subjects": [], "future": [1, 2]}),
                                         encoding="utf-8")
    st = store.Store(root)
    keep = root / store.INTERNAL_DIR / f"studyflow.v{newer}.json"
    assert keep.exists()
    assert st.snapshot()["future"] == [1, 2]  # nieznane pola też zostają w pliku


def test_uninstall_keeps_folder_with_user_data(cfgdir, tmp_path, monkeypatch):
    """Deinstalacja kopii bez instalatora nie kasuje folderu programu, gdy leży w nim projekt albo kopie."""
    from studyflow import __main__ as main, config
    app_dir = tmp_path / "app"
    (app_dir / "Nauka").mkdir(parents=True)
    cfg = config.load_config()
    cfg.data_dir = str(tmp_path / "gdzie-indziej")
    cfg.projects = [{"id": "a", "name": "A", "path": str(app_dir / "Nauka"), "color": "#000", "last_opened": ""}]
    config.save_config(cfg)
    assert main._user_data_inside(app_dir)
    cfg.projects[0]["path"] = str(tmp_path / "osobno")
    config.save_config(cfg)
    assert not main._user_data_inside(app_dir)
    cfg.backup_dir = str(app_dir / "kopie")
    config.save_config(cfg)
    assert main._user_data_inside(app_dir)
