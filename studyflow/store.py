"""Dane nauki w folderze danych: studyflow.json + struktura katalogów."""
from __future__ import annotations

import copy
import json
import re
import threading
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

from .config import default_downloads_dir, load_config

# Formy zajęć są własne dla każdego przedmiotu: zawsze „Ogólne” + dowolne nazwane przez użytkownika.
DEFAULT_FORM = "ogolny"
DEFAULT_FORM_NAME = "Ogólne"
# nazwy form z wersji 1 (wtedy stała lista) — tylko do migracji i jako awaryjna nazwa
LEGACY_FORMS: dict[str, str] = {
    "wyklad": "Wykład",
    "cwiczenia": "Ćwiczenia",
    "laboratorium": "Laboratorium",
    "ogolny": DEFAULT_FORM_NAME,
}
REPEATS = ("once", "weekly", "odd", "even", "every_n", "monthly", "dates")
DATA_VERSION = 3
# wpisy planu, które się powtarzają (przechodzą do nowego semestru); once/dates to konkretne daty
REPEATING = ("weekly", "odd", "even", "every_n", "monthly")
SEMESTER_KINDS = {"Z": "zimowy", "L": "letni"}

EVENT_KINDS: dict[str, str] = {
    "kolokwium": "Kolokwium",
    "egzamin": "Egzamin",
    "termin": "Termin oddania",
    "inne": "Inne",
}

LANGS = {"en": "angielski", "pl": "polski", "auto": "wykryj automatycznie"}
TERMINOLOGY = {
    "pl": "polskie terminy (angielskie w słowniczku)",
    "pl-only": "wyłącznie polskie — bez angielskich słówek",
    "en": "angielskie terminy",
    "pl+en": "polski termin + angielski w nawiasie",
}

# „wyłącznie polskie”: dopisywane do poleceń lekcji i rozmowy (bez znaków specjalnych cmd.exe: %^"!)
PL_ONLY_RULE = ("Pisz wyłącznie po polsku: żadnych angielskich odpowiedników, wtrąceń ani nawiasów (ang. …), "
                "także w słowniczku — tam tylko polskie terminy z definicjami. Angielskie słowa z zajęć przekładaj "
                "na polskie nazwy.")

SUBJECTS_DIR = "przedmioty"
INBOX_DIR = "inbox"
DROP_DIR = "_wrzuc_nagrania"
INTERNAL_DIR = ".studyflow"

DEFAULT_DATA: dict[str, Any] = {
    "version": DATA_VERSION,
    "settings": {
        "study_language": "pl",       # w jakim języku uczę się (lekcje)
        "terminology": "pl",          # jakie terminy w lekcjach
        "class_language": "en",       # domyślny język zajęć (dla Whispera)
        "auto_transcribe": True,      # po imporcie od razu do kolejki
        "receive_folder": "",         # folder LocalSend (pusty = Pobrane)
        "receive_minutes": 30,
        "keep_originals": True,       # kopiuj zamiast przenosić
        "match_tolerance_min": 15,
        "polish_holidays": True,      # polskie święta = dni bez zajęć
        "backup_recordings": False,   # kopie zapasowe także z nagraniami (dużo miejsca)
        "autostart_chat": "",         # przy otwarciu projektu: "" | "chat" (rozmowa) | "server" (Remote Control)
        "tailnet_site": False,        # przy otwarciu projektu: strona nauki w sieci Tailscale
        "tailnet_panel": False,       # przy otwarciu projektu: panel sterowania (budzenie rozmów Claude) w Tailscale
        "site_repo": "",              # repozytorium GitHub strony do hostowania („Zaktualizuj układ stron”)
        "auto_lessons": True,         # „Komplet” na zajęciach → StudyFlow sam robi lekcję (automation.py)
        "notifications": True,        # powiadomienia Windows (lekcja gotowa, transkrypcja gotowa w tle)
        "keep_in_tray": True,         # zamknięcie okna chowa StudyFlow do zasobnika — praca trwa w tle
        "lesson_command": "/teach",   # „Zrób lekcję” = sam ten skill Claude Code (w folderze zajęć)
        "lesson_base_prompt": "",     # opcjonalny prompt bazowy do lekcji (--append-system-prompt); pusty = brak
        "chat_base_prompt": "",       # opcjonalny prompt bazowy do rozmowy w aplikacji; pusty = brak
        "claude_site_info": True,     # dołączaj dane StudyFlow: gdzie zapisywać lekcje, wygląd (claude_tools.STUDYFLOW_INFO)
        "claude_lang_info": True,     # dołączaj język nauki i terminologię
        "chat_cmd": True,             # w rozmowie przycisk „Przejdź do CMD” (ta sama sesja w oknie konsoli)
        "chat_view": "chat",          # wygląd rozmowy: "chat" (dymki) | "split" (dymki + konsola) | "console" (konsola)
        "engine": {
            "model": "large-v3",
            "device": "auto",         # auto | cuda | cpu
            "batch_size": 8,
            "diarize": True,
            "denoise": True,
        },
    },
    # bieżący semestr; code: "Z1" (zimowy, 1. rok), "L1" (letni), "Z2"… — puste = jeszcze nie wybrany
    "semester": {"code": "", "name": "", "start": "", "end": ""},
    "semesters": [],     # zakończone semestry (historia): {code, name, start, end, ended}
    # archived: "" = aktywny, inaczej kod semestru, po którym trafił do archiwum (lekcje i pliki zostają)
    "subjects": [],      # {id, name, color, forms: [{id, name}], archived, class_language, study_language, terminology, glossary}
    # zajęcia w planie; subject=None → zwykły wpis w kalendarzu (title), bez nagrań i lekcji
    # semester: kod semestru wpisu ("" = bieżący) — stary plan zostaje w historii z datami swojego semestru
    "schedule": [],      # {id, subject, title, kind(=id formy), weekday(0=pon), date, start, end, room, notes,
                         #  repeat: once|weekly|odd|even|every_n|monthly|dates, every, dates, until, skip, semester}
    "events": [],        # {id, subject, kind, date, time, end, room, title, notes}
    "days_off": [],      # {date, note}
    "recordings": [],    # patrz importer.py
    # ręczne przypisanie materiału do dnia zajęć: {ścieżka materiału względem folderu nauki: "YYYY-MM-DD"}
    "material_dates": {},
    # „Komplet” na dniu zajęć: {subject, kind, date, marked_at, state, job, lesson, error} — patrz automation.py
    "class_marks": [],
}

