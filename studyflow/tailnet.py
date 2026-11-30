"""Strona nauki w sieci Tailscale (tailnet): spis treści, przedmioty, lekcje, materiały — na telefonie.

Bezpieczeństwo:
- osobny, prosty serwer TYLKO do odczytu plików strony (bez API panelu, które np. otwiera terminale),
  słucha wyłącznie na 127.0.0.1;
- `tailscale serve` (nie `funnel`) udostępnia go tylko urządzeniom w Twoim tailnecie, przez HTTPS;
- pliki wewnętrzne (studyflow.json, .studyflow/, .claude/, materialy/.tekst/, …) nie są wydawane.

Działa, dopóki okno projektu jest otwarte; po zamknięciu adres jest wyłączany.
"""
from __future__ import annotations

import http.server
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import urllib.parse
from pathlib import Path

from .media import NO_WINDOW

log = logging.getLogger("studyflow.tailnet")

FIRST_PORT = 8443  # kolejne projekty: 8444, 8445, …
HIDDEN_DIRS = {"_wrzuc_nagrania", "inbox"}

_lock = threading.RLock()
_server: http.server.ThreadingHTTPServer | None = None
_state: dict = {"active": False, "busy": False, "url": "", "error": "", "fix": "", "port": None}


# ---------------------------------------------------------------- serwer plików (tylko odczyt)
def allowed(rel: str) -> bool:
    """Czy ścieżkę (względem folderu danych) wolno pokazać w tailnecie."""
    parts = [p for p in rel.replace("\\", "/").split("/") if p]
    if any(p.startswith(".") or p in ("..",) for p in parts):
        return False
    if parts and parts[0] in HIDDEN_DIRS:
        return False
    return not (parts and parts[-1].lower().startswith("studyflow.") and parts[-1].lower().endswith(".json"))


class _Handler(http.server.SimpleHTTPRequestHandler):
    root: Path

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(self.root), **kw)

    def _rel(self) -> str:
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        return path.lstrip("/")

    def send_head(self):
        rel = self._rel()
        if not allowed(rel):
            self.send_error(404)
            return None
        target = (self.root / rel)
        try:
            target.resolve().relative_to(self.root.resolve())
        except (ValueError, OSError):
            self.send_error(404)
            return None
        if target.is_dir():
            if rel and not self.path.split("?", 1)[0].endswith("/"):
                # przekierowanie względne — działa niezależnie od tego, jak tailscale przekaże ścieżkę
                self.send_response(301)
                self.send_header("Location", target.name + "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            if not (target / "index.html").exists():
                self.send_error(404)  # bez listowania folderów
                return None
        return super().send_head()

    def guess_type(self, path):
        t = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if t.startswith("text/") or t in ("application/javascript", "application/json", "image/svg+xml"):
            t += "; charset=utf-8"  # polskie znaki w .txt / .md na telefonie
        return t

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, *args):  # bez zaśmiecania logu każdym zapytaniem
        pass


def _start_server(root: Path) -> int:
    global _server
    if _server is not None:
        if Path(_server.RequestHandlerClass.root) == root:
            return _server.server_address[1]
        _stop_server()
    handler = type("Handler", (_Handler,), {"root": root})
    _server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    _server.daemon_threads = True
    threading.Thread(target=_server.serve_forever, name="tailnet-site", daemon=True).start()
    return _server.server_address[1]


def _stop_server() -> None:
    global _server
    if _server is not None:
        _server.shutdown()
        _server.server_close()
        _server = None


# ---------------------------------------------------------------- tailscale
def tailscale_exe() -> str | None:
    exe = shutil.which("tailscale")
    if exe:
        return exe
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base and (Path(base) / "Tailscale" / "tailscale.exe").exists():
            return str(Path(base) / "Tailscale" / "tailscale.exe")
    return None


def _ts(*args: str, timeout: float = 25) -> subprocess.CompletedProcess:
    exe = tailscale_exe()
    if not exe:
        raise RuntimeError("Nie znaleziono Tailscale. Zainstaluj go ze strony tailscale.com i zaloguj się.")
    return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW)


def _status() -> dict:
    r = _ts("status", "--json")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError((r.stderr or r.stdout or "Tailscale nie odpowiada").strip()[:300]) from None


