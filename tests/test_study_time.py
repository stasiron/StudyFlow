import json
from datetime import date

from studyflow import study_time


def test_clean_path_rejects_junk():
    assert study_time.clean_path("przedmioty/fiz/ogolny/lessons/0001.html") == "przedmioty/fiz/ogolny/lessons/0001.html"
    assert study_time.clean_path("/index.html?x=1#y") == "index.html"
    for bad in ("", "../secret.txt", ".studyflow/logs/a.log", "studyflow.json", "a/./b"):
        assert study_time.clean_path(bad) is None


def test_add_and_summary(proj):
    study_time.reset_cache()
    root = proj.root
    d = date(2026, 12, 3)
    cls = proj.class_dir("fiz", "ogolny")
    cls.mkdir(parents=True, exist_ok=True)
    (cls / "kurs.json").write_text(json.dumps({"lessons": [{"n": 1, "title": "Wektory", "file": "0001-wektory.html"}]}),
                                   encoding="utf-8")
    lesson = "przedmioty/fiz/ogolny/lessons/0001-wektory.html"
    assert study_time.add(root, lesson, 30, d)
    assert study_time.add(root, lesson, 30, d)
    assert study_time.add(root, "index.html", 20, date(2026, 12, 1))
    assert study_time.add(root, lesson, 9999, d) is False      # śmieciowa paczka
    assert study_time.add(root, "../x", 10, d) is False

    study_time.reset_cache()  # czytamy z pliku
    s = study_time.summary(proj, days=14, today=d)
    assert s["today"] == 60 and s["week"] == 80 and s["total"] == 80
    assert s["subjects"] == [{"id": "fiz", "name": "Fizyka", "secs": 60}]
    assert s["forms"] == {"fiz/ogolny": 60}
    assert s["paths"][lesson] == 60
    assert s["top_week"][0]["title"] == "Fizyka · Lekcja 1: Wektory"
    assert len(s["daily"]) == 14 and s["daily"][-1] == {"date": "2026-12-03", "secs": 60}


def test_classify():
    assert study_time.classify("przedmioty/fiz/index.html") == {"subject": "fiz", "kind": None, "area": None}
    assert study_time.classify("przedmioty/fiz/wyklad/index.html")["kind"] == "wyklad"
    assert study_time.classify("przedmioty/fiz/wyklad/transkrypcje/a.html")["area"] == "transkrypcje"
