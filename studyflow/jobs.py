"""Zadania w tle: transkrypcje (kolejka, jedno naraz — GPU), lekcje Claude (równolegle),
instalacja silnika i pobieranie modeli."""
from __future__ import annotations

import json
import os
import logging
import queue
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import engine
from .config import LOCAL_DIR, MODELS_DIR
from .media import NO_WINDOW
from .store import get_store, new_id

log = logging.getLogger("studyflow.jobs")


class Job:
    def __init__(self, kind: str, title: str, meta: dict | None = None):
        self.id = new_id()
        self.kind = kind
        self.title = title
        self.meta = meta or {}
        self.status = "queued"       # queued | running | done | error | cancelled
        self.progress: float | None = 0.0
        self.stage = "W kolejce"
        self.lines: list[str] = []
        self.result: dict = {}
        self.created = time.time()
        self.started: float | None = None
        self.finished: float | None = None
        self.proc: subprocess.Popen | None = None
        self._log_file: Path | None = None
        self._history_file: Path | None = None
        # etapy z czasami: [{"name", "start", "end"}] — „pobieranie 5 min, transkrypcja 3 min”
        self.phases: list[dict] = []

    def set_stage(self, stage: str, phase: bool = True):
        """Ustawia opis etapu; gdy `phase`, zmiana nazwy zamyka poprzedni etap i zaczyna nowy (z czasem)."""
        self.stage = stage
        if not phase or (self.phases and self.phases[-1]["name"] == stage):
            return
        now = time.time()
        if self.phases and self.phases[-1]["end"] is None:
            self.phases[-1]["end"] = now
        self.phases.append({"name": stage, "start": now, "end": None})

    def close_phases(self, at: float | None = None):
        if self.phases and self.phases[-1]["end"] is None:
            self.phases[-1]["end"] = at or time.time()

    def timings(self) -> dict:
        """Ile czekało w kolejce, ile trwało i ile zajęły poszczególne etapy (sekundy)."""
        end = self.finished or time.time()
        out = {"wait": round((self.started or end) - self.created, 1) if self.started or self.finished else None,
               "took": round(end - self.started, 1) if self.started else None, "phases": []}
        for ph in self.phases:
            out["phases"].append({"name": ph["name"], "secs": round((ph["end"] or end) - ph["start"], 1)})
        return out

    def log(self, line: str):
        line = line.rstrip()
        if not line:
            return
        self.lines.append(line)
        if len(self.lines) > 300:
            self.lines = self.lines[-300:]
        if self._log_file:
            with self._log_file.open("a", encoding="utf-8") as f:
                f.write(line + "\n")

    def to_dict(self, with_lines: bool = False) -> dict:
        d = {
            "id": self.id, "kind": self.kind, "title": self.title, "meta": self.meta,
            "status": self.status, "progress": self.progress, "stage": self.stage,
            "result": self.result, "created": self.created, "started": self.started,
            "finished": self.finished, "last": self.lines[-1] if self.lines else "",
            "timings": self.timings(),
        }
        if with_lines:
            d["lines"] = self.lines
        return d


_jobs: dict[str, Job] = {}
_jobs_lock = threading.Lock()
_tq: "queue.Queue[str]" = queue.Queue()
_on_change: list[Callable[[], None]] = []
_on_finish: list[Callable[["Job"], None]] = []


def on_change(fn: Callable[[], None]):
    _on_change.append(fn)


def on_finish(fn: Callable[["Job"], None]):
    """fn(job) po zakończeniu zadania (gotowe, błąd albo anulowane) — np. auto-lekcje, powiadomienia."""
    if fn not in _on_finish:
        _on_finish.append(fn)


def _changed():
    for fn in _on_change:
        try:
            fn()
        except Exception:  # noqa: BLE001
            log.exception("on_change")


def _register(job: Job) -> Job:
    store = get_store()
    job._log_file = store.root / ".studyflow" / "logs" / f"{datetime.now():%Y%m%d-%H%M%S}-{job.kind}-{job.id}.log"
    job._history_file = history_file(store.root)
    with _jobs_lock:
        _jobs[job.id] = job
    return job


