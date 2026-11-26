"""Serwer panelu StudyFlow (FastAPI)."""
from __future__ import annotations

import logging
import shutil
import threading
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from . import __version__, backup, claude_tools, engine, holidays, importer, jobs, schedule, site, workspace
from .config import PACKAGE_DIR, active_project, backup_root, load_config, save_config
from .store import (EVENT_KINDS, INBOX_DIR, KINDS, LANGS, PALETTE, SUBJECTS_DIR, TERMINOLOGY, get_store,
                    new_id, reset_store, slugify)

log = logging.getLogger("studyflow")


def _startup():
    store = get_store()
    backup.on_startup(store)  # kopia zanim nowa wersja cokolwiek zmieni w plikach projektu
    _daily_backup.start()
    workspace.ensure_root(store)
    site.rebuild(store)
    jobs.start_workers()
    importer.watcher.start()
    site.lesson_watcher.start()
    threading.Thread(target=engine.refresh_status, daemon=True).start()


_daily_backup = backup.DailyBackup(get_store)
_rebuild_timer: threading.Timer | None = None
_rebuild_lock = threading.Lock()


def schedule_rebuild(delay: float = 1.0):
    """Odbudowa strony z małym opóźnieniem (żeby seria zmian nie robiła serii odbudów)."""
    global _rebuild_timer
    with _rebuild_lock:
        if _rebuild_timer:
            _rebuild_timer.cancel()
        _rebuild_timer = threading.Timer(delay, lambda: site.rebuild())
        _rebuild_timer.daemon = True
        _rebuild_timer.start()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _startup()
    jobs.on_change(lambda: schedule_rebuild(2.0))
    yield
    importer.watcher.stop()


