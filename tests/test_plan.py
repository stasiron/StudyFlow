"""Plan zajęć 0.3: powtarzanie, wpisy bez przedmiotu, formy przedmiotów, migracja danych v1."""
import json
from datetime import date, datetime

import pytest

from studyflow import schedule


def data(*entries, events=()):
    return {
        "settings": {"match_tolerance_min": 15, "polish_holidays": True},
        "semester": {"start": "2026-10-01", "end": "2027-02-15"},
        "days_off": [],
        "schedule": list(entries),
        "events": list(events),
    }


def entry(**kw):
    e = {"id": "x", "subject": "fizyka", "kind": "ogolny", "weekday": 2, "start": "10:00", "end": "11:30",
         "repeat": "weekly", "date": "", "every": 2, "dates": [], "until": "", "skip": []}
    e.update(kw)
    return e


def happens(e, *days):
    d = data(e)
    return [schedule.entry_happens_on(e, date.fromisoformat(x), d) for x in days]


def test_once_only_that_day_even_on_holiday():
    e = entry(repeat="once", date="2026-11-11", weekday=2)  # Święto Niepodległości — wpis ręczny i tak obowiązuje
    assert happens(e, "2026-11-11", "2026-11-18") == [True, False]


def test_every_n_weeks_from_anchor():
    e = entry(repeat="every_n", every=3, date="2026-11-04")
    assert happens(e, "2026-11-04", "2026-11-18", "2026-11-25", "2026-12-16", "2026-10-28") == [True, False, True, True, False]


def test_monthly_second_wednesday():
    e = entry(repeat="monthly", date="2026-12-09")
    assert happens(e, "2026-12-09", "2026-12-16", "2027-01-13", "2027-01-06") == [True, False, True, False]


def test_monthly_last_friday():
    e = entry(repeat="monthly", date="2026-10-30", weekday=4)  # 5. piątek października = „ostatni”
    # 25 grudnia to święto — zajęć nie ma
    assert happens(e, "2026-10-30", "2026-11-27", "2026-11-20", "2026-12-25", "2027-01-29") == [True, True, False, False, True]


def test_selected_dates_until_and_skip():
    assert happens(entry(repeat="dates", dates=["2026-11-05", "2026-11-19"]), "2026-11-05", "2026-11-12", "2026-11-19") == [True, False, True]
    assert happens(entry(until="2026-11-30"), "2026-11-25", "2026-12-02") == [True, False]
    assert happens(entry(skip=["2026-11-25"]), "2026-11-18", "2026-11-25") == [True, False]


def test_calendar_entry_does_not_catch_recordings():
    plain = entry(id="kolo", subject=None, title="Spotkanie koła")
    assert schedule.match_recording(datetime(2026, 11, 25, 10, 5), 3600, data(plain)) is None
    assert schedule.match_recording(datetime(2026, 11, 25, 10, 5), 3600, data(plain, entry(id="f")))["id"] == "f"


def test_occurrences_include_events():
    ev = {"id": "k1", "subject": "fizyka", "kind": "kolokwium", "date": "2026-11-26", "time": "12:00", "end": "13:00", "title": ""}
    occ = schedule.occurrences(date(2026, 11, 23), date(2026, 11, 29), data(entry(), events=[ev]))
    assert [(o["type"], o["on"]) for o in occ] == [("class", "2026-11-25"), ("event", "2026-11-26")]


# ------------------------------------------------------------------ migracja i API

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
    monkeypatch.setattr("studyflow.app.schedule_rebuild", lambda *a, **k: None)
    yield tmp_path
    config.set_active_project(None)
    store.reset_store()


