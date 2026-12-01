import io
import zipfile

import pytest


@pytest.fixture()
def env(tmp_path, monkeypatch):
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


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return buf.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
DOCX = _zip({"word/document.xml": f'<w:document {W}><w:body><w:p><w:r><w:t>Prawo </w:t></w:r><w:r><w:t>Ohma</w:t></w:r>'
                                  '</w:p><w:p><w:r><w:t>U = R·I</w:t></w:r></w:p></w:body></w:document>'})
PPTX = _zip({
    "ppt/slides/slide2.xml": f'<p:sld xmlns:p="p" {A}><a:p><a:r><a:t>Drugi slajd</a:t></a:r></a:p></p:sld>',
    "ppt/slides/slide10.xml": f'<p:sld xmlns:p="p" {A}><a:p><a:r><a:t>Dziesiąty</a:t></a:r></a:p></p:sld>',
    "ppt/notesSlides/notesSlide2.xml": f'<p:notes xmlns:p="p" {A}><a:p><a:r><a:t>to będzie na kolokwium</a:t></a:r></a:p></p:notes>',
})


def test_upload_list_and_office_text(env):
    from studyflow import materials, workspace
    workspace.ensure_class(env, "fiz", "ogolny")
    base = materials.folder(env, "fiz", "ogolny")
    assert base.is_dir()  # folder materiałów powstaje razem z przestrzenią zajęć

    materials.save(base, "wykład 1.docx", io.BytesIO(DOCX))
    materials.save(base, "slajdy.pptx", io.BytesIO(PPTX))
    materials.save(base, "slajdy.pptx", io.BytesIO(PPTX))  # ta sama nazwa → nie nadpisuje
    (base / "tablica.jpg").write_bytes(b"\xff\xd8")
    (base / "~$tmp.docx").write_bytes(b"x")  # plik blokady Worda — ukryty
    (base / "rozdzial").mkdir()
    (base / "rozdzial" / "notatki.pdf").write_bytes(b"%PDF-1.4")

    items = {m["name"]: m for m in materials.list_materials(env, "fiz", "ogolny")}
    assert set(items) == {"wykład 1.docx", "slajdy.pptx", "slajdy (2).pptx", "tablica.jpg", "rozdzial/notatki.pdf"}
    assert items["tablica.jpg"]["type"] == "image" and items["tablica.jpg"]["viewable"]
    assert items["slajdy.pptx"]["type"] == "slides" and not items["slajdy.pptx"]["viewable"]
    assert items["rozdzial/notatki.pdf"]["path"] == "przedmioty/fiz/ogolny/materialy/rozdzial/notatki.pdf"

    doc_text = (env.root / items["wykład 1.docx"]["text_path"]).read_text(encoding="utf-8")
    assert "Prawo Ohma" in doc_text and "U = R·I" in doc_text
    ppt_text = (env.root / items["slajdy.pptx"]["text_path"]).read_text(encoding="utf-8")
    assert ppt_text.index("Slajd 2") < ppt_text.index("Slajd 10")  # kolejność liczbowa, nie alfabetyczna
    assert "to będzie na kolokwium" in ppt_text


def test_delete_goes_to_trash_and_rejects_escape(env):
    from studyflow import materials, workspace
    workspace.ensure_class(env, "fiz", "ogolny")
    base = materials.folder(env, "fiz", "ogolny")
    materials.save(base, "a.docx", io.BytesIO(DOCX))
    materials.list_materials(env, "fiz", "ogolny")
    assert materials.resolve(base, "../CLAUDE.md") is None
    assert materials.resolve(base, "../../../../studyflow.json") is None
    assert not materials.delete(env, base, "../CLAUDE.md")

    assert materials.delete(env, base, "a.docx")
    assert not (base / "a.docx").exists()
    assert (env.root / ".studyflow" / "kosz" / "materialy" / "a.docx").exists()
    assert materials.list_materials(env, "fiz", "ogolny") == []
    assert not list((base / materials.TEXT_DIR).glob("*.md"))


def test_broken_office_file_does_not_break_listing(env):
    from studyflow import materials, workspace
    workspace.ensure_class(env, "fiz", "ogolny")
    base = materials.folder(env, "fiz", "ogolny")
    (base / "zepsuty.pptx").write_bytes(b"to nie jest zip")
    items = materials.list_materials(env, "fiz", "ogolny")
    assert items[0]["name"] == "zepsuty.pptx" and items[0]["text_path"] is None


def test_lesson_prompt_lists_materials(env):
    from studyflow import claude_tools, materials, workspace
    workspace.ensure_class(env, "fiz", "ogolny")
    materials.save(materials.folder(env, "fiz", "ogolny"), "slajdy.pptx", io.BytesIO(PPTX))
    prompt = claude_tools.lesson_prompt("fiz", "ogolny", [], "")
    assert "slajdy.pptx" in prompt and ".tekst" in prompt


