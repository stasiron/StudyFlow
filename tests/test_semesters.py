"""Semestry: Z1 → L1 → Z2, koniec semestru (plan / bez planu / archiwum), stary plan w historii."""
import json
from datetime import date, datetime

import pytest

from studyflow import schedule, store
from tests.test_plan import env  # noqa: F401  (fixture)


def test_next_code_and_suggestion():
    assert store.next_semester_code("Z1") == "L1"
    assert store.next_semester_code("l1") == "Z2"
    assert store.next_semester_code("") == "Z1"
    z = store.suggest_semester("Z1", today=date(2026, 11, 30))
    assert (z["start"], z["end"]) == ("2026-10-01", "2027-02-15")
    l1 = store.suggest_semester("L1", today=date(2026, 11, 30))
    assert (l1["start"], l1["end"]) == ("2027-02-16", "2027-06-30")
    assert store.suggest_semester("L1", after=z["end"])["start"] == "2027-02-16"
    assert store.suggest_semester("Z2", after="2027-06-30")["start"] == "2027-10-01"


def test_semester_label():
    assert store.semester_label({"code": "L2", "name": ""}) == "L2 · semestr letni"
    assert store.semester_label({"code": "Z1", "name": "Erasmus"}) == "Z1 · Erasmus"
    assert store.semester_label({"code": "Z1", "name": "Z1 · zima"}) == "Z1 · zima"
    assert store.semester_label({"code": "", "name": "Stara nazwa"}) == "Stara nazwa"


def _data(*entries, cur=None, hist=()):
    return {"semester": cur or {"code": "L1", "start": "2027-02-16", "end": "2027-06-30"},
            "semesters": list(hist), "schedule": list(entries), "days_off": [], "events": [],
            "settings": {"polish_holidays": False}}


def test_old_entry_lives_in_its_own_semester():
    z1 = {"code": "Z1", "start": "2026-10-01", "end": "2027-02-15"}
    old = store.normalize_entry({"id": "a", "subject": "fiz", "weekday": 2, "start": "10:00", "end": "11:30", "semester": "Z1"})
    new = store.normalize_entry({"id": "b", "subject": "fiz", "weekday": 2, "start": "12:00", "end": "13:30", "semester": "L1"})
    d = _data(old, new, hist=[z1])
    assert [e["id"] for e in schedule.classes_on(date(2026, 11, 25), d)] == ["a"]   # środa w Z1
    assert [e["id"] for e in schedule.classes_on(date(2027, 3, 3), d)] == ["b"]     # środa w L1
    # spóźnione nagranie z Z1 trafia do zajęć z Z1
    assert schedule.match_recording(datetime(2026, 11, 25, 10, 5), 3600, d)["id"] == "a"


def test_odd_weeks_count_from_entry_semester():
    z1 = {"code": "Z1", "start": "2026-10-01", "end": "2027-02-15"}
    odd = store.normalize_entry({"id": "o", "subject": "fiz", "weekday": 3, "start": "8:00", "end": "9:30",
                                 "repeat": "odd", "semester": "Z1"})
    d = _data(odd, hist=[z1])
    assert schedule.classes_on(date(2026, 10, 1), d)          # 1. tydzień Z1 — nieparzysty
    assert not schedule.classes_on(date(2026, 10, 8), d)


def test_migration_v2_to_v3(env):  # noqa: F811
    root = env / "Nauka"
    root.mkdir(parents=True, exist_ok=True)
    v2 = {"version": 2, "semester": {"name": "Zima", "start": "2026-10-01", "end": "2027-02-15"},
          "subjects": [{"id": "fiz", "name": "Fizyka", "forms": store.default_forms()}],
          "schedule": [{"id": "a", "subject": "fiz", "kind": "ogolny", "weekday": 2, "start": "10:00", "end": "11:00", "repeat": "weekly"}]}
    (root / "studyflow.json").write_text(json.dumps(v2), encoding="utf-8")
    store.reset_store()
    d = store.get_store().snapshot()
    assert d["version"] == store.DATA_VERSION == 3
    assert d["semester"]["code"] == "" and d["semesters"] == []
    assert d["subjects"][0]["archived"] == "" and d["schedule"][0]["semester"] == ""
    assert (root / ".studyflow" / "studyflow.v2.json").exists()