HISTORY_FILE = "historia_zadan.jsonl"
HISTORY_KEEP = 2000  # tyle ostatnich zadań trzymamy w pliku historii


def history_file(root: Path) -> Path:
    return root / ".studyflow" / HISTORY_FILE


def _save_history(job: Job):
    """Dopisuje zakończone zadanie do historii projektu (co, kiedy, ile trwało — także po restarcie)."""
    if not job._history_file:
        return
    res = {k: v for k, v in (job.result or {}).items() if k in ("cost_usd", "tokens", "provider", "turns", "language", "speakers")}
    rec = {"id": job.id, "kind": job.kind, "title": job.title, "meta": job.meta, "status": job.status,
           "created": job.created, "started": job.started, "finished": job.finished,
           "timings": job.timings(), "result": res, "error": job.stage if job.status == "error" else None}
    try:
        job._history_file.parent.mkdir(parents=True, exist_ok=True)
        with job._history_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        _trim_history(job._history_file)
    except OSError:
        log.exception("Historia zadań")


def _trim_history(path: Path):
    try:
        if path.stat().st_size < 4_000_000:
            return
        lines = path.read_text(encoding="utf-8").splitlines()[-HISTORY_KEEP:]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def read_history(root: Path, limit: int = 200) -> list[dict]:
    """Ostatnie zadania z historii, najnowsze pierwsze."""
    path = history_file(root)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
        if len(out) >= limit:
            break
    return out


def list_jobs() -> list[dict]:
    with _jobs_lock:
        jobs = sorted(_jobs.values(), key=lambda j: j.created, reverse=True)
    return [j.to_dict() for j in jobs[:50]]


def get_job(jid: str) -> Job | None:
    return _jobs.get(jid)


def cancel(jid: str) -> bool:
    job = _jobs.get(jid)
    if not job or job.status not in ("queued", "running"):
        return False
    job.status = "cancelled"
    job.stage = "Anulowano"
    if job.proc and job.proc.poll() is None:
        job.proc.terminate()
    if job.kind == "transcribe":
        rid = job.meta.get("recording")
        if rid:
            get_store().update_recording(rid, status="ready")
    return True


