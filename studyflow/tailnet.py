"""Strony w sieci Tailscale (tailnet), na telefonie:
- `site` — strona nauki: spis treści, przedmioty, lekcje, materiały (tylko odczyt plików);
- `panel` — panel sterowania: budzenie rozmów Claude z Remote Control dla przedmiotów (remote_panel.py).

Bezpieczeństwo (strona nauki; panel ma własne zasady w remote_panel.py):
- osobny, prosty serwer TYLKO do odczytu plików strony (bez API panelu, które np. otwiera terminale),
  słucha wyłącznie na 127.0.0.1;
- `tailscale serve` (nie `funnel`) udostępnia go tylko urządzeniom w Twoim tailnecie, przez HTTPS;
- pliki wewnętrzne (studyflow.json, .studyflow/, .claude/, materialy/.tekst/, …) nie są wydawane.

Działa, dopóki okno projektu jest otwarte; po zamknięciu adres jest wyłączany. Włączenie jest zapisane
w ustawieniach projektu (tailnet_site / tailnet_panel), więc przy następnym starcie włącza się samo.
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


def project_port(pid: str, key: str = "tailnet_port") -> int:
    """Stały port HTTPS projektu w tailnecie (zapamiętany w konfiguracji aplikacji).
    key: "tailnet_port" — strona nauki, "tailnet_panel_port" — panel sterowania."""
    from .config import load_config, save_config  # noqa: PLC0415
    cfg = load_config()
    proj = cfg.project(pid) or {}
    if proj.get(key):
        return int(proj[key])
    taken = {int(p[k]) for p in cfg.projects for k in PORT_KEYS if p.get(k)} | set(_serve_ports())
    port = FIRST_PORT
    while port in taken or port == 443:
        port += 1
    if proj:
        proj[key] = port
        save_config(cfg)
    return port


def owner_login(st: dict) -> str:
    """Login (e-mail) właściciela tego komputera w Tailscale — z `tailscale status --json`."""
    uid = (st.get("Self") or {}).get("UserID")
    user = (st.get("User") or {}).get(str(uid)) or {}
    return user.get("LoginName") or ""


class Share:
    """Jedna strona udostępniona w tailnecie: lokalny serwer (127.0.0.1) + `tailscale serve` na stałym porcie.

    Dwie niezależne: `site` (strona nauki, tylko odczyt plików) i `panel` (panel sterowania — remote_panel.py)."""

    def __init__(self, key: str, port_key: str, make_handler, label: str):
        self.key, self.port_key, self.make_handler, self.label = key, port_key, make_handler, label
        self._lock = threading.RLock()
        self._server: http.server.ThreadingHTTPServer | None = None
        self._root: Path | None = None
        self.owner = ""  # login właściciela w Tailscale (panel wpuszcza tylko jego)
        self._state: dict = {"active": False, "busy": False, "url": "", "error": "", "fix": "", "port": None}

    # ---------- lokalny serwer
    def _start_server(self, root: Path) -> int:
        if self._server is not None:
            if self._root == root:
                return self._server.server_address[1]
            self._stop_server()
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self.make_handler(root, self))
        self._server.daemon_threads = True
        self._root = root
        threading.Thread(target=self._server.serve_forever, name=f"tailnet-{self.key}", daemon=True).start()
        return self._server.server_address[1]

    def _stop_server(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
            self._root = None

    # ---------- stan i sterowanie
    def state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def start(self, root: Path, pid: str) -> dict:
        with self._lock:
            self._state.update(busy=True, error="", fix="")
        try:
            st = _status()
            if st.get("BackendState") != "Running":
                raise RuntimeError(f"Tailscale: {st.get('BackendState') or 'nie działa'}")
            dns = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
            if not dns:
                raise RuntimeError("Tailscale nie podał nazwy tego komputera (MagicDNS wyłączony?)")
            self.owner = owner_login(st)
            port = project_port(pid, self.port_key)
            local = self._start_server(root)
            r = _ts("serve", "--bg", f"--https={port}", f"http://127.0.0.1:{local}")
            if r.returncode != 0:
                raise RuntimeError((r.stderr or r.stdout).strip())
            url = f"https://{dns}:{port}/"
            with self._lock:
                self._state.update(active=True, url=url, port=port)
            log.info("%s w tailnecie: %s", self.label, url)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            msg, fix = explain(str(e) if not isinstance(e, subprocess.TimeoutExpired) else "Tailscale nie odpowiada")
            log.warning("Tailnet (%s): %s (%s)", self.key, msg, e)
            self._stop_server()
            with self._lock:
                self._state.update(active=False, url="", error=msg, fix=fix)
        finally:
            with self._lock:
                self._state["busy"] = False
        return self.state()

    def stop(self) -> dict:
        with self._lock:
            port = self._state.get("port")
            was_active = self._state.get("active")
            self._state.update(active=False, url="", error="", fix="")
        if port and was_active:
            try:
                _ts("serve", f"--https={port}", "off", timeout=15)
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                log.info("Nie wyłączono adresu w tailnecie: %s", e)
        self._stop_server()
        return self.state()

    def start_async(self, root: Path, pid: str) -> None:
        with self._lock:
            self._state["busy"] = True
        threading.Thread(target=self.start, args=(root, pid), name=f"tailnet-{self.key}-start", daemon=True).start()

    def restart(self, root: Path, pid: str) -> dict:
        """Przeładowanie: zdejmuje adres i lokalny serwer, potem włącza wszystko od nowa."""
        with self._lock:
            self._state["reloading"] = True
        try:
            self.stop()
            return self.start(root, pid)
        finally:
            with self._lock:
                self._state["reloading"] = False

    def restart_async(self, root: Path, pid: str) -> None:
        with self._lock:
            self._state.update(busy=True, reloading=bool(self._state.get("active")))
        threading.Thread(target=self.restart, args=(root, pid), name=f"tailnet-{self.key}-restart", daemon=True).start()


def _site_handler(root: Path, _share: Share):
    return type("Handler", (_Handler,), {"root": root})


def _panel_handler(root: Path, share: Share):
    from . import remote_panel  # noqa: PLC0415  (panel zależy od claude_tools — ładujemy go dopiero tu)
    return remote_panel.make_handler(root, share)


PORT_KEYS = ("tailnet_port", "tailnet_panel_port")
site = Share("site", "tailnet_port", _site_handler, "Strona nauki")
panel = Share("panel", "tailnet_panel_port", _panel_handler, "Panel sterowania")
SHARES = {"site": site, "panel": panel}


# zgodność: dotychczasowe wywołania dotyczą strony nauki
def state() -> dict:
    return site.state()


def start(root: Path, pid: str) -> dict:
    return site.start(root, pid)


def stop() -> dict:
    return site.stop()


def restart(root: Path, pid: str) -> dict:
    return site.restart(root, pid)


def start_async(root: Path, pid: str) -> None:
    site.start_async(root, pid)


def restart_async(root: Path, pid: str) -> None:
    site.restart_async(root, pid)


def _start_server(root: Path) -> int:
    return site._start_server(root)


def _stop_server() -> None:
    site._stop_server()