def test_migration_v1(env):
    from studyflow.store import DATA_VERSION, get_store, reset_store
    root = env / "Nauka"
    root.mkdir(parents=True, exist_ok=True)
    v1 = {
        "version": 1,
        "subjects": [{"id": "fizyka", "name": "Fizyka", "color": "#000", "kinds": ["cwiczenia"]}],
        "schedule": [{"id": "a", "subject": "fizyka", "kind": "wyklad", "weekday": 2, "start": "10:15", "end": "11:45", "weeks": "odd"}],
        "recordings": [{"id": "r", "subject": "fizyka", "kind": "laboratorium"}],
    }
    (root / "studyflow.json").write_text(json.dumps(v1), encoding="utf-8")
    reset_store()  # wczytaj od nowa — jak przy starcie nowej wersji aplikacji
    s = get_store()
    d = s.snapshot()
    assert d["version"] == DATA_VERSION
    assert [f["name"] for f in d["subjects"][0]["forms"]] == ["Ogólne", "Wykład", "Ćwiczenia", "Laboratorium"]
    assert "kinds" not in d["subjects"][0]
    assert d["schedule"][0]["repeat"] == "odd" and "weeks" not in d["schedule"][0]
    assert json.loads((root / ".studyflow" / "studyflow.v1.json").read_text(encoding="utf-8"))["version"] == 1
    assert s.form_name("fizyka", "wyklad") == "Wykład"


def _call(fn, *args, **kw):
    """Wywołanie funkcji endpointu; błąd HTTP → kod statusu."""
    from fastapi import HTTPException
    try:
        return fn(*args, **kw)
    except HTTPException as e:
        return e.status_code


def test_api_forms_schedule_and_week(env):
    from studyflow import app as A
    from studyflow.store import get_store
    fiz = A.save_subject({"name": "Fizyka"})
    assert [f["id"] for f in fiz["forms"]] == ["ogolny"]
    form = A.subject_forms(fiz["id"], {"action": "add", "name": "Konwersatorium"})["form"]["id"]
    assert form == "konwersatorium"
    assert (get_store().class_dir("fizyka", form) / "lessons").is_dir()

    # zajęcia z własną formą + zwykły wpis kalendarza raz w miesiącu
    e = A.save_schedule({"subject": "fizyka", "kind": form, "weekday": 2, "start": "10:15", "end": "11:45", "repeat": "weekly"})
    kolo = A.save_schedule({"title": "Spotkanie koła", "date": "2026-12-09", "start": "18:00", "end": "19:00", "repeat": "monthly"})
    assert kolo["subject"] is None and kolo["weekday"] == 2
    # nazwa przedmiotu wpisana ręcznie = ten przedmiot
    assert A.save_schedule({"title": "fizyka", "weekday": 0, "start": "08:00", "end": "09:00"})["subject"] == "fizyka"
    # forma, której przedmiot nie ma; zajęcia bez nazwy
    assert _call(A.save_schedule, {"subject": "fizyka", "kind": "nie-ma", "weekday": 0, "start": "8:00", "end": "9:00"}) == 400
    assert _call(A.save_schedule, {"weekday": 0, "start": "8:00", "end": "9:00"}) == 400
    ev = A.save_event({"subject": "fizyka", "kind": "kolokwium", "date": "2026-12-10", "time": "12:00", "end": "13:00", "room": "A1"})
    assert ev["room"] == "A1"

    wk = A.week("2026-12-07")
    got = {(i["type"], i["on"], i.get("title") or i.get("subject")) for i in wk["items"]}
    assert {("class", "2026-12-09", "Spotkanie koła"), ("event", "2026-12-10", "fizyka"), ("class", "2026-12-09", "fizyka")} <= got
    assert not any(i.get("title") == "Spotkanie koła" for i in A.week("2026-12-14")["items"])

    # odwołanie jednego dnia i usunięcie formy (wpisy wracają do „Ogólne”)
    A.skip_schedule_day(e["id"], {"date": "2026-12-09"})
    assert not any(i.get("id") == e["id"] for i in A.week("2026-12-07")["items"])
    A.subject_forms(fiz["id"], {"action": "delete", "id": form})
    assert next(x for x in get_store().snapshot()["schedule"] if x["id"] == e["id"])["kind"] == "ogolny"


def test_cannot_delete_form_with_recordings(env):
    from studyflow import app as A
    from studyflow.store import get_store
    A.save_subject({"name": "Chemia"})
    form = A.subject_forms("chemia", {"action": "add", "name": "Lab"})["form"]["id"]
    get_store().update(lambda d: d["recordings"].append({"id": "r1", "subject": "chemia", "kind": form}))
    assert _call(A.subject_forms, "chemia", {"action": "delete", "id": form}) == 400
    renamed = A.subject_forms("chemia", {"action": "rename", "id": form, "name": "Laboratorium"})
    assert renamed["subject"]["forms"][1] == {"id": form, "name": "Laboratorium"}
