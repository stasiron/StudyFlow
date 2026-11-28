"""Generator statycznej strony nauki: główna → przedmiot → typ zajęć → daty, lekcje, transkrypcje.

Strony są zwykłymi plikami HTML w folderze danych, z linkami względnymi — działają
z panelu (http://localhost) i po dwukliku z dysku.
"""
from __future__ import annotations

import html
import logging
import re
import threading
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import materials, schedule
from .config import PACKAGE_DIR
from .store import EVENT_KINDS, LEGACY_FORMS, SUBJECTS_DIR, Store, get_store

log = logging.getLogger("studyflow.site")

env = Environment(
    loader=FileSystemLoader(PACKAGE_DIR / "templates" / "site"),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)
WEEKDAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
MONTHS = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia",
          "września", "października", "listopada", "grudnia"]


def pl_date(d: date | str | None) -> str:
    if isinstance(d, str):
        d = schedule.parse_date(d[:10])
    if not d:
        return ""
    return f"{WEEKDAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]} {d.year}"


env.filters["pl_date"] = pl_date
_form_names: dict[tuple[str, str], str] = {}


def form_name(sid: str, kind: str) -> str:
    return _form_names.get((sid, kind)) or LEGACY_FORMS.get(kind, kind)


def repeat_label(e: dict) -> str:
    rep = schedule.repeat_of(e)
    if rep == "odd":
        return "tyg. nieparzyste"
    if rep == "even":
        return "tyg. parzyste"
    if rep == "every_n":
        return f"co {e.get('every', 2)} tyg."
    if rep == "monthly":
        return "raz w miesiącu"
    if rep == "once":
        return "jednorazowo"
    if rep == "dates":
        return "wybrane dni"
    return ""


env.globals["form_name"] = form_name
env.filters["repeat_label"] = repeat_label
env.globals["EVENT_KINDS"] = EVENT_KINDS

TOC_FILE = "spis-lekcji.html"
_TITLE = re.compile(r"<title>(.*?)</title>", re.I | re.S)
_SOURCE = re.compile(r'<meta\s+name=["\']studyflow-source["\']\s+content=["\']([^"\']+)', re.I)
_DATE_IN = re.compile(r"(20\d{2}-\d{2}-\d{2})")


def _html_info(path: Path) -> dict:
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:6000]
    except OSError:
        head = ""
    m = _TITLE.search(head)
    title = html.unescape(m.group(1).strip()) if m else path.stem
    src = _SOURCE.search(head)
    src_date = None
    if src:
        dm = _DATE_IN.search(src.group(1))
        src_date = dm.group(1) if dm else None
    mtime = datetime.fromtimestamp(path.stat().st_mtime)
    return {"title": title, "file": path.name, "source_date": src_date or mtime.date().isoformat(),
            "mtime": mtime}


def _render_transcript_html(md_path: Path, back: str) -> Path:
    """Prosty podgląd transkrypcji .md jako .html (nasz własny format z engine_worker)."""
    out = md_path.with_suffix(".html")
    if out.exists() and out.stat().st_mtime >= md_path.stat().st_mtime:
        return out
    lines = md_path.read_text(encoding="utf-8", errors="replace").splitlines()
    title = lines[0].lstrip("# ").strip() if lines else md_path.stem
    body = []
    for ln in lines[1:]:
        if not ln.strip():
            continue
        esc = html.escape(ln)
        esc = re.sub(r"\*\*(.+?)\*\*", r'<b class="sp">\1</b>', esc)
        esc = re.sub(r"^_(.+)_$", r'<span class="meta">\1</span>', esc)
        esc = re.sub(r"^\[(\d[\d:]*)\]", r'<span class="ts">\1</span>', esc)
        body.append(f"<p>{esc}</p>")
    tpl = env.get_template("transcript.html")
    out.write_text(tpl.render(title=title, body="\n".join(body), back=back, root="../../../../"),
                   encoding="utf-8")
    return out


def class_data(store: Store, data: dict, sid: str, kind: str) -> dict[str, Any]:
    folder = store.class_dir(sid, kind)
    lessons = sorted((_html_info(p) for p in (folder / "lessons").glob("*.html")), key=lambda x: x["file"])
    refs = sorted((_html_info(p) for p in (folder / "reference").glob("*.html")), key=lambda x: x["file"])
    days: dict[str, dict] = defaultdict(lambda: {"recordings": [], "lessons": []})
    for r in data["recordings"]:
        if r.get("subject") == sid and r.get("kind") == kind and r.get("start"):
            d = r["start"][:10]
            item = dict(r)
            if r.get("transcript"):
                md = store.root / r["transcript"]
                if md.exists():
                    _render_transcript_html(md, back="../index.html")
                    item["transcript_html"] = "transkrypcje/" + md.with_suffix(".html").name
                    item["transcript_md"] = "transkrypcje/" + md.name
            days[d]["recordings"].append(item)
    for les in lessons:
        days[les["source_date"]]["lessons"].append(les)
    ordered = sorted(days.items(), key=lambda kv: kv[0], reverse=True)
    return {
        "lessons": lessons, "refs": refs, "days": ordered,
        "materials": materials.list_materials(store, sid, kind) if folder.exists() else [],
        "has_mission": (folder / "MISSION.md").exists(),
        "toc": TOC_FILE if (folder / TOC_FILE).exists() else None,  # własny spis lekcji (np. ułożony z Claude)
        "exists": folder.exists(),
    }


