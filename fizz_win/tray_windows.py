import ctypes
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Callable, Optional

IS_WINDOWS = sys.platform == "win32"


def get_startup_vbs_path() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home())
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "FizzRGB-Daemon.vbs"


def get_ui_profile_dir() -> Path:
    if IS_WINDOWS:
        appdata = os.environ.get("APPDATA") or str(Path.home())
        return Path(appdata) / "fizz-rgb" / "ui-profile"
    return Path.home() / ".config" / "fizz-rgb" / "ui-profile"


RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "00_FizzK617"
_MUTEX_HANDLE: Optional[int] = None
_UI_PROCS: list[subprocess.Popen] = []


def acquire_single_instance_mutex() -> bool:
    global _MUTEX_HANDLE
    if not IS_WINDOWS:
        return True
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    ERROR_ALREADY_EXISTS = 183
    handle = kernel32.CreateMutexW(None, False, "Local\\FizzK617RgbSingleInstance")
    if not handle:
        return True
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False
    _MUTEX_HANDLE = handle
    return True


def release_single_instance_mutex() -> None:
    global _MUTEX_HANDLE
    if IS_WINDOWS and _MUTEX_HANDLE:
        try:
            ctypes.WinDLL("kernel32", use_last_error=False).CloseHandle(_MUTEX_HANDLE)
        except Exception:
            pass
        _MUTEX_HANDLE = None


def _resolve_pythonw() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        return str(exe)
    candidate = exe.with_name("pythonw.exe")
    if candidate.exists():
        return str(candidate)
    return "pythonw.exe"


def _list_fizz_startup_files() -> list[Path]:
    if not IS_WINDOWS:
        return []
    startup_dir = get_startup_vbs_path().parent
    if not startup_dir.exists():
        return []
    matches: list[Path] = []
    for p in startup_dir.iterdir():
        if p.is_file() and "fizz" in p.name.lower():
            matches.append(p)
    return matches


def _list_fizz_run_entries() -> list[str]:
    if not IS_WINDOWS:
        return []
    import winreg

    found: list[str] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            idx = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(key, idx)
                    idx += 1
                    low_name = str(name).lower()
                    low_val = str(val).lower()
                    if "fizz" in low_name or "fizz_win" in low_val or "fizz-rgb" in low_val or "fizz-k617" in low_val:
                        found.append(str(name))
                except OSError:
                    break
    except OSError:
        pass
    return found


def cleanup_all_fizz_autostart() -> None:
    if not IS_WINDOWS:
        return
    import winreg

    for p in _list_fizz_startup_files():
        try:
            p.unlink()
        except OSError:
            pass

    names = _list_fizz_run_entries()
    if names:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
                for name in names:
                    try:
                        winreg.DeleteValue(key, name)
                    except OSError:
                        pass
        except OSError:
            pass


def dedupe_autostart_on_boot(app_dir: Optional[Path] = None) -> None:
    if not IS_WINDOWS:
        return
    files = _list_fizz_startup_files()
    entries = _list_fizz_run_entries()
    if files or len(entries) > 1 or (len(entries) == 1 and entries[0] != RUN_REG_NAME):
        set_windows_autostart(True, app_dir=app_dir)


def get_windows_autostart() -> bool:
    if not IS_WINDOWS:
        return False
    return bool(_list_fizz_run_entries() or _list_fizz_startup_files())


def set_windows_autostart(enabled: bool, app_dir: Optional[Path] = None) -> bool:
    if not IS_WINDOWS:
        return False
    import winreg

    cleanup_all_fizz_autostart()
    if enabled:
        target = app_dir or Path(__file__).resolve().parent.parent
        launcher = target / "launcher.pyw"
        pythonw = _resolve_pythonw()
        cmd = f'"{pythonw}" "{launcher}" --tray --open-ui'
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, RUN_REG_NAME, 0, winreg.REG_SZ, cmd)
        return True
    return False


