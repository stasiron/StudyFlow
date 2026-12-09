"""Kurs: najpierw plan (kurs.json), potem lekcje pojedynczo — i strony w stylu lekcji."""
import json

import pytest

from tests.test_materials import env  # noqa: F401  (fixture)


def _course(folder, lessons, **extra):
    (folder / "kurs.json").write_text(json.dumps({"title": "Fizyka", "lessons": lessons, **extra}), encoding="utf-8")


def _lesson(folder, name):
    (folder / "lessons" / name).write_text("<title>L</title>", encoding="utf-8")


@pytest.fixture()
def cls(env):  # noqa: F811
    from studyflow import workspace
    return workspace.ensure_class(env, "fiz", "ogolny")


def test_course_links_only_existing_files(cls):
    from studyflow import site
    _lesson(cls, "0001-a.html")
    _course(cls, [
        {"n": "1", "title": "Wektory", "part": "Podstawy", "file": "0001-a.html", "done": True},
        {"n": "2", "title": "Iloczyny", "part": "Podstawy", "file": "0002-b.html"},  # pliku nie ma
        {"n": "3", "title": "Ruch", "part": "Kinematyka", "file": None, "done": True},
        {"title": ""},  # pomijany
    ])
    c = site.load_course(cls)
    assert [x["state"] for x in c["lessons"]] == ["done", "soon", "soon"]
    assert c["lessons"][1]["file"] is None and not c["lessons"][2]["done"]
    assert c["next"]["n"] == "2" and c["now"] is None
    assert [p for p, _ in c["parts"]] == ["Podstawy", "Kinematyka"]
    assert (c["ready"], c["total"]) == (1, 3)


def test_course_rejects_paths_outside_lessons(cls):
    from studyflow import site
    (cls / "secret.html").write_text("x", encoding="utf-8")
    _course(cls, [{"n": "1", "title": "X", "file": "../secret.html"}])
    assert site.load_course(cls)["lessons"][0]["file"] is None


def test_broken_course_is_reported_not_fatal(env, cls):  # noqa: F811
    from studyflow import site
    (cls / "kurs.json").write_text("{zepsute", encoding="utf-8")
    assert site.load_course(cls)["error"]
    site.rebuild(env)
    assert "uszkodzony" in (cls / "index.html").read_text(encoding="utf-8")


def test_rebuild_writes_course_page_and_nav_data(env, cls):  # noqa: F811
    from studyflow import site
    _lesson(cls, "0001-a.html")
    _lesson(cls, "0009-poza.html")
    _course(cls, [{"n": "1", "title": "Wektory", "file": "0001-a.html"},
                  {"n": "2", "title": "Iloczyny </script>", "file": None}])
    site.rebuild(env)
    page = (cls / "index.html").read_text(encoding="utf-8")
    assert 'href="lessons/0001-a.html"' in page and "(wkrótce)" in page and "Zrób lekcję 2" in page
    assert "Inne lekcje" in page and "0009-poza.html" in page
    js = (cls / "kurs.js").read_text(encoding="utf-8")
    data = json.loads(js.split("window.KURS = ", 1)[1].rstrip().rstrip(";"))
    assert data["lessons"][1] == {"n": "2", "title": "Iloczyny </script>", "file": None}
    assert "page-head" in (env.root / "index.html").read_text(encoding="utf-8")


def test_prompt_modes(env, cls):  # noqa: F811
    from studyflow import claude_tools
    assert claude_tools.lesson_mode("fiz", "ogolny", None) == "plan"
    _course(cls, [{"n": "1", "title": "A", "file": None}])
    assert claude_tools.lesson_mode("fiz", "ogolny", None) == "extend"
    assert claude_tools.lesson_mode("fiz", "ogolny", "2") == "next"
    assert claude_tools.lesson_input("", "quiz 3/5, znaki") == "/teach quiz 3/5, znaki"


def test_next_lesson_endpoint_validates(env, cls, monkeypatch):  # noqa: F811
    from fastapi import HTTPException

    from studyflow import app as app_mod, claude_tools
    calls = []
    monkeypatch.setattr(claude_tools, "lesson_job",
                        lambda *a: calls.append(a) or type("J", (), {"to_dict": lambda self: {"ok": 1}})())
    _lesson(cls, "0001-a.html")
    _course(cls, [{"n": "1", "title": "A", "file": "0001-a.html"}, {"n": "2", "title": "B", "file": None}])
    with pytest.raises(HTTPException):  # lekcja 1 już jest
        app_mod.claude_lesson({"subject": "fiz", "kind": "ogolny", "next": "1"})
    assert app_mod.claude_lesson({"subject": "fiz", "kind": "ogolny", "next": "2", "feedback": "ok"}) == {"ok": 1}
    assert calls[0][4:] == ("2", "ok")
    info = app_mod.class_info("fiz", "ogolny")["course"]
    assert info["next"] == "2" and info["lessons"][0]["path"].endswith("lessons/0001-a.html")


