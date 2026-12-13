"""Generator statycznej strony nauki: główna → przedmiot → typ zajęć → daty, lekcje, transkrypcje.

Strony są zwykłymi plikami HTML w folderze danych, z linkami względnymi — działają
z panelu (http://localhost) i po dwukliku z dysku.
"""
from __future__ import annotations

import html
import json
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
from .store import EVENT_KINDS, LEGACY_FORMS, SUBJECTS_DIR, Store, get_store, parse_semester_code, semester_label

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


def lekcje(n: int) -> str:
    """1 lekcja, 2 lekcje, 5 lekcji."""
    few = n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)
    return f"{n} {'lekcja' if n == 1 else 'lekcje' if few else 'lekcji'}"


env.filters["lekcje"] = lekcje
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
COURSE_FILE = "kurs.json"  # plan kursu: pisze go Claude (zadanie „Zrób lekcje”), czyta StudyFlow
COURSE_JS = "kurs.js"      # to samo dla nawigacji w lekcjach (_assets/nav.js) — działa też po dwukliku z dysku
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


def load_course(folder: Path) -> dict | None:
    """Plan kursu z kurs.json. Lekcja ma link tylko wtedy, gdy jej plik naprawdę istnieje w lessons/."""
    path = folder / COURSE_FILE
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw.get("lessons") if isinstance(raw, dict) else None
        if not isinstance(items, list):
            raise ValueError("brak listy „lessons”")
    except (OSError, ValueError) as e:
        log.warning("Nieczytelny %s: %s", path, e)
        return {"error": str(e)[:200], "lessons": [], "parts": [], "total": 0, "ready": 0}
    lessons = []
    for item in items:
        if not isinstance(item, dict) or not str(item.get("title") or "").strip():
            continue
        name = Path(str(item.get("file") or "")).name
        ready = bool(name) and (folder / "lessons" / name).is_file()
        lessons.append({
            "n": str(item.get("n") or len(lessons) + 1), "title": str(item["title"]).strip(),
            "goal": str(item.get("goal") or "").strip(), "part": str(item.get("part") or "").strip(),
            "time": str(item.get("time") or "").strip(), "file": name if ready else None,
            "done": bool(item.get("done")) and ready,
        })
    now = next((x for x in lessons if x["file"] and not x["done"]), None)
    nxt = next((x for x in lessons if not x["file"]), None)
    for x in lessons:
        x["state"] = "done" if x["done"] else "now" if x is now else "ready" if x["file"] else "soon"
    parts: list[tuple[str, list]] = []
    for x in lessons:
        if not parts or parts[-1][0] != x["part"]:
            parts.append((x["part"], []))
        parts[-1][1].append(x)
    return {"title": str(raw.get("title") or "").strip(), "subtitle": str(raw.get("subtitle") or "").strip(),
            "lessons": lessons, "parts": parts, "now": now, "next": nxt,
            "total": len(lessons), "ready": sum(1 for x in lessons if x["file"])}


def _course_js(course: dict | None) -> str:
    lessons = [{"n": x["n"], "title": x["title"], "file": x["file"]} for x in (course or {}).get("lessons", [])]
    return ("/* Wygenerowane przez StudyFlow z kurs.json — nie edytuj. */\nwindow.KURS = "
            + json.dumps({"lessons": lessons}, ensure_ascii=False) + ";\n")


def class_data(store: Store, data: dict, sid: str, kind: str, public: bool = False) -> dict[str, Any]:
    """public=True: wersja do hostowania (publish.py) — bez nagrań, transkrypcji i materiałów."""
    folder = store.class_dir(sid, kind)
    lessons = sorted((_html_info(p) for p in (folder / "lessons").glob("*.html")), key=lambda x: x["file"])
    refs = sorted((_html_info(p) for p in (folder / "reference").glob("*.html")), key=lambda x: x["file"])
    days: dict[str, dict] = defaultdict(lambda: {"recordings": [], "lessons": []})
    for r in [] if public else data["recordings"]:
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
    course = load_course(folder)
    in_course = {x["file"] for x in (course or {}).get("lessons", []) if x["file"]}
    return {
        "lessons": lessons, "refs": refs, "days": ordered, "course": course,
        "extra_lessons": [x for x in lessons if x["file"] not in in_course],
        "materials": materials.list_materials(store, sid, kind) if folder.exists() and not public else [],
        "has_mission": (folder / "MISSION.md").exists() and not public,
        "toc": TOC_FILE if (folder / TOC_FILE).exists() else None,  # własny spis lekcji (np. ułożony z Claude)
        "exists": folder.exists(),
    }


def _sem_order(code: str) -> int:
    p = parse_semester_code(code)
    return p[1] * 2 + (p[0] == "L") if p else -1