def _serve_ports() -> dict[int, str]:
    """Porty HTTPS już używane przez `tailscale serve` → dokąd prowadzą."""
    try:
        cfg = json.loads(_ts("serve", "status", "--json").stdout or "{}")
    except (json.JSONDecodeError, RuntimeError, subprocess.TimeoutExpired):
        return {}
    out = {}
    for hostport, web in (cfg.get("Web") or {}).items():
        port = int(hostport.rsplit(":", 1)[-1])
        handler = (web.get("Handlers") or {}).get("/") or {}
        out[port] = handler.get("Proxy") or handler.get("Path") or handler.get("Text") or "?"
    for port in (cfg.get("TCP") or {}):
        out.setdefault(int(port), "?")
    return out


def explain(err: str) -> tuple[str, str]:
    """Komunikat dla użytkownika + polecenie naprawy (jeśli jest)."""
    low = err.lower()
    if "local admin" in low:
        return ("Tailscale wymaga uprawnień administratora, bo w jego konfiguracji jest ręcznie udostępniony "
                "folder (tailscale serve <folder>). Usuń to stare udostępnienie raz, jako administrator — potem "
                "StudyFlow poradzi sobie sam.", "tailscale serve reset")
    m = re.search(r"https://login\.tailscale\.com/\S+", err)
    if m or "not enabled" in low:
        return ("W Twoim tailnecie trzeba raz włączyć HTTPS/Serve (panel administracyjny Tailscale).",
                m.group(0) if m else "https://login.tailscale.com/admin/dns")
    if "logged out" in low or "needslogin" in low or "stopped" in low:
        return "Tailscale jest wyłączony albo wylogowany — włącz go i spróbuj ponownie.", ""
    return err.strip()[:400] or "Nie udało się włączyć udostępniania w Tailscale.", ""


def project_port(pid: str) -> int:
    """Stały port HTTPS projektu w tailnecie (zapamiętany w konfiguracji aplikacji)."""
    from .config import load_config, save_config  # noqa: PLC0415
    cfg = load_config()
    proj = cfg.project(pid) or {}
    if proj.get("tailnet_port"):
        return int(proj["tailnet_port"])
    taken = {int(p["tailnet_port"]) for p in cfg.projects if p.get("tailnet_port")} | set(_serve_ports())
    port = FIRST_PORT
    while port in taken or port == 443:
        port += 1
    if proj:
        proj["tailnet_port"] = port
        save_config(cfg)
    return port


def state() -> dict:
    with _lock:
        return dict(_state)


def start(root: Path, pid: str) -> dict:
    with _lock:
        _state.update(busy=True, error="", fix="")
    try:
        st = _status()
        if st.get("BackendState") != "Running":
            raise RuntimeError(f"Tailscale: {st.get('BackendState') or 'nie działa'}")
        dns = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
        if not dns:
            raise RuntimeError("Tailscale nie podał nazwy tego komputera (MagicDNS wyłączony?)")
        port = project_port(pid)
        local = _start_server(root)
        r = _ts("serve", "--bg", f"--https={port}", f"http://127.0.0.1:{local}")
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip())
        url = f"https://{dns}:{port}/"
        with _lock:
            _state.update(active=True, url=url, port=port)
        log.info("Strona nauki w tailnecie: %s", url)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        msg, fix = explain(str(e) if not isinstance(e, subprocess.TimeoutExpired) else "Tailscale nie odpowiada")
        log.warning("Tailnet: %s (%s)", msg, e)
        _stop_server()
        with _lock:
            _state.update(active=False, url="", error=msg, fix=fix)
    finally:
        with _lock:
            _state["busy"] = False
    return state()


def stop() -> dict:
    with _lock:
        port = _state.get("port")
        was_active = _state.get("active")
        _state.update(active=False, url="", error="", fix="")
    if port and was_active:
        try:
            _ts("serve", f"--https={port}", "off", timeout=15)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            log.info("Nie wyłączono adresu w tailnecie: %s", e)
    _stop_server()
    return state()


def start_async(root: Path, pid: str) -> None:
    with _lock:
        _state["busy"] = True
    threading.Thread(target=start, args=(root, pid), name="tailnet-start", daemon=True).start()


def restart(root: Path, pid: str) -> dict:
    """Przeładowanie: zdejmuje adres i lokalny serwer, potem włącza wszystko od nowa."""
    with _lock:
        _state["reloading"] = True
    try:
        stop()
        return start(root, pid)
    finally:
        with _lock:
            _state["reloading"] = False


def restart_async(root: Path, pid: str) -> None:
    with _lock:
        _state.update(busy=True, reloading=bool(_state.get("active")))
    threading.Thread(target=restart, args=(root, pid), name="tailnet-restart", daemon=True).start()
