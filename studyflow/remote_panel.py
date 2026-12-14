"""Panel sterowania w tailnecie: z telefonu budzisz rozmowy Claude z Remote Control — dla całej nauki,
całego przedmiotu albo jednej formy zajęć (np. Fizyka · Laby). Rozmowa otwiera się w oknie konsoli na tym
komputerze i od razu jest w aplikacji Claude na telefonie (Code).

Bezpieczeństwo — przycisk uruchamia proces na komputerze, więc:
- serwer słucha tylko na 127.0.0.1, z zewnątrz dostępny wyłącznie przez `tailscale serve` (HTTPS, tylko tailnet);
- każde zapytanie musi mieć nagłówek `Tailscale-User-Login` (dokleja go Tailscale) równy właścicielowi
  tego komputera w Tailscale — inni użytkownicy tailnetu i przeglądarki lokalne dostają 403;
- akcje tylko POST z JSON-em i nagłówkiem Origin tej samej strony (ochrona przed CSRF);
- tylko stałe akcje na znanych przedmiotach/formach — żadnych ścieżek ani poleceń z zapytania.
Samo obudzenie nie wysyła niczego do modelu — tokeny zużywa dopiero Twoja wiadomość w rozmowie.
"""
from __future__ import annotations

import http.server
import json
import logging
import threading
import time
import urllib.parse
from pathlib import Path

from . import claude_tools
from .config import active_project
from .store import get_store

log = logging.getLogger("studyflow.panel")

_cache: dict = {"t": 0.0, "running": set()}
_cache_lock = threading.Lock()


def _running(names: list[str], fresh: bool = False) -> set[str]:
    """Lista procesów jest wolna (PowerShell) — wynik trzymamy kilka sekund."""
    with _cache_lock:
        if not fresh and time.monotonic() - _cache["t"] < 4:
            return _cache["running"] & set(names)
    found = claude_tools.running_sessions(names)
    with _cache_lock:
        _cache.update(t=time.monotonic(), running=found)
    return found


def _invalidate() -> None:
    with _cache_lock:
        _cache["t"] = 0.0


def listing(fresh: bool = False) -> dict:
    """Przedmioty (bez archiwum) i ich formy zajęć z nazwami rozmów i stanem: działa / uśpiona."""
    store = get_store()
    data = store.snapshot()
    proj = active_project()
    root_name = claude_tools.session_name()
    subjects = []
    for s in data["subjects"]:
        if s.get("archived"):
            continue
        forms = [{"id": f["id"], "name": f["name"], "session": claude_tools.class_title(s["id"], f["id"])}
                 for f in s.get("forms") or []]
        subjects.append({"id": s["id"], "name": s["name"], "color": s.get("color") or "#8a8f99",
                         "session": claude_tools.subject_title(s["id"]), "forms": forms})
    names = [root_name] + [x["session"] for s in subjects for x in [s, *s["forms"]]]
    running = _running(names, fresh)
    for s in subjects:
        s["running"] = s["session"] in running
        for f in s["forms"]:
            f["running"] = f["session"] in running
    return {"project": proj["name"] if proj else "StudyFlow", "claude": bool(claude_tools.claude_exe()),
            "gemini": store.settings.get("ai_provider") == "gemini",
            "root": {"session": root_name, "running": root_name in running}, "subjects": subjects}


def wake(subject: str | None, kind: str | None) -> dict:
    """Budzi rozmowę: cała nauka (bez subject), przedmiot (bez kind) albo jedna forma zajęć."""
    store = get_store()
    if subject and not store.subject(subject):
        raise ValueError("Nie ma takiego przedmiotu")
    if subject and kind and not store.has_form(subject, kind):
        raise ValueError("Nie ma takich zajęć")
    name = (claude_tools.class_title(subject, kind) if subject and kind
            else claude_tools.subject_title(subject) if subject else claude_tools.session_name())
    if claude_tools.remote_running(name):
        return {"ok": True, "already": True, "name": name}
    try:
        if subject and kind:
            out = claude_tools.open_terminal(subject, kind)
        elif subject:
            out = claude_tools.open_subject_terminal(subject)
        else:
            out = claude_tools.open_root_chat()
    except RuntimeError as e:
        raise ValueError(str(e)) from None
    _invalidate()
    return {"ok": True, "already": False, "name": out["name"]}


