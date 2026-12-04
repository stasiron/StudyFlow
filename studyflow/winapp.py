"""StudyFlow jako „prawdziwa” aplikacja Windows (bez instalatora MSI, bez uprawnień administratora).

Dlaczego to potrzebne: okno StudyFlow należy do ogólnego procesu `pythonw.exe`. Żeby Windows traktował je
jak osobną aplikację (własna ikona na pasku zadań, „Przypnij do paska zadań”, ponowne uruchomienie
z przypiętej ikony), proces ustawia AppUserModelID, a w menu Start musi leżeć skrót z TYM SAMYM ID
— to z niego Windows bierze nazwę, ikonę i polecenie uruchomienia.

Tu jest:
- skróty .lnk z AppUserModelID (menu Start, pulpit, skróty projektów),
- wpis w Ustawienia → Aplikacje (HKCU, z odinstalowaniem),
- lista skoków (prawy klik na ikonie na pasku zadań → projekty),
- pokazanie okna innego procesu (druga próba uruchomienia).

Wszystko przez ctypes (COM), bez dodatkowych bibliotek.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import sys
import time
from datetime import date
from pathlib import Path

from . import __version__
from .config import PACKAGE_DIR

log = logging.getLogger("studyflow")

APP_ID = "StudyFlow.App"
APP_NAME = "StudyFlow"
APP_DIR = PACKAGE_DIR.parent
ICON = PACKAGE_DIR / "resources" / "icon" / "studyflow.ico"
DESCRIPTION = "StudyFlow — nauka z nagrań zajęć"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\StudyFlow"
PROTOCOL = "studyflow"  # studyflow://open?project=…&view=… — klik w powiadomienie Windows otwiera aplikację
PROTOCOL_KEY = rf"Software\Classes\{PROTOCOL}"
# Instalator (Inno Setup, installer/StudyFlow.iss): ten sam AppId co w skrypcie — jego wpis w Aplikacjach
SETUP_APP_ID = "{3C968B27-3420-4C1A-A4EA-2A24AC53A113}"
SETUP_UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{SETUP_APP_ID}_is1"
SETUP_INFO = APP_DIR / "installer.json"   # zapisuje go instalator: wersja i wybrane opcje

IS_WINDOWS = sys.platform == "win32"


# ---------------------------------------------------------------- instalator (StudyFlow-Setup.exe)
def setup_info() -> dict | None:
    """Opcje z instalatora ({version, desktop, autostart, whisper}) albo None — kopia z ZIP-a / git clone."""
    try:
        d = json.loads(SETUP_INFO.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def installed_by_setup() -> bool:
    """Kopia z instalatora: skróty, protokół i wpis w Aplikacjach należą do niego (i jego deinstalatora)."""
    return setup_info() is not None


def setup_uninstaller() -> Path | None:
    exe = APP_DIR / "unins000.exe"
    return exe if exe.exists() else None


# ---------------------------------------------------------------- ścieżki
def gui_python() -> Path:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return w if w.exists() else exe


def _shell_folder(csidl: int) -> Path:
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    return Path(buf.value)


def start_menu_dir() -> Path:
    return _shell_folder(0x0002)  # CSIDL_PROGRAMS: %APPDATA%\Microsoft\Windows\Start Menu\Programs


def desktop_dir() -> Path:
    return _shell_folder(0x0010)  # CSIDL_DESKTOPDIRECTORY (działa też z pulpitem w OneDrive)


def start_menu_shortcut() -> Path:
    return start_menu_dir() / f"{APP_NAME}.lnk"


def desktop_shortcut() -> Path:
    return desktop_dir() / f"{APP_NAME}.lnk"


def startup_shortcut() -> Path:
    """Skrót w Autostarcie (shell:startup) — StudyFlow uruchamia się po zalogowaniu do Windows."""
    return _shell_folder(0x0007) / f"{APP_NAME}.lnk"  # CSIDL_STARTUP


def autostart_project() -> str | None:
    """Projekt, który StudyFlow otwiera po zalogowaniu do Windows (None = wyłączone)."""
    if not IS_WINDOWS:
        return None
    lnk = startup_shortcut()
    try:
        mtime = lnk.stat().st_mtime_ns
    except OSError:
        return None
    if _autostart_cache.get("key") == (str(lnk), mtime):  # panel pyta o to co 2 s — skrót czytamy tylko po zmianie
        return _autostart_cache["pid"]
    try:
        args = read_shortcut(lnk)["args"].split()
    except OSError:
        return None
    pid = args[args.index("--project") + 1] if "--project" in args[:-1] else ""
    _autostart_cache.update(key=(str(lnk), mtime), pid=pid)
    return pid


_autostart_cache: dict = {}


def set_autostart(pid: str | None) -> str | None:
    """Włącza (dla projektu pid) albo wyłącza (None) uruchamianie StudyFlow po zalogowaniu.
    Jeden skrót = jeden projekt: włączenie dla tego projektu zastępuje poprzedni. Bez uprawnień administratora."""
    lnk = startup_shortcut()
    if pid:  # po zalogowaniu okno startuje schowane w zasobniku — auto-lekcje działają, nic nie wyskakuje
        write_shortcut(lnk, ["--project", pid, "--hidden"], description="StudyFlow — uruchamianie po zalogowaniu")
    else:
        lnk.unlink(missing_ok=True)
    return pid or None


# ---------------------------------------------------------------- COM przez ctypes
if IS_WINDOWS:
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                    ("r3", ctypes.c_ushort), ("val", ctypes.c_void_p), ("pad", ctypes.c_void_p)]

    _ole32 = ctypes.windll.ole32
    _ole32.CoInitializeEx.restype = ctypes.c_long
    _ole32.CoCreateInstance.restype = ctypes.HRESULT

    def _guid(s: str) -> GUID:
        g = GUID()
        ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(g))
        return g

    def _pkey(fmtid: str, pid: int) -> PROPERTYKEY:
        return PROPERTYKEY(_guid(fmtid), pid)

    CLSID_ShellLink = "{00021401-0000-0000-C000-000000000046}"
    IID_IShellLinkW = "{000214F9-0000-0000-C000-000000000046}"
    IID_IPersistFile = "{0000010B-0000-0000-C000-000000000046}"
    IID_IPropertyStore = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"
    CLSID_DestinationList = "{77F10CF0-3DB5-4966-B520-B7C54FD35ED6}"
    IID_ICustomDestinationList = "{6332DEBF-87B5-4670-90C0-5E57B408A49E}"
    CLSID_EnumerableObjectCollection = "{2D3468C1-36A7-43B6-AC24-D3F02FD9607A}"
    IID_IObjectCollection = "{5632B1A4-E38A-400A-928A-D4CD63230295}"
    IID_IObjectArray = "{92CA9DCD-5622-4BBA-A805-5E9F541BD8C9}"
    PKEY_AppUserModel_ID = ("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}", 5)
    PKEY_Title = ("{F29F85E0-4FF9-1068-AB91-08002B27B3D9}", 2)
    VT_LPWSTR = 31


def _method(ptr, index: int, *argtypes, restype=None):
    """Metoda nr `index` z tablicy wirtualnej obiektu COM `ptr`."""
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(restype or ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    return lambda *args: proto(vtbl[index])(ptr, *args)


def _release(ptr) -> None:
    if ptr:
        _method(ptr, 2, restype=ctypes.c_ulong)()


def _create(clsid: str, iid: str) -> ctypes.c_void_p:
    ptr = ctypes.c_void_p()
    _ole32.CoCreateInstance(ctypes.byref(_guid(clsid)), None, 1, ctypes.byref(_guid(iid)), ctypes.byref(ptr))
    return ptr


def _query(ptr, iid: str) -> ctypes.c_void_p:
    out = ctypes.c_void_p()
    _method(ptr, 0, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(_guid(iid)), ctypes.byref(out))
    return out


class _Com:
    """with _Com(): … — COM zainicjowany w bieżącym wątku."""

    def __enter__(self):
        self._ok = _ole32.CoInitializeEx(None, 0x2) in (0, 1)  # STA; S_OK albo S_FALSE
        return self

    def __exit__(self, *exc):
        if self._ok:
            _ole32.CoUninitialize()


def _set_string_prop(store, key: tuple[str, int], value: str) -> None:
    buf = ctypes.create_unicode_buffer(value)
    pv = PROPVARIANT(vt=VT_LPWSTR, val=ctypes.cast(buf, ctypes.c_void_p).value)
    _method(store, 6, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(_pkey(*key)), ctypes.byref(pv))


def _get_string_prop(store, key: tuple[str, int]) -> str:
    pv = PROPVARIANT()
    _method(store, 5, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(_pkey(*key)), ctypes.byref(pv))
    try:
        return ctypes.wstring_at(pv.val) if pv.vt == VT_LPWSTR and pv.val else ""
    finally:
        ctypes.oledll.ole32.PropVariantClear(ctypes.byref(pv))


def _shell_link(target: str, args: str, cwd: str, icon: str, description: str, *,
                app_id: str | None = None, title: str | None = None) -> ctypes.c_void_p:
    link = _create(CLSID_ShellLink, IID_IShellLinkW)
    w = ctypes.c_wchar_p
    _method(link, 20, w)(target)                          # SetPath
    _method(link, 11, w)(args)                            # SetArguments
    _method(link, 9, w)(cwd)                              # SetWorkingDirectory
    _method(link, 7, w)(description[:259])                # SetDescription (podpowiedź)
    _method(link, 17, w, ctypes.c_int)(icon, 0)           # SetIconLocation
    if app_id or title:
        store = _query(link, IID_IPropertyStore)
        try:
            if app_id:
                _set_string_prop(store, PKEY_AppUserModel_ID, app_id)
            if title:
                _set_string_prop(store, PKEY_Title, title)
            _method(store, 7)()                           # Commit
        finally:
            _release(store)
    return link


# ---------------------------------------------------------------- skróty
def write_shortcut(path: Path, args: list[str] | None = None, description: str = DESCRIPTION,
                   app_id: str = APP_ID) -> Path:
    """Skrót .lnk do StudyFlow z AppUserModelID (bez tego okna nie da się przypiąć do paska zadań)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    arguments = " ".join(["-m", "studyflow", *(args or [])])
    with _Com():
        link = _shell_link(str(gui_python()), arguments, str(APP_DIR), str(ICON), description, app_id=app_id)
        try:
            pf = _query(link, IID_IPersistFile)
            try:
                _method(pf, 6, ctypes.c_wchar_p, ctypes.c_int)(str(path), 1)  # Save
            finally:
                _release(pf)
        finally:
            _release(link)
    return path


