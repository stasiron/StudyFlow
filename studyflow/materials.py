"""Materiały do zajęć: zwykłe pliki w folderze `materialy/` przestrzeni nauki.

Użytkownik wrzuca tam co chce (PDF-y, slajdy, zdjęcia tablicy, notatki, arkusze) — z panelu albo
po prostu w Eksploratorze — i może je rozkładać do własnych folderów (np. laby: „Wejściówki”, „Protokoły”). StudyFlow tylko je pokazuje i dla plików Office (.docx/.pptx/.xlsx/.odt/.odp)
zapisuje obok wyciągnięty tekst w `materialy/.tekst/`, bo Claude czyta PDF-y, obrazy i tekst,
ale nie pliki Office.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO

from . import schedule, timestamps
from .store import Store

log = logging.getLogger("studyflow.materials")

MATERIALS_DIR = "materialy"
TEXT_DIR = ".tekst"
SKIP_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}

KINDS: dict[str, tuple[str, ...]] = {
    "pdf": (".pdf",),
    "slides": (".pptx", ".ppt", ".odp", ".key"),
    "doc": (".docx", ".doc", ".odt", ".rtf", ".pages"),
    "sheet": (".xlsx", ".xls", ".ods", ".csv", ".numbers"),
    "image": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".heic"),
    "text": (".txt", ".md", ".tex", ".json", ".py", ".m", ".c", ".cpp", ".h", ".java", ".js", ".ts", ".sql",
             ".r", ".ipynb", ".xml", ".yaml", ".yml"),
    "web": (".html", ".htm"),
    "audio": (".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".flac"),
    "video": (".mp4", ".webm", ".mkv", ".mov", ".avi"),
    "archive": (".zip", ".rar", ".7z", ".tar", ".gz"),
}
KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts}
# co da się pokazać w oknie aplikacji (reszta otwiera się w programie systemowym)
VIEWABLE = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".txt", ".html", ".htm",
            ".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".mp4", ".webm"}
EXTRACTABLE = {".docx", ".pptx", ".xlsx", ".odt", ".odp"}
# „Otwórz w programie” (os.startfile) dla tych plików URUCHAMIA je zamiast pokazać — takich StudyFlow nie otwiera
# (można je tylko pokazać w Eksploratorze). Materiały bywają z internetu, a .js/.py to też notatki z programowania.
NO_OPEN = {".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".psd1", ".vbs", ".vbe", ".js", ".jse", ".mjs",
           ".wsf", ".wsh", ".hta", ".lnk", ".url", ".website", ".scr", ".pif", ".msi", ".msp", ".msix", ".appx",
           ".appinstaller", ".application", ".appref-ms", ".reg", ".cpl", ".msc", ".inf", ".scf", ".jar", ".py",
           ".pyw", ".pyz", ".sh", ".settingcontent-ms", ".library-ms", ".search-ms", ".diagcab", ".gadget", ".chm",
           ".xll", ".iqy", ".slk", ".sys", ".dll", ".ocx", ".drv", ".theme", ".themepack", ".deskthemepack"}


def may_open(path: Path) -> bool:
    """Czy plik wolno otworzyć programem systemowym (a nie uruchomić)."""
    return path.suffix.lower() not in NO_OPEN
MAX_XML = 40 << 20  # ochrona przed „bombą zip”


def folder(store: Store, sid: str, kind: str) -> Path:
    return store.class_dir(sid, kind) / MATERIALS_DIR


def _visible(path: Path, base: Path) -> bool:
    rel = path.relative_to(base)
    if any(p.startswith(".") for p in rel.parts):
        return False
    name = path.name.lower()
    return not (name in SKIP_NAMES or name.startswith("~$") or name.endswith((".tmp", ".crdownload", ".part")))


def _files(base: Path) -> list[Path]:
    if not base.exists():
        return []
    return [p for p in base.rglob("*") if p.is_file() and _visible(p, base)]


def text_path(base: Path, f: Path) -> Path:
    return base / TEXT_DIR / (f.relative_to(base).as_posix().replace("/", "__") + ".md")


def list_materials(store: Store, sid: str, kind: str) -> list[dict[str, Any]]:
    """Pliki materiałów (najnowsze pierwsze) — przy okazji odświeża wyciągnięty tekst."""
    base = folder(store, sid, kind)
    files = _files(base)
    sync_texts(base, files, prune=True)
    out = []
    for f in files:
        try:
            st = f.stat()
        except OSError:
            continue
        ext = f.suffix.lower()
        tp = text_path(base, f)
        rel = f.relative_to(base)
        out.append({
            "name": rel.as_posix(),
            "dir": rel.parent.as_posix() if rel.parent.parts else "",  # folder w materiałach ("" = główny)
            "path": store.rel(f),
            "size": st.st_size,
            "mtime": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            "ext": ext.lstrip("."),
            "type": KIND_OF.get(ext, "other"),
            "viewable": ext in VIEWABLE,
            "text_path": store.rel(tp) if ext in EXTRACTABLE and tp.exists() else None,
        })
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


# ---------------------------------------------------------------- dodawanie i usuwanie
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(name: str) -> str:
    name = _BAD.sub("_", Path(name or "").name).strip(" .")
    return name or "material"


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    i = 2
    while True:
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
        i += 1


def save(base: Path, filename: str, data: BinaryIO, sub: str = "", mtime: float | None = None) -> Path:
    """Zapisuje plik w materiałach (sub: folder w materiałach, np. „Wejściówki”).
    mtime: data modyfikacji pliku na dysku użytkownika (z przeglądarki) — żeby grupowanie wg daty
    pokazywało, kiedy materiał powstał, a nie kiedy go wrzucono."""
    base.mkdir(parents=True, exist_ok=True)
    where = resolve_dir(base, sub) if sub else base
    if where is None:
        raise ValueError("Nie ma takiego folderu")
    dst = _unique(where / safe_name(filename))
    tmp = dst.with_name(dst.name + ".part")
    with tmp.open("wb") as fh:
        shutil.copyfileobj(data, fh, length=1 << 20)
    tmp.replace(dst)
    if mtime and 946684800 < mtime < 4102444800:  # 2000–2100
        try:
            os.utime(dst, (mtime, mtime))
        except OSError:
            pass
    sync_texts(base, [dst])
    return dst


def _inside(base: Path, name: str) -> Path | None:
    """Ścieżka z panelu → plik/folder wewnątrz materiałów (bez wyjścia poza nie i bez folderów ukrytych)."""
    try:
        p = (base / (name or "")).resolve()
        rel = p.relative_to(base.resolve())
    except (ValueError, OSError):
        return None
    if any(x.startswith(".") for x in rel.parts):
        return None
    return p


def resolve(base: Path, name: str) -> Path | None:
    """Ścieżka materiału po nazwie z panelu — tylko wewnątrz folderu materiałów."""
    p = _inside(base, name)
    return p if p and p.is_file() else None


def resolve_dir(base: Path, name: str) -> Path | None:
    """Folder w materiałach ("" = sam folder materiałów)."""
    p = _inside(base, name)
    return p if p and p.is_dir() else None


def _rel(base: Path, p: Path) -> str:
    return p.resolve().relative_to(base.resolve()).as_posix()


def list_folders(base: Path) -> list[dict[str, Any]]:
    """Wszystkie foldery w materiałach (także puste), z liczbą plików w środku (razem z podfolderami)."""
    if not base.exists():
        return []
    files = _files(base)
    out = []
    for d in sorted(p for p in base.rglob("*") if p.is_dir()):
        rel = d.relative_to(base)
        if any(x.startswith(".") for x in rel.parts):
            continue
        out.append({"name": rel.as_posix(), "files": sum(1 for f in files if d in f.parents)})
    return out


def make_folder(base: Path, parent: str, name: str) -> str:
    where = resolve_dir(base, parent) if parent else base
    clean = safe_name(name).lstrip(".")
    if where is None or not clean or not name.strip():
        raise ValueError("Nieprawidłowa nazwa folderu")
    where.mkdir(parents=True, exist_ok=True)
    d = where / clean
    if d.exists():
        raise ValueError(f"Folder „{clean}” już tu jest")
    d.mkdir()
    return _rel(base, d)


def move(base: Path, name: str, to: str) -> str:
    """Przenosi plik albo folder do innego folderu materiałów ("" = główny). Zwraca nową ścieżkę."""
    src = _inside(base, name)
    dst_dir = resolve_dir(base, to) if to else base
    if not name or src is None or not src.exists() or src == base.resolve() or dst_dir is None:
        raise ValueError("Nie ma takiego pliku albo folderu")
    if src.is_dir() and (dst_dir.resolve() == src or src in dst_dir.resolve().parents):
        raise ValueError("Nie można przenieść folderu do niego samego")
    if src.parent == dst_dir.resolve():
        return _rel(base, src)
    dst = _unique(dst_dir / src.name)
    shutil.move(str(src), dst)
    sync_texts(base)  # tekst z plików Office liczony od nowej ścieżki
    return _rel(base, dst)


def rename(base: Path, name: str, new: str) -> str:
    src = _inside(base, name)
    clean = safe_name(new).lstrip(".")
    if not name or src is None or not src.exists() or src == base.resolve() or not clean or not new.strip():
        raise ValueError("Nieprawidłowa nazwa")
    if src.is_file() and not Path(clean).suffix:
        clean += src.suffix  # zmiana nazwy pliku bez rozszerzenia zostawia stare
    dst = src.with_name(clean)
    if dst == src:
        return _rel(base, src)
    if dst.exists() and dst.name.casefold() != src.name.casefold():
        raise ValueError(f"„{clean}” już tu jest")
    src.rename(dst)
    sync_texts(base)
    return _rel(base, dst)


def delete(store: Store, base: Path, name: str) -> bool:
    """Nie kasuje na stałe — plik (albo cały folder) trafia do kosza StudyFlow (.studyflow/kosz/materialy)."""
    p = _inside(base, name)
    if not name or not p or not p.exists() or p == base.resolve():
        return False
    trash = store.root / ".studyflow" / "kosz" / MATERIALS_DIR
    trash.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), _unique(trash / p.name))
    if p.is_file() or not p.exists():
        sync_texts(base)  # usuwa tekst po przeniesionych do kosza plikach Office
    return True


# ---------------------------------------------------------------- daty i zajęcia (wirtualne foldery w panelu)
SESSION_BACK_DAYS = 7    # materiał po zajęciach (notatki, zdjęcia tablicy) — do tygodnia po nich
SESSION_AHEAD_DAYS = 3   # materiał przed zajęciami (slajdy wrzucone wcześniej) — do 3 dni przed


def class_dates(data: dict, sid: str, kind: str, start: date, end: date) -> list[str]:
    """Dni (ISO), w które w planie są zajęcia tej formy, rosnąco."""
    out = []
    d = start
    while d <= end:
        if any(e.get("subject") == sid and e.get("kind") == kind for e in schedule.classes_on(d, data)):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def match_session(day: str, sessions: list[str]) -> str | None:
    """Zajęcia, do których należy materiał z dnia `day`: ten sam dzień → ostatnie zajęcia w ciągu tygodnia
    przed → najbliższe w ciągu 3 dni po."""
    if not sessions:
        return None
    if day in sessions:
        return day
    d = date.fromisoformat(day)
    before = [s for s in sessions if s < day and (d - date.fromisoformat(s)).days <= SESSION_BACK_DAYS]
    if before:
        return before[-1]
    after = [s for s in sessions if s > day and (date.fromisoformat(s) - d).days <= SESSION_AHEAD_DAYS]
    return after[0] if after else None


def annotate(items: list[dict], data: dict, sid: str, kind: str) -> list[str]:
    """Dopisuje do materiałów `date` (dzień), `date_src` (manual | filename | file) i `session` (dzień zajęć albo
    None). Zwraca listę dni zajęć tej formy w okolicy materiałów (do ręcznego przypisania)."""
    manual = data.get("material_dates") or {}
    days = []
    for m in items:
        if manual.get(m["path"]):
            m["date"], m["date_src"] = manual[m["path"]], "manual"
        else:
            dt, _ = timestamps.from_filename(m["name"].rsplit("/", 1)[-1])
            m["date"], m["date_src"] = (dt.date().isoformat(), "filename") if dt else (m["mtime"][:10], "file")
        days.append(m["date"])
    today = date.today()
    lo = min([date.fromisoformat(x) for x in days] + [today - timedelta(days=120)]) - timedelta(days=SESSION_BACK_DAYS)
    hi = max([date.fromisoformat(x) for x in days] + [today]) + timedelta(days=SESSION_AHEAD_DAYS + 14)
    sessions = class_dates(data, sid, kind, lo, hi)
    for m in items:
        m["session"] = m["date"] if m["date_src"] == "manual" else match_session(m["date"], sessions)
    return sessions


def retarget_dates(data: dict, old: str, new: str | None) -> None:
    """Po przeniesieniu/zmianie nazwy (new) albo usunięciu (None) pliku lub folderu — ścieżki ręcznych dat
    (ścieżki względem folderu nauki, jak `path` materiału)."""
    md = data.get("material_dates") or {}
    for k in list(md):
        if k == old or k.startswith(old + "/"):
            v = md.pop(k)
            if new is not None:
                md[new + k[len(old):]] = v
    data["material_dates"] = md


# ---------------------------------------------------------------- tekst z plików Office
def sync_texts(base: Path, files: list[Path] | None = None, prune: bool = False) -> None:
    """Tekst z plików Office (odświeżany, gdy plik się zmienił). prune: usuń tekst po usuniętych plikach
    (tylko gdy `files` to pełna lista materiałów)."""
    if files is None:
        files, prune = _files(base), True
    tdir = base / TEXT_DIR
    wanted = set()
    for f in files:
        if f.suffix.lower() not in EXTRACTABLE:
            continue
        out = text_path(base, f)
        wanted.add(out.name)
        try:
            if out.exists() and out.stat().st_mtime >= f.stat().st_mtime:
                continue
            text = extract_text(f)
        except Exception as e:  # noqa: BLE001 — uszkodzony plik nie może psuć widoku
            log.info("Nie odczytano tekstu z %s: %s", f.name, e)
            continue
        if text:
            tdir.mkdir(exist_ok=True)
            head = f"# {f.name}\n\n_Tekst wyciągnięty automatycznie przez StudyFlow z `{f.relative_to(base).as_posix()}` " \
                   "(bez obrazków i wykresów)._\n\n"
            out.write_text(head + text, encoding="utf-8")
    if prune and tdir.exists():
        for old in tdir.glob("*.md"):  # tekst po usuniętych plikach
            if old.name not in wanted:
                old.unlink(missing_ok=True)


def _xml(zf: zipfile.ZipFile, name: str) -> ET.Element:
    if zf.getinfo(name).file_size > MAX_XML:
        raise ValueError("za duży plik XML")
    return ET.fromstring(zf.read(name))


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _paragraphs(root: ET.Element, para: str, text: str) -> list[str]:
    out = []
    for el in root.iter():
        if _local(el.tag) == para:
            s = "".join(t.text or "" for t in el.iter() if _local(t.tag) == text).strip()
            if s:
                out.append(s)
    return out


def _num(name: str) -> int:
    m = re.search(r"(\d+)\.xml$", name)
    return int(m.group(1)) if m else 0


def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        if ext == ".docx":
            return "\n\n".join(_paragraphs(_xml(zf, "word/document.xml"), "p", "t"))
        if ext == ".pptx":
            parts = []
            slides = sorted((n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)), key=_num)
            for n in slides:
                body = "\n".join(_paragraphs(_xml(zf, n), "p", "t"))
                notes_name = f"ppt/notesSlides/notesSlide{_num(n)}.xml"
                notes = "\n".join(_paragraphs(_xml(zf, notes_name), "p", "t")) if notes_name in names else ""
                parts.append(f"## Slajd {_num(n)}\n\n{body}" + (f"\n\n_Notatki prowadzącego:_ {notes}" if notes else ""))
            return "\n\n".join(parts)
        if ext == ".xlsx":
            shared = []
            if "xl/sharedStrings.xml" in names:
                for si in _xml(zf, "xl/sharedStrings.xml"):
                    shared.append("".join(t.text or "" for t in si.iter() if _local(t.tag) == "t"))
            parts = []
            for n in sorted((n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), key=_num):
                rows = []
                for row in _xml(zf, n).iter():
                    if _local(row.tag) != "row":
                        continue
                    cells = []
                    for c in row:
                        v = next((x.text for x in c.iter() if _local(x.tag) in ("v", "t")), None) or ""
                        if c.get("t") == "s" and v.isdigit() and int(v) < len(shared):
                            v = shared[int(v)]
                        cells.append(v)
                    if any(cells):
                        rows.append("\t".join(cells))
                parts.append(f"## Arkusz {_num(n)}\n\n" + "\n".join(rows))
            return "\n\n".join(parts)
        if ext in (".odt", ".odp"):
            texts = ("".join(el.itertext()).strip() for el in _xml(zf, "content.xml").iter()
                     if _local(el.tag) in ("p", "h"))
            return "\n\n".join(t for t in texts if t)
    return ""
