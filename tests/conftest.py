import pytest


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    """Świeży projekt StudyFlow w katalogu tymczasowym, z przedmiotem „Fizyka” (id fiz)."""
    from studyflow import config, store

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "cfg" / "config.json")
    monkeypatch.setattr(config, "_config", None)
    monkeypatch.setattr(config, "_loaded_mtime", 0.0)
    cfg = config.load_config()
    cfg.data_dir = str(tmp_path / "Nauka")
    config.save_config(cfg)
    config.ensure_projects()
    config.set_active_project(config.load_config().projects[0]["id"])
    store.reset_store()
    st = store.get_store()
    st.update(lambda d: d["subjects"].append({"id": "fiz", "name": "Fizyka", "forms": store.default_forms()}))
    yield st
    config.set_active_project(None)
    store.reset_store()
