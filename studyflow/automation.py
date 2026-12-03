"""Auto-lekcje: oznaczasz dzień zajęć jako „Komplet” (nagranie i materiały są już w StudyFlow) →
StudyFlow sam robi z nich lekcję i pokazuje powiadomienie Windows.

Znaczniki leżą w studyflow.json → `class_marks`:
    {subject, kind, date, marked_at, state, job, lesson, error}
state: waiting (czeka — np. na transkrypcję) | running (Claude robi lekcję) | done | error | off (auto-lekcje wyłączone)

`check()` uruchamia to, co może ruszyć. Wywołują go: oznaczenie „Komplet”, koniec każdego zadania
(np. transkrypcji z tego dnia) i start aplikacji.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import date

from . import jobs, materials, notify
from .config import active_project
from .store import SUBJECTS_DIR, get_store

log = logging.getLogger("studyflow.automation")

_lock = threading.RLock()
WAIT_STATUSES = ("ready", "queued", "transcribing")  # nagranie z tego dnia jeszcze nie ma tekstu


def _find(d: dict, sid: str, kind: str, day: str) -> dict | None:
    return next((m for m in d.get("class_marks", []) if (m["subject"], m["kind"], m["date"]) == (sid, kind, day)), None)


def mark_complete(sid: str, kind: str, day: str) -> dict:
    """Oznacza zajęcia jako komplet i (gdy auto-lekcje są włączone) startuje lekcję albo czeka na transkrypcję."""
    store = get_store()
    if not store.has_form(sid, kind):
        raise ValueError("Nie ma takich zajęć")
    day = date.fromisoformat(day).isoformat()
    auto = bool(store.settings.get("auto_lessons", True))

    def fn(d):
        marks = d.setdefault("class_marks", [])
        m = _find(d, sid, kind, day)
        if m and m["state"] == "running":
            return dict(m)
        if not m:
            m = {"subject": sid, "kind": kind, "date": day}
            marks.append(m)
        m.update(marked_at=time.time(), state="waiting" if auto else "off", job=None, lesson=None, error=None)
        return dict(m)

    out = store.update(fn)
    check()
    return _find(store.snapshot(), sid, kind, day) or out


def unmark(sid: str, kind: str, day: str) -> bool:
    def fn(d):
        m = _find(d, sid, kind, day)
        if not m or m["state"] == "running":
            return False
        d["class_marks"].remove(m)
        return True

    return get_store().update(fn)


def _day_inputs(store, data: dict, sid: str, kind: str, day: str) -> tuple[list[dict], list[str], list[dict]]:
    """(nagrania tego dnia, transkrypcje bez lekcji, materiały przypisane do tych zajęć)."""
    recs = [r for r in data["recordings"] if r.get("subject") == sid and r.get("kind") == kind
            and (r.get("start") or "")[:10] == day]
    transcripts = [r["transcript"] for r in sorted(recs, key=lambda r: r["start"])
                   if r.get("transcript") and r.get("status") == "done" and not r.get("lessons_made")]
    mats = materials.list_materials(store, sid, kind)
    materials.annotate(mats, data, sid, kind)
    return recs, transcripts, [m for m in mats if m.get("session") == day]


def _lesson_running(sid: str, kind: str) -> bool:
    return any(j["kind"] == "lesson" and j["status"] in ("queued", "running") and j["meta"].get("subject") == sid
               and j["meta"].get("kind") == kind for j in jobs.list_jobs())


def _set(sid: str, kind: str, day: str, **fields) -> None:
    def fn(d):
        m = _find(d, sid, kind, day)
        if m:
            m.update(fields)

    get_store().update(fn)


def check() -> None:
    """Startuje lekcje dla znaczników, które już mogą ruszyć."""
    with _lock:
        store = get_store()
        if not store.settings.get("auto_lessons", True):
            return
        data = store.snapshot()
        for m in [x for x in data.get("class_marks", []) if x["state"] == "waiting"]:
            sid, kind, day = m["subject"], m["kind"], m["date"]
            if not store.has_form(sid, kind):
                continue
            recs, transcripts, mats = _day_inputs(store, data, sid, kind, day)
            pending = [r for r in recs if r.get("status") in WAIT_STATUSES]
            if pending:
                for r in pending:  # nagranie czeka bez kolejki (np. wyłączona automatyczna transkrypcja)
                    if r.get("status") == "ready":
                        jobs.enqueue_transcription(r["id"])
                continue
            if _lesson_running(sid, kind):
                continue  # druga lekcja dla tych samych zajęć poczeka na pierwszą
            if not transcripts and not mats:
                _set(sid, kind, day, state="error", error="Z tych zajęć nie ma jeszcze nowego nagrania z tekstem ani materiałów.")
                continue
            _start(store, sid, kind, day, transcripts, mats)


def _start(store, sid: str, kind: str, day: str, transcripts: list[str], mats: list[dict]) -> None:
    from . import claude_tools  # noqa: PLC0415 — claude_tools importuje jobs, unikamy pętli przy starcie

    names = "\n".join(f"- {store.root / m['path']}" for m in mats) or "- (brak)"
    extra = (f"To są zajęcia z dnia {day}, oznaczone przez studenta jako komplet. Skup się na nich. "
             f"Materiały z tych zajęć:\n{names}")
    try:
        job = claude_tools.lesson_job(sid, kind, transcripts, extra, meta={"auto": True, "day": day})
    except RuntimeError as e:
        _set(sid, kind, day, state="error", error=str(e))
        _notify_error(sid, kind, day, str(e))
        return
    _set(sid, kind, day, state="running", job=job.id, error=None, started=time.time())
    log.info("Auto-lekcja: %s/%s %s (zadanie %s)", sid, kind, day, job.id)


def _newest_lesson(store, sid: str, kind: str, since: float) -> str | None:
    folder = store.class_dir(sid, kind) / "lessons"
    try:
        files = [p for p in folder.glob("*.html") if p.stat().st_mtime >= since - 5]
    except OSError:
        return None
    if not files:
        return None
    newest = max(files, key=lambda p: p.stat().st_mtime)
    return f"{SUBJECTS_DIR}/{sid}/{kind}/lessons/{newest.name}"


def _title(store, sid: str, kind: str, day: str) -> str:
    subj = store.subject(sid) or {"name": sid}
    return f"{subj['name']} · {store.form_name(sid, kind)}, {_pl_day(day)}"


def _pl_day(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} {['sty', 'lut', 'mar', 'kwi', 'maj', 'cze', 'lip', 'sie', 'wrz', 'paź', 'lis', 'gru'][d.month - 1]}"


def _project_id() -> str | None:
    p = active_project()
    return p["id"] if p else None


def _notify_error(sid: str, kind: str, day: str, err: str) -> None:
    store = get_store()
    if store.settings.get("notifications", True):
        notify.send("Nie udało się zrobić lekcji", f"{_title(store, sid, kind, day)}: {err[:160]}",
                    notify.open_url(_project_id(), f"przedmiot/{sid}/{kind}"), "Otwórz")


def on_job_finished(job: jobs.Job) -> None:
    """Hook z jobs.on_finish: koniec auto-lekcji → stan + powiadomienie; koniec transkrypcji → może ruszyć lekcja."""
    store = get_store()
    if job.kind == "lesson" and job.meta.get("auto"):
        sid, kind, day = job.meta.get("subject"), job.meta.get("kind"), job.meta.get("day")
        if job.status == "done":
            lesson = _newest_lesson(store, sid, kind, job.started or job.created)
            _set(sid, kind, day, state="done", lesson=lesson, finished=time.time())
            if store.settings.get("notifications", True):
                view = f"czytaj/{lesson}" if lesson else f"przedmiot/{sid}/{kind}"
                notify.send("Lekcja gotowa ✓", _title(store, sid, kind, day),
                            notify.open_url(_project_id(), view), "Otwórz lekcję")
        else:
            err = "Anulowano" if job.status == "cancelled" else (job.stage or "Błąd").removeprefix("Błąd: ")
            _set(sid, kind, day, state="error", error=err)
            if job.status == "error":
                _notify_error(sid, kind, day, err)
    threading.Thread(target=_safe_check, name="automation", daemon=True).start()


def _safe_check():
    try:
        check()
    except Exception:  # noqa: BLE001
        log.exception("Auto-lekcje")


def on_startup() -> None:
    """Lekcje przerwane zamknięciem aplikacji → błąd z możliwością ponowienia; potem zaległe znaczniki."""
    def fn(d):
        for m in d.get("class_marks", []):
            if m["state"] == "running":
                m.update(state="error", error="Przerwane — StudyFlow został zamknięty w trakcie. Kliknij „Ponów”.")

    get_store().update(fn)
    jobs.on_finish(on_job_finished)
    _safe_check()

