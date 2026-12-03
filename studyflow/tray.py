"""Ikona StudyFlow w zasobniku (obok zegara): zamknięcie okna chowa aplikację, a transkrypcje i auto-lekcje
działają dalej. Menu: Otwórz · Strona nauki · Zakończ.

WinForms NotifyIcon przez pythonnet — ta sama biblioteka, na której stoi okno pywebview na Windows,
więc bez nowych zależności. Ikona żyje w wątku okna (form.Invoke).
"""
from __future__ import annotations

import logging
import threading
from typing import Callable

from .config import PACKAGE_DIR

log = logging.getLogger("studyflow.tray")

ICON = PACKAGE_DIR / "resources" / "icon" / "studyflow.ico"


class Tray:
    def __init__(self, window, title: str, items: list[tuple[str, Callable[[], None]]], on_click: Callable[[], None]):
        self.window = window
        self.title = title
        self.items = items
        self.on_click = on_click
        self.icon = None

    def _ui(self, fn):
        from System import Action  # noqa: PLC0415
        form = self.window.native
        form.Invoke(Action(fn))

    @staticmethod
    def _bg(fn):
        threading.Thread(target=fn, name="tray-action", daemon=True).start()

    def start(self) -> bool:
        try:
            import clr  # noqa: PLC0415, F401
            from System.Drawing import Icon  # noqa: PLC0415
            from System.Windows.Forms import (ContextMenuStrip, MouseButtons, NotifyIcon,  # noqa: PLC0415
                                              ToolStripMenuItem, ToolStripSeparator)
        except Exception as e:  # noqa: BLE001
            log.info("Zasobnik niedostępny: %s", e)
            return False

        def make():
            ni = NotifyIcon()
            ni.Icon = Icon(str(ICON))
            ni.Text = self.title[:63]
            menu = ContextMenuStrip()
            for label, fn in self.items:
                if label == "-":
                    menu.Items.Add(ToolStripSeparator())
                    continue
                item = ToolStripMenuItem(label)
                item.Click += lambda _s, _e, fn=fn: self._bg(fn)
                menu.Items.Add(item)
            ni.ContextMenuStrip = menu
            ni.MouseClick += lambda _s, e: self._bg(self.on_click) if e.Button == MouseButtons.Left else None
            ni.Visible = True
            self.icon = ni

        try:
            self._ui(make)
        except Exception as e:  # noqa: BLE001
            log.info("Nie utworzono ikony w zasobniku: %s", e)
            return False
        return self.icon is not None

    def balloon(self, title: str, text: str) -> None:
        if not self.icon:
            return
        from System.Windows.Forms import ToolTipIcon  # noqa: PLC0415
        self._ui(lambda: self.icon.ShowBalloonTip(6000, title, text, ToolTipIcon.Info))

    def stop(self) -> None:
        if not self.icon:
            return
        ni, self.icon = self.icon, None
        try:
            self._ui(lambda: (setattr(ni, "Visible", False), ni.Dispose()))
        except Exception:  # noqa: BLE001 — okno już zamknięte
            pass
