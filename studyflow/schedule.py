"""Plan zajęć: które zajęcia odbywają się danego dnia i do których pasuje nagranie."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from .holidays import holiday_name
from .store import entry_semester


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


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def nth_weekday(d: date) -> int:
    """Który to dzień tygodnia w miesiącu: 1–4, albo -1 = ostatni (5. wystąpienie)."""
    n = (d.day - 1) // 7 + 1
    return -1 if n >= 5 else n


def _is_nth(d: date, nth: int) -> bool:
    if nth == -1:
        return (d + timedelta(days=7)).month != d.month
    return (d.day - 1) // 7 + 1 == nth


def repeat_of(entry: dict[str, Any]) -> str:
    rep = entry.get("repeat")
    if rep:
        return rep
    return {"odd": "odd", "even": "even"}.get(entry.get("weeks", "all"), "weekly")  # dane z wersji 1


def entry_happens_on(entry: dict[str, Any], d: date, data: dict[str, Any]) -> bool:
    iso = d.isoformat()
    if iso in (entry.get("skip") or []):
        return False
    rep = repeat_of(entry)
    anchor = parse_date(entry.get("date"))
    # konkretne daty wpisane ręcznie obowiązują zawsze (także w święta i poza semestrem)
    if rep == "once":
        return anchor == d
    if rep == "dates":
        return iso in (entry.get("dates") or [])

    if entry.get("weekday") != d.weekday():
        return False
    if anchor and d < anchor:
        return False
    until = parse_date(entry.get("until"))
    if until and d > until:
        return False
    sem = entry_semester(entry, data)  # stary plan obowiązuje w datach swojego semestru
    s_start, s_end = parse_date(sem.get("start")), parse_date(sem.get("end"))
    if s_start and d < s_start:
        return False
    if s_end and d > s_end:
        return False
    if any(off.get("date") == iso for off in data.get("days_off", [])):
        return False
    if holiday_name(d, data.get("settings", {}).get("polish_holidays", True)):
        return False
    if rep in ("odd", "even"):
        n = week_number(d, s_start)
        return (rep == "odd") == (n % 2 == 1)
    if rep == "every_n":
        every = max(1, int(entry.get("every") or 2))
        base = anchor or s_start
        if not base:
            return True
        return ((_monday(d) - _monday(base)).days // 7) % every == 0
    if rep == "monthly":
        nth = entry.get("nth")
        if nth is None:
            nth = nth_weekday(anchor) if anchor else 1
        return _is_nth(d, int(nth))
    return True  # weekly


def classes_on(d: date, data: dict[str, Any]) -> list[dict[str, Any]]:
    out = [e for e in data.get("schedule", []) if entry_happens_on(e, d, data)]
    return sorted(out, key=lambda e: e.get("start", ""))


def occurrences(start: date, end: date, data: dict[str, Any]) -> list[dict[str, Any]]:
    """Wszystko z planu w zakresie dat [start, end]: zajęcia (type=class) i terminy (type=event)."""
    out: list[dict[str, Any]] = []
    d = start
    while d <= end:
        for e in classes_on(d, data):
            out.append({**e, "type": "class", "on": d.isoformat()})
        d += timedelta(days=1)
    for ev in data.get("events", []):
        ed = parse_date(ev.get("date"))
        if ed and start <= ed <= end:
            out.append({**ev, "type": "event", "on": ed.isoformat()})
    return out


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
            if not entry.get("subject"):
                continue  # zwykły wpis w kalendarzu — nagrania do niego nie trafiają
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
