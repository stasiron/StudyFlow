import io
import os
from datetime import datetime

from studyflow import materials


def _add(st, name, when: datetime, sub=""):
    base = materials.folder(st, "fiz", "ogolne")
    p = materials.save(base, name, io.BytesIO(b"x"), sub, when.timestamp())
    return p


def _plan(st, weekday=0):
    st.update(lambda d: d["schedule"].append({"id": "c1", "subject": "fiz", "kind": "ogolne", "weekday": weekday,
                                              "start": "10:00", "end": "11:30", "repeat": "weekly"}))


def test_match_session_rules():
    s = ["2026-03-02", "2026-03-09", "2026-03-16"]
    assert materials.match_session("2026-03-09", s) == "2026-03-09"       # ten sam dzień
    assert materials.match_session("2026-03-11", s) == "2026-03-09"       # notatki po zajęciach
    assert materials.match_session("2026-03-01", s) == "2026-03-02"       # slajdy dzień przed pierwszymi
    assert materials.match_session("2026-04-30", s) is None
    assert materials.match_session("2026-03-05", []) is None


def test_annotate_uses_mtime_filename_and_manual(proj):
    st = proj
    _plan(st)  # poniedziałki
    _add(st, "notatki.pdf", datetime(2026, 3, 10, 18, 0))           # wtorek → poniedziałek 9.03
    _add(st, "tablica_2026-03-16.jpg", datetime(2026, 5, 1, 12, 0))  # data z nazwy wygrywa z mtime
    p = _add(st, "inne.pdf", datetime(2026, 3, 3, 9, 0), "")
    items = materials.list_materials(st, "fiz", "ogolne")
    sessions = materials.annotate(items, st.snapshot(), "fiz", "ogolne")
    by = {m["name"]: m for m in items}
    assert by["notatki.pdf"]["date"] == "2026-03-10" and by["notatki.pdf"]["session"] == "2026-03-09"
    assert by["tablica_2026-03-16.jpg"]["date_src"] == "filename"
    assert by["tablica_2026-03-16.jpg"]["session"] == "2026-03-16"
    assert "2026-03-09" in sessions

    key = st.rel(p)
    st.update(lambda d: d["material_dates"].__setitem__(key, "2026-03-16"))
    items = materials.list_materials(st, "fiz", "ogolne")
    materials.annotate(items, st.snapshot(), "fiz", "ogolne")
    m = next(x for x in items if x["name"] == "inne.pdf")
    assert m["date_src"] == "manual" and m["session"] == "2026-03-16"


def test_upload_keeps_original_mtime(proj):
    p = _add(proj, "a.pdf", datetime(2026, 1, 5, 8, 0))
    assert datetime.fromtimestamp(os.path.getmtime(p)).date().isoformat() == "2026-01-05"


def test_retarget_dates():
    d = {"material_dates": {"p/m/Lab/a.pdf": "2026-03-02", "p/m/Lab/sub/b.pdf": "2026-03-09", "p/m/c.pdf": "2026-03-16"}}
    materials.retarget_dates(d, "p/m/Lab", "p/m/Laby")
    assert d["material_dates"] == {"p/m/Laby/a.pdf": "2026-03-02", "p/m/Laby/sub/b.pdf": "2026-03-09", "p/m/c.pdf": "2026-03-16"}
    materials.retarget_dates(d, "p/m/c.pdf", None)
    assert "p/m/c.pdf" not in d["material_dates"]
