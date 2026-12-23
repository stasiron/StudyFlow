"""Start StudyFlow.

- `pythonw -m studyflow`                  → okno wyboru projektu (skrót „StudyFlow” na pulpicie)
- `pythonw -m studyflow --project <id>`   → okno konkretnego projektu (np. skrót „StudyFlow – Fizyka 2026”)
- `python -m studyflow --browser`         → panel w przeglądarce (awaryjnie, gdy okno nie działa)
- `pythonw -m studyflow --quit`           → zamyka wszystkie okna StudyFlow (instalator, aktualizacja)

Każdy projekt to niezależny folder nauki (własny plan, przedmioty, nagrania, lekcje, ustawienia)
i działa we własnym oknie i procesie. Serwer każdego okna słucha tylko na 127.0.0.1 — nic nie jest
wystawiane do internetu.
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from . import __version__, winapp
from .config import (CONFIG_DIR, LOCAL_DIR, PACKAGE_DIR, add_project, apply_uv_env, backup_root, default_data_dir,
                     ensure_projects, load_config, remove_project, save_config, set_active_project)

ICON = winapp.ICON
ICON_PNG = PACKAGE_DIR / "static" / "icon.png"
LOG_FILE = LOCAL_DIR / "studyflow.log"
LOG_MAX = 5 * 1024 * 1024
RUN_DIR = LOCAL_DIR / "running"
APP_DIR = PACKAGE_DIR.parent
log = logging.getLogger("studyflow")


# ---------------------------------------------------------------- pomocnicze
def _port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _setup_logging() -> None:
    """pythonw nie ma konsoli (sys.stdout = None) — wszystko idzie do pliku logu."""
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    # log rośnie z każdym uruchomieniem: powyżej LOG_MAX zaczynamy nowy (poprzedni zostaje jako studyflow.log.1).
    # Rotacja tylko przy starcie — kilka okien (procesów) pisze do jednego pliku, w trakcie nie da się go przenieść.
    try:
        if LOG_FILE.stat().st_size > LOG_MAX:
            LOG_FILE.replace(LOG_FILE.with_name(LOG_FILE.name + ".1"))
    except OSError:
        pass  # brak pliku albo używa go inne okno — spróbujemy przy następnym starcie
    handlers: list[logging.Handler] = [logging.FileHandler(LOG_FILE, encoding="utf-8")]
    if sys.stdout is None or sys.stderr is None:
        f = open(LOG_FILE, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or f
        sys.stderr = sys.stderr or f
    else:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(process)d %(name)s: %(message)s", handlers=handlers)


def _message_box(text: str, title: str = "StudyFlow", ask: bool = False) -> bool:
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415
        flags = (0x04 | 0x30) if ask else 0x40
        return ctypes.windll.user32.MessageBoxW(None, text, title, flags | 0x00010000) == 6
    print(text)
    return True


def _set_app_id() -> None:
    """Okna StudyFlow to dla Windows osobna aplikacja (a nie „pythonw.exe”): ikona na pasku zadań, przypinanie.
    Ten sam ID ma skrót w menu Start (winapp.ensure_registered) — z niego przypięta ikona uruchamia StudyFlow."""
    if sys.platform == "win32":
        try:
            import ctypes  # noqa: PLC0415
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(winapp.APP_ID)
        except Exception:  # noqa: BLE001
            pass


def _update_jump_list() -> None:
    projects = sorted(load_config().projects, key=lambda p: p.get("last_opened") or "", reverse=True)
    winapp.safe(winapp.set_jump_list, projects)


def _refresh_jump_list() -> None:
    """Prawy klik na ikonie StudyFlow na pasku zadań → lista projektów (w tle, nie blokuje okna)."""
    threading.Thread(target=_update_jump_list, name="jumplist", daemon=True).start()


def _register_in_background() -> None:
    """Skrót w menu Start + wpis w Aplikacjach, gdy ich brakuje (np. po aktualizacji), i lista skoków."""
    def run():
        winapp.safe(winapp.ensure_registered)
        _update_jump_list()
    threading.Thread(target=run, name="shell-integration", daemon=True).start()


def _wait_ready(port: int, timeout: float = 120, thread: threading.Thread | None = None) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _port_busy(port):
            return True
        if thread is not None and not thread.is_alive():
            return False  # serwer padł przy starcie — nie ma na co czekać
        time.sleep(0.2)
    return False


def _focus(port: int, view: str = "") -> bool:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/window/focus", method="POST",
                                     data=json.dumps({"view": view}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return bool(json.loads(r.read() or b"{}").get("ok"))
    except Exception:  # noqa: BLE001
        return False


def _gui_python() -> str:
    return str(winapp.gui_python())


def spawn(args: list[str]) -> None:
    """Uruchamia StudyFlow w nowym procesie (np. okno projektu z okna wyboru)."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([_gui_python(), "-m", "studyflow", *args], cwd=str(APP_DIR), creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


