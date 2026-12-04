"""Strona do hostowania: same strony, bez źródeł, materiałów i kontekstu — i wysyłka do repozytorium Git."""
import shutil
import subprocess
import zipfile

import pytest

from tests.test_materials import env  # noqa: F401  (fixture)

LESSON = """<html><head><title>Wektory</title>
<meta name="studyflow-source" content="transkrypcje/2026-11-20.md">
<link rel="stylesheet" href="../assets/style.css"></head>
<body><p>Zobacz <a href="../materialy/PHYS1_1.pdf">slajdy z wykładu</a> i <a href="../reference/sciaga.html">ściągę</a>.</p>
<img src="../materialy/tablica.jpg"><a href="https://openstax.org/x">OpenStax</a>
<a href="../RESOURCES.md">źródła</a> <a href="https://github.com/a/b/README.md">README</a></body></html>"""


@pytest.fixture()
def project(env):  # noqa: F811
    from studyflow import workspace
    workspace.ensure_root(env)
    cls = workspace.ensure_class(env, "fiz", "ogolny")
    (cls / "lessons" / "0001-wektory.html").write_text(LESSON, encoding="utf-8")
    (cls / "reference" / "sciaga.html").write_text("<title>Ściąga</title>", encoding="utf-8")
    (cls / "assets" / "style.css").write_text("body{}", encoding="utf-8")
    (cls / "materialy" / "PHYS1_1.pdf").write_bytes(b"%PDF")
    (cls / "transkrypcje" / "2026-11-20.md").write_text("# T", encoding="utf-8")
    (cls / "learning-records" / "r.md").write_text("x", encoding="utf-8")
    for name in ("MISSION.md", "NOTES.md", "kurs.json"):
        (cls / name).write_text('{"lessons": []}', encoding="utf-8")
    return env


def test_build_keeps_pages_and_drops_private_files(project, tmp_path):
    from studyflow import publish
    out = tmp_path / "out"
    stats = publish.build(project, out)
    files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    c = "przedmioty/fiz/ogolny/"
    assert {"index.html", "przedmioty/fiz/index.html", c + "index.html", c + "lessons/0001-wektory.html",
            c + "reference/sciaga.html", c + "assets/style.css", "_assets/site.css", c + "kurs.js"} <= files
    assert not [f for f in files if any(x in f for x in ("materialy", "transkrypcje", "nagrania", "learning-records",
                                                         ".md", "kurs.json", "studyflow.json", ".studyflow"))]
    assert stats["pages"] == 5  # 3 spisy + lekcja + ściąga
    assert stats["removed_links"] == 3  # PDF i obrazek z materiałów, RESOURCES.md
    lesson = (out / c / "lessons/0001-wektory.html").read_text(encoding="utf-8")
    assert "studyflow-source" not in lesson and "materialy" not in lesson
    assert "RESOURCES.md" not in lesson and "źródła" in lesson and 'href="https://github.com/a/b/README.md"' in lesson
    assert "slajdy z wykładu" in lesson and 'href="../reference/sciaga.html"' in lesson and "openstax" in lesson
    page = (out / c / "index.html").read_text(encoding="utf-8")
    assert "Materiały z zajęć" not in page and "Zajęcia wg dat" not in page
    # strony w samym projekcie zostają w pełnej wersji
    from studyflow import site
    site.rebuild(project)
    assert "Materiały z zajęć" in (project.class_dir("fiz", "ogolny") / "index.html").read_text(encoding="utf-8")


def test_build_finds_pages_wherever_the_skill_put_them(project, tmp_path):
    """Skill może zapisać lekcję luzem, w nowym folderze, z obrazkami obok i danymi ładowanymi ze skryptu."""
    from studyflow import publish
    cls = project.class_dir("fiz", "ogolny")
    (cls / "obrazki").mkdir()
    (cls / "obrazki" / "wykres.png").write_bytes(b"png")
    (cls / "materialy" / "skan.jpg").write_bytes(b"jpg")
    (cls / "assets" / "dane.json").write_text("[]", encoding="utf-8")
    (cls / "assets" / "app.js").write_text('fetch("../assets/dane.json"); fetch("../kurs.json")', encoding="utf-8")
    (cls / "lekcja-luzem.html").write_text(
        '<title>Luzem</title><img src="obrazki/wykres.png"><img src="materialy/skan.jpg">'
        '<script src="assets/app.js"></script><a href="Reference/Sciaga.html">ściąga</a>'
        '<a href="nie-ma-takiej.html">martwy link</a>'
        '<script>list.innerHTML = \'<a href="lessons/\' + l.file + \'">\' + l.title + \'</a>\';</script>', encoding="utf-8")
    other = project.root / "powtorki"
    other.mkdir()
    (other / "egzamin.html").write_text('<title>Powtórka przed egzaminem</title>'
                                        '<link rel="stylesheet" href="../przedmioty/fiz/ogolny/assets/style.css">',
                                        encoding="utf-8")
    out = tmp_path / "out"
    stats = publish.build(project, out)
    c = out / "przedmioty/fiz/ogolny"
    assert (c / "obrazki/wykres.png").exists() and (c / "assets/dane.json").exists()
    assert not (c / "kurs.json").exists() and not (c / "materialy").exists()
    page = (c / "lekcja-luzem.html").read_text(encoding="utf-8")
    assert 'href="reference/sciaga.html"' in page            # wielkość liter poprawiona (serwer jej pilnuje)
    assert "skan.jpg" not in page and 'src="obrazki/wykres.png"' in page
    assert "martwy link" in page and "nie-ma-takiej" not in page
    assert """'<a href="lessons/' + l.file + '">' + l.title + '</a>'""" in page  # JS w stronie nietknięty
    assert stats["fixed_links"] == 1 and stats["added_to_index"] == 2
    assert sorted(x for x in stats["removed"] if x.startswith("przedmioty/fiz/ogolny/lekcja-luzem")) == [
        "przedmioty/fiz/ogolny/lekcja-luzem.html → materialy/skan.jpg",
        "przedmioty/fiz/ogolny/lekcja-luzem.html → nie-ma-takiej.html"]
    # strony spoza spisu są dopisane: w zajęciach i na stronie głównej
    assert 'href="lekcja-luzem.html"' in (c / "index.html").read_text(encoding="utf-8")
    home = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="powtorki/egzamin.html"' in home and "Powtórka przed egzaminem" in home
    assert (out / "powtorki/egzamin.html").exists()


