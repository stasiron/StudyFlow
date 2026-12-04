"""Import nagrań: przeciągnij i upuść, folder „_wrzuc_nagrania”, tryb „Odbieram nagrania” (LocalSend)."""
from __future__ import annotations

import hashlib
import logging
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import media, schedule, timestamps
from .store import DROP_DIR, INBOX_DIR, Store, get_store, new_id

log = logging.getLogger("studyflow.import")


def quick_hash(path: Path) -> str:
    h = hashlib.sha1()
    size = path.stat().st_size
    h.update(str(size).encode())
    with path.open("rb") as f:
        h.update(f.read(1 << 20))
        if size > 2 << 20:
            f.seek(-(1 << 20), 2)
            h.update(f.read(1 << 20))
    return h.hexdigest()


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    i = 2
    while True:
        cand = path.with_name(f"{path.stem}-{i}{path.suffix}")
        if not cand.exists():
            return cand
        i += 1


def import_file(src: Path, original_name: str | None = None, move: bool = False,
                store: Store | None = None) -> dict[str, Any]:
    """Importuje plik audio. Zwraca rekord nagrania (także gdy to duplikat)."""
    store = store or get_store()
    original_name = original_name or src.name
    digest = quick_hash(src)
    for r in store.snapshot()["recordings"]:
        if r.get("hash") == digest:
            if move:
                src.unlink(missing_ok=True)
            return {**r, "duplicate": True}

    meta = media.probe(src)
    start, source = timestamps.guess_start(src, meta, original_name)

    inbox = store.root / INBOX_DIR
    dst = _unique(inbox / original_name)
    try:
        if move:
            shutil.move(str(src), dst)
        else:
            shutil.copy2(src, dst)
    except BaseException:
        if src.exists():
            dst.unlink(missing_ok=True)  # niepełna kopia (np. brak miejsca na dysku) — oryginał został
        raise

    rec = {
        "id": new_id(),
        "original_name": original_name,
        "file": store.rel(dst),
        "hash": digest,
        "size": dst.stat().st_size,
        "duration": meta.get("duration"),
        "start": start.isoformat(timespec="minutes") if start else None,
        "start_source": source,
        "subject": None,
        "kind": None,
        "status": "unassigned",
        "transcript": None,
        "error": None,
        "imported_at": datetime.now().isoformat(timespec="seconds"),
    }
    store.update(lambda d: d["recordings"].append(rec))

    if start:
        entry = schedule.match_recording(start, meta.get("duration"), store.snapshot())
        if entry:
            rec = assign(rec["id"], entry["subject"], entry["kind"], start, store=store,
                         auto=True) or rec
    return rec


def assign(rid: str, subject_id: str, kind: str, start: datetime | None = None,
           store: Store | None = None, auto: bool = False) -> dict[str, Any] | None:
    """Przypisuje nagranie do przedmiotu i typu zajęć, przenosi plik do folderu zajęć."""
    from . import jobs, workspace  # noqa: PLC0415  (unikamy cyklicznych importów)

    store = store or get_store()
    rec = store.recording(rid)
    if not rec or not store.has_form(subject_id, kind):
        return None
    if start is None and rec.get("start"):
        start = datetime.fromisoformat(rec["start"])
    start = start or datetime.now()

    workspace.ensure_class(store, subject_id, kind)
    src = store.root / rec["file"]
    folder = store.class_dir(subject_id, kind) / "nagrania"
    folder.mkdir(parents=True, exist_ok=True)
    dst = _unique(folder / f"{start:%Y-%m-%d_%H%M}_{kind}{src.suffix.lower()}")
    if src.exists() and src.resolve() != dst.resolve():
        shutil.move(str(src), dst)

    fields = {
        "subject": subject_id,
        "kind": kind,
        "start": start.isoformat(timespec="minutes"),
        "file": store.rel(dst),
        "status": "ready",
        "auto_assigned": auto,
    }
    if not auto:
        fields["start_source"] = rec.get("start_source") if rec.get("start") == fields["start"] else "manual"
    rec = store.update_recording(rid, **fields)
    if store.settings.get("auto_transcribe"):
        jobs.enqueue_transcription(rid)
    return rec


def unassign(rid: str, store: Store | None = None) -> dict[str, Any] | None:
    store = store or get_store()
    rec = store.recording(rid)
    if not rec:
        return None
    src = store.root / rec["file"]
    dst = _unique(store.root / INBOX_DIR / rec["original_name"])
    if src.exists():
        shutil.move(str(src), dst)
    return store.update_recording(rid, subject=None, kind=None, status="unassigned",
                                  file=store.rel(dst))


