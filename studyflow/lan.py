"""Strona nauki w sieci lokalnej (Wi-Fi w domu): telefon otwiera ją, skanując kod QR — bez Tailscale.

Bezpieczeństwo — strona ma być osiągalna wyłącznie z Twojej sieci lokalnej, nic dalej:
- ten sam serwer TYLKO do odczytu plików strony co w tailnecie (tailnet._Handler): bez API panelu,
  bez plików wewnętrznych (studyflow.json, .studyflow/, .claude/, …), bez listowania folderów;
- słucha tylko na adresie prywatnym tego komputera w sieci lokalnej (192.168.x.x / 10.x / 172.16–31.x),
  nie na 0.0.0.0 — gdy komputer ma tylko adres publiczny, strona się nie włączy;
- odpowiada tylko urządzeniom z adresów prywatnych (sieć lokalna) i z tego komputera, innym — 403;
- wymaga klucza z kodu QR (losowe 128 bitów): pierwsze wejście `/?k=…` zapisuje go w ciasteczku
  (HttpOnly, SameSite=Strict) i przekierowuje na adres bez klucza; bez klucza — 403;
- nagłówek Host musi być adresem tej strony (ochrona przed DNS rebinding);
- nic nie włącza się samo: tylko przełącznikiem, do zamknięcia okna projektu. „Nowy link” zmienia klucz —
  stare kody QR i zakładki przestają działać.
- połączenie to zwykły HTTP (bez certyfikatu), więc w sieci, którą Windows oznaczył jako PUBLICZNĄ (kawiarnia,
  akademik, hotel), strona domyślnie się NIE włącza: użytkownik musi to świadomie potwierdzić („Czy na pewno?”),
  a panel i okno z kodem QR cały czas pokazują ostrzeżenie. Tam lepiej użyć strony w Tailnet (szyfrowana).
"""
from __future__ import annotations

import errno
import hmac
import http.server
import ipaddress
import logging
import secrets
import socket
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path

from . import tailnet
from .media import NO_WINDOW

log = logging.getLogger("studyflow.lan")

FIRST_PORT = 8600  # kolejne projekty: 8601, 8602, …
COOKIE = "sf_lan"
COOKIE_DAYS = 30
WATCH_SECONDS = 30  # co tyle sprawdzamy (tanio, bez PowerShella), czy komputer nie zmienił sieci