def test_build_edge_cases(project, tmp_path, monkeypatch):
    """Własny index.html skilla, linki do folderów i url() w CSS z inną wielkością liter, za duże pliki."""
    from studyflow import publish
    subj = project.subject_dir("fiz")
    (subj / "kurs").mkdir()
    (subj / "kurs" / "index.html").write_text('<title>Kurs od skilla</title><a href="../ogolny/Reference/">ściągi</a>'
                                              '<video src="film.mp4"></video>', encoding="utf-8")
    (subj / "kurs" / "film.mp4").write_bytes(b"x" * 400_000)
    cls = project.class_dir("fiz", "ogolny")
    (cls / "reference" / "index.html").write_text("<title>Ściągi</title>", encoding="utf-8")
    (cls / "assets" / "Fonts").mkdir()
    (cls / "assets" / "Fonts" / "Font.woff2").write_bytes(b"woff")
    (cls / "assets" / "style.css").write_text('@font-face{src:url("fonts/font.woff2")}', encoding="utf-8")
    monkeypatch.setattr(publish, "MAX_FILE", 300_000)
    out = tmp_path / "out"
    stats = publish.build(project, out)
    page = (out / "przedmioty/fiz/kurs/index.html").read_text(encoding="utf-8")
    assert "Kurs od skilla" in page                                  # nie wzięty za spis StudyFlow
    assert 'href="../ogolny/reference/"' in page                     # folder z poprawioną wielkością liter
    assert 'url("Fonts/Font.woff2")' in (out / "przedmioty/fiz/ogolny/assets/style.css").read_text(encoding="utf-8")
    assert stats["too_big"] == ["przedmioty/fiz/kurs/film.mp4"] and "film.mp4" not in page
    assert 'href="przedmioty/fiz/kurs/index.html"' in (out / "index.html").read_text(encoding="utf-8")


def test_build_twice_is_identical(project, tmp_path):
    """Druga aktualizacja bez zmian w projekcie nie zmienia żadnego pliku (brak pustych commitów)."""
    from studyflow import publish
    out = tmp_path / "out"
    publish.build(project, out)
    first = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    publish.build(project, out)
    assert first == {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}


def test_export_zip_is_one_self_contained_file(project, tmp_path):
    from studyflow import publish
    r = publish.export_zip(project, "studia", tmp_path / "dl")
    with zipfile.ZipFile(r["path"]) as z:
        names = z.namelist()
    assert "index.html" in names and "przedmioty/fiz/ogolny/lessons/0001-wektory.html" in names
    assert not [n for n in names if "materialy" in n or n.endswith(".md")]


def test_normalize_repo():
    from studyflow import publish
    assert publish.normalize_repo("ja/strona") == "https://github.com/ja/strona.git"
    assert publish.normalize_repo("https://github.com/ja/strona/") == "https://github.com/ja/strona.git"
    assert publish.normalize_repo("git@github.com:ja/strona.git") == "git@github.com:ja/strona.git"


@pytest.mark.skipif(not shutil.which("git"), reason="brak gita")
def test_update_repo_commits_and_pushes(project, tmp_path):
    from studyflow import publish
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
    ident = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
    repo = project.root / publish.REPO_DIR
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True)

    r = publish.update_repo(project, str(remote))
    assert r["committed"]
    log = subprocess.run(["git", *ident, "-C", str(remote), "ls-tree", "-r", "--name-only", "main"],
                         capture_output=True, text=True, check=True).stdout
    assert "przedmioty/fiz/ogolny/lessons/0001-wektory.html" in log and "materialy" not in log

    assert publish.saved_remote(project) == str(remote)  # bez ustawienia: adres z .git/config repozytorium strony
    again = publish.update_repo(project, str(remote))  # nic się nie zmieniło → bez nowego commita
    assert not again["committed"] and again["commit"] == r["commit"]
