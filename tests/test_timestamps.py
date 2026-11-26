import os
from datetime import datetime

import pytest

from studyflow import timestamps


@pytest.mark.parametrize("name,expected", [
    ("20261126_101503.m4a", datetime(2026, 11, 26, 10, 15, 3)),
    ("REC20261126101503.mp3", datetime(2026, 11, 26, 10, 15, 3)),
    ("2026-11-26_10-15-03.wav", datetime(2026, 11, 26, 10, 15, 3)),
    ("Recording 2026-11-26 at 10.15.03.m4a", datetime(2026, 11, 26, 10, 15, 3)),
    ("Nagranie 2026-11-26 10.15.m4a", datetime(2026, 11, 26, 10, 15)),
    ("Voice_2026.11.26_1015.aac", datetime(2026, 11, 26, 10, 15)),
    ("261126_1015.mp3", datetime(2026, 11, 26, 10, 15)),        # Sony ICD
    ("261126_101503.MP3", datetime(2026, 11, 26, 10, 15, 3)),
])
def test_filename_patterns(name, expected):
    dt, has_time = timestamps.from_filename(name)
    assert has_time
    assert dt == expected


def test_date_without_time():
    dt, has_time = timestamps.from_filename("Wykład 2026-11-26.mp3")
    assert dt == datetime(2026, 11, 26)
    assert not has_time


def test_no_date():
    assert timestamps.from_filename("Voice 001.m4a") == (None, False)
    assert timestamps.from_filename("nagranie_123456789.m4a")[0] is None


def test_guess_prefers_filename(tmp_path):
    p = tmp_path / "20261126_101503.m4a"
    p.write_bytes(b"x")
    start, src = timestamps.guess_start(p, {"created": datetime(2026, 11, 27, 8, 0), "duration": 60})
    assert src == "filename" and start == datetime(2026, 11, 26, 10, 15, 3)


def test_guess_metadata_then_mtime(tmp_path):
    p = tmp_path / "Voice 001.m4a"
    p.write_bytes(b"x")
    start, src = timestamps.guess_start(p, {"created": datetime(2026, 11, 26, 10, 14), "duration": 60})
    assert src == "metadata" and start == datetime(2026, 11, 26, 10, 14)

    end = datetime(2026, 11, 26, 11, 45).timestamp()
    os.utime(p, (end, end))
    start, src = timestamps.guess_start(p, {"created": None, "duration": 5400})
    assert src == "mtime" and start == datetime(2026, 11, 26, 10, 15)
