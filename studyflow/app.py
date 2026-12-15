"""Serwer panelu StudyFlow (FastAPI)."""
from __future__ import annotations

import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import traceback
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from . import (__version__, ai, automation, backup, chat, claude_tools, gemini_tools, engine, holidays, importer, jobs, lan, materials, notes, publish, schedule,
               site, study_time, tailnet, terminal, updates, winapp, workspace)
from .config import PACKAGE_DIR, active_project, backup_root, load_config, save_config
from .store import (DEFAULT_FORM, EVENT_KINDS, INBOX_DIR, LANGS, PALETTE, REPEATING, REPEATS, SUBJECTS_DIR,
                    TERMINOLOGY, default_forms, get_store, new_id, next_semester_code, normalize_semester_code,
                    reset_store, slugify, suggest_semester)

log = logging.getLogger("studyflow")


def _startup():
    store = get_store()
    backup.on_startup(store)  # kopia zanim nowa wersja cokolwiek zmieni w plikach projektu
    _daily_backup.start()
    workspace.ensure_root(store)
    site.rebuild(store)
    jobs.start_workers()
    automation.on_startup()
    importer.watcher.start()
    site.lesson_watcher.start()
    threading.Thread(target=engine.refresh_status, daemon=True).start()
    threading.Thread(target=_autostart, args=(store,), name="autostart", daemon=True).start()
    updates.background()


def _autostart(store):
    """Rzeczy, które użytkownik sam włączył w Ustawieniach → „Telefon i Tailnet”. Domyślnie nic.
    Żadna z nich nie wysyła poleceń do Claude — tokeny zużywa dopiero Twoja wiadomość albo „Zrób lekcje”."""
    st = store.settings
    proj = active_project()
    if st.get("tailnet_panel") and proj:
        tailnet.panel.start(store.root, proj["id"])
    if st.get("tailnet_site") and proj:
        tailnet.site.start(store.root, proj["id"])
    if st.get("autostart_chat"):
        try:
            claude_tools.autostart(st["autostart_chat"])
        except RuntimeError as e:
            log.warning("Autostart rozmowy z Claude: %s", e)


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


startup_error = ""  # czytane przez okno aplikacji, gdy serwer nie wstanie


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global startup_error
    try:
        _startup()
    except Exception as e:
        startup_error = "".join(traceback.format_exception_only(e)).strip()
        raise
    jobs.on_change(lambda: schedule_rebuild(2.0))
    yield
    importer.watcher.stop()
    terminal.stop_all()
    chat.stop_all()
    for share in tailnet.SHARES.values():
        share.stop()
    lan.site.stop()


app = FastAPI(title="StudyFlow", version=__version__, lifespan=lifespan)


# ------------------------------------------------------------------ dwa originy: panel i strony nauki
# Panel i jego API: http://127.0.0.1:<port>. Strony nauki (/nauka — lekcje pisane przez Claude, materiały HTML
# z internetu): http://localhost:<port> — INNY origin. Skrypt w lekcji nie może więc wołać API panelu (Origin się
# nie zgadza) ani sięgać do okna panelu, choć panel pokazuje lekcję w ramce. Jedyny wyjątek: /api/study-time
# (czas nauki z czas.js). Zły nagłówek Host (np. DNS rebinding) → 403.
PANEL_HOST = "127.0.0.1"
CONTENT_HOST = "localhost"
CONTENT_API = "/api/study-time"


def _hostname(host: str) -> str:
    return host.rsplit(":", 1)[0].lower() if host and not host.startswith("[") else (host or "").lower()


def access_check(method: str, path: str, query: str, headers) -> tuple[int, str] | None:
    """None — wpuszczamy; (403, powód) — odmowa; (307, adres) — przekierowanie na właściwy origin."""
    host = (headers.get("host") or "").strip().lower()
    name = _hostname(host)
    origin = (headers.get("origin") or "").strip().lower()
    fetch_site = (headers.get("sec-fetch-site") or "").lower()
    if path == "/nauka" or path.startswith("/nauka/"):
        if name == CONTENT_HOST:
            return None
        if name == PANEL_HOST and method in ("GET", "HEAD"):  # stare linki i zakładki → origin stron nauki
            return 307, f"http://{CONTENT_HOST}:{host.rsplit(':', 1)[-1]}{path}" + (f"?{query}" if query else "")
        return 403, "Nieprawidłowy adres"
    if name == CONTENT_HOST:
        # ze stron nauki wolno tylko zgłosić czas nauki (sendBeacon z czas.js, ten sam origin)
        if path == CONTENT_API and method == "POST" and origin in ("", f"http://{host}"):
            return None
        if path == "/" and method == "GET":
            return 307, f"http://{PANEL_HOST}:{host.rsplit(':', 1)[-1]}/"
        return 403, "Zabronione"
    if name != PANEL_HOST:
        return 403, "Nieprawidłowy adres"
    # panel: zapytania tylko z samego panelu (albo bez Origin — okno, curl, mostek MCP)
    if origin and origin != f"http://{host}":
        return 403, "Zabronione"
    if fetch_site in ("cross-site", "same-site"):
        return 403, "Zabronione"
    return None


@app.middleware("http")
async def local_only(request: Request, call_next):
    """Panel działa tylko lokalnie: odrzucamy zapytania z innych stron (także ze stron nauki — patrz wyżej)."""
    verdict = access_check(request.method, request.url.path, request.url.query, request.headers)
    if verdict:
        code, info = verdict
        if code == 307:
            return Response(status_code=307, headers={"Location": info, "Cache-Control": "no-store"})
        return JSONResponse({"detail": info}, status_code=code)
    response = await call_next(request)
    # po aktualizacji aplikacji przeglądarka ma pobrać nowy panel i świeże strony nauki
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")

# Dopisywany do każdej strony HTML z /nauka. W ramce panelu (inny origin) podaje panelowi tytuł i ścieżkę strony
# oraz sygnał aktywności (do licznika czasu nauki) — przez postMessage tylko do originu panelu. Nic poza tym.
FRAME_SCRIPT = """<script>(function(){if(window.parent===window)return;
var P=location.protocol+'//127.0.0.1:'+location.port,t=0;
function post(m){m.sf=1;try{parent.postMessage(m,P)}catch(e){}}
function page(){post({type:'page',path:location.pathname,title:document.title||''})}
if(document.readyState!=='loading')page();else document.addEventListener('DOMContentLoaded',page);
addEventListener('load',page);addEventListener('hashchange',page);
['mousemove','mousedown','keydown','scroll','wheel','touchstart'].forEach(function(e){addEventListener(e,function(){
var n=Date.now();if(n-t>2000){t=n;post({type:'act'})}},{passive:true,capture:true})});})();</script>"""
_HTML_EXT = (".html", ".htm")


def inject_frame_script(html: bytes) -> bytes:
    low = html.lower()
    i = low.rfind(b"</body>")
    script = FRAME_SCRIPT.encode("utf-8")
    return html[:i] + script + html[i:] if i >= 0 else html + script