def rebuild(store: Store | None = None) -> None:
    with _lock:
        store = store or get_store()
        data = store.snapshot()
        today = date.today()
        subjects = data["subjects"]
        upcoming = schedule.upcoming_events(data, today)
        subj_by_id = {s["id"]: s for s in subjects}
        _form_names.clear()
        for s in subjects:
            for f in s.get("forms") or []:
                _form_names[(s["id"], f["id"])] = f["name"]
        today_classes = [
            {**e, "subject_name": subj_by_id[e["subject"]]["name"]}
            for e in schedule.classes_on(today, data) if e.get("subject") in subj_by_id
        ]
        upcoming = [e for e in upcoming if e.get("subject") in subj_by_id]

        tiles = []
        recent: list[dict] = []
        for s in subjects:
            kinds = []
            for k in [f["id"] for f in s.get("forms") or []]:
                folder = store.class_dir(s["id"], k)
                in_plan = any(e.get("subject") == s["id"] and e["kind"] == k for e in data["schedule"])
                if not folder.exists() and not in_plan:
                    continue
                cd = class_data(store, data, s["id"], k)
                kinds.append({"kind": k, "lessons": len(cd["lessons"]),
                              "recordings": sum(len(v["recordings"]) for _, v in cd["days"])})
                for les in cd["lessons"]:
                    recent.append({**les, "href": f"{SUBJECTS_DIR}/{s['id']}/{k}/lessons/{les['file']}",
                                   "subject": s["name"], "subject_id": s["id"], "kind": k})
                _write(store.class_dir(s["id"], k) / "index.html", "class.html",
                       subject=s, kind=k, cd=cd, root="../../../",
                       events=[e for e in data["events"] if e.get("subject") == s["id"]],
                       plan=[e for e in data["schedule"] if e.get("subject") == s["id"] and e["kind"] == k],
                       weekdays=WEEKDAYS)
            s_events = sorted((e for e in data["events"] if e.get("subject") == s["id"]),
                              key=lambda e: (e["date"], e.get("time", "")))
            _write(store.subject_dir(s["id"]) / "index.html", "subject.html",
                   subject=s, kinds=kinds, events=s_events, today=today.isoformat(), root="../../",
                   plan=sorted((e for e in data["schedule"] if e.get("subject") == s["id"]),
                               key=lambda e: (e["weekday"], e["start"])), weekdays=WEEKDAYS)
            tiles.append({"subject": s, "kinds": kinds,
                          "next_event": next((e for e in upcoming if e.get("subject") == s["id"]), None)})

        recent.sort(key=lambda x: x["mtime"], reverse=True)
        _write(store.root / "index.html", "index.html", tiles=tiles, upcoming=upcoming,
               today_classes=today_classes, today=today, recent=recent[:12], subj_by_id=subj_by_id,
               semester=data["semester"], root="", generated=datetime.now())


def _write(path: Path, template: str, **ctx) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    txt = env.get_template(template).render(**ctx)
    if path.exists() and path.read_text(encoding="utf-8", errors="replace") == txt:
        return
    path.write_text(txt, encoding="utf-8")


_lock = threading.RLock()


class LessonWatcher:
    """Odbudowuje strony, gdy w folderach zajęć pojawi się/zmieni lekcja (np. z rozmowy w terminalu)."""

    def __init__(self):
        self._sig: tuple | None = None
        self._stop = threading.Event()

    def _signature(self) -> tuple:
        store = get_store()
        base = store.root / SUBJECTS_DIR
        items = []
        for p in base.glob("*/*/lessons/*.html"):
            items.append((str(p), p.stat().st_mtime))
        for p in base.glob("*/*/reference/*.html"):
            items.append((str(p), p.stat().st_mtime))
        for p in base.glob(f"*/*/{materials.MATERIALS_DIR}/**/*"):  # materiały wrzucone w Eksploratorze
            if materials.TEXT_DIR not in p.parts:
                items.append((str(p), p.stat().st_mtime))
        return tuple(sorted(items))

    def start(self):
        threading.Thread(target=self._run, name="lesson-watcher", daemon=True).start()

    def _run(self):
        while not self._stop.wait(5):
            try:
                sig = self._signature()
                if self._sig is not None and sig != self._sig:
                    rebuild()
                self._sig = sig
            except Exception:  # noqa: BLE001
                log.exception("lesson watcher")


lesson_watcher = LessonWatcher()