def read_shortcut(path: Path) -> dict:
    """{target, args, app_id} skrótu .lnk."""
    with _Com():
        link = _create(CLSID_ShellLink, IID_IShellLinkW)
        try:
            pf = _query(link, IID_IPersistFile)
            try:
                _method(pf, 5, ctypes.c_wchar_p, ctypes.c_ulong)(str(path), 0)  # Load (STGM_READ)
            finally:
                _release(pf)
            buf = ctypes.create_unicode_buffer(1024)
            _method(link, 3, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong)(buf, 1024, None, 0x4)
            target = buf.value
            _method(link, 10, ctypes.c_wchar_p, ctypes.c_int)(buf, 1024)
            args = buf.value
            store = _query(link, IID_IPropertyStore)
            try:
                app_id = _get_string_prop(store, PKEY_AppUserModel_ID)
            finally:
                _release(store)
        finally:
            _release(link)
    return {"target": target, "args": args, "app_id": app_id}


def _is_ours(info: dict) -> bool:
    """Skrót do StudyFlow (nasz pythonw + `-m studyflow`)?"""
    try:
        same = Path(info["target"]).resolve() == gui_python().resolve()
    except OSError:
        same = False
    return same and info["args"].split()[:2] == ["-m", "studyflow"]


def our_shortcuts(folder: Path) -> list[Path]:
    out = []
    for lnk in Path(folder).glob("*.lnk"):
        try:
            if _is_ours(read_shortcut(lnk)):
                out.append(lnk)
        except OSError:
            continue
    return out