def local_ip() -> str | None:
    """Adres tego komputera w sieci lokalnej (interfejs z trasą domyślną). UDP connect nie wysyła pakietów."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 80))  # TEST-NET-1: tylko wybór interfejsu, nic nie wychodzi
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return ip if is_lan(ip) and not ipaddress.ip_address(ip).is_loopback else None


def is_lan(ip: str) -> bool:
    """Adres z sieci lokalnej (prywatny, lokalny dla łącza albo ten komputer) — nigdy z internetu."""
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    if addr.is_loopback or addr.is_link_local:
        return True
    # is_private obejmuje też zakresy specjalne (np. dokumentacyjne) — wystarczy, że nie są globalne;
    # 100.64.0.0/10 (CGNAT, Tailscale) nie jest is_private, więc odpada
    return addr.is_private and not addr.is_global


def network_category(ip: str) -> str:
    """Jak Windows oznaczył sieć, w której jest ten adres: "Public", "Private", "DomainAuthenticated"
    albo "" (nie wiadomo / inny system)."""
    if sys.platform != "win32":
        return ""
    try:
        ip = str(ipaddress.ip_address(ip))  # tylko poprawny adres trafia do polecenia
    except ValueError:
        return ""
    cmd = f"(Get-NetIPAddress -IPAddress '{ip}' -ErrorAction Stop | Get-NetConnectionProfile).NetworkCategory"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=15, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    out = (r.stdout or "").strip().splitlines()
    return out[0].strip() if out and out[0].strip() in ("Public", "Private", "DomainAuthenticated") else ""


PUBLIC_MSG = ("Komputer jest w sieci publicznej (tak oznaczył ją Windows — np. kawiarnia, akademik, hotel). Strona "
              "lokalna używa zwykłego HTTP: inne osoby w tej sieci mogłyby podejrzeć przesyłane strony. Użyj strony "
              "w Tailnet albo włącz mimo to. Jeśli to Twoja sieć domowa, możesz ją oznaczyć jako prywatną "
              "(Ustawienia Windows → Sieć i Internet → właściwości sieci → Prywatna).")


class _Handler(tailnet._Handler):
    share: LanShare

    def _deny(self, code: int, text: str) -> None:
        body = (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                f"<title>StudyFlow</title><p style='font:16px system-ui;margin:2em'>{text}</p>").encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _authorized(self) -> bool | None:
        """True — wpuszczamy; False — odmowa (już wysłana); None — przekierowanie (już wysłane)."""
        if not is_lan(self.client_address[0]):
            self._deny(403, "Ta strona jest dostępna tylko w sieci lokalnej.")
            return False
        if (self.headers.get("Host") or "").lower() != self.share.host.lower():
            self._deny(403, "Nieprawidłowy adres strony.")
            return False
        token = self.share.token
        url = urllib.parse.urlsplit(self.path)
        given = urllib.parse.parse_qs(url.query).get("k", [""])[0]
        if given:
            if not hmac.compare_digest(given.encode(), token.encode()):
                self._deny(403, "Ten kod QR jest nieaktualny. Zeskanuj nowy kod w StudyFlow na komputerze.")
                return False
            # klucz z kodu QR → ciasteczko, a w pasku adresu (i historii) już bez klucza
            self.send_response(303)
            self.send_header("Set-Cookie", f"{COOKIE}={token}; Max-Age={COOKIE_DAYS * 86400}; Path=/; "
                                           "HttpOnly; SameSite=Strict")
            self.send_header("Location", url.path or "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        cookies = {}
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            cookies[k] = v
        if hmac.compare_digest(cookies.get(COOKIE, "").encode(), token.encode()):
            return True
        self._deny(403, "Zeskanuj kod QR w StudyFlow na komputerze (pasek boczny → Strona lokalnie).")
        return False

    def send_head(self):
        ok = self._authorized()
        if not ok:
            return None
        return super().send_head()

    def end_headers(self):
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()


class _Server(http.server.ThreadingHTTPServer):
    """Bez SO_REUSEADDR: w Windows pozwalałby innemu programowi zająć ten sam port i podsłuchiwać zapytania."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class LanShare:
    """Strona nauki w sieci lokalnej: serwer tylko do odczytu na adresie LAN tego komputera, z kluczem z kodu QR."""

    key = "local"
    label = "Strona lokalnie"

    def __init__(self):
        self._lock = threading.RLock()
        self._server: _Server | None = None
        self._stopped = threading.Event()
        self.token = ""
        self.host = ""
        self._state: dict = {"active": False, "busy": False, "url": "", "error": "", "fix": "", "port": None,
                             "network": "", "public_blocked": False}

    def state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def _bind(self, ip: str, port: int, root: Path) -> _Server:
        handler = type("Handler", (_Handler,), {"root": root, "share": self})
        return _Server((ip, port), handler)

    def start(self, root: Path, pid: str, new_token: bool = False, allow_public: bool = False) -> dict:
        from .config import load_config, save_config  # noqa: PLC0415
        with self._lock:
            self._state.update(busy=True, error="", fix="", public_blocked=False)
        try:
            self._stop_server()
            ip = local_ip()
            if not ip:
                raise RuntimeError("Ten komputer nie jest w sieci lokalnej (brak prywatnego adresu Wi-Fi/Ethernet). "
                                   "Połącz się z siecią domową albo użyj strony w Tailnet.")
            network = network_category(ip)
            with self._lock:
                self._state["network"] = network
            if network == "Public" and not allow_public:
                with self._lock:
                    self._state["public_blocked"] = True
                raise RuntimeError(PUBLIC_MSG)
            cfg = load_config()
            proj = cfg.project(pid) or {}
            # klucz i port zostają między uruchomieniami (zakładka na telefonie dalej działa), „Nowy link” je zmienia
            token = proj.get("lan_token") or ""
            if new_token or len(token) < 20:
                token = secrets.token_urlsafe(16)
            port = int(proj.get("lan_port") or 0)
            taken = {int(p["lan_port"]) for p in cfg.projects if p.get("lan_port") and p is not proj}
            candidates = ([port] if port else []) + [p for p in range(FIRST_PORT, FIRST_PORT + 50) if p not in taken]
            server = None
            for cand in candidates:
                try:
                    server = self._bind(ip, cand, root)
                    port = cand
                    break
                except OSError as e:
                    if e.errno not in (errno.EADDRINUSE, errno.EACCES, 10048, 10013):
                        raise
            if server is None:
                raise RuntimeError("Brak wolnego portu dla strony w sieci lokalnej.")
            if proj and (proj.get("lan_token") != token or proj.get("lan_port") != port):
                proj["lan_token"], proj["lan_port"] = token, port
                save_config(cfg)
            with self._lock:
                self._server, self.token, self.host = server, token, f"{ip}:{port}"
            threading.Thread(target=server.serve_forever, name="lan-site", daemon=True).start()
            threading.Thread(target=self._watch, args=(server, ip, self._stopped), name="lan-watch", daemon=True).start()
            url = f"http://{ip}:{port}/?k={token}"
            with self._lock:
                self._state.update(active=True, url=url, port=port, error="", fix="")
            log.info("Strona nauki w sieci lokalnej: http://%s:%d/ (sieć: %s)", ip, port, network or "?")
        except (RuntimeError, OSError) as e:
            log.warning("Strona lokalnie: %s", e)
            self._stop_server()
            with self._lock:
                self._state.update(active=False, url="", error=str(e)[:400])
        finally:
            with self._lock:
                self._state["busy"] = False
        return self.state()

    def _watch(self, server: _Server, ip: str, stopped: threading.Event) -> None:
        """Zmiana sieci (np. z domowej do kawiarni) → strona się wyłącza, zanim ktoś obcy ją zobaczy.
        Koniec, gdy ten serwer zostanie zatrzymany (wyłączenie, „Nowy link”, zamknięcie okna)."""
        while not stopped.wait(WATCH_SECONDS):
            with self._lock:
                if self._server is not server:
                    return
            if local_ip() != ip:
                log.info("Strona lokalnie: zmiana sieci (%s → %s) — wyłączam", ip, local_ip())
                self._stop_server()
                with self._lock:
                    self._state.update(active=False, url="", port=None, network="",
                                       error="Komputer zmienił sieć, więc strona lokalna została wyłączona. "
                                             "Włącz ją ponownie, jeśli chcesz jej używać w nowej sieci.")
                return

    def _stop_server(self) -> None:
        with self._lock:
            server, self._server = self._server, None
            self._stopped.set()
            self._stopped = threading.Event()  # nowy serwer — nowy strażnik
        if server is not None:
            server.shutdown()
            server.server_close()

    def stop(self) -> dict:
        self._stop_server()
        with self._lock:
            self._state.update(active=False, url="", error="", fix="", port=None, network="", public_blocked=False)
        return self.state()

    def start_async(self, root: Path, pid: str, new_token: bool = False, allow_public: bool = False) -> None:
        with self._lock:
            self._state.update(busy=True, public_blocked=False)
        threading.Thread(target=self.start, args=(root, pid, new_token, allow_public), name="lan-start",
                         daemon=True).start()


site = LanShare()