def close_ui_windows() -> None:
    if not IS_WINDOWS:
        return
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=False)
    WM_CLOSE = 0x0010
    ENUM_CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    user32.EnumWindows.argtypes = [ENUM_CB, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    def callback(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip().lower()
                if "fizz k617" in title or "fizz rgb" in title:
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return True

    try:
        user32.EnumWindows(ENUM_CB(callback), 0)
    except Exception:
        pass

    for proc in list(_UI_PROCS):
        try:
            if proc.poll() is None:
                proc.terminate()
        except Exception:
            pass
    _UI_PROCS.clear()


def open_ui_window(url: str, width: int = 1100, height: int = 740) -> None:
    w = max(560, min(3840, int(width)))
    h = max(440, min(2160, int(height)))
    if IS_WINDOWS:
        profile_dir = get_ui_profile_dir()
        profile_dir.mkdir(parents=True, exist_ok=True)
        candidates = [
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("LocalAppData", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
        for exe in candidates:
            if exe.exists():
                try:
                    proc = subprocess.Popen(
                        [
                            str(exe),
                            f"--app={url}",
                            f"--window-size={w},{h}",
                            f"--user-data-dir={profile_dir}",
                            "--no-first-run",
                            "--no-default-browser-check",
                            "--disable-extensions",
                            "--disable-default-apps",
                            "--disable-sync",
                            "--disable-translate",
                            "--disable-pinch",
                            "--overscroll-history-navigation=0",
                            "--disable-features=msEdgeSidebarV2,msUndersideButton,msHubApps,msEdgeCollections,msEdgeMiniMenu,Translate",
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    _UI_PROCS.append(proc)
                    return
                except Exception:
                    pass
    try:
        webbrowser.open(url)
    except Exception:
        pass


def ask_close_preference_windows() -> str:
    if not IS_WINDOWS:
        return "exit"
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    MB_YESNO = 0x00000004
    MB_ICONQUESTION = 0x00000020
    MB_TOPMOST = 0x00040000
    IDYES = 6
    msg = (
        "Minimize Fizz K617 to the system tray?\n\n"
        "Yes: Keep lighting running in the system tray\n"
        "No: Exit Fizz K617 completely\n\n"
        "(This choice is saved. You can change it anytime in Settings.)"
    )
    res = user32.MessageBoxW(None, msg, "Fizz K617", MB_YESNO | MB_ICONQUESTION | MB_TOPMOST)
    return "tray" if res == IDYES else "exit"


class WindowsTrayIcon:
    def __init__(
        self,
        icon_path: Path,
        on_open: Callable[[], None],
        on_toggle_power: Callable[[], None],
        on_toggle_autostart: Callable[[], None],
        get_autostart: Callable[[], bool],
        on_exit: Callable[[], None],
    ) -> None:
        self._icon_path = icon_path
        self._on_open = on_open
        self._on_toggle_power = on_toggle_power
        self._on_toggle_autostart = on_toggle_autostart
        self._get_autostart = get_autostart
        self._on_exit = on_exit
        self._thread: Optional[threading.Thread] = None
        self._hwnd: Optional[int] = None
        self._running = False

    def start(self) -> bool:
        if not IS_WINDOWS:
            return False
        if self._thread and self._thread.is_alive():
            return True
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, name="fizz-tray", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._running = False
        if IS_WINDOWS and self._hwnd:
            try:
                from ctypes import wintypes
                user32 = ctypes.WinDLL("user32", use_last_error=False)
                user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                user32.PostMessageW.restype = wintypes.BOOL
                WM_CLOSE = 0x0010
                user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass

    def _run_loop(self) -> None:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        WM_DESTROY = 0x0002
        WM_CLOSE = 0x0010
        WM_COMMAND = 0x0111
        WM_USER = 0x0400
        WM_TRAY = WM_USER + 20
        WM_LBUTTONUP = 0x0202
        WM_LBUTTONDBLCLK = 0x0203
        WM_RBUTTONUP = 0x0205

        NIM_ADD = 0x00000000
        NIM_DELETE = 0x00000002
        NIF_MESSAGE = 0x00000001
        NIF_ICON = 0x00000002
        NIF_TIP = 0x00000004

        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        LR_DEFAULTSIZE = 0x00000040
        IDI_APPLICATION = 32512

        MF_STRING = 0x00000000
        MF_CHECKED = 0x00000008
        MF_SEPARATOR = 0x00000800
        TPM_LEFTALIGN = 0x0000
        TPM_BOTTOMALIGN = 0x0020
        TPM_RIGHTBUTTON = 0x0002

        ID_OPEN = 1001
        ID_POWER = 1002
        ID_AUTOSTART = 1003
        ID_EXIT = 1004

        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_longlong, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HICON),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
            ]

        class POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = ctypes.c_longlong
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL

        def show_menu(hwnd: int) -> None:
            hmenu = user32.CreatePopupMenu()
            user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN, "Open Fizz K617")
            user32.AppendMenuW(hmenu, MF_STRING, ID_POWER, "Toggle LEDs")
            auto_flags = MF_STRING | (MF_CHECKED if self._get_autostart() else 0)
            user32.AppendMenuW(hmenu, auto_flags, ID_AUTOSTART, "Start with Windows")
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, ID_EXIT, "Exit")
            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            user32.TrackPopupMenu(hmenu, TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RIGHTBUTTON, pt.x, pt.y, 0, hwnd, None)
            user32.DestroyMenu(hmenu)

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TRAY:
                if lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    threading.Thread(target=self._on_open, daemon=True).start()
                    return 0
                if lparam == WM_RBUTTONUP:
                    show_menu(hwnd)
                    return 0
            elif msg == WM_COMMAND:
                cmd = wparam & 0xFFFF
                if cmd == ID_OPEN:
                    threading.Thread(target=self._on_open, daemon=True).start()
                elif cmd == ID_POWER:
                    threading.Thread(target=self._on_toggle_power, daemon=True).start()
                elif cmd == ID_AUTOSTART:
                    threading.Thread(target=self._on_toggle_autostart, daemon=True).start()
                elif cmd == ID_EXIT:
                    threading.Thread(target=self._on_exit, daemon=True).start()
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                return 0
            elif msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        hinst = kernel32.GetModuleHandleW(None)
        class_name = "FizzK617TrayWindow"
        proc = WNDPROC(wnd_proc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = proc
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(0, class_name, "Fizz K617", 0, 0, 0, 0, 0, None, None, hinst, None)
        self._hwnd = hwnd

        hicon = None
        if self._icon_path.exists():
            hicon = user32.LoadImageW(None, str(self._icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if not hicon:
            hicon = user32.LoadIconW(None, IDI_APPLICATION)

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = hicon
        nid.szTip = "Fizz K617 RGB"
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            self._hwnd = None