def delete_recording(rid: str, store: Store | None = None) -> bool:
    store = store or get_store()
    rec = store.recording(rid)
    if not rec:
        return False
    # plik nie jest kasowany na stałe — trafia do kosza StudyFlow
    trash = store.root / ".studyflow" / "kosz"
    trash.mkdir(parents=True, exist_ok=True)
    src = store.root / rec["file"]
    if src.exists():
        shutil.move(str(src), _unique(trash / src.name))
    store.update(lambda d: d.__setitem__("recordings", [r for r in d["recordings"] if r["id"] != rid]))
    return True


# ---------------------------------------------------------------- obserwowanie folderów

class FolderWatcher:
    """Co kilka sekund sprawdza foldery. Plik jest importowany, gdy jego rozmiar
    przestanie się zmieniać (LocalSend skończył zapis)."""

    POLL = 3.0
    LOCKED_TRIES = 40  # ~2 minuty prób dla pliku zablokowanego przez inny program

    def __init__(self):
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._sizes: dict[Path, tuple[int, int]] = {}
        # pliki, których import się nie udał → podpis (rozmiar, czas) z chwili błędu; ponawiamy dopiero, gdy plik
        # się zmieni. Zablokowany plik (PermissionError) próbujemy LOCKED_TRIES razy, potem tak samo czekamy.
        self._failed: dict[Path, tuple[int, int]] = {}
        self._locked: dict[Path, int] = {}
        self.receive_until: float = 0.0
        self.receive_baseline: set[Path] = set()
        self.receive_folder: Path | None = None
        self.received: list[str] = []

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="watcher", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    # tryb „Odbieram nagrania”
    def start_receiving(self, minutes: int) -> dict:
        store = get_store()
        folder = store.receive_folder()
        folder.mkdir(parents=True, exist_ok=True)
        self.receive_folder = folder
        self.receive_baseline = {p for p in folder.iterdir() if p.is_file()}
        self.receive_until = time.time() + minutes * 60
        self.received = []
        return self.receive_status()

    def stop_receiving(self) -> dict:
        self.receive_until = 0.0
        return self.receive_status()

    def receive_status(self) -> dict:
        active = time.time() < self.receive_until
        return {
            "active": active,
            "folder": str(self.receive_folder or get_store().receive_folder()),
            "seconds_left": max(0, int(self.receive_until - time.time())) if active else 0,
            "received": list(self.received),
        }

    def _candidates(self) -> list[tuple[Path, bool]]:
        store = get_store()
        out: list[tuple[Path, bool]] = []
        drop = store.root / DROP_DIR
        if drop.exists():
            out += [(p, True) for p in drop.iterdir() if p.is_file() and media.is_audio(p)]
        if time.time() < self.receive_until and self.receive_folder and self.receive_folder.exists():
            out += [
                (p, False) for p in self.receive_folder.iterdir()
                if p.is_file() and media.is_audio(p) and p not in self.receive_baseline
            ]
        return out

    def _run(self):
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:  # noqa: BLE001 — obserwator nie może umrzeć
                log.exception("Błąd obserwatora folderów")
            self._stop.wait(self.POLL)

    def _tick(self):
        seen = set()
        for path, move in self._candidates():
            seen.add(path)
            try:
                st = path.stat()
            except OSError:
                continue
            sig = (st.st_size, int(st.st_mtime))
            prev = self._sizes.get(path)
            self._sizes[path] = sig
            if prev != sig or st.st_size == 0:
                continue  # jeszcze się zapisuje
            if path.name.endswith((".part", ".tmp", ".crdownload")):
                continue
            if self._failed.get(path) == sig:
                continue  # już się nie udało, a plik się nie zmienił
            try:
                rec = import_file(path, move=move)
            except PermissionError:
                n = self._locked[path] = self._locked.get(path, 0) + 1
                if n >= self.LOCKED_TRIES:
                    log.warning("Pomijam %s: plik wciąż zablokowany przez inny program", path.name)
                    self._failed[path] = sig
                    self._locked.pop(path, None)
                continue
            except Exception:  # noqa: BLE001 — jeden zły plik nie może zatrzymać reszty ani wracać co 3 s
                log.exception("Nie udało się zaimportować %s — spróbuję ponownie, gdy plik się zmieni", path.name)
                self._failed[path] = sig
                continue
            self._locked.pop(path, None)
            self._failed.pop(path, None)
            self._sizes.pop(path, None)
            if not move:
                self.receive_baseline.add(path)
                self.received.append(rec.get("original_name", path.name))
        for d in (self._sizes, self._failed, self._locked):
            for p in list(d):
                if p not in seen:
                    d.pop(p, None)


watcher = FolderWatcher()