def upgrade_shortcuts(folder: Path) -> int:
    """Starsze skróty StudyFlow (np. z pulpitu) dostają AppUserModelID — inaczej grupują się źle na pasku."""
    n = 0
    for lnk in our_shortcuts(folder):
        info = read_shortcut(lnk)
        if info["app_id"] != APP_ID:
            args = info["args"].split()[2:]
            write_shortcut(lnk, args)
            n += 1
    return n


# ---------------------------------------------------------------- wpis w „Aplikacjach”
def uninstall_command() -> str:
    return f'"{gui_python()}" -m studyflow --uninstall'


def register_uninstall(key_path: str | None = None) -> None:
    key_path = key_path or UNINSTALL_KEY
    import winreg  # noqa: PLC0415
    values = {
        "DisplayName": APP_NAME,
        "DisplayVersion": __version__,
        "DisplayIcon": f"{ICON},0",
        "Publisher": APP_NAME,
        "InstallLocation": str(APP_DIR),
        "UninstallString": uninstall_command(),
        "Comments": DESCRIPTION,
    }
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE) as k:
        for name, v in values.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, v)
        winreg.SetValueEx(k, "InstallDate", 0, winreg.REG_SZ, date.today().strftime("%Y%m%d"))
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 1)


def protocol_command() -> str:
    return f'"{gui_python()}" -m studyflow --url "%1"'


