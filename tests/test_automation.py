import io
from datetime import datetime

import pytest

from studyflow import automation, claude_tools, jobs, materials, notify

DAY = "2026-11-30"  # poniedziałek


@pytest.fixture()
def auto(proj, monkeypatch):
    st = proj
    st.update(lambda d: d["schedule"].append({"id": "c1", "subject": "fiz", "kind": "ogolny", "weekday": 0,
                                              "start": "10:00", "end": "11:30", "repeat": "weekly"}))
    started, sent = [], []

    def fake_lesson_job(sid, kind, transcripts, extra="", next_n=None, feedback="", meta=None):
        job = jobs._register(jobs.Job("lesson", f"Lekcja {sid}", {"subject": sid, "kind": kind, **(meta or {})}))
        job.status = "running"
        started.append({"sid": sid, "kind": kind, "transcripts": transcripts, "extra": extra, "job": job})
        return job

    monkeypatch.setattr(claude_tools, "lesson_job", fake_lesson_job)
    monkeypatch.setattr(jobs, "enqueue_transcription", lambda rid: None)
    monkeypatch.setattr(notify, "send", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(jobs, "_on_finish", [])
    jobs._jobs.clear()
    automation.on_startup()
    return st, started, sent


def _rec(st, status, transcript=True, rid="r1"):
    st.update(lambda d: d["recordings"].append({
        "id": rid, "subject": "fiz", "kind": "ogolny", "start": f"{DAY}T10:01:00", "status": status,
        "transcript": f"przedmioty/fiz/ogolny/transkrypcje/{rid}.md" if transcript else None}))


def _finish(job, status="done"):
    job.status = status
    job.finished = job.started = job.created
    for fn in list(jobs._on_finish):
        fn(job)
    for t in list(__import__("threading").enumerate()):  # check() rusza w osobnym wątku — czekamy na niego
        if t.name == "automation":
            t.join(2)


def test_waits_for_transcription_then_starts(auto):
    st, started, sent = auto
    _rec(st, "transcribing", transcript=False)
    m = automation.mark_complete("fiz", "ogolny", DAY)
    assert m["state"] == "waiting" and not started

    st.update_recording("r1", status="done", transcript="przedmioty/fiz/ogolny/transkrypcje/r1.md")
    tr = jobs._register(jobs.Job("transcribe", "T", {"recording": "r1"}))
    _finish(tr)
    assert len(started) == 1 and started[0]["transcripts"] == ["przedmioty/fiz/ogolny/transkrypcje/r1.md"]
    mark = st.snapshot()["class_marks"][0]
    assert mark["state"] == "running" and mark["job"] == started[0]["job"].id

    _finish(started[0]["job"])
    mark = st.snapshot()["class_marks"][0]
    assert mark["state"] == "done"
    assert sent and sent[0][0].startswith("Lekcja gotowa")


def test_materials_only_and_no_duplicate(auto):
    st, started, _ = auto
    base = materials.folder(st, "fiz", "ogolny")
    materials.save(base, "slajdy.pdf", io.BytesIO(b"x"), "", datetime(2026, 11, 30, 9).timestamp())
    automation.mark_complete("fiz", "ogolny", DAY)
    assert len(started) == 1 and started[0]["transcripts"] == [] and "slajdy.pdf" in started[0]["extra"]
    automation.mark_complete("fiz", "ogolny", DAY)  # już trwa — bez drugiej lekcji
    automation.check()
    assert len(started) == 1


def test_nothing_to_do_is_error(auto):
    st, started, _ = auto
    m = automation.mark_complete("fiz", "ogolny", DAY)
    assert m["state"] == "error" and not started


def test_disabled_auto_lessons(auto):
    st, started, _ = auto
    st.update(lambda d: d["settings"].__setitem__("auto_lessons", False))
    _rec(st, "done")
    assert automation.mark_complete("fiz", "ogolny", DAY)["state"] == "off" and not started


def test_interrupted_running_becomes_error_on_startup(auto):
    st, _, _ = auto
    st.update(lambda d: d["class_marks"].append({"subject": "fiz", "kind": "ogolny", "date": DAY, "state": "running"}))
    automation.on_startup()
    assert st.snapshot()["class_marks"][0]["state"] == "error"


def test_toast_xml_escapes():
    xml = notify.toast_xml('Lekcja <1> & "x"', "a&b", "studyflow://open?project=p&view=v", "Otwórz")
    assert "&lt;1&gt; &amp;" in xml and 'launch="studyflow://open?project=p&amp;view=v"' in xml
    assert notify.open_url("p1", "czytaj/a b.html") == "studyflow://open?project=p1&view=czytaj%2Fa+b.html"