def test_workspace_leaves_no_claude_context(env):
    """Folder nauki ma być zwykłym folderem dla Claude: bez CLAUDE.md i bez skilla StudyFlow.
    Pliki z dawnych wersji są sprzątane, ale ręcznie zmienione zostają."""
    from studyflow import workspace
    skill = env.root / ".claude" / "skills" / workspace.SKILL_NAME
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("stara wersja", encoding="utf-8")
    (env.root / "CLAUDE.md").write_text("# Folder nauki StudyFlow\n\nTen folder jest zarządzany…", encoding="utf-8")
    cls = workspace.ensure_class(env, "fiz", "ogolny")
    (cls / "CLAUDE.md").write_text("# Fizyka — ogólny\n\nTo jest przestrzeń nauki StudyFlow dla…", encoding="utf-8")
    own = env.root / ".claude" / "skills" / "moj-skill"
    own.mkdir(parents=True)
    workspace.ensure_root(env)
    assert not (env.root / "CLAUDE.md").exists()
    assert not (cls / "CLAUDE.md").exists()
    assert not skill.exists() and own.exists()  # skill użytkownika nietknięty
    (env.root / "CLAUDE.md").write_text("moje notatki", encoding="utf-8")
    workspace.ensure_root(env)
    assert (env.root / "CLAUDE.md").read_text(encoding="utf-8") == "moje notatki"


def test_lesson_job_prompt_has_settings_and_instructions(env):
    from studyflow import claude_tools, workspace
    workspace.ensure_class(env, "fiz", "ogolny")
    prompt = claude_tools.lesson_prompt("fiz", "ogolny", [], "")
    assert "Język" in prompt or "język" in prompt
    assert "Słowniczek" in prompt and "/studyflow-teach" not in prompt
    assert "materialy" in workspace.skill_text() and not workspace.skill_text().startswith("---")


def test_project_lock_is_exclusive(tmp_path, monkeypatch):
    import subprocess
    import sys

    from studyflow import __main__ as m
    monkeypatch.setattr(m, "RUN_DIR", tmp_path)
    assert m._lock_project("p1")
    code = ("import sys, pathlib; from studyflow import __main__ as m; "
            f"m.RUN_DIR = pathlib.Path(r'{tmp_path}'); sys.exit(0 if m._lock_project('p1') else 7)")
    other = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert other.returncode == 7, other.stderr  # drugi proces nie dostaje tego samego projektu
    other = subprocess.run([sys.executable, "-c", code.replace("'p1'", "'p2'")], capture_output=True, text=True)
    assert other.returncode == 0, other.stderr


def test_material_folders_create_move_rename_delete(env):
    """Foldery w materiałach (np. laby: Wejściówki / Protokoły) — tworzenie, przenoszenie, zmiana nazwy, kosz."""
    from studyflow import materials, workspace
    workspace.ensure_class(env, "fiz", "ogolny")
    base = materials.folder(env, "fiz", "ogolny")
    materials.save(base, "instrukcja.docx", io.BytesIO(DOCX))
    (base / "protokol.pdf").write_bytes(b"%PDF")

    assert materials.make_folder(base, "", "Wejściówki") == "Wejściówki"
    assert materials.make_folder(base, "Wejściówki", "Lab 1") == "Wejściówki/Lab 1"
    with pytest.raises(ValueError):
        materials.make_folder(base, "", "Wejściówki")           # już jest
    with pytest.raises(ValueError):
        materials.make_folder(base, "", "   ")
    assert materials.make_folder(base, "", "../poza") == "poza"  # bez wychodzenia poza materiały
    assert not (base.parent / "poza").exists()

    # plik Office przeniesiony do folderu: tekst dla Claude liczony od nowej ścieżki
    assert materials.move(base, "instrukcja.docx", "Wejściówki/Lab 1") == "Wejściówki/Lab 1/instrukcja.docx"
    items = {m["name"]: m for m in materials.list_materials(env, "fiz", "ogolny")}
    assert items["Wejściówki/Lab 1/instrukcja.docx"]["dir"] == "Wejściówki/Lab 1"
    assert items["protokol.pdf"]["dir"] == ""
    assert "Prawo Ohma" in (env.root / items["Wejściówki/Lab 1/instrukcja.docx"]["text_path"]).read_text(encoding="utf-8")
    assert [p.name for p in (base / materials.TEXT_DIR).glob("*.md")] == ["Wejściówki__Lab 1__instrukcja.docx.md"]

    folders = {f["name"]: f["files"] for f in materials.list_folders(base)}
    assert folders == {"Wejściówki": 1, "Wejściówki/Lab 1": 1, "poza": 0}  # .tekst ukryty

    with pytest.raises(ValueError):
        materials.move(base, "Wejściówki", "Wejściówki/Lab 1")  # folder do samego siebie
    with pytest.raises(ValueError):
        materials.move(base, "../../../studyflow.json", "")
    with pytest.raises(ValueError):
        materials.move(base, "protokol.pdf", ".tekst")          # do ukrytego folderu nie
    assert materials.rename(base, "poza", "Protokoły") == "Protokoły"
    assert materials.move(base, "protokol.pdf", "Protokoły") == "Protokoły/protokol.pdf"
    assert materials.rename(base, "Protokoły/protokol.pdf", "Lab 1 - sprawozdanie") == "Protokoły/Lab 1 - sprawozdanie.pdf"

    # dodawanie prosto do folderu
    assert materials.save(base, "wzor.pdf", io.BytesIO(b"%PDF"), "Protokoły").parent.name == "Protokoły"
    with pytest.raises(ValueError):
        materials.save(base, "x.pdf", io.BytesIO(b"%PDF"), "nie-ma")

    # usunięcie folderu: cały do kosza StudyFlow, tekst Office znika
    assert materials.delete(env, base, "Wejściówki")
    assert (env.root / ".studyflow" / "kosz" / "materialy" / "Wejściówki" / "Lab 1" / "instrukcja.docx").exists()
    assert not list((base / materials.TEXT_DIR).glob("*.md"))
    assert not materials.delete(env, base, "")  # sam folder materiałów — nie
    assert base.is_dir()