def _run_proc(job: Job, cmd: list[str], cwd: Path | None = None, env: dict | None = None,
              on_line: Callable[[str], None] | None = None, stdin_text: str | None = None) -> int:
    job.log("$ " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    job.proc = subprocess.Popen(
        cmd, cwd=str(cwd) if cwd else None, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=NO_WINDOW,
    )
    if stdin_text is not None:
        assert job.proc.stdin
        job.proc.stdin.write(stdin_text)
        job.proc.stdin.close()
    assert job.proc.stdout
    for line in job.proc.stdout:
        if on_line:
            on_line(line)
        else:
            job.log(line)
    return job.proc.wait()


# ------------------------------------------------------------------ transkrypcja

def enqueue_transcription(rid: str) -> Job | None:
    store = get_store()
    rec = store.recording(rid)
    if not rec or not rec.get("subject"):
        return None
    with _jobs_lock:
        for j in _jobs.values():
            if j.kind == "transcribe" and j.meta.get("recording") == rid and j.status in ("queued", "running"):
                return j
    subj = store.subject(rec["subject"]) or {"name": rec["subject"]}
    title = f"Transkrypcja: {subj['name']} – {get_store().form_name(rec['subject'], rec['kind'])} ({(rec.get('start') or '')[:16].replace('T', ' ')})"
    job = _register(Job("transcribe", title, {"recording": rid}))
    store.update_recording(rid, status="queued", error=None)
    _tq.put(job.id)
    _changed()
    return job


@contextmanager
def gpu_lock(job: Job):
    """Jedna transkrypcja naraz na całym komputerze — także gdy otwartych jest kilka projektów
    (każdy w swoim procesie). Karta graficzna nie zmieści dwóch modeli large-v3."""
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    f = open(LOCAL_DIR / "transkrypcja.lock", "a+b")  # noqa: SIM115
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt  # noqa: PLC0415
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl  # noqa: PLC0415
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if job.status == "cancelled":
                    raise RuntimeError("Anulowano") from None
                if job.stage != "Czeka na transkrypcję w innym projekcie":
                    job.set_stage("Czeka na transkrypcję w innym projekcie")
                    job.progress = None
                    _changed()
                time.sleep(3)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt  # noqa: PLC0415
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        f.close()


def _transcribe(job: Job):
    store = get_store()
    rid = job.meta["recording"]
    rec = store.recording(rid)
    if not rec:
        raise RuntimeError("Nagranie zniknęło")
    if not engine.engine_python().exists():
        raise RuntimeError("Silnik transkrypcji nie jest zainstalowany (Ustawienia → Rozpoznawanie mowy)")
    st = store.settings
    eng = st["engine"]
    model = eng.get("model", "large-v3")
    if model not in engine.downloaded_models():
        raise RuntimeError(f"Model {model} nie jest pobrany (Ustawienia → Rozpoznawanie mowy → Pobierz model)")
    subj = store.subject(rec["subject"]) or {"name": rec["subject"], "glossary": ""}
    lang = store.effective_lang(rec["subject"])
    start = datetime.fromisoformat(rec["start"])
    name = f"{start:%Y-%m-%d_%H%M}_{rec['kind']}"
    outdir = store.class_dir(rec["subject"], rec["kind"]) / "transkrypcje"
    form = store.form_name(rec["subject"], rec["kind"])
    title = f"{subj['name']} — {form}, {start:%d.%m.%Y %H:%M}"
    glossary = " ".join((subj.get("glossary") or "").split())
    prompt = f"{subj['name']} {form.lower()}. {glossary}".strip()[:600]

    cmd = engine.worker_cmd(
        "transcribe", "--input", str(store.root / rec["file"]), "--outdir", str(outdir),
        "--name", name, "--title", title, "--model", model, "--models-dir", str(MODELS_DIR),
        "--language", lang["class_language"], "--device", eng.get("device", "auto"),
        "--batch-size", str(eng.get("batch_size", 8)), "--prompt", prompt,
        "--hotwords", glossary[:300],
    )
    if eng.get("diarize", True):
        cmd.append("--diarize")
    if eng.get("denoise", True):
        cmd.append("--denoise")

    done: dict = {}

    def on_line(line: str):
        if line.startswith("@@"):
            try:
                ev = json.loads(line[2:])
            except json.JSONDecodeError:
                job.log(line)
                return
            t = ev.get("type")
            if t == "progress":
                job.progress = float(ev.get("progress", 0))
                job.set_stage(ev.get("stage", job.stage))
            elif t == "warning":
                job.log("⚠ " + ev.get("message", ""))
            elif t == "error":
                job.log("✖ " + ev.get("message", ""))
                done["error"] = ev.get("message")
            elif t == "done":
                done.update(ev)
        else:
            job.log(line)

    with gpu_lock(job):
        store.update_recording(rid, status="transcribing")
        _changed()
        code = _run_proc(job, cmd, env=engine.worker_env(), on_line=on_line)
    if job.status == "cancelled":
        return
    if code != 0 or "md" not in done:
        raise RuntimeError(done.get("error") or f"Proces transkrypcji zakończył się kodem {code}")
    md = Path(done["md"])
    job.result = done
    job.close_phases()
    t = job.timings()
    t["took"] = round(time.time() - (job.started or time.time()), 1)
    store.update_recording(rid, status="done", transcript=store.rel(md), error=None,
                           language=done.get("language"), speakers=done.get("speakers"),
                           timings={**t, "finished": time.time()})


def _transcription_loop():
    while True:
        jid = _tq.get()
        job = _jobs.get(jid)
        if not job or job.status == "cancelled":
            continue
        _execute(job, _transcribe, on_error=lambda e: get_store().update_recording(
            job.meta["recording"], status="error", error=str(e)))


def _execute(job: Job, fn: Callable[[Job], None], on_error: Callable[[Exception], None] | None = None):
    job.status = "running"
    job.started = time.time()
    job.stage = "Start"
    _changed()
    try:
        fn(job)
        if job.status != "cancelled":
            job.status = "done"
            job.progress = 1.0
            job.stage = "Gotowe"
    except Exception as e:  # noqa: BLE001
        log.exception("Zadanie %s", job.title)
        job.status = "error"
        job.stage = f"Błąd: {e}"
        job.log(f"✖ {e}")
        if on_error:
            on_error(e)
    finally:
        job.finished = time.time()
        job.close_phases(job.finished)
        job.proc = None
        _save_history(job)
        _changed()
        for fn in list(_on_finish):
            try:
                fn(job)
            except Exception:  # noqa: BLE001
                log.exception("on_finish")


def start_background(job: Job, fn: Callable[[Job], None]) -> Job:
    threading.Thread(target=_execute, args=(job, fn), name=f"job-{job.id}", daemon=True).start()
    _changed()
    return job


def start_workers():
    threading.Thread(target=_transcription_loop, name="transcriber", daemon=True).start()
    # nagrania, które czekały przy poprzednim zamknięciu aplikacji
    store = get_store()
    for r in store.snapshot()["recordings"]:
        if r.get("status") in ("queued", "transcribing"):
            store.update_recording(r["id"], status="ready")
            if store.settings.get("auto_transcribe"):
                enqueue_transcription(r["id"])


# ------------------------------------------------------------------ silnik

def install_engine(variant: str) -> Job:
    job = _register(Job("engine", f"Instalacja silnika transkrypcji ({variant.upper()})", {"variant": variant}))

    def run(job: Job):
        steps = engine.install_steps(variant)
        for i, (desc, cmd) in enumerate(steps):
            job.set_stage(desc)
            job.progress = i / (len(steps) + 1)
            _changed()
            if cmd[0] == "@venv":
                uv, venv = cmd[1], cmd[2]
                py = engine.find_python312(uv)
                cmd = [uv, "venv", venv, "--python", py, "--allow-existing"]
            code = _run_proc(job, cmd)
            if job.status == "cancelled":
                return
            if code != 0 and i > 0:
                raise RuntimeError(f"Krok „{desc}” nie powiódł się (kod {code})")
        job.stage = "Sprawdzanie silnika"
        st = engine.refresh_status()
        job.result = st
        if not st.get("installed"):
            raise RuntimeError(st.get("error") or "Silnik się nie uruchamia")

    return start_background(job, run)


def download_model(model: str, diarize: bool) -> Job:
    job = _register(Job("download", f"Pobieranie modelu {model}" + (" + podział na mówców" if diarize else ""),
                        {"model": model}))

    def run(job: Job):
        cmd = engine.worker_cmd("download", "--model", model, "--models-dir", str(MODELS_DIR), "--align", "en,pl")
        if diarize:
            cmd.append("--diarize")
        err: dict = {}

        def on_line(line: str):
            if line.startswith("@@"):
                ev = json.loads(line[2:])
                if ev.get("type") == "progress":
                    job.progress = ev.get("progress", 0)
                    job.set_stage(ev.get("stage", ""))
                elif ev.get("type") == "error":
                    err["e"] = ev.get("message")
                    job.log("✖ " + ev.get("message", ""))
                elif ev.get("type") == "warning":
                    job.log("⚠ " + ev.get("message", ""))
            else:
                job.log(line)

        code = _run_proc(job, cmd, env=engine.worker_env(), on_line=on_line)
        if code != 0:
            raise RuntimeError(err.get("e") or f"kod {code}")

    return start_background(job, run)


def snapshot() -> dict[str, Any]:
    return {"jobs": list_jobs()}