PALETTE = ["#4f6bed", "#d9534f", "#2e9d6a", "#c2861a", "#8a55c9", "#1f8fa8", "#c4487f", "#6b7a8f"]


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L"))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "przedmiot"


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def default_forms() -> list[dict[str, str]]:
    return [{"id": DEFAULT_FORM, "name": DEFAULT_FORM_NAME}]


def normalize_entry(e: dict[str, Any]) -> dict[str, Any]:
    """Uzupełnia brakujące pola wpisu planu (dla starych i niepełnych danych)."""
    e.setdefault("subject", None)
    e.setdefault("title", "")
    e.setdefault("kind", DEFAULT_FORM)
    e.setdefault("date", "")
    e.setdefault("room", "")
    e.setdefault("notes", "")
    if e.get("repeat") not in REPEATS:
        e["repeat"] = "weekly"
    e.setdefault("every", 2)
    e.setdefault("dates", [])
    e.setdefault("until", "")
    e.setdefault("skip", [])
    e.setdefault("semester", "")
    return e


# ---------------------------------------------------------------- semestry
def parse_semester_code(code: str) -> tuple[str, int] | None:
    m = re.fullmatch(r"\s*([ZzLl])\s*(\d{1,2})\s*", code or "")
    return (m.group(1).upper(), int(m.group(2))) if m else None


def normalize_semester_code(code: str) -> str:
    p = parse_semester_code(code)
    return f"{p[0]}{p[1]}" if p else ""


def next_semester_code(code: str) -> str:
    """Z1 → L1 → Z2 → L2… (cyfra = rok studiów). Bez kodu: Z1."""
    p = parse_semester_code(code)
    if not p:
        return "Z1"
    kind, n = p
    return f"L{n}" if kind == "Z" else f"Z{n + 1}"


def suggest_semester(code: str, today: date | None = None, after: str = "") -> dict[str, str]:
    """Propozycja dat semestru (do poprawienia przez użytkownika).

    Zimowy: 1 października – 15 lutego, letni: 16 lutego – 30 czerwca. `after` = koniec poprzedniego
    semestru (ISO) — nowy zaczyna się po nim; bez tego rok akademicki wynika z dzisiejszej daty."""
    code = normalize_semester_code(code) or "Z1"
    kind = code[0]

    def bounds(y: int) -> tuple[date, date]:  # y = pierwszy rok roku akademickiego y/y+1
        if kind == "Z":
            return date(y, 10, 1), date(y + 1, 2, 15)
        return date(y + 1, 2, 16), date(y + 1, 6, 30)

    if after:  # pierwszy taki semestr, który zaczyna się po poprzednim
        ref = date.fromisoformat(after)
        year = next(y for y in range(ref.year - 2, ref.year + 3) if bounds(y)[0] > ref)
    else:  # trwający albo najbliższy semestr tego rodzaju
        ref = today or date.today()
        year = next(y for y in range(ref.year - 2, ref.year + 3) if bounds(y)[1] >= ref)
    start, end = bounds(year)
    return {"code": code, "start": start.isoformat(), "end": end.isoformat()}


