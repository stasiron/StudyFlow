"""Czas nauki: ile minut spędzasz na stronie nauki (lekcje, ściągi, transkrypcje, materiały).

Strony nauki (resources/site_assets/czas.js) i czytnik w panelu co ~30 s wysyłają aktywny czas do
/api/study-time. Zapisujemy go w osobnym pliku `.studyflow/czas_nauki.json`
({"days": {"YYYY-MM-DD": {"ścieżka strony": sekundy}}}), a nie w studyflow.json — częste zapisy nie
odświeżają wtedy panelu.
"""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .site import COURSE_FILE
from .store import SUBJECTS_DIR, Store

FILE = "czas_nauki.json"
MAX_BEAT_S = 120          # jedna paczka z przeglądarki to najwyżej tyle sekund (ochrona przed błędnymi danymi)
KEEP_DAYS = 800

_lock = threading.Lock()
_cache: dict[str, dict] = {}  # ścieżka pliku → dane


def _file(root: Path) -> Path:
    return root / ".studyflow" / FILE


def _load(root: Path) -> dict:
    f = _file(root)
    key = str(f)
    if key not in _cache:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(data.get("days"), dict):
                raise ValueError
        except (OSError, ValueError):
            data = {"days": {}}
        _cache[key] = data
    return _cache[key]


def clean_path(path: str) -> str | None:
    """Ścieżka strony względem folderu nauki (jak w /nauka/<ścieżka>); None dla śmieci i plików wewnętrznych."""
    p = str(path or "").replace("\\", "/").split("?")[0].split("#")[0].strip("/")
    parts = [x for x in p.split("/") if x]
    if not parts or any(x in (".", "..") or x.startswith(".") for x in parts) or len(p) > 400:
        return None
    if parts[-1] in ("studyflow.json",):
        return None
    return "/".join(parts)


def add(root: Path, path: str, seconds: float, day: date | None = None) -> bool:
    p = clean_path(path)
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return False
    if not p or not (0 < s <= MAX_BEAT_S * 3):
        return False
    s = min(s, MAX_BEAT_S)
    d = (day or date.today()).isoformat()
    with _lock:
        data = _load(root)
        days = data["days"]
        bucket = days.setdefault(d, {})
        bucket[p] = round(bucket.get(p, 0) + s, 1)
        if len(days) > KEEP_DAYS:
            for old in sorted(days)[:-KEEP_DAYS]:
                days.pop(old, None)
        f = _file(root)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)
    return True


def classify(path: str) -> dict[str, Any]:
    """przedmioty/<przedmiot>/<forma>/<lessons|reference|transkrypcje|materialy>/plik → części."""
    parts = path.split("/")
    out: dict[str, Any] = {"subject": None, "kind": None, "area": None}
    if len(parts) >= 3 and parts[0] == SUBJECTS_DIR:
        out["subject"] = parts[1]
        if len(parts) >= 4 or not parts[2].endswith(".html"):
            out["kind"] = parts[2]
        if len(parts) >= 5:
            out["area"] = parts[3]
    return out


def _lesson_titles(store: Store, sid: str, kind: str, cache: dict) -> dict[str, str]:
    key = f"{sid}/{kind}"
    if key not in cache:
        titles = {}
        try:
            course = json.loads((store.class_dir(sid, kind) / COURSE_FILE).read_text(encoding="utf-8"))
            for l in course.get("lessons", []) or []:
                if l.get("file"):
                    titles[l["file"]] = f"Lekcja {l.get('n', '')}: {l.get('title', '')}".strip()
        except (OSError, ValueError, AttributeError):
            pass
        cache[key] = titles
    return cache[key]


def summary(store: Store, days: int = 14, today: date | None = None) -> dict[str, Any]:
    """Podsumowanie: dziś, ostatnie 7 dni, dzień po dniu (`days` dni), przedmioty, formy, najdłużej czytane strony,
    oraz `paths` — łączny czas każdej strony (do pokazania przy lekcjach)."""
    today = today or date.today()
    with _lock:
        data = json.loads(json.dumps(_load(store.root)))  # kopia
    by_day = data["days"]
    week_start = today - timedelta(days=6)
    daily = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        daily.append({"date": d.isoformat(), "secs": round(sum(by_day.get(d.isoformat(), {}).values()))})
    subjects: dict[str, float] = {}
    forms: dict[str, float] = {}
    paths: dict[str, float] = {}
    week_paths: dict[str, float] = {}
    total = 0.0
    for d, bucket in by_day.items():
        in_week = week_start.isoformat() <= d <= today.isoformat()
        for p, s in bucket.items():
            total += s
            paths[p] = paths.get(p, 0) + s
            if in_week:
                week_paths[p] = week_paths.get(p, 0) + s
            c = classify(p)
            if c["subject"]:
                subjects[c["subject"]] = subjects.get(c["subject"], 0) + s
                if c["kind"]:
                    k = f"{c['subject']}/{c['kind']}"
                    forms[k] = forms.get(k, 0) + s
    names = {s["id"]: s["name"] for s in store.snapshot()["subjects"]}
    titles_cache: dict = {}

    def page_title(p: str) -> str:
        c = classify(p)
        name = p.rsplit("/", 1)[-1]
        if c["area"] == "lessons" and c["subject"] and c["kind"]:
            name = _lesson_titles(store, c["subject"], c["kind"], titles_cache).get(name, name)
        elif c["area"] == "transkrypcje":
            name = "Transkrypcja " + name.rsplit(".", 1)[0]
        elif name == "index.html":
            name = "Spis"
        subj = names.get(c["subject"]) if c["subject"] else None
        return f"{subj} · {name}" if subj else name

    top = sorted(week_paths.items(), key=lambda x: -x[1])[:8]
    return {
        "today": round(sum(by_day.get(today.isoformat(), {}).values())),
        "week": round(sum(x["secs"] for x in daily[-7:])),
        "total": round(total),
        "daily": daily,
        "subjects": sorted(({"id": k, "name": names.get(k, k), "secs": round(v)} for k, v in subjects.items()),
                           key=lambda x: -x["secs"]),
        "forms": {k: round(v) for k, v in forms.items()},
        "top_week": [{"path": p, "title": page_title(p), "secs": round(s)} for p, s in top],
        "paths": {p: round(s) for p, s in paths.items() if s >= 30},
    }


def reset_cache() -> None:
    with _lock:
        _cache.clear()


@contextmanager
def reloading():
    """Podmiana pliku z zewnątrz (przywracanie kopii): bez zapisów w trakcie, potem odczyt od nowa."""
    with _lock:
        try:
            yield
        finally:
            _cache.clear()