# ---------------------------------------------------------------- które projekty są otwarte
def _run_file(pid: str) -> Path:
    return RUN_DIR / f"{pid}.json"


_held_locks: list = []


def _lock_project(pid: str) -> bool:
    """Blokada „jeden proces na projekt” (trzymana do końca procesu).

    Dwa szybkie kliknięcia w skrót uruchamiały dwa procesy, które naraz przygotowywały folder
    projektu — jeden z nich się wywracał."""
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    f = open(RUN_DIR / f"{pid}.lock", "a+b")  # noqa: SIM115
    try:
        f.seek(0)
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _held_locks.append(f)
    return True


def _wait_for_other_instance(pid: str, timeout: float = 150) -> bool:
    """Inny proces właśnie otwiera ten projekt: pokaż jego okno, gdy wstanie.
    Zwraca True, gdy tamten przejął sprawę; False, gdy padł (blokada zwolniona — otwieramy sami)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        port = running_port(pid)
        if port and _focus(port):
            return True
        if _lock_project(pid):
            return False
        time.sleep(0.5)
    return True


def running_port(pid: str) -> int | None:
    f = _run_file(pid)
    try:
        port = int(json.loads(f.read_text(encoding="utf-8"))["port"])
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return None
    if _port_busy(port):
        return port
    f.unlink(missing_ok=True)
    return None


def _alive(pid: int) -> bool:
    if not pid:
        return False
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    import ctypes  # noqa: PLC0415
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        return k32.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0x102  # WAIT_TIMEOUT = wciąż działa
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


def _process_path(pid: int) -> str:
    """Pełna ścieżka programu procesu (Windows) albo "" (nie ma go / brak dostępu)."""
    if sys.platform != "win32" or not pid:
        return ""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buf))
        ok = k32.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, buf, ctypes.byref(size))
        return buf.value if ok else ""
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


def _is_studyflow(pid: int) -> bool:
    """Czy pod tym numerem działa NASZ Python (z folderu tej kopii StudyFlow albo ten sam co nasz).
    Plik z numerem procesu mógł zostać po awarii, a Windows daje ten numer potem innemu programowi —
    taki proces nie może zostać zamknięty ani zabity."""
    if not _alive(pid):
        return False
    if sys.platform != "win32":
        return True
    path = _process_path(pid).lower()
    if not path or Path(path).name not in ("python.exe", "pythonw.exe"):
        return False
    # .venv\Scripts\python.exe w Windows uruchamia interpreter bazowy (u kopii z instalatora:
    # %LOCALAPPDATA%\StudyFlow\python) — to jego ścieżkę widzi system
    dirs = (APP_DIR, Path(sys.executable).parent, Path(getattr(sys, "_base_executable", sys.executable)).parent,
            Path(sys.base_prefix))
    # resolve: uv trzyma Pythona za dowiązaniem (cpython-3.12-… → cpython-3.12.16-…), a system podaje prawdziwy folder
    return any(path.startswith(str(d).lower().rstrip("\\") + "\\") for d in (*dirs, *(d.resolve() for d in dirs)))


def _kill(pid: int) -> None:
    try:
        if sys.platform == "win32":
            # bez /T: instalator aktualizacji (i ten proces) jest potomkiem zamykanego okna
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=15,
                           creationflags=0x08000000)
        else:
            os.kill(pid, 9)
    except (OSError, subprocess.TimeoutExpired):
        pass


def quit_all(timeout: float = 15) -> int:
    """Zamyka wszystkie okna StudyFlow — dla instalatora, aktualizacji i deinstalatora.

    Najpierw grzecznie (POST /api/app/quit: trwające zadania są anulowane, okna zamknięte), po `timeout` s
    dobija to, co zostało. Zwraca liczbę procesów, które trzeba było dobić."""
    pids: set[int] = set()
    for f in RUN_DIR.glob("*.json") if RUN_DIR.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            port, pid = int(d["port"]), int(d.get("pid") or 0)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if pid and pid != os.getpid() and _is_studyflow(pid):
            pids.add(pid)
        if _port_busy(port):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/app/quit", method="POST", data=b"{}",
                                             headers={"Content-Type": "application/json", "X-StudyFlow-Quit": "1"})
                urllib.request.urlopen(req, timeout=3).close()
            except Exception:  # noqa: BLE001
                pass
    try:  # okno wyboru projektu nie ma serwera ani stanu do zapisania
        lp = int((RUN_DIR / f"{LAUNCHER_ID}.pid").read_text(encoding="utf-8"))
        if lp != os.getpid() and _is_studyflow(lp):
            _kill(lp)
    except (OSError, ValueError):
        pass
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and any(_is_studyflow(p) for p in pids):
        time.sleep(0.3)
    left = [p for p in pids if _is_studyflow(p)]
    for p in left:
        _kill(p)
    log.info("Zamykanie StudyFlow: %d okien, dobitych %d", len(pids), len(left))
    return len(left)


# ---------------------------------------------------------------- serwer + okno projektu
def _start_server(port: int):
    import uvicorn  # noqa: PLC0415
    config = uvicorn.Config("studyflow.app:app", host="127.0.0.1", port=port, log_level="warning", log_config=None)
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, name="server", daemon=True)
    t.start()
    return server, t


def _set_window_icon(window) -> None:
    if sys.platform != "win32" or not ICON.exists():
        return
    try:  # pywebview ustawia ikonę tylko na GTK/QT — na Windows przez WinForms
        import clr  # noqa: PLC0415, F401
        from System import Action  # noqa: PLC0415
        from System.Drawing import Icon  # noqa: PLC0415
        form = window.native
        form.Invoke(Action(lambda: setattr(form, "Icon", Icon(str(ICON)))))
    except Exception as e:  # noqa: BLE001
        log.info("Nie ustawiono ikony okna: %s", e)


def _bring_to_front(window) -> None:
    """Pokazuje okno na wierzchu. Na Windows wszystko w jednym Invoke na wątku okna: pywebview ustawia `on_top`
    (Form.TopMost) prosto z wątku, który woła — z wątku serwera/zasobnika to cudzy SetWindowPos na oknie WinForms,
    a po kliku w powiadomienie „Lekcja gotowa” okno przestało odpowiadać (7.12.2026)."""
    if sys.platform != "win32":
        window.restore()
        window.show()
        window.on_top = True
        window.on_top = False
        return
    import clr  # noqa: PLC0415, F401
    from System import Action  # noqa: PLC0415
    from System.Windows.Forms import FormWindowState  # noqa: PLC0415
    form = window.native

    def front():
        if form.WindowState == FormWindowState.Minimized:
            form.WindowState = FormWindowState.Normal
        form.Show()
        form.TopMost = True
        form.TopMost = False
        form.Activate()
    form.Invoke(Action(front))


def _hang_watchdog(window, every: float = 10, limit: int = 45) -> None:
    """Okno nie odpowiada dłużej niż `limit` s → stosy wszystkich wątków do logu (faulthandler działa bez GIL-a,
    więc zapisze je także przy zakleszczeniu). Daje ślad, gdyby okno znów się zawiesiło."""
    import faulthandler  # noqa: PLC0415
    try:
        import clr  # noqa: PLC0415, F401
        from System import Action  # noqa: PLC0415
        out = open(LOG_FILE, "a", encoding="utf-8")  # noqa: SIM115 — otwarty do końca procesu
    except Exception:  # noqa: BLE001
        return
    form = window.native

    def arm():
        faulthandler.dump_traceback_later(limit, repeat=False, file=out, exit=False)

    def loop():
        arm()
        while True:
            time.sleep(every)
            try:
                form.BeginInvoke(Action(arm))  # przestawia licznik dopiero, gdy wątek okna to wykona
            except Exception:  # noqa: BLE001 — okno zamknięte
                faulthandler.cancel_dump_traceback_later()
                return
    threading.Thread(target=loop, name="hang-watchdog", daemon=True).start()


def run_project_window(project: dict, port: int | None = None, view: str = "", hidden: bool = False,
                       updated: bool = False) -> None:
    import webview  # noqa: PLC0415

    from . import app as app_module  # noqa: PLC0415
    from . import firstrun, jobs, notify  # noqa: PLC0415
    from .store import get_store  # noqa: PLC0415
    from .tray import Tray  # noqa: PLC0415

    port = port or _free_port()
    server, thread = _start_server(port)
    if not _wait_ready(port, thread=thread):
        err = getattr(app_module, "startup_error", "")
        if err:
            raise RuntimeError(f"Serwer StudyFlow zatrzymał się przy starcie:\n{err}")
        raise RuntimeError("Serwer StudyFlow nie wystartował w 2 minuty.")
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    _run_file(project["id"]).write_text(json.dumps({"port": port, "pid": os.getpid()}), encoding="utf-8")

    window = webview.create_window(
        f"{project['name']} — StudyFlow", f"http://127.0.0.1:{port}/" + (f"#{view}" if view else ""), width=1320,
        height=860, min_size=(980, 640), background_color="#F6F5F1", text_select=True, hidden=hidden)
    state = {"quitting": False, "hidden_note": False, "hwnd": 0}

    def focus(view: str = ""):
        try:
            _bring_to_front(window)
            if view:  # np. klik w powiadomienie „Lekcja gotowa” → od razu ta lekcja
                window.evaluate_js(f"location.hash = {json.dumps('#' + view)}")
        except Exception:  # noqa: BLE001
            pass
    app_module.window_hooks["focus"] = focus

    site_win: dict = {}

    def open_site(path: str):
        """Strona nauki w drugim oknie (jedno na projekt — kolejne otwarcie tylko zmienia stronę)."""
        url = f"http://localhost:{port}/nauka/{quote(path)}"  # origin stron nauki ≠ origin panelu (app.access_check)
        w = site_win.get("w")
        if w is not None:
            try:
                w.load_url(url)
                _bring_to_front(w)
                return
            except Exception:  # noqa: BLE001 — okno zamknięte w międzyczasie
                site_win.clear()
        w = webview.create_window(f"Nauka — {project['name']}", url, width=1180, height=880, min_size=(640, 480),
                                  background_color="#F6F5F1", text_select=True)
        w.events.shown += lambda: _set_window_icon(w)
        w.events.closed += lambda: site_win.clear()
        site_win["w"] = w
    app_module.window_hooks["open_site"] = open_site

    def confirm_quit() -> bool:
        running = [j for j in jobs.list_jobs() if j["status"] in ("queued", "running")]
        if running:
            names = "\n".join("• " + j["title"] for j in running[:5])
            if not _message_box(f"Trwa praca:\n{names}\n\nZamknięcie StudyFlow ją przerwie (dokończysz ją później).\n"
                                "Zamknąć mimo to?", ask=True):
                return False
            for j in running:
                jobs.cancel(j["id"])
        return True

    tray = Tray(window, f"StudyFlow — {project['name']}", [
        ("Otwórz StudyFlow", focus),
        ("Strona nauki", lambda: open_site("index.html")),
        ("-", None),
        ("Zakończ StudyFlow", lambda: quit_app()),
    ], on_click=focus)

    def quit_app(force: bool = False):
        if force:  # instalator / aktualizacja: bez pytania, zadania wznowią się po starcie
            for j in jobs.list_jobs():
                if j["status"] in ("queued", "running"):
                    jobs.cancel(j["id"])
        elif not confirm_quit():
            return
        state["quitting"] = True
        tray.stop()
        for w in list(webview.windows):
            try:
                w.destroy()
            except Exception:  # noqa: BLE001
                pass

    app_module.window_hooks["quit"] = lambda: quit_app(force=True)

    def on_closing():
        if state["quitting"]:
            return None
        if get_store().settings.get("keep_in_tray", True) and tray.icon is not None:
            # okno do zasobnika — transkrypcje i auto-lekcje działają dalej
            threading.Thread(target=window.hide, daemon=True).start()
            if not state["hidden_note"]:
                state["hidden_note"] = True
                tray.balloon("StudyFlow działa w tle",
                             "Ikona jest przy zegarze. Pełne zamknięcie: prawy przycisk na ikonie → Zakończ.")
            return False
        if not confirm_quit():
            return False
        state["quitting"] = True
        tray.stop()
        return None

    def on_shown():
        _set_window_icon(window)
        try:
            state["hwnd"] = int(window.native.Handle.ToInt64())
        except Exception:  # noqa: BLE001
            pass
        if sys.platform == "win32" and not state.get("watchdog"):
            state["watchdog"] = True
            _hang_watchdog(window)
        if sys.platform == "win32" and tray.icon is None and tray.start():
            notify.fallback = tray.balloon
        if updated and not state.get("updated_note"):
            state["updated_note"] = True
            notify.send(f"StudyFlow zaktualizowany do {__version__} ✓", "Zobacz, co nowego.",
                        notify.open_url(project["id"], "ustawienia/o-programie"), "Co nowego")

    def setup_options():
        """Opcje z instalatora (raz): autostart dla tego projektu i instalacja rozpoznawania mowy."""
        try:
            firstrun.apply_autostart(project["id"])
            firstrun.apply_whisper(get_store())
        except Exception:  # noqa: BLE001
            log.exception("Opcje z instalatora")
    threading.Thread(target=setup_options, name="setup-options", daemon=True).start()

    def notify_finished(job):
        """Transkrypcja albo lekcja (nie auto — o tych mówi automation.py) skończyła się, a okno jest schowane
        albo pracujesz w innej aplikacji → powiadomienie Windows."""
        if job.status != "done" or job.kind not in ("transcribe", "lesson") or job.meta.get("auto"):
            return
        if not get_store().settings.get("notifications", True) or winapp.is_foreground(state["hwnd"]):
            return
        what = job.title.split(": ", 1)[-1]
        if job.kind == "transcribe":
            notify.send("Transkrypcja gotowa ✓", what, notify.open_url(project["id"], "nagrania"), "Otwórz")
        else:
            m = job.meta
            notify.send("Lekcja gotowa ✓", what, notify.open_url(project["id"], f"przedmiot/{m.get('subject')}/{m.get('kind')}"),
                        "Otwórz")
    jobs.on_finish(notify_finished)

    window.events.shown += on_shown
    window.events.closing += on_closing
    storage = LOCAL_DIR / "webview" / project["id"]
    storage.mkdir(parents=True, exist_ok=True)
    try:
        webview.start(private_mode=False, storage_path=str(storage))
    finally:
        tray.stop()
        _run_file(project["id"]).unlink(missing_ok=True)
        server.should_exit = True
        thread.join(timeout=8)


def run_browser(port: int, open_browser: bool) -> None:
    url = f"http://127.0.0.1:{port}/"
    if open_browser:
        threading.Thread(target=lambda: _wait_ready(port) and webbrowser.open(url), daemon=True).start()
    print(f"StudyFlow: {url}  (Ctrl+C albo zamknięcie okna konsoli wyłącza aplikację)")
    server, thread = _start_server(port)
    try:
        while thread.is_alive():
            thread.join(0.5)
    except KeyboardInterrupt:
        server.should_exit = True
        thread.join(timeout=8)


# ---------------------------------------------------------------- okno wyboru projektu
class LauncherApi:
    """Metody wywoływane z launcher.html (window.pywebview.api.*)."""

    def __init__(self):
        self._window = None

    def list(self):
        cfg = load_config()
        out = []
        for p in sorted(cfg.projects, key=lambda x: x.get("last_opened") or "", reverse=True):
            path = Path(p["path"]).expanduser()
            info = {"subjects": 0, "lessons": 0}
            try:
                data = json.loads((path / "studyflow.json").read_text(encoding="utf-8"))
                info["subjects"] = len(data.get("subjects", []))
                info["semester"] = (data.get("semester") or {}).get("name", "")
                info["sem_code"] = (data.get("semester") or {}).get("code", "")
            except (OSError, json.JSONDecodeError):
                pass
            out.append({**p, **info, "exists": path.exists(), "running": running_port(p["id"]) is not None})
        return out

    def open(self, pid: str):
        port = running_port(pid)
        if not (port and _focus(port)):
            spawn(["--project", pid])
        threading.Timer(0.8, self._close).start()
        return True

    def _close(self):
        try:
            self._window.destroy()
        except Exception:  # noqa: BLE001
            pass

    def suggest_path(self, name: str):
        base = default_data_dir().parent
        folder = (name or "").strip() or "Nauka"
        used = {Path(p["path"]).expanduser() for p in load_config().projects}
        candidate, i = base / folder, 2
        while candidate in used or (candidate.exists() and any(candidate.iterdir())):
            candidate, i = base / f"{folder} {i}", i + 1
        return str(candidate)

    def choose_folder(self):
        import webview  # noqa: PLC0415
        res = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return res[0] if res else None

    def create(self, name: str, path: str, sem_code: str = ""):
        name = (name or "").strip()
        if not name:
            return {"error": "Podaj nazwę projektu"}
        p = Path(path or self.suggest_path(name)).expanduser()
        if not p.is_absolute():
            return {"error": "Podaj pełną ścieżkę folderu"}
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return {"error": f"Nie można utworzyć folderu: {e}"}
        init_project_data(p, sem_code)
        proj = add_project(name, str(p))
        _refresh_jump_list()
        return {"project": proj}

    def choose_import(self):
        """„Importuj z pliku…”: wybór ZIP-a (kopia albo „Eksportuj wszystko”) i co w nim jest."""
        import webview  # noqa: PLC0415
        res = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Kopia StudyFlow (*.zip)",))
        return self.inspect_import(res[0]) if res else None

    def inspect_import(self, path: str):
        from . import backup  # noqa: PLC0415
        try:
            out = backup.inspect_zip(Path(path))
        except ValueError as e:
            return {"error": str(e)}
        safe = "".join("_" if c in '<>:"/\\|?*' else c for c in out["name"]).strip(" .")
        return {**out, "folder": self.suggest_path(safe)}

    def import_project(self, zip_path: str, name: str, path: str):
        """ZIP → nowy projekt w pustym folderze. Istniejących projektów nie rusza."""
        from . import backup  # noqa: PLC0415
        name = (name or "").strip()
        if not name:
            return {"error": "Podaj nazwę projektu"}
        dest = Path(path or "").expanduser()
        if not dest.is_absolute():
            return {"error": "Podaj pełną ścieżkę folderu"}
        try:
            out = backup.import_zip(Path(zip_path), dest)
        except (ValueError, OSError) as e:
            return {"error": str(e)}
        proj = add_project(name, str(dest))
        _refresh_jump_list()
        return {"project": proj, **out}

    def add_existing(self):
        folder = self.choose_folder()
        if not folder:
            return None
        p = Path(folder)
        name = p.name
        try:
            data = json.loads((p / "studyflow.json").read_text(encoding="utf-8"))
            name = (data.get("semester") or {}).get("name") or name
        except (OSError, json.JSONDecodeError):
            pass
        proj = add_project(name, str(p))
        _refresh_jump_list()
        return {"project": proj}

    def rename(self, pid: str, name: str):
        cfg = load_config()
        p = cfg.project(pid)
        if p and name.strip():
            p["name"] = name.strip()
            save_config(cfg)
            _refresh_jump_list()
        return True

    def remove(self, pid: str):
        remove_project(pid)
        _refresh_jump_list()
        return True

    def reveal(self, pid: str):
        p = load_config().project(pid)
        if p and Path(p["path"]).exists():
            if sys.platform == "win32":
                os.startfile(p["path"])  # noqa: S606
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p["path"]])
        return True

    def shortcut(self, pid: str):
        p = load_config().project(pid)
        if not p:
            return {"error": "Nie ma takiego projektu"}
        if sys.platform != "win32":
            return {"error": "Skróty na pulpicie działają na razie tylko w Windows"}
        return create_shortcut(f"StudyFlow – {p['name']}", ["--project", pid])


def init_project_data(folder: Path, sem_code: str) -> bool:
    """Nowy projekt zaczyna się od wybranego semestru (np. Z1). Istniejących danych nie nadpisuje."""
    from .store import initial_data, normalize_semester_code, suggest_semester  # noqa: PLC0415
    f = Path(folder) / "studyflow.json"
    code = normalize_semester_code(sem_code)
    if f.exists() or not code:
        return False
    f.write_text(json.dumps(initial_data(suggest_semester(code)), ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def create_shortcut(name: str, args: list[str]) -> dict:
    """Skrót na pulpicie (np. „StudyFlow – Fizyka”), z AppUserModelID — okno trafia pod ikonę StudyFlow na pasku."""
    safe = "".join(c for c in name if c not in '<>:"/\\|?*').strip()
    try:
        winapp.write_shortcut(winapp.desktop_dir() / f"{safe}.lnk", args, description=name)
    except OSError as e:
        return {"error": f"Nie udało się utworzyć skrótu: {e}"[:300]}
    return {"ok": True, "name": safe}


LAUNCHER_ID = "_start"
LAUNCHER_TITLE = "StudyFlow"


def _launcher_already_open(timeout: float = 20) -> bool:
    """Okno wyboru projektu jest już otwarte w innym procesie → pokaż je zamiast otwierać drugie."""
    pid_file = RUN_DIR / f"{LAUNCHER_ID}.pid"
    deadline = time.monotonic() + timeout
    while True:
        if _lock_project(LAUNCHER_ID):
            pid_file.write_text(str(os.getpid()), encoding="utf-8")
            return False
        if sys.platform != "win32" or time.monotonic() > deadline:
            return False  # nie umiemy go pokazać — lepiej drugie okno niż żadne
        try:
            pid = int(pid_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pid = 0
        if pid and winapp.focus_process_window(pid, LAUNCHER_TITLE):
            return True
        time.sleep(0.3)


def run_launcher() -> None:
    import webview  # noqa: PLC0415

    if _launcher_already_open():
        return

    api = LauncherApi()
    html = (PACKAGE_DIR / "templates" / "launcher.html").read_text(encoding="utf-8")
    icon = base64.b64encode(ICON_PNG.read_bytes()).decode() if ICON_PNG.exists() else ""
    html = html.replace("{{ICON}}", f"data:image/png;base64,{icon}")
    window = webview.create_window(LAUNCHER_TITLE, html=html, js_api=api, width=820, height=640, min_size=(640, 520),
                                   background_color="#F6F5F1")
    api._window = window
    window.events.shown += lambda: _set_window_icon(window)
    storage = LOCAL_DIR / "webview" / "_start"
    storage.mkdir(parents=True, exist_ok=True)
    webview.start(private_mode=False, storage_path=str(storage))


# ---------------------------------------------------------------- instalacja w systemie
def run_install(desktop: bool = True) -> None:
    if sys.platform != "win32":
        print("Skróty i wpis w Aplikacjach są tylko w Windows.")
        return
    for line in winapp.install(desktop=desktop):
        print("  " + line)
    _update_jump_list()


def _user_data_inside(folder: Path) -> bool:
    """Czy w folderze leżą dane użytkownika: projekt, kopie zapasowe albo ustawienia."""
    folder = folder.resolve()
    cfg = load_config()
    places = [Path(p["path"]) for p in cfg.projects] + [Path(cfg.data_dir), backup_root(), CONFIG_DIR]
    for place in places:
        try:
            place = place.expanduser().resolve()
        except OSError:
            continue
        if place == folder or folder in place.parents:
            return True
    return False


def run_uninstall(quiet: bool = False) -> None:
    if sys.platform != "win32":
        return
    if quiet:  # wołane przez deinstalator z instalatora: tylko nasze skróty, lista skoków, autostart
        removed = winapp.uninstall()
        log.info("Deinstalator: usunięte skróty %d", len(removed))
        return
    unins = winapp.setup_uninstaller()
    if winapp.installed_by_setup() and unins:  # kopia z instalatora → jego okno odinstalowania
        subprocess.Popen([str(unins)], cwd=os.environ.get("TEMP") or None, close_fds=True)
        return
    if any(running_port(p["id"]) for p in load_config().projects):
        _message_box("StudyFlow jest włączony. Zamknij wszystkie jego okna i spróbuj ponownie.")
        return
    installed = winapp.is_installed_copy()  # kopia z instalatora: usuwamy też jej folder
    if installed and _user_data_inside(APP_DIR):
        installed = False  # projekt albo kopie zapasowe w folderze programu — nie kasujemy go w całości
    folder = f"\n\nUsunę też folder programu:\n{APP_DIR}" if installed else ""
    if not _message_box("Odinstalować StudyFlow?\n\nUsunę skróty (menu Start, pulpit, skróty projektów) i wpis "
                        f"w Ustawienia → Aplikacje.{folder}\n\nTwoje projekty, nagrania, lekcje i ustawienia "
                        "ZOSTAJĄ na dysku.", ask=True):
        return
    try:
        removed = winapp.uninstall()
    except OSError as e:
        _message_box(f"Nie udało się odinstalować StudyFlow:\n{e}")
        return
    left = "" if installed else f"Folder programu możesz teraz usunąć ręcznie:\n{APP_DIR}\n\n"
    _message_box(f"StudyFlow odinstalowany (usunięte skróty: {len(removed)}).\n\n"
                 "Jeśli StudyFlow jest przypięty do paska zadań, odepnij go prawym przyciskiem.\n"
                 f"{left}Twoje dane zostały, ustawienia są w:\n{CONFIG_DIR}")
    if installed:
        winapp.remove_folder_after_exit(APP_DIR)


# ---------------------------------------------------------------- start
def main():
    ap = argparse.ArgumentParser(prog="studyflow")
    ap.add_argument("--project", help="id projektu do otwarcia (bez tego: okno wyboru projektu)")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--browser", action="store_true", help="panel w przeglądarce zamiast okna aplikacji")
    ap.add_argument("--no-browser", action="store_true", help="tylko serwer (bez okna i przeglądarki)")
    ap.add_argument("--install", action="store_true", help="skróty (menu Start, pulpit) i wpis w Aplikacjach")
    ap.add_argument("--no-desktop", action="store_true", help="przy --install: bez skrótu na pulpicie")
    ap.add_argument("--uninstall", action="store_true", help="usuń skróty i wpis w Aplikacjach (dane zostają)")
    ap.add_argument("--url", help="studyflow://open?project=…&view=… (klik w powiadomienie Windows)")
    ap.add_argument("--quiet", action="store_true", help="przy --uninstall: bez okienek (deinstalator)")
    ap.add_argument("--quit", action="store_true", help="zamknij wszystkie okna StudyFlow (instalator)")
    ap.add_argument("--hidden", action="store_true", help="okno projektu schowane w zasobniku (autostart)")
    ap.add_argument("--updated", action="store_true", help="pierwszy start po aktualizacji („co nowego”)")
    args = ap.parse_args()
    view = ""
    if args.url:
        args.project, view = parse_url(args.url)

    _setup_logging()
    _set_app_id()
    apply_uv_env()
    if args.quit:
        quit_all()
        return
    if args.install:
        run_install(desktop=not args.no_desktop)
        return
    if args.uninstall:
        run_uninstall(quiet=args.quiet)
        return
    cfg = ensure_projects()

    def pick(pid: str | None) -> dict | None:
        if pid:
            return cfg.project(pid)
        return sorted(cfg.projects, key=lambda p: p.get("last_opened") or "", reverse=True)[0]

    if args.browser or args.no_browser:
        project = pick(args.project)
        if not project:
            raise SystemExit(f"Nie ma projektu „{args.project}”")
        set_active_project(project["id"])
        port = args.port or cfg.port
        if _port_busy(port):
            if not args.no_browser:
                webbrowser.open(f"http://127.0.0.1:{port}/")
            return
        run_browser(port, open_browser=not args.no_browser)
        return

    try:
        import webview  # noqa: PLC0415, F401
    except ImportError as e:  # brak okna aplikacji na tym systemie → przeglądarka
        log.warning("Okno aplikacji niedostępne (%s) — otwieram w przeglądarce", e)
        project = pick(args.project)
        set_active_project(project["id"])
        run_browser(args.port or cfg.port, open_browser=True)
        return

    _register_in_background()
    if not args.project and args.updated:  # po aktualizacji: ostatnio otwarty projekt
        args.project = (pick(None) or {}).get("id")
    if not args.project:
        run_launcher()
        return

    project = cfg.project(args.project)
    if not project:
        _message_box(f"Nie znaleziono projektu „{args.project}”. Otwieram listę projektów.")
        run_launcher()
        return
    port = running_port(project["id"])
    if port and _focus(port, view):
        return  # ten projekt jest już otwarty — pokazaliśmy jego okno
    if not _lock_project(project["id"]) and _wait_for_other_instance(project["id"]):
        return  # ten projekt właśnie otwiera inny proces (np. podwójne kliknięcie skrótu)
    set_active_project(project["id"])
    project["last_opened"] = datetime.now().isoformat(timespec="seconds")
    save_config(cfg)
    run_project_window(project, args.port, view, hidden=args.hidden and not view, updated=args.updated)


def parse_url(url: str) -> tuple[str | None, str]:
    """studyflow://open?project=<id>&view=<widok panelu> → (id projektu, widok). Widok tylko z dozwolonych."""
    from urllib.parse import parse_qs, urlsplit  # noqa: PLC0415
    try:
        q = parse_qs(urlsplit(url).query)
    except ValueError:
        return None, ""
    pid = (q.get("project") or [""])[0].strip() or None
    view = (q.get("view") or [""])[0].strip().lstrip("#")
    if not view.split("/", 1)[0] in ("dzis", "przedmiot", "przedmioty", "nagrania", "plan", "ustawienia", "czytaj", "rozmowa"):
        view = ""
    return pid, view[:500]


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        msg = traceback.format_exc()
        logging.getLogger("studyflow").error(msg)
        _message_box(f"StudyFlow nie mógł się uruchomić.\n\n{msg[-900:]}\n\nPełny log: {LOG_FILE}")
        os._exit(1)
