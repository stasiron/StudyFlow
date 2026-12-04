"""Powiadomienia Windows (prawy dolny róg ekranu, także gdy pracujesz w innej aplikacji).

Toast idzie przez PowerShell + WinRT (ToastNotificationManager) z AppUserModelID StudyFlow
(`winapp.APP_ID` — ten sam ma skrót w menu Start, więc Windows pokazuje nazwę i ikonę StudyFlow).
Klik w powiadomienie otwiera adres studyflow://… (rejestrowany w winapp.register_protocol), który pokazuje
okno projektu na właściwej stronie. Gdy toast się nie uda (np. brak skrótu w menu Start), zostaje
dymek ikony w zasobniku (tray.py).
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from typing import Callable
from urllib.parse import urlencode
from xml.sax.saxutils import escape, quoteattr

from .media import NO_WINDOW

log = logging.getLogger("studyflow.notify")

# zapasowa droga: dymek ikony w zasobniku — tray.py ustawia ją po utworzeniu ikony
fallback: Callable[[str, str], None] | None = None

_PS = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($env:STUDYFLOW_TOAST_XML)
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:STUDYFLOW_TOAST_APP).Show($toast)
"""


def open_url(project: str | None, view: str = "") -> str:
    """Adres, który po kliknięciu pokaże projekt na danym widoku (np. „czytaj/przedmioty/…/lekcja.html”)."""
    q = {k: v for k, v in (("project", project or ""), ("view", view)) if v}
    return "studyflow://open?" + urlencode(q)


def toast_xml(title: str, body: str, url: str | None = None, button: str | None = None) -> str:
    launch = f" launch={quoteattr(url)} activationType=\"protocol\"" if url else ""
    actions = (f"<actions><action content={quoteattr(button)} activationType=\"protocol\" arguments={quoteattr(url)}/>"
               "</actions>") if url and button else ""
    return (f"<toast{launch}><visual><binding template=\"ToastGeneric\">"
            f"<text>{escape(title)}</text><text>{escape(body)}</text></binding></visual>{actions}</toast>")


def _show_toast(xml: str) -> bool:
    from .winapp import APP_ID  # noqa: PLC0415
    env = os.environ.copy()
    env["STUDYFLOW_TOAST_XML"] = xml
    env["STUDYFLOW_TOAST_APP"] = APP_ID
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS],
                           env=env, capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("Toast: %s", e)
        return False
    if r.returncode != 0:
        log.info("Toast nie wyszedł: %s", (r.stderr or r.stdout).strip()[:300])
    return r.returncode == 0


def send(title: str, body: str, url: str | None = None, button: str | None = None, wait: bool = False) -> None:
    """Pokazuje powiadomienie (w tle — nie blokuje). Na innych systemach niż Windows tylko zapisuje w logu."""
    def run():
        ok = sys.platform == "win32" and _show_toast(toast_xml(title, body, url, button))
        if not ok and fallback:
            try:
                fallback(title, body)
            except Exception:  # noqa: BLE001
                log.exception("Dymek w zasobniku")
        log.info("Powiadomienie: %s — %s", title, body)

    if wait:
        run()
    else:
        threading.Thread(target=run, name="notify", daemon=True).start()