def test_delete_lessons_goes_to_trash(env, cls, monkeypatch):  # noqa: F811
    """Usuwanie lekcji: pojedyncza albo wszystkie z planem kursu — do kosza StudyFlow; notatki i postępy zostają."""
    from fastapi import HTTPException

    from studyflow import app as app_mod
    monkeypatch.setattr(app_mod, "schedule_rebuild", lambda *a: None)
    for n in ("0001-a.html", "0002-b.html", "0003-c.html"):
        _lesson(cls, n)
    _course(cls, [{"n": "1", "title": "A", "file": "0001-a.html"}])
    (cls / "NOTES.md").write_text("notatki", encoding="utf-8")
    trash = env.root / ".studyflow" / "kosz" / "lekcje"

    assert app_mod.lessons_delete("fiz", "ogolny", {"file": "0002-b.html"})["moved"] == 1
    assert not (cls / "lessons" / "0002-b.html").exists() and list(trash.rglob("0002-b.html"))
    with pytest.raises(HTTPException):  # tylko pliki z lessons/ — bez wychodzenia poza folder
        app_mod.lessons_delete("fiz", "ogolny", {"file": "../NOTES.md"})
    with pytest.raises(HTTPException):
        app_mod.lessons_delete("fiz", "ogolny", {"file": "0002-b.html"})

    r = app_mod.lessons_delete("fiz", "ogolny", {"all": True})
    assert r["moved"] == 3  # 0001, 0003 i kurs.json
    assert not list((cls / "lessons").glob("*.html")) and not (cls / "kurs.json").exists()
    assert (cls / "NOTES.md").read_text(encoding="utf-8") == "notatki"


def test_rebuild_drops_stale_course_js(env, cls):  # noqa: F811
    """Plan kursu usunięty → kurs.js też znika (stary wprowadzał w błąd nawigację i Claude przy nowej lekcji)."""
    from studyflow import site
    _course(cls, [{"n": "1", "title": "A", "file": None}])
    site.rebuild(env)
    assert (cls / "kurs.js").exists()
    (cls / "kurs.json").unlink()
    site.rebuild(env)
    assert not (cls / "kurs.js").exists()


def _fake_claude(monkeypatch, write):
    """lesson_job bez prawdziwego Claude: `write(folder)` udaje to, co zapisał, a wynik to pytania."""
    from studyflow import claude_tools, jobs

    def run_proc(job, cmd, cwd, env, on_line, stdin_text):
        write(cwd)
        on_line(json.dumps({"type": "result", "result": "Zanim zrobię lekcję, mam pytania: 1. Kiedy egzamin?"}))
        return 0
    monkeypatch.setattr(claude_tools, "claude_exe", lambda: "claude")
    monkeypatch.setattr(jobs, "_run_proc", run_proc)
    monkeypatch.setattr(jobs, "start_background", lambda job, fn: (fn(job), job)[1])
    monkeypatch.setattr("studyflow.site.rebuild", lambda *a, **k: None)


def _ref(folder):
    (folder / "reference" / "sciaga.html").write_text("<title>S</title>", encoding="utf-8")


@pytest.mark.parametrize("writes,ok", [(None, False), (_ref, False), (lambda f: _lesson(f, "0001-a.html"), True)])
def test_lesson_job_without_new_lesson_fails(env, cls, monkeypatch, writes, ok):  # noqa: F811
    """Claude skończył samymi pytaniami (albo zrobił tylko ściągę) → błąd z jego treścią, a nagranie nie jest
    oznaczane jako przerobione. Liczy się tylko nowa albo zmieniona lekcja w lessons/."""
    from studyflow import claude_tools
    tr = "przedmioty/fiz/ogolny/transkrypcje/t.md"
    env.update(lambda d: d["recordings"].append({"id": "r1", "subject": "fiz", "kind": "ogolny", "transcript": tr}))
    _lesson(cls, "0000-stara.html")  # lekcja sprzed zadania — sama w sobie nie jest sukcesem
    _fake_claude(monkeypatch, lambda folder: writes and writes(folder))
    if ok:
        claude_tools.lesson_job("fiz", "ogolny", [tr])
    else:
        with pytest.raises(RuntimeError, match="nie zapisał lekcji.*Kiedy egzamin"):
            claude_tools.lesson_job("fiz", "ogolny", [tr])
    assert env.snapshot()["recordings"][0].get("lessons_made", False) is ok

