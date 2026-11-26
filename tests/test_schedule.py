from datetime import date, datetime

from studyflow import schedule


def data(**kw):
    d = {
        "settings": {"match_tolerance_min": 15},
        "semester": {"start": "2026-10-01", "end": "2027-02-15"},
        "days_off": [{"date": "2026-11-11", "note": "Święto"}],
        "schedule": [
            # środa (2) wykład 10:15–11:45 co tydzień
            {"id": "a", "subject": "fizyka", "kind": "wyklad", "weekday": 2, "start": "10:15", "end": "11:45", "weeks": "all"},
            # środa laboratorium 12:00–13:30 tylko w tygodnie nieparzyste
            {"id": "b", "subject": "fizyka", "kind": "laboratorium", "weekday": 2, "start": "12:00", "end": "13:30", "weeks": "odd"},
            # środa ćwiczenia 12:00–13:30 w tygodnie parzyste
            {"id": "c", "subject": "matma", "kind": "cwiczenia", "weekday": 2, "start": "12:00", "end": "13:30", "weeks": "even"},
        ],
    }
    d.update(kw)
    return d


def test_week_number_from_semester_start():
    start = date(2026, 10, 1)  # czwartek → tydzień 1 to 28.09–04.10
    assert schedule.week_number(date(2026, 10, 1), start) == 1
    assert schedule.week_number(date(2026, 10, 5), start) == 2
    assert schedule.week_number(date(2026, 11, 25), start) == 9


def test_match_exact_start():
    m = schedule.match_recording(datetime(2026, 11, 25, 10, 14), 5400, data())
    assert m["id"] == "a"


def test_match_started_early_within_tolerance():
    m = schedule.match_recording(datetime(2026, 11, 25, 10, 2), None, data())
    assert m["id"] == "a"


def test_no_match_too_early_without_duration():
    assert schedule.match_recording(datetime(2026, 11, 25, 9, 30), None, data()) is None


def test_fragment_in_the_middle():
    # fragment nagrany od 11:00 przez 20 min
    m = schedule.match_recording(datetime(2026, 11, 25, 11, 0), 1200, data())
    assert m["id"] == "a"


def test_recording_mostly_overlapping_by_duration():
    # włączone 40 min przed zajęciami, ale trwa do końca — większość pokrywa się z wykładem
    m = schedule.match_recording(datetime(2026, 11, 25, 9, 35), 7800, data())
    assert m["id"] == "a"


def test_odd_even_weeks():
    # 25.11.2026 → tydzień 9 (nieparzysty) → laboratorium
    assert schedule.match_recording(datetime(2026, 11, 25, 12, 3), None, data())["id"] == "b"
    # 02.12.2026 → tydzień 10 (parzysty) → ćwiczenia z matmy
    assert schedule.match_recording(datetime(2026, 12, 2, 12, 3), None, data())["id"] == "c"


def test_prefers_closest_class_when_windows_touch():
    # 11:50 jest po końcu wykładu (11:45) i w tolerancji labu (12:00 - 15 min)
    assert schedule.match_recording(datetime(2026, 11, 25, 11, 50), None, data())["id"] == "b"


def test_day_off_and_outside_semester():
    assert schedule.match_recording(datetime(2026, 11, 11, 10, 15), None, data()) is None
    assert schedule.match_recording(datetime(2027, 3, 3, 10, 15), None, data()) is None


def test_wrong_weekday():
    assert schedule.match_recording(datetime(2026, 11, 26, 10, 15), None, data()) is None


def test_upcoming_events():
    d = data(events=[{"id": "1", "subject": "fizyka", "kind": "kolokwium", "date": "2026-12-10", "time": ""},
                     {"id": "2", "subject": "fizyka", "kind": "kolokwium", "date": "2026-10-10", "time": ""}])
    ev = schedule.upcoming_events(d, date(2026, 11, 26))
    assert [e["id"] for e in ev] == ["1"]