def register_protocol() -> None:
    """Adres studyflow:// (HKCU, bez uprawnień administratora) — z niego korzystają powiadomienia Windows."""
    import winreg  # noqa: PLC0415
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY, 0, winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:StudyFlow")
        winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY + r"\DefaultIcon", 0, winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f"{ICON},0")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY + r"\shell\open\command", 0,
                            winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, protocol_command())


def read_protocol() -> str | None:
    import winreg  # noqa: PLC0415
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY + r"\shell\open\command") as k:
            return winreg.QueryValueEx(k, "")[0]
    except OSError:
        return None


def unregister_protocol() -> None:
    import winreg  # noqa: PLC0415
    for sub in (r"\shell\open\command", r"\shell\open", r"\shell", r"\DefaultIcon", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY + sub)
        except OSError:
            pass


def is_foreground(hwnd: int) -> bool:
    """Czy to okno jest teraz na wierzchu (użytkownik w nim pracuje)."""
    if not IS_WINDOWS or not hwnd:
        return False
    user32 = ctypes.windll.user32
    user32.GetAncestor.restype = ctypes.c_void_p
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    fg = user32.GetForegroundWindow()
    return bool(fg) and (fg == hwnd or user32.GetAncestor(ctypes.c_void_p(fg), 3) == hwnd)  # GA_ROOTOWNER


def read_uninstall(key_path: str | None = None) -> dict | None:
    key_path = key_path or UNINSTALL_KEY
    import winreg  # noqa: PLC0415
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            out, i = {}, 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(k, i)
                except OSError:
                    return out
                out[name] = value
                i += 1
    except OSError:
        return None


def unregister_uninstall(key_path: str | None = None) -> None:
    key_path = key_path or UNINSTALL_KEY
    import winreg  # noqa: PLC0415
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------- instalacja / naprawa / odinstalowanie
def install(desktop: bool = True) -> list[str]:
    """Rejestruje StudyFlow w systemie (menu Start, pulpit, Aplikacje). Zwraca opis zrobionych rzeczy."""
    done = [f"Menu Start: {write_shortcut(start_menu_shortcut())}"]
    if desktop:
        done.append(f"Pulpit: {write_shortcut(desktop_shortcut())}")
    n = upgrade_shortcuts(desktop_dir())
    if n:
        done.append(f"Zaktualizowane skróty projektów na pulpicie: {n}")
    register_uninstall()
    done.append("Ustawienia → Aplikacje: StudyFlow (z odinstalowaniem)")
    return done


