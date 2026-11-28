"""Start StudyFlow.

- `pythonw -m studyflow`                  → okno wyboru projektu (skrót „StudyFlow” na pulpicie)
- `pythonw -m studyflow --project <id>`   → okno konkretnego projektu (np. skrót „StudyFlow – Fizyka 2026”)
- `python -m studyflow --browser`         → panel w przeglądarce (awaryjnie, gdy okno nie działa)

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

from .config import (LOCAL_DIR, PACKAGE_DIR, add_project, default_data_dir, ensure_projects, load_config,
                     remove_project, save_config, set_active_project)

ICON = PACKAGE_DIR / "resources" / "icon" / "studyflow.ico"
ICON_PNG = PACKAGE_DIR / "static" / "icon.png"
LOG_FILE = LOCAL_DIR / "studyflow.log"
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
    if sys.platform == "win32":
        try:
            import ctypes  # noqa: PLC0415
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("StudyFlow.App")
        except Exception:  # noqa: BLE001
            pass


def _wait_ready(port: int, timeout: float = 120, thread: threading.Thread | None = None) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _port_busy(port):
            return True
        if thread is not None and not thread.is_alive():
            return False  # serwer padł przy starcie — nie ma na co czekać
        time.sleep(0.2)
    return False


def _focus(port: int) -> bool:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/window/focus", method="POST", data=b"{}",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return bool(json.loads(r.read() or b"{}").get("ok"))
    except Exception:  # noqa: BLE001
        return False


def _gui_python() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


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


def run_project_window(project: dict, port: int | None = None) -> None:
    import webview  # noqa: PLC0415

    from . import app as app_module  # noqa: PLC0415
    from . import jobs  # noqa: PLC0415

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
        f"{project['name']} — StudyFlow", f"http://127.0.0.1:{port}/", width=1320, height=860, min_size=(980, 640),
        background_color="#F6F5F1", text_select=True)

    def focus():
        try:
            window.restore()
            window.show()
            window.on_top = True
            window.on_top = False
        except Exception:  # noqa: BLE001
            pass
    app_module.window_hooks["focus"] = focus

    def on_closing():
        running = [j for j in jobs.list_jobs() if j["status"] in ("queued", "running")]
        if running:
            names = "\n".join("• " + j["title"] for j in running[:5])
            if not _message_box(f"Trwa praca:\n{names}\n\nZamknięcie okna ją przerwie (dokończysz ją później).\n"
                                "Zamknąć mimo to?", ask=True):
                return False
            for j in running:
                jobs.cancel(j["id"])
        return None

    window.events.shown += lambda: _set_window_icon(window)
    window.events.closing += on_closing
    storage = LOCAL_DIR / "webview" / project["id"]
    storage.mkdir(parents=True, exist_ok=True)
    try:
        webview.start(private_mode=False, storage_path=str(storage))
    finally:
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

    def create(self, name: str, path: str):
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
        proj = add_project(name, str(p))
        return {"project": proj}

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
        return {"project": add_project(name, str(p))}

    def rename(self, pid: str, name: str):
        cfg = load_config()
        p = cfg.project(pid)
        if p and name.strip():
            p["name"] = name.strip()
            save_config(cfg)
        return True

    def remove(self, pid: str):
        remove_project(pid)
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


def create_shortcut(name: str, args: list[str]) -> dict:
    safe = "".join(c for c in name if c not in '<>:"/\\|?*').strip()
    ps = (
        "$d=[Environment]::GetFolderPath('Desktop');"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d $env:SF_NAME));"
        "$s.TargetPath=$env:SF_TARGET;$s.Arguments=$env:SF_ARGS;$s.WorkingDirectory=$env:SF_CWD;"
        "$s.IconLocation=$env:SF_ICON;$s.Description='StudyFlow';$s.Save()"
    )
    env = {**os.environ, "SF_NAME": safe + ".lnk", "SF_TARGET": _gui_python(), "SF_ARGS": " ".join(["-m", "studyflow", *args]),
           "SF_CWD": str(APP_DIR), "SF_ICON": f"{ICON},0"}
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env, capture_output=True,
                       text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        return {"error": (r.stderr or "Nie udało się utworzyć skrótu").strip()[:300]}
    return {"ok": True, "name": safe}


def run_launcher() -> None:
    import webview  # noqa: PLC0415

    api = LauncherApi()
    html = (PACKAGE_DIR / "templates" / "launcher.html").read_text(encoding="utf-8")
    icon = base64.b64encode(ICON_PNG.read_bytes()).decode() if ICON_PNG.exists() else ""
    html = html.replace("{{ICON}}", f"data:image/png;base64,{icon}")
    window = webview.create_window("StudyFlow", html=html, js_api=api, width=820, height=640, min_size=(640, 520),
                                   background_color="#F6F5F1")
    api._window = window
    window.events.shown += lambda: _set_window_icon(window)
    storage = LOCAL_DIR / "webview" / "_start"
    storage.mkdir(parents=True, exist_ok=True)
    webview.start(private_mode=False, storage_path=str(storage))


# ---------------------------------------------------------------- start
def main():
    ap = argparse.ArgumentParser(prog="studyflow")
    ap.add_argument("--project", help="id projektu do otwarcia (bez tego: okno wyboru projektu)")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--browser", action="store_true", help="panel w przeglądarce zamiast okna aplikacji")
    ap.add_argument("--no-browser", action="store_true", help="tylko serwer (bez okna i przeglądarki)")
    args = ap.parse_args()

    _setup_logging()
    _set_app_id()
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

    if not args.project:
        run_launcher()
        return

    project = cfg.project(args.project)
    if not project:
        _message_box(f"Nie znaleziono projektu „{args.project}”. Otwieram listę projektów.")
        run_launcher()
        return
    port = running_port(project["id"])
    if port and _focus(port):
        return  # ten projekt jest już otwarty — pokazaliśmy jego okno
    if not _lock_project(project["id"]) and _wait_for_other_instance(project["id"]):
        return  # ten projekt właśnie otwiera inny proces (np. podwójne kliknięcie skrótu)
    set_active_project(project["id"])
    project["last_opened"] = datetime.now().isoformat(timespec="seconds")
    save_config(cfg)
    run_project_window(project, args.port)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        msg = traceback.format_exc()
        logging.getLogger("studyflow").error(msg)
        _message_box(f"StudyFlow nie mógł się uruchomić.\n\n{msg[-900:]}\n\nPełny log: {LOG_FILE}")
        os._exit(1)