def authorized(login: str, owner: str) -> bool:
    return bool(login) and bool(owner) and login.strip().casefold() == owner.strip().casefold()


def same_origin(origin: str, host: str) -> bool:
    if not origin or not host:
        return False
    o = urllib.parse.urlsplit(origin)
    return o.scheme in ("https", "http") and o.netloc.casefold() == host.strip().casefold()


class PanelHandler(http.server.BaseHTTPRequestHandler):
    share = None  # tailnet.Share — z niego login właściciela

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _allowed(self) -> bool:
        login = self.headers.get("Tailscale-User-Login", "")
        if authorized(login, getattr(self.share, "owner", "")):
            return True
        log.warning("Panel sterowania: odmowa dla %r", login or "(brak loginu Tailscale)")
        msg = ("Panel sterowania StudyFlow jest dostępny tylko dla właściciela tego komputera w Tailscale, "
               "przez adres w tailnecie.")
        if self.path.startswith("/api/"):
            self._json(403, {"detail": msg})
        else:
            self._send(403, _page_403(msg).encode("utf-8"), "text/html; charset=utf-8")
        return False

    def do_GET(self):  # noqa: N802
        if not self._allowed():
            return
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/list":
            self._json(200, listing(fresh="fresh" in self.path))
        else:
            self._json(404, {"detail": "Nie ma takiej strony"})

    def do_POST(self):  # noqa: N802
        if not self._allowed():
            return
        if not same_origin(self.headers.get("Origin", ""), self.headers.get("Host", "")) or \
                not self.headers.get("Content-Type", "").startswith("application/json"):
            self._json(403, {"detail": "Zabronione"})
            return
        if urllib.parse.urlsplit(self.path).path != "/api/wake":
            self._json(404, {"detail": "Nie ma takiej akcji"})
            return
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            item = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(item, dict):
                raise ValueError("Zły format")
            out = wake(str(item.get("subject") or "") or None, str(item.get("kind") or "") or None)
        except (ValueError, json.JSONDecodeError) as e:
            self._json(400, {"detail": str(e)})
            return
        log.info("Panel sterowania: %s „%s” (%s)", "już działa" if out["already"] else "obudzono", out["name"],
                 self.headers.get("Tailscale-User-Login", ""))
        self._json(200, out)

    def log_message(self, *args):
        pass


def make_handler(_root: Path, share) -> type:
    return type("Handler", (PanelHandler,), {"share": share})


def _page_403(msg: str) -> str:
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>StudyFlow</title><body style='font:16px system-ui;padding:24px;max-width:520px'>"
            f"<h2>Brak dostępu</h2><p>{msg}</p></body>")