def semester_label(sem: dict[str, Any]) -> str:
    """„Z1 · semestr zimowy” albo „Z1 · <własna nazwa>” — nazwa jest nieobowiązkowa."""
    code, name = sem.get("code") or "", (sem.get("name") or "").strip()
    if not code or name.startswith(code):
        return name or code
    return f"{code} · {name or 'semestr ' + SEMESTER_KINDS[code[0]]}"


def semester_by_code(data: dict[str, Any], code: str) -> dict[str, Any] | None:
    cur = data.get("semester") or {}
    if not code or code == cur.get("code"):
        return cur
    return next((s for s in data.get("semesters", []) if s.get("code") == code), None)


def entry_semester(entry: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Semestr, w którym obowiązuje wpis planu (jego daty ograniczają zajęcia co tydzień)."""
    return semester_by_code(data, entry.get("semester") or "") or data.get("semester") or {}


def initial_data(semester: dict[str, str]) -> dict[str, Any]:
    """studyflow.json nowego projektu (z wybranym semestrem startowym)."""
    data = copy.deepcopy(DEFAULT_DATA)
    data["semester"] = {k: semester.get(k, "") for k in ("code", "name", "start", "end")}
    return data


def migrate(data: dict[str, Any]) -> bool:
    """Wersja 1 → 2: stałe rodzaje zajęć → formy przedmiotu, weeks → repeat. Zwraca True, gdy coś zmieniono."""
    changed = False
    if int(data.get("version") or 1) < 2:
        for s in data.get("subjects", []):
            used = set(s.pop("kinds", None) or [])
            used |= {e.get("kind") for e in data.get("schedule", []) if e.get("subject") == s["id"]}
            used |= {r.get("kind") for r in data.get("recordings", []) if r.get("subject") == s["id"]}
            used.discard(None)
            used.discard("")
            forms = default_forms()
            for k in ("wyklad", "cwiczenia", "laboratorium"):
                if k in used:
                    forms.append({"id": k, "name": LEGACY_FORMS[k]})
            for k in sorted(used - set(LEGACY_FORMS)):
                forms.append({"id": k, "name": k})
            s["forms"] = forms
        for e in data.get("schedule", []):
            weeks = e.pop("weeks", "all")
            e["repeat"] = {"odd": "odd", "even": "even"}.get(weeks, "weekly")
        data["version"] = DATA_VERSION
        changed = True
    if int(data.get("version") or 1) < 3:
        # wersja 2 → 3: semestry (kod semestru, historia, archiwum przedmiotów) — pola dopisuje pętla niżej
        data["version"] = DATA_VERSION
        changed = True
    sem = data.setdefault("semester", {})
    if sem.get("code") != normalize_semester_code(sem.get("code", "")):
        sem["code"] = normalize_semester_code(sem.get("code", ""))
        changed = True
    # zawsze: każdy przedmiot ma „Ogólne” i pole archived, każdy wpis ma komplet pól
    for s in data.get("subjects", []):
        if "archived" not in s:
            s["archived"] = ""
            changed = True
        forms = s.get("forms") or []
        if not any(f.get("id") == DEFAULT_FORM for f in forms):
            s["forms"] = default_forms() + forms
            changed = True
    for e in data.get("schedule", []):
        before = dict(e)
        normalize_entry(e)
        changed = changed or before != e
    for ev in data.get("events", []):
        for k in ("end", "room", "time", "notes", "title"):
            if k not in ev:
                ev[k] = ""
                changed = True
    return changed


class Store:
    """Wątkowo-bezpieczny dostęp do studyflow.json."""

    def __init__(self, root: Path):
        self.root = root
        self.file = root / "studyflow.json"
        self._lock = threading.RLock()
        self._data: dict[str, Any] = {}
        self.ensure_layout()
        self.load()

    # ---------- pliki ----------
    def ensure_layout(self) -> None:
        for sub in (SUBJECTS_DIR, INBOX_DIR, DROP_DIR, f"{INTERNAL_DIR}/logs", f"{INTERNAL_DIR}/tmp"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def load(self) -> None:
        with self._lock:
            data = copy.deepcopy(DEFAULT_DATA)
            if self.file.exists():
                try:
                    raw = json.loads(self.file.read_text(encoding="utf-8"))
                    old_version = int(raw.get("version") or 1)
                    _deep_merge(data, raw)
                    data["version"] = old_version
                    if old_version != DATA_VERSION:
                        # kopia danych sprzed zmiany formatu — można do niej wrócić ręcznie; także gdy plik
                        # zapisała nowsza wersja StudyFlow, a otwiera go starsza (powrót do poprzedniej wersji)
                        keep = self.root / INTERNAL_DIR / f"studyflow.v{old_version}.json"
                        if not keep.exists():
                            keep.write_text(self.file.read_text(encoding="utf-8"), encoding="utf-8")
                except (OSError, json.JSONDecodeError, ValueError, TypeError):
                    backup = self.file.with_suffix(f".broken-{date.today()}.json")
                    self.file.replace(backup)
                    data = copy.deepcopy(DEFAULT_DATA)
            migrate(data)
            self._data = data
            self._save_unlocked()

    @contextmanager
    def reloading(self):
        """Podmiana plików projektu z zewnątrz (przywracanie kopii): nikt w tym czasie nie zapisuje studyflow.json,
        a na końcu dane są wczytywane od nowa."""
        with self._lock:
            try:
                yield
            finally:
                self.ensure_layout()
                self.load()

    def _save_unlocked(self) -> None:
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.file)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, fn) -> Any:
        """fn(data) modyfikuje dane w miejscu; zapis atomowy."""
        with self._lock:
            result = fn(self._data)
            self._save_unlocked()
            return result

    # ---------- pomocnicze ----------
    @property
    def settings(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data["settings"])

    def subject(self, sid: str) -> dict[str, Any] | None:
        with self._lock:
            for s in self._data["subjects"]:
                if s["id"] == sid:
                    return copy.deepcopy(s)
        return None

    def forms(self, sid: str | None) -> list[dict[str, str]]:
        s = self.subject(sid) if sid else None
        return (s or {}).get("forms") or default_forms()

    def form_name(self, sid: str | None, kind: str) -> str:
        for f in self.forms(sid):
            if f["id"] == kind:
                return f["name"]
        return LEGACY_FORMS.get(kind, kind)

    def has_form(self, sid: str | None, kind: str) -> bool:
        return bool(sid) and self.subject(sid) is not None and any(f["id"] == kind for f in self.forms(sid))

    def recording(self, rid: str) -> dict[str, Any] | None:
        with self._lock:
            for r in self._data["recordings"]:
                if r["id"] == rid:
                    return copy.deepcopy(r)
        return None

    def update_recording(self, rid: str, **fields) -> dict[str, Any] | None:
        def fn(d):
            for r in d["recordings"]:
                if r["id"] == rid:
                    r.update(fields)
                    return copy.deepcopy(r)
            return None

        return self.update(fn)

    def receive_folder(self) -> Path:
        f = self.settings.get("receive_folder") or ""
        return Path(f).expanduser() if f else default_downloads_dir()

    def effective_lang(self, subject_id: str | None) -> dict[str, str]:
        """Ustawienia języka dla przedmiotu (nadpisania przedmiotu > globalne)."""
        st = self.settings
        subj = self.subject(subject_id) if subject_id else None
        out = {
            "class_language": st["class_language"],
            "study_language": st["study_language"],
            "terminology": st["terminology"],
        }
        if subj:
            for k in out:
                if subj.get(k):
                    out[k] = subj[k]
        return out

    # ---------- ścieżki ----------
    def class_dir(self, subject_id: str, kind: str) -> Path:
        return self.root / SUBJECTS_DIR / subject_id / kind

    def subject_dir(self, subject_id: str) -> Path:
        return self.root / SUBJECTS_DIR / subject_id

    def rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.root.resolve()).as_posix()


def _deep_merge(base: dict, extra: dict) -> None:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


_store: Store | None = None
_store_lock = threading.Lock()


def get_store() -> Store:
    global _store
    with _store_lock:
        root = load_config().data_path
        if _store is None or _store.root != root:
            root.mkdir(parents=True, exist_ok=True)
            _store = Store(root)
        return _store


def reset_store() -> None:
    global _store
    with _store_lock:
        _store = None