app = FastAPI(title="StudyFlow", version=__version__, lifespan=lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    """Panel działa tylko lokalnie: odrzucamy zapytania wysłane z innych stron w przeglądarce."""
    origin = request.headers.get("origin")
    if origin and request.method != "GET":
        host = origin.split("://", 1)[-1].split(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return JSONResponse({"detail": "Zabronione"}, status_code=403)
    response = await call_next(request)
    # po aktualizacji aplikacji przeglądarka ma pobrać nowy panel i świeże strony nauki
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")


class DataStatic(StaticFiles):
    """Serwuje aktualny folder danych (może się zmienić w ustawieniach)."""

    def __init__(self):
        super().__init__(directory=None, check_dir=False, html=True)

    def get_directories(self, directory=None, packages=None):
        return [str(get_store().root)]

    async def get_response(self, path: str, scope: Scope):
        self.all_directories = self.get_directories()
        if path.startswith(".studyflow") or path.endswith("studyflow.json"):
            raise HTTPException(404)
        return await super().get_response(path, scope)


app.mount("/nauka", DataStatic(), name="nauka")


@app.get("/", response_class=HTMLResponse)
def panel():
    return FileResponse(PACKAGE_DIR / "templates" / "panel.html")


# ------------------------------------------------------------------ stan

@app.get("/api/state")
def state() -> dict[str, Any]:
    store = get_store()
    data = store.snapshot()
    today = date.today()
    return {
        "version": __version__,
        "data": data,
        "config": load_config().public(),
        "project": active_project(),
        "data_dir": str(store.root),
        "jobs": jobs.list_jobs(),
        "receive": importer.watcher.receive_status(),
        "today": today.isoformat(),
        "today_classes": schedule.classes_on(today, data),
        "holidays": _holidays_for(data, today) if data["settings"].get("polish_holidays", True) else [],
        "kinds": KINDS,
        "event_kinds": EVENT_KINDS,
        "langs": LANGS,
        "terminology": TERMINOLOGY,
        "palette": PALETTE,
        "drop_folder": str(store.root / "_wrzuc_nagrania"),
        "receive_folder": str(store.receive_folder()),
    }


def _holidays_for(data: dict, today: date) -> list[dict]:
    sem = data.get("semester", {})
    start = min(filter(None, [schedule.parse_date(sem.get("start")), today - timedelta(days=60)]))
    end = max(filter(None, [schedule.parse_date(sem.get("end")), today + timedelta(days=400)]))
    return holidays.holidays_between(start, end)


@app.get("/api/status/engine")
def engine_status(refresh: bool = False):
    if refresh:
        engine.refresh_status()
    return engine.status()


@app.get("/api/status/claude")
def claude_status():
    return claude_tools.status()


# ------------------------------------------------------------------ przedmioty, plan, terminy

def _upsert(collection: str, item: dict, id_key: str = "id") -> dict:
    store = get_store()

    def fn(d):
        lst = d[collection]
        for i, x in enumerate(lst):
            if x[id_key] == item[id_key]:
                lst[i] = {**x, **item}
                return lst[i]
        lst.append(item)
        return item

    out = store.update(fn)
    schedule_rebuild()
    return out


@app.post("/api/subjects")
def save_subject(item: dict = Body(...)):
    store = get_store()
    name = (item.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Podaj nazwę przedmiotu")
    if not item.get("id"):
        base = slugify(name)
        existing = {s["id"] for s in store.snapshot()["subjects"]}
        sid, i = base, 2
        while sid in existing:
            sid, i = f"{base}-{i}", i + 1
        item["id"] = sid
        item.setdefault("color", PALETTE[len(existing) % len(PALETTE)])
    clean = {k: item.get(k, "") for k in ("id", "name", "color", "class_language", "study_language",
                                          "terminology", "glossary")}
    clean["name"] = name
    # formy zajęć (wykład, ćwiczenia, laboratorium…) wybrane przy przedmiocie
    kinds = item.get("kinds")
    if not isinstance(kinds, list):
        kinds = (store.subject(clean["id"]) or {}).get("kinds", [])
    clean["kinds"] = [k for k in KINDS if k in kinds]
    out = _upsert("subjects", clean)
    store.subject_dir(out["id"]).mkdir(parents=True, exist_ok=True)
    for k in KINDS:
        if k in clean["kinds"] or store.class_dir(out["id"], k).exists():
            workspace.ensure_class(store, out["id"], k)
    return out


@app.delete("/api/subjects/{sid}")
def delete_subject(sid: str):
    store = get_store()

    def fn(d):
        d["subjects"] = [s for s in d["subjects"] if s["id"] != sid]
        d["schedule"] = [e for e in d["schedule"] if e["subject"] != sid]
        d["events"] = [e for e in d["events"] if e["subject"] != sid]

    store.update(fn)
    schedule_rebuild()
    # pliki przedmiotu zostają na dysku — nic nie kasujemy bez wiedzy użytkownika
    return {"ok": True, "files_kept": str(store.subject_dir(sid))}


@app.post("/api/schedule")
def save_schedule(item: dict = Body(...)):
    store = get_store()
    if item.get("kind") not in KINDS or not store.subject(item.get("subject", "")):
        raise HTTPException(400, "Wybierz przedmiot i typ zajęć")
    try:
        schedule.parse_hm(item["start"])
        schedule.parse_hm(item["end"])
    except (KeyError, ValueError):
        raise HTTPException(400, "Godziny w formacie GG:MM") from None
    clean = {
        "id": item.get("id") or new_id(),
        "subject": item["subject"], "kind": item["kind"], "weekday": int(item["weekday"]),
        "start": item["start"], "end": item["end"], "room": item.get("room", ""),
        "weeks": item.get("weeks", "all") if item.get("weeks") in ("all", "odd", "even") else "all",
    }
    out = _upsert("schedule", clean)
    workspace.ensure_class(store, clean["subject"], clean["kind"])
    return out


@app.delete("/api/schedule/{eid}")
def delete_schedule(eid: str):
    get_store().update(lambda d: d.__setitem__("schedule", [e for e in d["schedule"] if e["id"] != eid]))
    schedule_rebuild()
    return {"ok": True}


@app.post("/api/events")
def save_event(item: dict = Body(...)):
    if not schedule.parse_date(item.get("date")):
        raise HTTPException(400, "Podaj datę")
    clean = {
        "id": item.get("id") or new_id(), "subject": item.get("subject", ""),
        "kind": item.get("kind") if item.get("kind") in EVENT_KINDS else "inne",
        "date": item["date"], "time": item.get("time", ""), "title": item.get("title", ""),
        "notes": item.get("notes", ""),
    }
    return _upsert("events", clean)


@app.delete("/api/events/{eid}")
def delete_event(eid: str):
    get_store().update(lambda d: d.__setitem__("events", [e for e in d["events"] if e["id"] != eid]))
    schedule_rebuild()
    return {"ok": True}


@app.post("/api/semester")
def save_semester(item: dict = Body(...)):
    def fn(d):
        d["semester"] = {"name": item.get("name", ""), "start": item.get("start", ""), "end": item.get("end", "")}
        d["days_off"] = [x for x in item.get("days_off", d["days_off"]) if schedule.parse_date(x.get("date"))]

    get_store().update(fn)
    schedule_rebuild()
    return {"ok": True}


@app.post("/api/settings")
def save_settings(item: dict = Body(...)):
    store = get_store()

    def fn(d):
        st = d["settings"]
        for k in ("study_language", "terminology", "class_language", "auto_transcribe", "receive_folder",
                  "receive_minutes", "keep_originals", "match_tolerance_min", "polish_holidays",
                  "backup_recordings"):
            if k in item:
                st[k] = item[k]
        if isinstance(item.get("engine"), dict):
            st["engine"].update(item["engine"])

    store.update(fn)
    workspace.ensure_root(store)
    return store.settings


@app.post("/api/config")
def save_app_config(item: dict = Body(...)):
    cfg = load_config()
    if "hf_token" in item:
        cfg.hf_token = (item.get("hf_token") or "").strip()
    proj = active_project()
    if item.get("data_dir"):
        new = Path(item["data_dir"]).expanduser()
        if not new.is_absolute():
            raise HTTPException(400, "Podaj pełną ścieżkę folderu")
        new.mkdir(parents=True, exist_ok=True)
        if proj:
            proj["path"] = str(new)
        else:
            cfg.data_dir = str(new)
    if proj and (item.get("project_name") or "").strip():
        proj["name"] = item["project_name"].strip()
    if "backup_dir" in item:
        bd = (item.get("backup_dir") or "").strip()
        if bd and not Path(bd).expanduser().is_absolute():
            raise HTTPException(400, "Podaj pełną ścieżkę folderu na kopie")
        cfg.backup_dir = bd
    save_config(cfg)
    reset_store()
    store = get_store()
    workspace.ensure_root(store)
    site.rebuild(store)
    return cfg.public()


# ------------------------------------------------------------------ nagrania

@app.post("/api/upload")
async def upload(files: list[UploadFile] = File(...)):
    store = get_store()
    tmp_dir = store.root / ".studyflow" / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for f in files:
        name = Path(f.filename or "nagranie").name
        tmp = tmp_dir / f"{new_id()}-{name}"
        with tmp.open("wb") as fh:
            shutil.copyfileobj(f.file, fh, length=1 << 20)
        try:
            rec = importer.import_file(tmp, original_name=name, move=True)
            out.append(rec)
        finally:
            tmp.unlink(missing_ok=True)
    schedule_rebuild()
    return {"imported": out}


@app.post("/api/receive/start")
def receive_start(item: dict = Body(default={})):
    minutes = int(item.get("minutes") or get_store().settings.get("receive_minutes", 30))
    return importer.watcher.start_receiving(minutes)


@app.post("/api/receive/stop")
def receive_stop():
    return importer.watcher.stop_receiving()


@app.post("/api/recordings/{rid}/assign")
def assign(rid: str, item: dict = Body(...)):
    start = None
    if item.get("start"):
        try:
            start = datetime.fromisoformat(item["start"])
        except ValueError:
            raise HTTPException(400, "Zła data") from None
    rec = importer.assign(rid, item.get("subject", ""), item.get("kind", ""), start)
    if not rec:
        raise HTTPException(400, "Nie udało się przypisać — sprawdź przedmiot i typ")
    schedule_rebuild()
    return rec


@app.post("/api/recordings/{rid}/suggest")
def suggest(rid: str, item: dict = Body(...)):
    """Podpowiedź przypisania dla ręcznie poprawionej godziny."""
    try:
        start = datetime.fromisoformat(item["start"])
    except (KeyError, ValueError):
        raise HTTPException(400, "Zła data") from None
    rec = get_store().recording(rid) or {}
    entry = schedule.match_recording(start, rec.get("duration"), get_store().snapshot())
    return {"match": entry}


@app.post("/api/recordings/{rid}/unassign")
def unassign(rid: str):
    rec = importer.unassign(rid)
    schedule_rebuild()
    return rec


@app.post("/api/recordings/{rid}/transcribe")
def transcribe(rid: str):
    job = jobs.enqueue_transcription(rid)
    if not job:
        raise HTTPException(400, "Najpierw przypisz nagranie do zajęć")
    return job.to_dict()


@app.delete("/api/recordings/{rid}")
def delete_recording(rid: str):
    ok = importer.delete_recording(rid)
    schedule_rebuild()
    return {"ok": ok}


# ------------------------------------------------------------------ zadania

@app.get("/api/jobs/{jid}")
def job_detail(jid: str):
    job = jobs.get_job(jid)
    if not job:
        raise HTTPException(404)
    return job.to_dict(with_lines=True)


@app.post("/api/jobs/{jid}/cancel")
def job_cancel(jid: str):
    return {"ok": jobs.cancel(jid)}


@app.post("/api/engine/install")
def engine_install(item: dict = Body(default={})):
    variant = item.get("variant") or ("cuda" if engine.has_nvidia() else "cpu")
    if variant not in ("cuda", "cpu"):
        raise HTTPException(400)
    return jobs.install_engine(variant).to_dict()


@app.post("/api/engine/download")
def engine_download(item: dict = Body(...)):
    model = item.get("model", "large-v3")
    if model not in engine.MODELS:
        raise HTTPException(400, "Nieznany model")
    if not engine.engine_python().exists():
        raise HTTPException(400, "Najpierw zainstaluj silnik")
    diarize = bool(item.get("diarize"))
    if diarize and not load_config().hf_token:
        raise HTTPException(400, "Do podziału na mówców potrzebny jest token Hugging Face")
    return jobs.download_model(model, diarize).to_dict()


# ------------------------------------------------------------------ Claude

@app.post("/api/claude/terminal")
def claude_terminal(item: dict = Body(...)):
    if item.get("kind") not in KINDS or not get_store().subject(item.get("subject", "")):
        raise HTTPException(400)
    try:
        return claude_tools.open_terminal(item["subject"], item["kind"])
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from None


@app.post("/api/claude/remote")
def claude_remote():
    try:
        return claude_tools.open_remote_server()
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from None


@app.post("/api/claude/lesson")
def claude_lesson(item: dict = Body(...)):
    store = get_store()
    sid, kind = item.get("subject", ""), item.get("kind", "")
    if kind not in KINDS or not store.subject(sid):
        raise HTTPException(400)
    transcripts = item.get("transcripts") or []
    if not transcripts:
        # domyślnie: transkrypcje z tych zajęć, z których nie było jeszcze lekcji
        recs = [r for r in store.snapshot()["recordings"]
                if r.get("subject") == sid and r.get("kind") == kind and r.get("transcript")
                and not r.get("lessons_made")]
        transcripts = [r["transcript"] for r in sorted(recs, key=lambda r: r["start"])]
    if not transcripts:
        raise HTTPException(400, "Brak nowych transkrypcji — wybierz je ręcznie")
    try:
        job = claude_tools.lesson_job(sid, kind, transcripts, item.get("extra", ""))
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from None
    return job.to_dict()


@app.post("/api/site/rebuild")
def rebuild_site():
    site.rebuild()
    return {"ok": True}


@app.post("/api/open-folder")
def open_folder(item: dict = Body(default={})):
    import os
    import subprocess
    import sys

    store = get_store()
    target = store.root
    if item.get("subject"):
        target = store.subject_dir(item["subject"])
        if item.get("kind"):
            target = store.class_dir(item["subject"], item["kind"])
    if item.get("which") == "inbox":
        target = store.root / INBOX_DIR
    elif item.get("which") == "drop":
        target = store.root / "_wrzuc_nagrania"
    elif item.get("which") == "backups":
        target = backup.folder()
    target.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(target)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return {"ok": True, "path": str(target)}


@app.get("/api/class/{sid}/{kind}")
def class_info(sid: str, kind: str):
    """Lekcje, materiały i zajęcia wg dat dla widoku przedmiotu w aplikacji."""
    store = get_store()
    if not store.subject(sid) or kind not in KINDS:
        raise HTTPException(404, "Nie ma takich zajęć")
    data = store.snapshot()
    info = site.class_data(store, data, sid, kind)
    base = f"{SUBJECTS_DIR}/{sid}/{kind}"

    def page(p: dict, folder: str) -> dict:
        return {"title": p["title"], "file": p["file"], "date": p["source_date"], "path": f"{base}/{folder}/{p['file']}"}

    days = []
    for d, v in info["days"]:
        days.append({
            "date": d,
            "recordings": [{k: r.get(k) for k in ("id", "start", "duration", "status", "error", "speakers", "lessons_made",
                                                  "original_name", "start_source")}
                           | ({"transcript_path": f"{base}/{r['transcript_html']}"} if r.get("transcript_html") else {})
                           for r in v["recordings"]],
            "lessons": [page(p, "lessons") for p in v["lessons"]],
        })
    return {
        "lessons": [page(p, "lessons") for p in info["lessons"]],
        "refs": [page(p, "reference") for p in info["refs"]],
        "days": days,
        "has_mission": info["has_mission"],
        "page": f"{base}/index.html" if (store.class_dir(sid, kind) / "index.html").exists() else None,
    }


# ------------------------------------------------------------------ kopie zapasowe

@app.get("/api/backups")
def backups_list():
    return {"items": backup.list_backups(), "folder": str(backup.folder()), "root": str(backup_root())}


@app.post("/api/backups")
def backups_make():
    return backup.make_backup(get_store(), "reczna")


@app.post("/api/backups/restore")
def backups_restore(item: dict = Body(...)):
    if any(j["status"] in ("queued", "running") for j in jobs.list_jobs()):
        raise HTTPException(409, "Poczekaj, aż skończą się transkrypcje i lekcje w toku.")
    try:
        out = backup.restore(get_store(), item.get("name", ""))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    store = get_store()
    workspace.ensure_root(store)
    site.rebuild(store)
    return out


# ------------------------------------------------------------------ projekty i okno

@app.post("/api/launcher")
def open_launcher():
    """Otwiera okno wyboru projektów (osobny proces)."""
    from .__main__ import spawn  # noqa: PLC0415
    spawn([])
    return {"ok": True}


window_hooks: dict[str, Any] = {}


@app.post("/api/window/focus")
def window_focus():
    """Druga próba uruchomienia aplikacji pokazuje istniejące okno."""
    fn = window_hooks.get("focus")
    if fn:
        fn()
    return {"ok": bool(fn)}


@app.exception_handler(Exception)
async def on_error(_req, exc: Exception):
    log.exception("Błąd API")
    return JSONResponse({"detail": str(exc)}, status_code=500)