class DataStatic(StaticFiles):
    """Serwuje aktualny folder danych (może się zmienić w ustawieniach) — tylko na originie stron nauki."""

    def __init__(self):
        super().__init__(directory=None, check_dir=False, html=True)

    def get_directories(self, directory=None, packages=None):
        return [str(get_store().root)]

    async def get_response(self, path: str, scope: Scope):
        self.all_directories = self.get_directories()
        if path.startswith(".studyflow") or path.endswith("studyflow.json") or ".agents" in path.replace("\\", "/").split("/"):
            raise HTTPException(404)  # .agents/ — zasady dla Gemini (gemini_tools.RULES_FILE), nie treść do nauki
        response = await super().get_response(path, scope)
        file = getattr(response, "path", None)
        if isinstance(response, FileResponse) and file and str(file).lower().endswith(_HTML_EXT):
            body = inject_frame_script(Path(file).read_bytes())
            response = Response(body, media_type="text/html; charset=utf-8", status_code=response.status_code)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


app.mount("/nauka", DataStatic(), name="nauka")


@app.get("/", response_class=HTMLResponse)
def panel():
    # ?v=<wersja> przy skryptach i stylach: po aktualizacji okno nie miesza starego panel.js (z pamięci podręcznej)
    # z nowymi plikami
    html = (PACKAGE_DIR / "templates" / "panel.html").read_text(encoding="utf-8")
    html = re.sub(r'(/static/[\w.-]+\.(?:js|css))"', lambda m: f'{m.group(1)}?v={__version__}"', html)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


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
        "next_classes": _next_classes(data, today),
        "holidays": _holidays_for(data, today) if data["settings"].get("polish_holidays", True) else [],
        "event_kinds": EVENT_KINDS,
        "langs": LANGS,
        "terminology": TERMINOLOGY,
        "palette": PALETTE,
        "drop_folder": str(store.root / "_wrzuc_nagrania"),
        "receive_folder": str(store.receive_folder()),
        "tailnet": tailnet.site.state(),
        "tailnet_panel": tailnet.panel.state(),
        "lan": lan.site.state(),
        "winstart": _winstart_state(),
        "site_repo": publish.saved_remote(store),
        "session_name": claude_tools.session_name(),
        "update": updates.status(),
    }


def _next_classes(data: dict, today: date) -> dict | None:
    """Najbliższy kolejny dzień z zajęciami (Dziś → „gdy dziś już nic nie zostało”); szukamy do 2 tygodni naprzód."""
    for i in range(1, 15):
        d = today + timedelta(days=i)
        classes = schedule.classes_on(d, data)
        if classes:
            return {"date": d.isoformat(), "classes": classes}
    return None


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


@app.get("/api/status/ai")
def ai_status(refresh: bool = False):
    """Ustawienia → AI: dostawca projektu, stan obu programów i modele Gemini (tylko gdy agy jest)."""
    p = ai.provider()
    gem = gemini_tools.status(refresh)
    return {"provider": p, "name": ai.name(p), "claude": claude_tools.status(refresh), "gemini": gem,
            "models": gemini_tools.models(refresh) if gem.get("installed") else [],
            "rules": gemini_tools.rules_text() if p == "gemini" else ""}


