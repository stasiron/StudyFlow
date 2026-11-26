"""Ustalanie, o której nagranie się zaczęło.

Kolejność: nazwa pliku → metadane → data modyfikacji (minus długość nagrania,
bo dyktafony zapisują plik na końcu nagrywania).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

# 2026-11-26_10-15-03, 20261126_101503, 2026.11.26 10.15, "Recording 2026-11-26 at 10.15.03",
# REC20261126101503, Nagranie_2026-11-26-1015
_FULL = re.compile(
    r"(?<!\d)(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})"
    r"(?:[ _T\-]*(?:at[ _]?|o[ _]?)?(\d{2})[-_.:h]?(\d{2})(?:[-_.:m]?(\d{2}))?)?(?!\d)",
    re.IGNORECASE,
)
# Sony/Olympus: 261126_1015.mp3 lub 261126_101503 (RRMMDD_GGMM[SS])
_SHORT = re.compile(r"(?<!\d)(\d{2})(\d{2})(\d{2})[_-](\d{2})(\d{2})(\d{2})?(?!\d)")


def _mk(y, mo, d, h=None, mi=None, s=None) -> datetime | None:
    try:
        return datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0))
    except (TypeError, ValueError):
        return None


def from_filename(name: str) -> tuple[datetime | None, bool]:
    """Zwraca (data_czas, czy_jest_godzina)."""
    stem = Path(name).stem
    for m in _FULL.finditer(stem):
        y, mo, d, h, mi, s = m.groups()
        dt = _mk(y, mo, d, h, mi, s)
        if dt and 2015 <= dt.year <= 2100:
            return dt, h is not None
    for m in _SHORT.finditer(stem):
        y, mo, d, h, mi, s = m.groups()
        dt = _mk(2000 + int(y), mo, d, h, mi, s)
        if dt and 2015 <= dt.year <= 2100:
            return dt, True
    return None, False


def guess_start(path: Path, meta: dict, original_name: str | None = None) -> tuple[datetime | None, str]:
    """Zwraca (start, źródło). Źródło: filename | metadata | mtime | none."""
    name = original_name or path.name
    dt, has_time = from_filename(name)
    if dt and has_time:
        return dt, "filename"

    created = meta.get("created")
    duration = meta.get("duration")
    if created:
        # część urządzeń zapisuje czas końca — jeśli data z nazwy jest, a godziny brak, ufamy metadanym
        return created, "metadata"

    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        mtime = None
    if mtime:
        start = mtime - timedelta(seconds=duration) if duration else mtime
        if dt and start.date() != dt.date():
            return dt, "filename"
        return start, "mtime"
    if dt:
        return dt, "filename"
    return None, "none"