def rebuild(store: Store | None = None, out: Path | None = None, public: bool = False,
            extra: dict[str, list[dict]] | None = None) -> None:
    """Strony nauki w folderze projektu. Z out= zapisuje je do innego folderu (ta sama struktura) —
    tak powstaje wersja do hostowania (publish.py, z public=True). extra: strony spoza spisu do dopisania
    ({"przedmioty/fiz/wyklad": [{"href", "title"}], "": [...] — strona główna})."""
    extra = extra or {}
    with _lock:
        store = store or get_store()

        def dest(path: Path) -> Path:
            return out / path.relative_to(store.root) if out else path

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

        cur_code = data["semester"].get("code", "")

        def subject_plan(s: dict) -> list[dict]:
            """Plan przedmiotu z jego semestru: aktywny — bieżący, w archiwum — ten, po którym trafił do archiwum."""
            want = {s["archived"]} if s.get("archived") else {"", cur_code}
            return [e for e in data["schedule"] if e.get("subject") == s["id"] and (e.get("semester") or "") in want]

        tiles = []
        archived: dict[str, list[dict]] = {}
        recent: list[dict] = []
        for s in subjects:
            s_plan = subject_plan(s)
            kinds = []
            for k in [f["id"] for f in s.get("forms") or []]:
                folder = store.class_dir(s["id"], k)
                in_plan = any(e.get("subject") == s["id"] and e["kind"] == k for e in data["schedule"])
                if not folder.exists() and not in_plan:
                    continue
                cd = class_data(store, data, s["id"], k, public)
                kinds.append({"kind": k, "lessons": len(cd["lessons"]),
                              "course_total": (cd["course"] or {}).get("total", 0),
                              "course_ready": (cd["course"] or {}).get("ready", 0),
                              "recordings": sum(len(v["recordings"]) for _, v in cd["days"])})
                if cd["course"] is not None:
                    _write_text(dest(folder / COURSE_JS), _course_js(cd["course"]))
                else:  # plan usunięty — stary kurs.js wprowadzałby w błąd nawigację i Claude
                    dest(folder / COURSE_JS).unlink(missing_ok=True)
                for les in cd["lessons"]:
                    recent.append({**les, "href": f"{SUBJECTS_DIR}/{s['id']}/{k}/lessons/{les['file']}",
                                   "subject": s["name"], "subject_id": s["id"], "kind": k})
                _write(dest(folder / "index.html"), "class.html", extra=extra.get(f"{SUBJECTS_DIR}/{s['id']}/{k}", []),
                       subject=s, kind=k, cd=cd, root="../../../", public=public,
                       events=[e for e in data["events"] if e.get("subject") == s["id"]],
                       plan=[e for e in s_plan if e["kind"] == k],
                       weekdays=WEEKDAYS)
            s_events = sorted((e for e in data["events"] if e.get("subject") == s["id"]),
                              key=lambda e: (e["date"], e.get("time", "")))
            _write(dest(store.subject_dir(s["id"]) / "index.html"), "subject.html", public=public,
                   subject=s, kinds=kinds, events=s_events, today=today.isoformat(), root="../../",
                   plan=sorted(s_plan, key=lambda e: (e["weekday"], e["start"])), weekdays=WEEKDAYS)
            tile = {"subject": s, "kinds": kinds,
                    "next_event": next((e for e in upcoming if e.get("subject") == s["id"]), None)}
            if s.get("archived"):
                archived.setdefault(s["archived"], []).append(tile)
            else:
                tiles.append(tile)
        sem_names = {x.get("code"): semester_label(x) for x in data.get("semesters", [])}
        archive = [{"code": c, "name": sem_names.get(c, c), "tiles": t}
                   for c, t in sorted(archived.items(), key=lambda kv: _sem_order(kv[0]), reverse=True)]

        recent.sort(key=lambda x: x["mtime"], reverse=True)
        rendered = {f"{SUBJECTS_DIR}/{s['id']}/{k['kind']}" for t in tiles + [x for a in archive for x in a["tiles"]]
                    for s in [t["subject"]] for k in t["kinds"]}
        home_extra = [x for key, items in sorted(extra.items()) if key not in rendered for x in
                      ([{**i, "href": f"{key}/{i['href']}"} for i in items] if key else items)]
        _write(dest(store.root / "index.html"), "index.html", public=public, extra=home_extra, tiles=tiles, upcoming=upcoming,
               today_classes=today_classes, today=today, recent=recent[:12], subj_by_id=subj_by_id, archive=archive,
               semester_name=semester_label(data["semester"]), root="", generated=datetime.now())


def _write(path: Path, template: str, **ctx) -> None:
    _write_text(path, env.get_template(template).render(**ctx))


def _write_text(path: Path, txt: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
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

        def add(p: Path) -> None:
            try:
                items.append((str(p), p.stat().st_mtime))
            except OSError:
                pass  # plik zniknął w trakcie skanu (np. usunięty w Eksploratorze)

        for pattern in ("*/*/lessons/*.html", "*/*/reference/*.html", f"*/*/{COURSE_FILE}"):
            for p in base.glob(pattern):
                add(p)
        for p in base.glob(f"*/*/{materials.MATERIALS_DIR}/**/*"):  # materiały wrzucone w Eksploratorze
            if materials.TEXT_DIR not in p.parts:
                add(p)
        return tuple(sorted(items))

    def start(self):
        threading.Thread(target=self._run, name="lesson-watcher", daemon=True).start()

    def _run(self):
        while not self._stop.wait(5):
            try:
                sig = self._signature()
                changed = self._sig is not None and sig != self._sig
                self._sig = sig  # przed przebudową: gdy się nie uda, nie powtarzamy jej co 5 s w nieskończoność
                if changed:
                    rebuild()
            except Exception:  # noqa: BLE001
                log.exception("lesson watcher")


lesson_watcher = LessonWatcher()