@app.post("/api/ai/convert")
def ai_convert(item: dict = Body(...)):
    """Projekt na Claude albo na Gemini — porządkuje pliki zależne od dostawcy (ai.convert)."""
    try:
        out = ai.convert(str(item.get("to") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    schedule_rebuild()
    return out


@app.get("/api/status/claude")
def claude_status(refresh: bool = False):
    # dane, które StudyFlow dołącza do lekcji i rozmowy — pokazywane w Ustawienia → Claude
    return {**claude_tools.status(refresh), "info": {"site": claude_tools.STUDYFLOW_INFO,
                                                      "lang": claude_tools.lang_info()}}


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


def _find_subject_by_name(store, name: str) -> dict | None:
    """Przedmiot o tej nazwie — najpierw wśród aktywnych, potem w archiwum."""
    key = name.strip().casefold()
    same = [x for x in store.snapshot()["subjects"] if x["name"].strip().casefold() == key]
    return next((x for x in same if not x.get("archived")), same[0] if same else None)


def _clean_forms(store, sid: str, forms_in: list) -> list[dict]:
    """Formy przedmiotu z formularza: „Ogólne” zawsze pierwsze, nowe dostają id z nazwy."""
    old = {f["id"]: f for f in store.forms(sid)}
    out = [{"id": DEFAULT_FORM, "name": (old.get(DEFAULT_FORM) or default_forms()[0])["name"]}]
    used = {DEFAULT_FORM}
    for f in forms_in:
        if not isinstance(f, dict):
            continue
        name = (f.get("name") or "").strip()
        fid = f.get("id") or ""
        if fid == DEFAULT_FORM:
            if name:
                out[0]["name"] = name
            continue
        if not name:
            continue
        if fid not in old:
            # nowa forma: id z nazwy, unikalne (także wobec form, które właśnie są usuwane — mają swoje foldery)
            base, i = slugify(name), 2
            fid = base
            while fid in used or fid in old:
                fid, i = f"{base}-{i}", i + 1
        if fid in used:
            continue
        used.add(fid)
        out.append({"id": fid, "name": name})
    return out


def _set_forms(store, sid: str, forms: list[dict]) -> dict:
    """Zapisuje formy; usunięta forma nie może mieć nagrań, jej wpisy w planie przechodzą do „Ogólne”."""
    keep = {f["id"] for f in forms}
    data = store.snapshot()
    removed = {f["id"] for f in store.forms(sid)} - keep
    busy = [k for k in removed if any(r.get("subject") == sid and r.get("kind") == k for r in data["recordings"])]
    if busy:
        raise HTTPException(400, f"Forma „{store.form_name(sid, busy[0])}” ma nagrania — nie można jej usunąć "
                                 "(możesz zmienić jej nazwę)")

    def fn(d):
        for x in d["subjects"]:
            if x["id"] == sid:
                x["forms"] = forms
        for e in d["schedule"]:
            if e.get("subject") == sid and e.get("kind") not in keep:
                e["kind"] = DEFAULT_FORM
        return next(x for x in d["subjects"] if x["id"] == sid)

    out = store.update(fn)
    for f in forms:
        if f["id"] != DEFAULT_FORM or store.class_dir(sid, f["id"]).exists():
            workspace.ensure_class(store, sid, f["id"])
    schedule_rebuild()
    return out


@app.post("/api/subjects")
def save_subject(item: dict = Body(...)):
    store = get_store()
    name = (item.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Podaj nazwę przedmiotu")
    is_new = not item.get("id")
    if is_new:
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
    if is_new:
        clean["forms"] = default_forms()
        clean["archived"] = ""
    out = _upsert("subjects", clean)
    store.subject_dir(out["id"]).mkdir(parents=True, exist_ok=True)
    if isinstance(item.get("forms"), list):
        out = _set_forms(store, out["id"], _clean_forms(store, out["id"], item["forms"]))
    for f in store.forms(out["id"]):
        if store.class_dir(out["id"], f["id"]).exists():
            workspace.ensure_class(store, out["id"], f["id"])
    return out


@app.post("/api/subjects/{sid}/forms")
def subject_forms(sid: str, item: dict = Body(...)):
    """Jedna zmiana formy: add (name) | rename (id, name) | delete (id)."""
    store = get_store()
    if not store.subject(sid):
        raise HTTPException(404, "Nie ma takiego przedmiotu")
    forms = [dict(f) for f in store.forms(sid)]
    action, fid, name = item.get("action"), item.get("id", ""), (item.get("name") or "").strip()
    if action == "add":
        if not name:
            raise HTTPException(400, "Podaj nazwę formy")
        same = next((f for f in forms if f["name"].casefold() == name.casefold()), None)
        if same:
            return {"subject": store.subject(sid), "form": same}
        forms.append({"name": name})
    elif action == "rename":
        if not name:
            raise HTTPException(400, "Podaj nazwę formy")
        for f in forms:
            if f["id"] == fid:
                f["name"] = name
    elif action == "delete":
        if fid == DEFAULT_FORM:
            raise HTTPException(400, "Formy „Ogólne” nie można usunąć")
        forms = [f for f in forms if f["id"] != fid]
    else:
        raise HTTPException(400)
    subj = _set_forms(store, sid, _clean_forms(store, sid, forms))
    form = next((f for f in subj["forms"] if f["name"].casefold() == name.casefold()), None) if name else None
    return {"subject": subj, "form": form}


@app.delete("/api/subjects/{sid}")
def delete_subject(sid: str):
    store = get_store()

    def fn(d):
        d["subjects"] = [s for s in d["subjects"] if s["id"] != sid]
        d["schedule"] = [e for e in d["schedule"] if e.get("subject") != sid]
        d["events"] = [e for e in d["events"] if e.get("subject") != sid]

    store.update(fn)
    schedule_rebuild()
    # pliki przedmiotu zostają na dysku — nic nie kasujemy bez wiedzy użytkownika
    return {"ok": True, "files_kept": str(store.subject_dir(sid))}


def _check_times(start: str | None, end: str | None) -> None:
    try:
        for t in (start, end):
            if t:
                schedule.parse_hm(t)
    except (ValueError, IndexError):
        raise HTTPException(400, "Godziny w formacie GG:MM") from None


@app.post("/api/schedule")
def save_schedule(item: dict = Body(...)):
    """Zajęcia w planie (z powtarzaniem) albo zwykły wpis w kalendarzu (bez przedmiotu)."""
    store = get_store()
    sid = item.get("subject") or None
    title = (item.get("title") or "").strip()
    if not sid and title:
        match = _find_subject_by_name(store, title)
        if match:
            sid, title = match["id"], ""
    if sid:
        subj = store.subject(sid)
        if not subj:
            raise HTTPException(400, "Nie ma takiego przedmiotu")
        if subj.get("archived") and not item.get("id"):
            _set_archived(store, sid, False)  # nowe zajęcia przedmiotu z archiwum → znów aktywny
        kind = item.get("kind") or DEFAULT_FORM
        if not store.has_form(sid, kind):
            raise HTTPException(400, "Ten przedmiot nie ma takiej formy zajęć")
    else:
        if not title:
            raise HTTPException(400, "Wpisz przedmiot albo nazwę")
        kind = DEFAULT_FORM
    if not item.get("start") or not item.get("end"):
        raise HTTPException(400, "Podaj godziny od–do")
    _check_times(item["start"], item["end"])
    repeat = item.get("repeat") if item.get("repeat") in REPEATS else "weekly"
    day = schedule.parse_date(item.get("date"))
    if repeat in ("once", "every_n", "monthly") and not day:
        raise HTTPException(400, "Podaj datę")
    dates = sorted({d for d in (item.get("dates") or []) if schedule.parse_date(d)})
    if repeat == "dates" and not dates:
        raise HTTPException(400, "Wybierz przynajmniej jeden dzień")
    try:
        every = min(52, max(1, int(item.get("every") or 2)))
        weekday = day.weekday() if day else int(item.get("weekday", 0))
    except (TypeError, ValueError):
        raise HTTPException(400, "Niepoprawne dane") from None
    until = item.get("until") if schedule.parse_date(item.get("until")) else ""
    clean = {
        "id": item.get("id") or new_id(),
        "subject": sid, "title": title, "kind": kind, "weekday": weekday,
        "date": day.isoformat() if day else "", "start": item["start"], "end": item["end"],
        "room": (item.get("room") or "").strip(), "notes": (item.get("notes") or "").strip(),
        "repeat": repeat, "every": every, "dates": dates, "until": until,
    }
    if not item.get("id"):
        clean["skip"] = []
        clean["semester"] = store.snapshot()["semester"].get("code", "")
    out = _upsert("schedule", clean)
    if sid:
        workspace.ensure_class(store, sid, kind)
    return out


@app.post("/api/schedule/{eid}/skip")
def skip_schedule_day(eid: str, item: dict = Body(...)):
    """Odwołuje pojedyncze zajęcia z serii (np. „w ten czwartek nie ma”)."""
    day = schedule.parse_date(item.get("date"))
    if not day:
        raise HTTPException(400, "Podaj datę")

    def fn(d):
        for e in d["schedule"]:
            if e["id"] == eid:
                e["skip"] = sorted(set(e.get("skip") or []) | {day.isoformat()})
                return e
        return None

    out = get_store().update(fn)
    if not out:
        raise HTTPException(404)
    schedule_rebuild()
    return out


@app.delete("/api/schedule/{eid}")
def delete_schedule(eid: str):
    get_store().update(lambda d: d.__setitem__("schedule", [e for e in d["schedule"] if e["id"] != eid]))
    schedule_rebuild()
    return {"ok": True}


@app.post("/api/events")
def save_event(item: dict = Body(...)):
    store = get_store()
    if not schedule.parse_date(item.get("date")):
        raise HTTPException(400, "Podaj datę")
    sid = item.get("subject") or ""
    title = (item.get("title") or "").strip()
    if not sid and title:
        match = _find_subject_by_name(store, title)
        if match:
            sid, title = match["id"], ""
    if sid and not store.subject(sid):
        raise HTTPException(400, "Nie ma takiego przedmiotu")
    if not sid and not title:
        raise HTTPException(400, "Wpisz przedmiot albo nazwę")
    _check_times(item.get("time"), item.get("end"))
    clean = {
        "id": item.get("id") or new_id(), "subject": sid,
        "kind": item.get("kind") if item.get("kind") in EVENT_KINDS else "inne",
        "date": item["date"], "time": item.get("time", ""), "end": item.get("end", ""),
        "room": (item.get("room") or "").strip(), "title": title, "notes": item.get("notes", ""),
    }
    return _upsert("events", clean)


@app.delete("/api/events/{eid}")
def delete_event(eid: str):
    get_store().update(lambda d: d.__setitem__("events", [e for e in d["events"] if e["id"] != eid]))
    schedule_rebuild()
    return {"ok": True}


@app.get("/api/week")
def week(start: str):
    """Tydzień (7 dni od podanej daty): zajęcia, terminy, święta i dni wolne."""
    first = schedule.parse_date(start)
    if not first:
        raise HTTPException(400, "Podaj datę początku tygodnia")
    last = first + timedelta(days=6)
    data = get_store().snapshot()
    hol = holidays.holidays_between(first, last) if data["settings"].get("polish_holidays", True) else []
    return {
        "start": first.isoformat(),
        "items": schedule.occurrences(first, last, data),
        "holidays": hol,
        "days_off": [x for x in data["days_off"] if first.isoformat() <= x.get("date", "") <= last.isoformat()],
    }


def _clean_semester(item: dict, current: dict | None = None) -> dict:
    current = current or {}
    code = normalize_semester_code(item.get("code", current.get("code", "")))
    if item.get("code") and not code:
        raise HTTPException(400, "Semestr to Z albo L i numer, np. Z1")
    sem = {"code": code}
    for k in ("start", "end"):
        v = item.get(k, current.get(k, ""))
        if v and not schedule.parse_date(v):
            raise HTTPException(400, "Niepoprawna data")
        sem[k] = v or ""
    if sem["start"] and sem["end"] and sem["end"] < sem["start"]:
        raise HTTPException(400, "Koniec semestru jest przed początkiem")
    sem["name"] = (item.get("name", current.get("name", "")) or "").strip()
    return sem


@app.post("/api/semester")
def save_semester(item: dict = Body(...)):
    store = get_store()
    sem = _clean_semester(item, store.snapshot()["semester"])
    if sem["code"] and any(s.get("code") == sem["code"] for s in store.snapshot()["semesters"]):
        raise HTTPException(400, f"Semestr {sem['code']} jest już zakończony — wybierz inny")

    def fn(d):
        d["semester"] = sem
        d["days_off"] = [x for x in item.get("days_off", d["days_off"]) if schedule.parse_date(x.get("date"))]

    store.update(fn)
    schedule_rebuild()
    return {"ok": True}


@app.get("/api/semester/next")
def semester_next():
    """Propozycja następnego semestru (do okna „Zakończ semestr”)."""
    cur = get_store().snapshot()["semester"]
    return suggest_semester(next_semester_code(cur.get("code", "")), after=cur.get("end") or "")


def _carry_entry(e: dict, sem: dict) -> dict:
    """Kopia powtarzającego się wpisu planu do nowego semestru (stary zostaje w historii)."""
    new = {**e, "id": new_id(), "semester": sem["code"], "until": "", "skip": []}
    if e.get("repeat") == "weekly" or not sem.get("start"):
        new["date"] = ""
    else:  # every_n / monthly / odd / even liczą się od początku nowego semestru
        start = schedule.parse_date(sem["start"])
        new["date"] = (start + timedelta(days=(int(e.get("weekday", 0)) - start.weekday()) % 7)).isoformat()
    return new


@app.post("/api/semester/end")
def semester_end(item: dict = Body(...)):
    """Koniec semestru: stary trafia do historii (z planem), przedmioty zostają w planie / bez planu / w archiwum.

    subjects: {sid: "plan" | "keep" | "archive"} (brak = archive), carry_entries: [id wpisów bez przedmiotu]."""
    store = get_store()
    data = store.snapshot()
    old = data["semester"]
    old_code = old.get("code") or ""
    if not old_code:
        raise HTTPException(400, "Najpierw wybierz, który to semestr (np. Z1) — Plan → Semestr")
    nxt = _clean_semester(item.get("next") or {}, {})
    if not nxt["code"]:
        raise HTTPException(400, "Wybierz następny semestr (np. L1)")
    if nxt["code"] == old_code or any(s.get("code") == nxt["code"] for s in data["semesters"]):
        raise HTTPException(400, f"Semestr {nxt['code']} już był — wybierz inny")
    choice = item.get("subjects") or {}
    carry = set(item.get("carry_entries") or [])
    bk = backup.make_backup(store, "przed-koncem-semestru")

    def fn(d):
        for e in d["schedule"]:
            if not e.get("semester"):
                e["semester"] = old_code
        d["semesters"].append({**d["semester"], "code": old_code, "ended": date.today().isoformat()})
        d["semester"] = nxt
        archived = []
        for s in d["subjects"]:
            if s.get("archived"):
                continue
            if choice.get(s["id"], "archive") == "archive":
                s["archived"] = old_code
                archived.append(s["id"])
        copies = [_carry_entry(e, nxt) for e in d["schedule"] if e.get("semester") == old_code
                  and e.get("repeat") in REPEATING
                  and ((e.get("subject") and choice.get(e["subject"]) == "plan" and e["subject"] not in archived)
                       or (not e.get("subject") and e["id"] in carry))]
        d["schedule"].extend(copies)
        return {"archived": len(archived), "carried": len(copies)}

    out = store.update(fn)
    schedule_rebuild()
    return {"ok": True, **out, "semester": nxt, "backup": (bk or {}).get("name", "")}


def _set_archived(store, sid: str, archived: bool) -> dict:
    code = store.snapshot()["semester"].get("code") or "archiwum"

    def fn(d):
        for s in d["subjects"]:
            if s["id"] == sid:
                s["archived"] = (s.get("archived") or code) if archived else ""
                return dict(s)
        return None

    out = store.update(fn)
    if out is None:
        raise HTTPException(404, "Nie ma takiego przedmiotu")
    schedule_rebuild()
    return out


@app.post("/api/subjects/{sid}/archive")
def archive_subject(sid: str, item: dict = Body(...)):
    """Przedmiot do archiwum albo z powrotem (lekcje, materiały i nagrania zostają)."""
    return _set_archived(get_store(), sid, bool(item.get("archived", True)))


CHAT_VIEWS = ("chat", "split", "console")  # Ustawienia → Claude → „Wygląd rozmowy” (chat.js)


@app.post("/api/settings")
def save_settings(item: dict = Body(...)):
    store = get_store()

    def fn(d):
        st = d["settings"]
        for k in ("study_language", "terminology", "class_language", "auto_transcribe", "receive_folder",
                  "receive_minutes", "keep_originals", "match_tolerance_min", "polish_holidays",
                  "backup_recordings", "tailnet_site", "tailnet_panel", "site_repo", "auto_lessons", "notifications",
                  "keep_in_tray", "claude_site_info", "claude_lang_info", "chat_cmd"):
            if k in item:
                st[k] = item[k]
        for k in ("lesson_command", "lesson_base_prompt", "chat_base_prompt"):
            if isinstance(item.get(k), str):
                st[k] = item[k].strip()[:20000]
        if isinstance(item.get("gemini_model"), str) and re.fullmatch(r"[a-z0-9.\-]{0,80}", item["gemini_model"]):
            st["gemini_model"] = item["gemini_model"]
        if item.get("chat_view") in CHAT_VIEWS:
            st["chat_view"] = item["chat_view"]
        if item.get("autostart_chat") in claude_tools.AUTOSTART_MODES:
            st["autostart_chat"] = item["autostart_chat"]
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

@app.get("/api/jobs/history")
def job_history(limit: int = 200):
    """Zakończone zadania tego projektu (także sprzed restartu) — co, kiedy i ile trwało."""
    return {"jobs": jobs.read_history(get_store().root, max(1, min(limit, 2000)))}


@app.get("/api/jobs/{jid}")
def job_detail(jid: str):
    job = jobs.get_job(jid)
    if job:
        return job.to_dict(with_lines=True)
    for rec in jobs.read_history(get_store().root, 2000):  # zadanie sprzed restartu: bez logu, z czasami
        if rec.get("id") == jid:
            return {**rec, "stage": rec.get("error") or "", "lines": [], "progress": 1.0}
    raise HTTPException(404)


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
    if not get_store().has_form(item.get("subject", ""), item.get("kind", "")):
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


@app.post("/api/claude/chat")
def claude_chat():
    """Rozmowa z Claude w całym folderze nauki, z włączonym Remote Control."""
    try:
        return claude_tools.open_root_chat()
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from None


# ------------------------------------------------------------------ strony w Tailscale: strona nauki i panel sterowania
TAILNET_SETTING = {"site": "tailnet_site", "panel": "tailnet_panel"}


def _share(item: dict | None):
    which = (item or {}).get("which") or "site"
    if which not in tailnet.SHARES:
        raise HTTPException(400, "Nieznana strona")
    return tailnet.SHARES[which]


def _project_id() -> str:
    proj = active_project()
    if not proj:
        raise HTTPException(400, "Najpierw otwórz projekt")
    return proj["id"]


@app.post("/api/tailnet/start")
def tailnet_start(item: dict = Body(default={})):
    share = _share(item)
    share.start_async(get_store().root, _project_id())
    return share.state()


@app.post("/api/tailnet/restart")
def tailnet_restart(item: dict = Body(default={})):
    share = _share(item)
    share.restart_async(get_store().root, _project_id())
    return share.state()


@app.post("/api/tailnet/stop")
def tailnet_stop(item: dict = Body(default={})):
    return _share(item).stop()


@app.post("/api/tailnet/toggle")
def tailnet_toggle(item: dict = Body(...)):
    """Przełącznik na pasku bocznym: zapisuje wybór (włącza się sam przy każdym starcie) i od razu włącza/wyłącza."""
    share, on = _share(item), bool(item.get("on"))
    store = get_store()
    pid = _project_id()
    store.update(lambda d: d["settings"].__setitem__(TAILNET_SETTING[share.key], on))
    if on:
        share.start_async(store.root, pid)
    else:
        share.stop()
    return share.state()


# ------------------------------------------------------------------ strona nauki w sieci lokalnej (lan.py)
@app.post("/api/lan/toggle")
def lan_toggle(item: dict = Body(...)):
    """Nie zapisujemy wyboru: strona w sieci lokalnej działa tylko do zamknięcia okna i nie włącza się sama.
    W sieci publicznej włącza się tylko z {"allow_public": true} — po potwierdzeniu w panelu („Czy na pewno?”)."""
    if item.get("on"):
        lan.site.start_async(get_store().root, _project_id(), allow_public=bool(item.get("allow_public")))
    else:
        lan.site.stop()
    return lan.site.state()


@app.post("/api/lan/renew")
def lan_renew():
    """Nowy klucz (i link): stare kody QR, zakładki i ciasteczka na telefonach przestają działać.
    Zgoda na sieć publiczną zostaje, jeśli strona już w niej działa."""
    allow = lan.site.state().get("network") == "Public" and lan.site.state().get("active")
    lan.site.start_async(get_store().root, _project_id(), new_token=True, allow_public=bool(allow))
    return lan.site.state()


@app.get("/api/qr")
def qr_code(which: str = "site"):
    """Kod QR (SVG) z aktualnym adresem jednej z trzech stron — tylko tych, nie dowolnego tekstu."""
    import segno  # noqa: PLC0415
    states = {"site": tailnet.site.state, "panel": tailnet.panel.state, "local": lan.site.state}
    if which not in states:
        raise HTTPException(400, "Nieznana strona")
    url = states[which]().get("url")
    if not url:
        raise HTTPException(404, "Strona jest wyłączona")
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=6, border=2, dark="#000", light="#fff", xmldecl=False,
                                    svgclass=None, lineclass=None)
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ aktualizacje i licencje (Ustawienia → O programie)

@app.get("/api/update")
def update_status():
    return updates.status()


@app.post("/api/update")
def update_action(item: dict = Body(default={})):
    """{"action": "check"} — zapytaj GitHuba teraz; {"action": "install"} — pobierz i uruchom instalator;
    {"auto": true/false} — codzienne sprawdzanie."""
    if "auto" in item:
        updates.set_auto(bool(item["auto"]))
    action = item.get("action")
    if action == "check":
        return updates.check(force=True)
    if action == "install":
        try:
            return updates.install()
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
    return updates.status()


LICENSE_FILES = {"license": ("LICENSE", "LICENSE.txt"), "notices": ("THIRD_PARTY_NOTICES.md",)}


@app.get("/api/licenses/{which}")
def license_text(which: str):
    """Licencja StudyFlow i informacje o cudzych częściach — z folderu aplikacji (działa bez internetu)."""
    for name in LICENSE_FILES.get(which, ()):
        f = winapp.APP_DIR / name
        if f.is_file():
            return {"name": name, "text": f.read_text(encoding="utf-8", errors="replace")}
    raise HTTPException(404, "Brak pliku")


# ------------------------------------------------------------------ uruchamianie po zalogowaniu do Windows
def _winstart_state() -> dict:
    if not winapp.IS_WINDOWS:
        return {"available": False, "on": False, "project": None}
    try:
        pid = winapp.autostart_project()
    except OSError:
        pid = None
    proj = active_project()
    return {"available": True, "on": bool(proj) and pid == proj["id"], "project": pid}


@app.post("/api/winstart")
def set_winstart(item: dict = Body(...)):
    if not winapp.IS_WINDOWS:
        raise HTTPException(400, "Dostępne tylko w Windows")
    pid = _project_id()
    try:
        winapp.set_autostart(pid if item.get("on") else None)
    except OSError as e:
        raise HTTPException(500, f"Nie udało się zapisać skrótu w Autostarcie: {e}") from None
    return _winstart_state()


@app.post("/api/class/{sid}/{kind}/complete")
def class_complete(sid: str, kind: str, item: dict = Body(...)):
    """„Komplet”: wszystko z tych zajęć jest w StudyFlow → lekcja robi się sama (gdy włączone auto-lekcje)."""
    try:
        if item.get("undo"):
            return {"ok": automation.unmark(sid, kind, item.get("date", ""))}
        return {"ok": True, "mark": automation.mark_complete(sid, kind, item.get("date", ""))}
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


# ------------------------------------------------------------------ rozmowa z Claude w aplikacji (chat.py)

def _chat(cid: str, request: Request | None = None) -> chat.Chat:
    if request is not None and request.url.port:
        chat.server_port = request.url.port
    c = chat.get(cid)
    if not c:
        raise HTTPException(404, "Nie ma takiej rozmowy")
    return c


@app.get("/api/chat")
def chat_list(request: Request, subject: str = "", kind: str = ""):
    chat.server_port = request.url.port or chat.server_port
    return {"chats": chat.list_chats(subject or None, kind or None)}


@app.post("/api/chat")
def chat_new(request: Request, item: dict = Body(...)):
    chat.server_port = request.url.port or chat.server_port
    try:
        c = chat.create(item.get("subject", ""), item.get("kind", ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    if "notes" in item:
        c.set_notes(bool(item["notes"]))
    return chat.snapshot(c)


@app.get("/api/chat/{cid}")
def chat_get(cid: str, request: Request):
    return chat.snapshot(_chat(cid, request))


@app.post("/api/chat/{cid}/send")
def chat_send(cid: str, request: Request, item: dict = Body(...)):
    c = _chat(cid, request)
    try:
        c.send(str(item.get("text") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    return {"ok": True}


@app.post("/api/chat/{cid}/answer")
def chat_answer(cid: str, request: Request, item: dict = Body(...)):
    c = _chat(cid, request)
    try:
        c.answer(str(item.get("ask") or ""), str(item.get("answer") or ""))
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    return {"ok": True}


@app.post("/api/chat/{cid}/stop")
def chat_stop(cid: str, request: Request):
    _chat(cid, request).interrupt()
    return {"ok": True}


@app.post("/api/chat/{cid}/notes")
def chat_notes(cid: str, request: Request, item: dict = Body(...)):
    """„Dołącz notatki” (KONTEKST.md) w tej rozmowie."""
    _chat(cid, request).set_notes(bool(item.get("on")))
    return {"ok": True}


@app.post("/api/chat/{cid}/pin")
def chat_pin(cid: str, request: Request, item: dict = Body(...)):
    """📌 do notatek: odpowiedź z karty pytania (ask) albo wypowiedź Claude (msg)."""
    try:
        _chat(cid, request).pin(str(item.get("ask") or ""), str(item.get("msg") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {"ok": True}


@app.post("/api/chat/{cid}/cmd")
def chat_cmd(cid: str, request: Request):
    """Ta rozmowa w oknie CMD (ta sama sesja Claude Code)."""
    terminal.stop(cid)  # jedna sesja — jeden Claude naraz
    try:
        return _chat(cid, request).to_cmd()
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from None


@app.get("/api/class/{sid}/{kind}/notes")
def class_notes(sid: str, kind: str):
    store = get_store()
    if not store.has_form(sid, kind):
        raise HTTPException(404, "Nie ma takich zajęć")
    return {"text": notes.read(sid, kind, store), "file": notes.NOTES_FILE}


@app.post("/api/class/{sid}/{kind}/notes")
def class_notes_save(sid: str, kind: str, item: dict = Body(...)):
    store = get_store()
    if not store.has_form(sid, kind):
        raise HTTPException(404, "Nie ma takich zajęć")
    text = item.get("text")
    if not isinstance(text, str) or len(text) > 200_000:
        raise HTTPException(400, "Niepoprawne notatki")
    notes.write(sid, kind, text, store)
    return {"ok": True}


@app.post("/api/chat/{cid}/delete")
def chat_delete(cid: str):
    terminal.stop(cid)
    if not chat.delete(cid):
        raise HTTPException(404, "Nie ma takiej rozmowy")
    return {"ok": True}


@app.post("/api/chat/{cid}/ask")
def chat_ask(cid: str, request: Request, item: dict = Body(...)):
    """Mostek MCP (chat_mcp.py): Claude pyta ucznia. Tylko z tokenem tej rozmowy."""
    c = _chat(cid)
    if not chat.check_token(c, request.headers.get("X-StudyFlow-Token")):
        raise HTTPException(403)
    opts = [str(o) for o in (item.get("options") or []) if str(o).strip()]
    return {"ask": c.ask(str(item.get("question") or "").strip() or "Pytanie", opts, bool(item.get("multi")),
                         bool(item.get("remember")))}


@app.post("/api/chat/{cid}/ask/{aid}/wait")
def chat_ask_wait(cid: str, aid: str, request: Request):
    c = _chat(cid)
    if not chat.check_token(c, request.headers.get("X-StudyFlow-Token")):
        raise HTTPException(403)
    return c.wait_answer(aid)


@app.get("/api/chat/{cid}/events")
def chat_events(cid: str, request: Request):
    """Strumień zdarzeń rozmowy (Server-Sent Events): najpierw cały stan, potem zmiany na bieżąco."""
    c = _chat(cid, request)
    q = chat.subscribe(c)

    def gen():
        try:
            yield f"data: {json.dumps({'type': 'snapshot', 'chat': chat.snapshot(c)}, ensure_ascii=False)}\n\n"
            while True:
                try:
                    ev = q.get(timeout=15)
                except Exception:  # noqa: BLE001 — queue.Empty: podtrzymanie połączenia
                    yield ": ping\n\n"
                    continue
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        finally:
            chat.unsubscribe(c, q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ CMD w oknie rozmowy (terminal.py)
def _term(cid: str, request: Request) -> terminal.Term:
    t = terminal.get(_chat(cid, request), create=False)
    if not t:
        raise HTTPException(409, "CMD tej rozmowy nie jest uruchomiony")
    return t


@app.post("/api/chat/{cid}/term/start")
def term_start(cid: str, request: Request, item: dict = Body(default={})):
    """Claude Code w prawdziwym CMD w panelu rozmowy (jeśli już działa — tylko nowy rozmiar)."""
    t = terminal.get(_chat(cid, request))
    try:
        t.start(item.get("rows"), item.get("cols"))
    except RuntimeError as e:
        if not t.alive():
            terminal.stop(cid)  # wiadomości z czatu wracają do `claude -p`, zamiast trafiać do martwego CMD
        raise HTTPException(400, str(e)) from None
    return {"ok": True, "phase": t.phase}


@app.post("/api/chat/{cid}/term/input")
def term_input(cid: str, request: Request, item: dict = Body(...)):
    try:
        _term(cid, request).type(str(item.get("data") or ""))
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    return {"ok": True}


@app.post("/api/chat/{cid}/term/resize")
def term_resize(cid: str, request: Request, item: dict = Body(...)):
    _term(cid, request).resize(int(item.get("rows") or 30), int(item.get("cols") or 100))
    return {"ok": True}


@app.post("/api/chat/{cid}/term/restart")
def term_restart(cid: str, request: Request):
    """„Uruchom Claude”: Claude z tą rozmową od nowa w panelu (np. po /exit)."""
    try:
        _term(cid, request).restart_claude()
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from None
    return {"ok": True}


@app.post("/api/chat/{cid}/term/close")
def term_close(cid: str):
    """Rozmowa otwarta w zwykłym widoku czatu: CMD tej rozmowy się zamyka (czat wraca do `claude -p`)."""
    terminal.stop(cid)
    return {"ok": True}


@app.get("/api/chat/{cid}/term/events")
def term_events(cid: str, request: Request):
    """Wyjście CMD (SSE): najpierw zapamiętany ekran, potem nowe dane na bieżąco."""
    t = _term(cid, request)
    q, first = terminal.subscribe(t)  # ekran i kolejka razem — nic się nie powtórzy ani nie zgubi

    def gen():
        try:
            yield f"data: {json.dumps(first, ensure_ascii=False)}\n\n"
            while True:
                try:
                    ev = q.get(timeout=15)
                except Exception:  # noqa: BLE001 — queue.Empty: podtrzymanie połączenia
                    yield ": ping\n\n"
                    continue
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        finally:
            terminal.unsubscribe(t, q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/claude/lesson")
def claude_lesson(item: dict = Body(...)):
    store = get_store()
    sid, kind = item.get("subject", ""), item.get("kind", "")
    if not store.has_form(sid, kind):
        raise HTTPException(400)
    next_n = str(item.get("next") or "").strip() or None
    if next_n:  # kolejna lekcja z planu kursu, po feedbacku z poprzedniej
        course = site.load_course(store.class_dir(sid, kind))
        if not course or not any(x["n"] == next_n and not x["file"] for x in course["lessons"]):
            raise HTTPException(400, "Tej lekcji nie ma w planie kursu albo już jest gotowa")
        try:
            job = ai.lesson_job(sid, kind, [], item.get("extra", ""), next_n, item.get("feedback", ""))
        except RuntimeError as e:
            raise HTTPException(400, str(e)) from None
        return job.to_dict()
    transcripts = item.get("transcripts") or []
    only_materials = bool(item.get("materials_only"))
    if not transcripts and not only_materials:
        # domyślnie: transkrypcje z tych zajęć, z których nie było jeszcze lekcji
        recs = [r for r in store.snapshot()["recordings"]
                if r.get("subject") == sid and r.get("kind") == kind and r.get("transcript")
                and not r.get("lessons_made")]
        transcripts = [r["transcript"] for r in sorted(recs, key=lambda r: r["start"])]
    if only_materials and not materials.list_materials(store, sid, kind):
        raise HTTPException(400, "Brak materiałów — dodaj je w zakładce przedmiotu")
    if not transcripts and not only_materials:
        raise HTTPException(400, "Brak nowych transkrypcji — wybierz je ręcznie")
    try:
        job = ai.lesson_job(sid, kind, transcripts, item.get("extra", ""))
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from None
    return job.to_dict()


@app.post("/api/site/rebuild")
def rebuild_site():
    site.rebuild()
    return {"ok": True}


_publish_lock = threading.Lock()


@app.post("/api/site/export")
def export_site():
    """„Eksportuj układ stron”: czysta strona (bez nagrań, transkrypcji, materiałów) jako ZIP w Pobranych."""
    proj = active_project()
    with _publish_lock:
        out = publish.export_zip(get_store(), proj["id"] if proj else "nauka")
    if sys.platform == "win32":  # pokaż plik w Eksploratorze
        subprocess.Popen(["explorer", "/select,", out["path"]])
    return out


@app.post("/api/site/publish")
def publish_site(item: dict = Body(default={})):
    """„Zaktualizuj układ stron”: to samo do repozytorium strony, potem commit i push na GitHub."""
    store = get_store()
    repo = publish.normalize_repo(item.get("repo") or publish.saved_remote(store))
    if not repo:
        raise HTTPException(400, "Podaj adres repozytorium GitHub")
    if repo != store.settings.get("site_repo"):
        store.update(lambda d: d["settings"].__setitem__("site_repo", repo))
    if not _publish_lock.acquire(blocking=False):
        raise HTTPException(409, "Strona już się aktualizuje")
    try:
        return publish.update_repo(store, repo)
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from None
    finally:
        _publish_lock.release()


@app.post("/api/open-folder")
def open_folder(item: dict = Body(default={})):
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
    elif item.get("which") == "materials" and store.has_form(item.get("subject", ""), item.get("kind", "")):
        target = workspace.ensure_class(store, item["subject"], item["kind"]) / materials.MATERIALS_DIR
        target = materials.resolve_dir(target, item.get("dir") or "") or target  # otwarty folder w materiałach
    target.mkdir(parents=True, exist_ok=True)
    _system_open(target)
    return {"ok": True, "path": str(target)}


def _system_open(target: Path) -> None:
    """Otwiera plik/folder w programie systemowym (PowerPoint, Word, Eksplorator…)."""
    if sys.platform == "win32":
        os.startfile(target)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])


# ------------------------------------------------------------------ materiały do zajęć

def _materials_dir(sid: str, kind: str) -> Path:
    store = get_store()
    if not store.has_form(sid, kind):
        raise HTTPException(404, "Nie ma takich zajęć")
    return materials.folder(store, sid, kind)


@app.post("/api/class/{sid}/{kind}/materials")
async def materials_upload(sid: str, kind: str, files: list[UploadFile] = File(...), dir: str = Form(""),  # noqa: A002
                           mtimes: str = Form("")):
    """mtimes: JSON — daty modyfikacji plików z dysku użytkownika (ms, jak File.lastModified), w kolejności plików."""
    base = _materials_dir(sid, kind)
    workspace.ensure_class(get_store(), sid, kind)
    try:
        times = [float(x) / 1000 if x else None for x in json.loads(mtimes)] if mtimes else []
    except (ValueError, TypeError):
        times = []
    try:
        saved = [materials.save(base, f.filename or "material", f.file, dir, times[i] if i < len(times) else None).name
                 for i, f in enumerate(files)]
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    schedule_rebuild()
    return {"saved": saved}


def _materials_op(fn, *args):
    try:
        out = fn(*args)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except OSError as e:  # np. plik otwarty w innym programie
        raise HTTPException(409, f"Nie udało się: {e.strerror or e}") from None
    schedule_rebuild()
    return {"name": out}


@app.post("/api/class/{sid}/{kind}/materials/folder")
def materials_folder(sid: str, kind: str, item: dict = Body(...)):
    """Nowy folder w materiałach (np. „Wejściówki”, „Protokoły”)."""
    base = _materials_dir(sid, kind)
    workspace.ensure_class(get_store(), sid, kind)
    return _materials_op(materials.make_folder, base, item.get("parent", ""), item.get("name", ""))


def _retarget(base: Path, old_name: str, new_name: str | None):
    """Ręczne daty materiałów idą za plikiem (przeniesienie, zmiana nazwy) albo znikają (usunięcie)."""
    store = get_store()
    old = store.rel(base / old_name)
    new = store.rel(base / new_name) if new_name is not None else None
    if old != new:
        store.update(lambda d: materials.retarget_dates(d, old, new))


@app.post("/api/class/{sid}/{kind}/materials/move")
def materials_move(sid: str, kind: str, item: dict = Body(...)):
    base = _materials_dir(sid, kind)
    out = _materials_op(materials.move, base, item.get("name", ""), item.get("to", ""))
    _retarget(base, item.get("name", ""), out["name"])
    return out


@app.post("/api/class/{sid}/{kind}/materials/rename")
def materials_rename(sid: str, kind: str, item: dict = Body(...)):
    base = _materials_dir(sid, kind)
    out = _materials_op(materials.rename, base, item.get("name", ""), item.get("new", ""))
    _retarget(base, item.get("name", ""), out["name"])
    return out


@app.post("/api/class/{sid}/{kind}/materials/assign")
def materials_assign(sid: str, kind: str, item: dict = Body(...)):
    """Ręczne przypisanie materiału do dnia zajęć (date: "YYYY-MM-DD"; null = automatycznie)."""
    base = _materials_dir(sid, kind)
    p = materials.resolve(base, item.get("name", ""))
    if not p:
        raise HTTPException(404, "Nie ma takiego pliku")
    day = item.get("date") or None
    if day:
        try:
            day = date.fromisoformat(day).isoformat()
        except ValueError:
            raise HTTPException(400, "Nieprawidłowa data") from None
    key = get_store().rel(p)

    def fn(d):
        md = d.setdefault("material_dates", {})
        if day:
            md[key] = day
        else:
            md.pop(key, None)

    get_store().update(fn)
    return {"ok": True, "date": day}


@app.post("/api/class/{sid}/{kind}/materials/open")
def materials_open(sid: str, kind: str, item: dict = Body(...)):
    base = _materials_dir(sid, kind)
    p = materials.resolve(base, item.get("name", ""))
    if not p:
        raise HTTPException(404, "Nie ma takiego pliku")
    if item.get("reveal") and sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(p)])
    elif not materials.may_open(p):
        raise HTTPException(400, f"Plików {p.suffix} StudyFlow nie otwiera — to mógłby być program, który by się "
                                 "uruchomił. Użyj „Pokaż w Eksploratorze”.")
    else:
        _system_open(p)
    return {"ok": True}


@app.post("/api/class/{sid}/{kind}/materials/delete")
def materials_delete(sid: str, kind: str, item: dict = Body(...)):
    base = _materials_dir(sid, kind)
    if not materials.delete(get_store(), base, item.get("name", "")):
        raise HTTPException(404, "Nie ma takiego pliku ani folderu")
    _retarget(base, item.get("name", ""), None)
    schedule_rebuild()
    return {"ok": True}


@app.post("/api/class/{sid}/{kind}/lessons/delete")
def lessons_delete(sid: str, kind: str, item: dict = Body(...)):
    """Lekcja/ściąga albo wszystkie lekcje z planem kursu (`all`) — do kosza StudyFlow (.studyflow/kosz/lekcje),
    nie na stałe. Notatki, misja i postępy (NOTES.md, MISSION.md, learning-records/) zostają."""
    store = get_store()
    if not store.has_form(sid, kind):
        raise HTTPException(404, "Nie ma takich zajęć")
    folder = store.class_dir(sid, kind)
    trash = store.root / ".studyflow" / "kosz" / "lekcje" / f"{sid}-{kind}-{datetime.now():%Y%m%d-%H%M%S}"
    if item.get("all"):
        moved = [p for p in sorted((folder / "lessons").glob("*.html"))] + \
            [p for p in (folder / site.COURSE_FILE,) if p.is_file()]
    else:
        sub = "reference" if item.get("ref") else "lessons"
        name = Path(str(item.get("file") or "")).name
        p = folder / sub / name
        if not name.endswith(".html") or not p.is_file():
            raise HTTPException(404, "Nie ma takiej lekcji")
        moved = [p]
    for p in moved:
        dst = trash / p.relative_to(folder)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(dst))
    if item.get("all"):
        def unmark(d):  # nagrania znowu „nowe” — można z nich zrobić lekcje od zera
            for r in d["recordings"]:
                if r.get("subject") == sid and r.get("kind") == kind:
                    r["lessons_made"] = False
        store.update(unmark)
    schedule_rebuild()
    return {"ok": True, "moved": len(moved), "trash": str(trash)}


def _course_api(course: dict | None, base: str) -> dict | None:
    if course is None:
        return None
    lessons = [{k: x[k] for k in ("n", "title", "goal", "part", "time", "state")}
               | {"path": f"{base}/lessons/{x['file']}" if x["file"] else None} for x in course["lessons"]]
    return {"title": course.get("title", ""), "subtitle": course.get("subtitle", ""), "error": course.get("error"),
            "lessons": lessons, "next": course["next"]["n"] if course.get("next") else None,
            "total": course["total"], "ready": course["ready"]}


@app.get("/api/class/{sid}/{kind}")
def class_info(sid: str, kind: str):
    """Lekcje, materiały i zajęcia wg dat dla widoku przedmiotu w aplikacji."""
    store = get_store()
    if not store.has_form(sid, kind):
        raise HTTPException(404, "Nie ma takich zajęć")
    data = store.snapshot()
    info = site.class_data(store, data, sid, kind)
    base = f"{SUBJECTS_DIR}/{sid}/{kind}"
    mats = materials.list_materials(store, sid, kind)
    sessions = materials.annotate(mats, data, sid, kind)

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
        "course": _course_api(info["course"], base),
        "toc": f"{base}/{info['toc']}" if info["toc"] else None,
        "materials": mats,
        "material_sessions": sessions,
        "material_folders": materials.list_folders(materials.folder(store, sid, kind)),
        "page":f"{base}/index.html" if (store.class_dir(sid, kind) / "index.html").exists() else None,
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


@app.post("/api/window/site")
def window_site(request: Request, item: dict = Body(default={})):
    """Strona nauki w osobnym oknie StudyFlow (w trybie przeglądarki — panel otwiera nową kartę)."""
    path = study_time.clean_path(item.get("path") or "index.html") or "index.html"
    fn = window_hooks.get("open_site")
    if fn:
        fn(path)
    return {"ok": bool(fn), "url": f"http://{CONTENT_HOST}:{request.url.port}/nauka/" + quote(path)}


@app.post("/api/study-time")
async def study_time_beat(request: Request):
    """Aktywny czas na stronie nauki (czas.js wysyła navigator.sendBeacon — dowolny Content-Type)."""
    try:
        item = json.loads((await request.body()) or b"{}")
    except ValueError:
        raise HTTPException(400) from None
    if not isinstance(item, dict):
        raise HTTPException(400)
    return {"ok": study_time.add(get_store().root, item.get("path", ""), item.get("seconds", 0))}


@app.get("/api/study-time/summary")
def study_time_summary(days: int = 14):
    return study_time.summary(get_store(), max(7, min(days, 90)))


@app.post("/api/app/quit")
def app_quit(request: Request):
    """Zamknięcie okna projektu na prośbę instalatora / aktualizacji (`python -m studyflow --quit`).
    Wymaga nagłówka, którego strona z innej witryny nie może wysłać bez zgody CORS."""
    if request.headers.get("X-StudyFlow-Quit") != "1":
        raise HTTPException(403)
    fn = window_hooks.get("quit")
    if fn:
        threading.Thread(target=fn, name="quit", daemon=True).start()
    return {"ok": bool(fn)}


@app.post("/api/window/focus")
def window_focus(item: dict = Body(default={})):
    """Druga próba uruchomienia aplikacji (albo klik w powiadomienie) pokazuje istniejące okno."""
    fn = window_hooks.get("focus")
    if fn:
        # w tle: odpowiedź od razu, a druga kopia (czeka 3 s) nie otwiera drugiego okna, gdy okno długo się pokazuje
        view = str((item or {}).get("view") or "")
        threading.Thread(target=fn, args=(view,) if view else (), name="focus", daemon=True).start()
    return {"ok": bool(fn)}


@app.exception_handler(Exception)
async def on_error(_req, exc: Exception):
    log.exception("Błąd API")
    return JSONResponse({"detail": str(exc)}, status_code=500)
