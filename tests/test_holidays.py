from datetime import date

from studyflow.holidays import easter, holiday_name, holidays_between, polish_holidays
from studyflow.schedule import classes_on


def test_easter_dates():
    assert easter(2026) == date(2026, 4, 5)
    assert easter(2027) == date(2027, 3, 28)
    assert easter(2025) == date(2025, 4, 20)


def test_movable_feasts_2026():
    h = polish_holidays(2026)
    assert h[date(2026, 4, 6)] == "Poniedziałek Wielkanocny"
    assert h[date(2026, 6, 4)] == "Boże Ciało"
    assert h[date(2026, 5, 24)] == "Zielone Świątki"


def test_fixed_and_wigilia():
    assert holiday_name(date(2026, 11, 11)) == "Narodowe Święto Niepodległości"
    assert holiday_name(date(2026, 12, 24)) == "Wigilia"
    assert holiday_name(date(2024, 12, 24)) is None
    assert holiday_name(date(2026, 11, 11), enabled=False) is None


def test_between():
    names = [x["name"] for x in holidays_between(date(2026, 10, 1), date(2027, 2, 15))]
    assert names[:2] == ["Wszystkich Świętych", "Narodowe Święto Niepodległości"]
    assert "Trzech Króli" in names


def _data(holidays=True):
    return {
        "settings": {"polish_holidays": holidays},
        "semester": {"start": "2026-10-01", "end": "2027-02-15"},
        "days_off": [],
        # 11.11.2026 to środa
        "schedule": [{"id": "a", "subject": "fiz", "kind": "wyklad", "weekday": 2, "start": "10:00", "end": "11:30", "weeks": "all"}],
    }


def test_no_classes_on_holiday():
    assert classes_on(date(2026, 11, 11), _data()) == []
    assert len(classes_on(date(2026, 11, 18), _data())) == 1


def test_holidays_can_be_disabled():
    assert len(classes_on(date(2026, 11, 11), _data(holidays=False))) == 1
