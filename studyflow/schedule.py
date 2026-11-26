"""Plan zajęć: które zajęcia odbywają się danego dnia i do których pasuje nagranie."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from .holidays import holiday_name


def parse_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def parse_hm(s: str) -> time:
    h, m = s.strip().split(":")[:2]
    return time(int(h), int(m))


def week_number(d: date, semester_start: date | None) -> int:
    """Numer tygodnia: 1 = pierwszy tydzień semestru (od poniedziałku).
    Bez daty semestru — numer tygodnia ISO."""
    if semester_start:
        monday0 = semester_start - timedelta(days=semester_start.weekday())
        monday = d - timedelta(days=d.weekday())
        return (monday - monday0).days // 7 + 1
    return d.isocalendar().week


def entry_happens_on(entry: dict[str, Any], d: date, data: dict[str, Any]) -> bool:
    if entry.get("weekday") != d.weekday():
        return False
    sem = data.get("semester", {})
    s_start, s_end = parse_date(sem.get("start")), parse_date(sem.get("end"))
    if s_start and d < s_start:
        return False
    if s_end and d > s_end:
        return False
    if any(off.get("date") == d.isoformat() for off in data.get("days_off", [])):
        return False
    if holiday_name(d, data.get("settings", {}).get("polish_holidays", True)):
        return False
    weeks = entry.get("weeks", "all")
    if weeks in ("odd", "even"):
        n = week_number(d, s_start)
        if (weeks == "odd") != (n % 2 == 1):
            return False
    return True


def classes_on(d: date, data: dict[str, Any]) -> list[dict[str, Any]]:
    out = [e for e in data.get("schedule", []) if entry_happens_on(e, d, data)]
    return sorted(out, key=lambda e: e.get("start", ""))


def _interval(entry: dict[str, Any], d: date) -> tuple[datetime, datetime]:
    start = datetime.combine(d, parse_hm(entry["start"]))
    end = datetime.combine(d, parse_hm(entry["end"]))
    if end <= start:
        end += timedelta(days=1)
    return start, end


def match_recording(
    start: datetime,
    duration_s: float | None,
    data: dict[str, Any],
    tolerance_min: int | None = None,
) -> dict[str, Any] | None:
    """Zwraca wpis planu, do którego należy nagranie, albo None.

    Nagranie pasuje, jeśli jego początek wypada w [start zajęć - tolerancja, koniec zajęć],
    albo (gdy znamy długość) nagranie w większości pokrywa się z zajęciami —
    tak łapiemy też nagrane fragmenty i nagrania włączone trochę wcześniej.
    """
    if tolerance_min is None:
        tolerance_min = int(data.get("settings", {}).get("match_tolerance_min", 15))
    tol = timedelta(minutes=tolerance_min)
    rec_end = start + timedelta(seconds=duration_s) if duration_s else None

    best: tuple[float, dict[str, Any]] | None = None
    # zajęcia mogą zaczynać się dzień wcześniej (np. nagranie po północy) — sprawdzamy oba dni
    for d in (start.date(), start.date() - timedelta(days=1)):
        for entry in classes_on(d, data):
            c_start, c_end = _interval(entry, d)
            score = 0.0
            if c_start - tol <= start <= c_end:
                # im bliżej początku zajęć, tym lepiej
                score = 1.0 + 1.0 / (1.0 + abs((start - c_start).total_seconds()) / 60.0)
            elif rec_end is not None:
                overlap = (min(rec_end, c_end) - max(start, c_start)).total_seconds()
                rec_len = (rec_end - start).total_seconds()
                if overlap > 0 and rec_len > 0 and overlap / rec_len >= 0.5:
                    score = overlap / rec_len
            if score > 0 and (best is None or score > best[0]):
                best = (score, entry)
    return best[1] if best else None


def upcoming_events(data: dict[str, Any], today: date, days: int = 60) -> list[dict[str, Any]]:
    out = []
    for ev in data.get("events", []):
        d = parse_date(ev.get("date"))
        if d and today <= d <= today + timedelta(days=days):
            out.append(ev)
    return sorted(out, key=lambda e: (e["date"], e.get("time", "")))