@pytest.fixture()
def project(env, monkeypatch):  # noqa: F811
    from studyflow import app as A
    calls = []
    monkeypatch.setattr(A.backup, "make_backup", lambda st, reason: calls.append(reason) or {"name": "kopia.zip"})
    A.save_semester({"code": "Z1", "start": "2026-10-01", "end": "2027-02-15"})
    for name in ("Fizyka", "Analiza", "Chemia"):
        sid = A.save_subject({"name": name})["id"]
        A.save_schedule({"subject": sid, "weekday": 0, "start": "10:00", "end": "11:30", "repeat": "weekly"})
    A.save_schedule({"title": "Koło naukowe", "weekday": 4, "start": "18:00", "end": "19:00", "repeat": "weekly"})
    return A, calls


def test_end_semester(project):
    A, calls = project
    st = store.get_store()
    assert st.snapshot()["semester"]["name"] == ""                     # nazwa jest nieobowiązkowa
    assert store.semester_label(st.snapshot()["semester"]) == "Z1 · semestr zimowy"
    nxt = A.semester_next()
    assert nxt["code"] == "L1" and nxt["start"] == "2027-02-16"
    kolo = next(e for e in st.snapshot()["schedule"] if not e["subject"])
    out = A.semester_end({"next": nxt, "subjects": {"fizyka": "plan", "analiza": "keep"}, "carry_entries": [kolo["id"]]})
    assert out["archived"] == 1 and out["carried"] == 2 and calls == ["przed-koncem-semestru"]

    d = st.snapshot()
    assert d["semester"]["code"] == "L1" and d["semesters"][0]["code"] == "Z1" and d["semesters"][0]["ended"]
    arch = {s["id"]: s["archived"] for s in d["subjects"]}
    assert arch == {"fizyka": "", "analiza": "", "chemia": "Z1"}   # brak wyboru = archiwum
    assert st.has_form("chemia", "ogolny")                          # lekcje z archiwum dalej działają
    l1 = {e["subject"] or e["title"] for e in schedule.classes_on(date(2027, 3, 1), d)}
    assert l1 == {"fizyka"}
    z1 = {e["subject"] for e in schedule.classes_on(date(2026, 11, 30), d)}
    assert z1 == {"fizyka", "analiza", "chemia"}                    # stary plan w historii
    assert schedule.match_recording(datetime(2026, 11, 30, 10, 5), 3600, d)["subject"] in z1
    assert any(e["title"] == "Koło naukowe" and e["semester"] == "L1" for e in d["schedule"])


def test_end_semester_rejects_repeated_code(project):
    from fastapi import HTTPException
    A, _ = project
    with pytest.raises(HTTPException):
        A.semester_end({"next": {"code": "Z1"}})
    A.semester_end({"next": {"code": "L1"}})
    with pytest.raises(HTTPException):
        A.save_semester({"code": "Z1"})


def test_archive_and_restore(project):
    A, _ = project
    assert A.archive_subject("chemia", {"archived": True})["archived"] == "Z1"
    assert A.archive_subject("chemia", {"archived": False})["archived"] == ""
    A.archive_subject("chemia", {"archived": True})
    A.save_schedule({"subject": "chemia", "weekday": 1, "start": "8:00", "end": "9:00", "repeat": "weekly"})
    assert store.get_store().subject("chemia")["archived"] == ""   # nowe zajęcia przywracają przedmiot


def test_new_project_starts_with_semester(tmp_path):
    from studyflow.__main__ import init_project_data
    assert init_project_data(tmp_path, "l1")
    d = json.loads((tmp_path / "studyflow.json").read_text(encoding="utf-8"))
    assert d["semester"]["code"] == "L1" and d["version"] == store.DATA_VERSION
    assert not init_project_data(tmp_path, "Z1")                   # istniejących danych nie nadpisuje