PAGE = r"""<!doctype html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="theme-color" content="#4f5fe0">
<title>Panel sterowania · StudyFlow</title>
<style>
:root { --bg:#f6f5f1; --surface:#fff; --ink:#1e2026; --muted:#6e717a; --line:#e6e3db; --accent:#4f5fe0; --accent-soft:#eceefd;
  --ok:#2f8558; --ok-soft:#e4f3ea; --bad:#b3362b; }
@media (prefers-color-scheme: dark) { :root { --bg:#17181c; --surface:#1f2126; --ink:#ececef; --muted:#9a9ea8; --line:#2c2f36;
  --accent:#8b95ff; --accent-soft:#272a45; --ok:#5fc48c; --ok-soft:#1d3327; --bad:#ff8378; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  padding: max(16px, env(safe-area-inset-top)) 16px 40px; }
main { max-width: 640px; margin: 0 auto; }
h1 { font-size: 22px; margin: 4px 0 2px; }
.sub { color: var(--muted); margin: 0 0 18px; font-size: 14px; }
.card { background:var(--surface); border:1px solid var(--line); border-radius:14px; margin-bottom:12px; overflow:hidden; }
.row { display:flex; align-items:center; gap:10px; padding:12px 14px; border-top:1px solid var(--line); }
.row:first-child { border-top:0; }
.row.subj { background: color-mix(in srgb, var(--c) 7%, var(--surface)); }
.dot { width:10px; height:10px; border-radius:50%; background:var(--c); flex:none; }
.grow { flex:1; min-width:0; }
.name { font-weight:600; }
.form .name { font-weight:500; padding-left:20px; }
.pill { font-size:12px; font-weight:600; padding:2px 9px; border-radius:999px; background:var(--line); color:var(--muted); white-space:nowrap; }
.pill.on { background:var(--ok-soft); color:var(--ok); }
button { font:inherit; font-weight:600; font-size:14px; border:0; border-radius:10px; padding:9px 14px; cursor:pointer;
  background:var(--accent); color:#fff; white-space:nowrap; }
button.ghost { background:var(--accent-soft); color:var(--accent); }
button:disabled { opacity:.55; cursor:default; }
.top { display:flex; gap:8px; margin-bottom:14px; }
.top button { flex:1; }
#msg { position:fixed; left:16px; right:16px; bottom:max(16px, env(safe-area-inset-bottom)); max-width:608px; margin:0 auto;
  background:var(--ink); color:var(--bg); padding:12px 14px; border-radius:12px; font-size:14px; display:none; }
.note { color:var(--muted); font-size:13px; margin-top:18px; }
.err { color: var(--bad); }
</style>
</head>
<body>
<main>
  <h1>Panel sterowania</h1>
  <p class="sub" id="sub">StudyFlow</p>
  <div class="top">
    <button id="root" class="ghost" type="button">Obudź całą naukę</button>
    <button id="refresh" class="ghost" type="button">Odśwież</button>
  </div>
  <div id="list"><p class="sub">Wczytuję…</p></div>
  <p class="note">„Obudź” otwiera na komputerze rozmowę Claude z Remote Control w folderze tych zajęć. Znajdziesz ją
  w aplikacji Claude → Code pod nazwą z panelu. Samo obudzenie nie zużywa tokenów — dopiero Twoje wiadomości.
  Komputer musi być włączony, a StudyFlow otwarty.</p>
</main>
<div id="msg"></div>
<script>
"use strict";
const $ = (s) => document.querySelector(s);
const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let hideMsg;
function msg(text, ms = 5000) { const m = $("#msg"); m.textContent = text; m.style.display = "block"; clearTimeout(hideMsg); hideMsg = setTimeout(() => (m.style.display = "none"), ms); }
async function call(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || r.statusText);
  return d;
}
function row(cls, color, name, running, data) {
  return `<div class="row ${cls}" style="--c:${esc(color)}">${cls === "subj" ? '<span class="dot"></span>' : ""}
    <div class="grow"><div class="name">${esc(name)}</div></div>
    <span class="pill ${running ? "on" : ""}">${running ? "działa" : "uśpiona"}</span>
    <button type="button" ${running ? 'class="ghost"' : ""} data-wake='${esc(JSON.stringify(data))}'>${running ? "Działa" : "Obudź"}</button></div>`;
}
function render(d) {
  $("#sub").textContent = d.project + (d.gemini ? " · projekt używa Gemini — rozmowy z telefonu działają tylko z Claude"
    : d.claude ? "" : " · na komputerze nie znaleziono Claude Code");
  $("#root").textContent = d.root.running ? "Cała nauka · działa" : "Obudź całą naukę";
  $("#root").dataset.wake = "{}";
  if (!d.subjects.length) { $("#list").innerHTML = '<p class="sub">Nie ma jeszcze przedmiotów.</p>'; return; }
  $("#list").innerHTML = d.subjects.map((s) => `<div class="card">${row("subj", s.color, s.name + " · cały przedmiot", s.running, { subject: s.id })}${
    s.forms.map((f) => row("form", s.color, f.name, f.running, { subject: s.id, kind: f.id })).join("")}</div>`).join("");
}
async function load(fresh) {
  try { render(await call("/api/list" + (fresh ? "?fresh=1" : ""))); }
  catch (e) { $("#list").innerHTML = `<p class="sub err">${esc(e.message)}</p>`; }
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-wake]");
  if (!b) return;
  b.disabled = true;
  try {
    const r = await call("/api/wake", JSON.parse(b.dataset.wake || "{}"));
    msg(r.already ? `„${r.name}” już działa — otwórz ją w aplikacji Claude → Code.` : `Budzę „${r.name}”. Za chwilę pojawi się w aplikacji Claude → Code.`, 7000);
    setTimeout(() => load(true), r.already ? 0 : 5000);
  } catch (err) { msg(err.message, 7000); }
  finally { b.disabled = false; }
});
$("#refresh").addEventListener("click", () => load(true));
load(false);
setInterval(() => document.visibilityState === "visible" && load(false), 20000);
</script>
</body>
</html>
"""
