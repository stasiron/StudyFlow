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
    p = claude_tools.lesson_prompt("fiz", "ogolny", [], "")
    assert claude_tools.lesson_mode("fiz", "ogolny", None) == "plan"
    assert "Ułóż plan całego kursu" in p and "TYLKO lekcję 1" in p
    _course(cls, [{"n": "1", "title": "A", "file": None}])
    assert claude_tools.lesson_mode("fiz", "ogolny", None) == "extend"
    assert "Dopisz do planu" in claude_tools.lesson_prompt("fiz", "ogolny", [], "")
    p = claude_tools.lesson_prompt("fiz", "ogolny", [], "", "2", "quiz 3/5, znaki")
    assert "TYLKO lekcję 2" in p and "quiz 3/5, znaki" in p and '"done": true' in p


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