def ensure_registered() -> None:
    """Przy każdym starcie: dorób brakujący albo zepsuty skrót w menu Start i wpis w Aplikacjach (np. po
    aktualizacji). Skrótu na pulpicie nie tworzy na nowo. Gdy menu Start wskazuje inną, działającą kopię
    StudyFlow (np. zainstalowaną z GitHuba obok wersji deweloperskiej), zostawiamy ją — `--install` przestawia.
    Kopia z instalatora niczego tu nie zakłada: skróty, protokół i wpis w Aplikacjach robi instalator."""
    if installed_by_setup():
        upgrade_shortcuts(desktop_dir())
        old = read_uninstall()  # wpis po dawnym instalatorze-skrypcie dla tego samego folderu → zostaje tylko nowy
        if old and old.get("InstallLocation") == str(APP_DIR):
            unregister_uninstall()
        return
    lnk = start_menu_shortcut()
    try:
        info = read_shortcut(lnk) if lnk.exists() else None
    except OSError:
        info = None
    if not info or info["app_id"] != APP_ID or not Path(info["target"]).exists():
        write_shortcut(lnk)
        log.info("Utworzono skrót w menu Start: %s", lnk)
    upgrade_shortcuts(desktop_dir())
    reg = read_uninstall()
    other = reg and reg.get("InstallLocation") not in ("", str(APP_DIR)) and Path(reg["InstallLocation"]).exists()
    setup = read_uninstall(SETUP_UNINSTALL_KEY)  # obok jest kopia z instalatora — to ona jest „tą” aplikacją
    if setup and setup.get("InstallLocation") and Path(setup["InstallLocation"]).exists():
        other = True
    if not other and (not reg or reg.get("DisplayVersion") != __version__ or reg.get("UninstallString") != uninstall_command()):
        register_uninstall()
    if not other and read_protocol() != protocol_command():
        register_protocol()


def is_installed_copy() -> bool:
    """Czy to kopia z instalatora (%LOCALAPPDATA%\\Programs) — jej folder usuwamy przy odinstalowaniu."""
    programs = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs"
    try:
        return APP_DIR.resolve().is_relative_to(programs.resolve())
    except OSError:
        return False


def remove_folder_after_exit(folder: Path) -> None:
    """Usuwa folder programu kilka sekund po zamknięciu StudyFlow (działający Python blokuje swoje pliki)."""
    import subprocess  # noqa: PLC0415
    subprocess.Popen(f'cmd /c ping -n 5 127.0.0.1 >nul & rmdir /s /q "{folder}"', cwd=os.environ.get("TEMP") or None,
                     creationflags=0x08000000 | 0x00000008, close_fds=True)  # CREATE_NO_WINDOW | DETACHED_PROCESS


def uninstall() -> list[str]:
    """Usuwa skróty StudyFlow i wpis w Aplikacjach. Dane nauki, ustawienia i folder programu zostają."""
    removed = []
    for folder in (start_menu_dir(), desktop_dir(), startup_shortcut().parent):
        for lnk in our_shortcuts(folder):
            lnk.unlink(missing_ok=True)
            removed.append(str(lnk))
    set_jump_list([])
    # wpis w Aplikacjach i studyflow:// usuwamy tylko, gdy są tej kopii — druga kopia (np. deweloperska obok
    # instalowanej) zostaje zarejestrowana
    info = read_uninstall()
    if info is not None and _same_dir(info.get("InstallLocation", ""), APP_DIR):
        unregister_uninstall()
    cmd = read_protocol() or ""
    if str(gui_python()).lower() in cmd.lower():
        unregister_protocol()
    return removed


def _same_dir(a: str, b: Path) -> bool:
    try:
        return bool(a) and Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


# ---------------------------------------------------------------- lista skoków (prawy klik na pasku zadań)
def set_jump_list(projects: list[dict]) -> None:
    """Prawy klik na ikonie StudyFlow → „Projekty”: od razu otwiera wybrany projekt."""
    with _Com():
        dl = _create(CLSID_DestinationList, IID_ICustomDestinationList)
        coll = arr = removed = None
        try:
            _method(dl, 3, ctypes.c_wchar_p)(APP_ID)                                      # SetAppID
            if not projects:
                _method(dl, 10)()                                                         # DeleteList
                return
            slots, removed = ctypes.c_uint(), ctypes.c_void_p()
            _method(dl, 4, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(            # BeginList
                ctypes.byref(slots), ctypes.byref(_guid(IID_IObjectArray)), ctypes.byref(removed))
            coll = _create(CLSID_EnumerableObjectCollection, IID_IObjectCollection)
            for p in projects[: max(int(slots.value), 1)]:
                link = _shell_link(str(gui_python()), f"-m studyflow --project {p['id']}", str(APP_DIR), str(ICON),
                                   f"Otwórz projekt {p['name']}", title=p["name"][:200])
                try:
                    _method(coll, 5, ctypes.c_void_p)(link)                               # AddObject
                finally:
                    _release(link)
            arr = _query(coll, IID_IObjectArray)
            try:
                _method(dl, 5, ctypes.c_wchar_p, ctypes.c_void_p)("Projekty", arr)        # AppendCategory
            except OSError:  # użytkownik wyłączył „ostatnio otwierane” w listach skoków → jako zadania
                _method(dl, 7, ctypes.c_void_p)(arr)                                      # AddUserTasks
            _method(dl, 8)()                                                              # CommitList
        finally:
            for p in (arr, coll, removed, dl):
                _release(p)


# ---------------------------------------------------------------- okno innego procesu
def focus_process_window(pid: int, title: str) -> bool:
    """Pokazuje (przywraca i wysuwa na wierzch) widoczne okno procesu `pid` o tytule `title`."""
    user32 = ctypes.windll.user32
    found: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            owner = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid:
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, 256)
                if buf.value == title:
                    found.append(hwnd)
                    return False
        return True

    user32.EnumWindows(WNDENUMPROC(cb), None)
    if not found:
        return False
    hwnd = ctypes.c_void_p(found[0])
    if user32.IsIconic(hwnd):
        # Tak jak kliknięcie na pasku zadań (WM_SYSCOMMAND/SC_RESTORE). Samo ShowWindow(SW_RESTORE)
        # z innego procesu przywraca ramkę, ale WebView2 zostaje puste.
        user32.SendMessageTimeoutW(hwnd, 0x0112, 0xF120, 0, 0x0002, 3000, None)
        time.sleep(0.2)
    if not user32.SetForegroundWindow(hwnd):
        # Windows nie zawsze pozwala innemu procesowi przejąć pierwszy plan — wtedy przynajmniej
        # wysuń okno nad pozostałe (na chwilę „zawsze na wierzchu”) i mrugnij przyciskiem na pasku.
        flags = 0x0001 | 0x0002 | 0x0040  # SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
        user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, flags)  # HWND_TOPMOST
        user32.SetWindowPos(hwnd, ctypes.c_void_p(-2), 0, 0, 0, 0, flags)  # HWND_NOTOPMOST
        user32.FlashWindow(hwnd, True)
    return True


def safe(fn, *args) -> None:
    """Integracja z systemem nigdy nie może zatrzymać aplikacji."""
    if not IS_WINDOWS or os.environ.get("STUDYFLOW_NO_SHELL_INTEGRATION"):
        return
    try:
        fn(*args)
    except Exception as e:  # noqa: BLE001
        log.warning("Integracja z Windows (%s): %s", getattr(fn, "__name__", fn), e)
