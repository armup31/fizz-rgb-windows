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


def get_windows_autostart_silent() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, RUN_REG_NAME)
            return "--silent" in str(val).lower()
    except OSError:
        return False


def dedupe_autostart_on_boot(app_dir: Optional[Path] = None) -> None:
    if not IS_WINDOWS:
        return
    files = _list_fizz_startup_files()
    entries = _list_fizz_run_entries()
    if files or len(entries) > 1 or (len(entries) == 1 and entries[0] != RUN_REG_NAME):
        set_windows_autostart(True, app_dir=app_dir, start_minimized=get_windows_autostart_silent())


def get_windows_autostart() -> bool:
    if not IS_WINDOWS:
        return False
    return bool(_list_fizz_run_entries() or _list_fizz_startup_files())


def set_windows_autostart(enabled: bool, app_dir: Optional[Path] = None, start_minimized: bool = False) -> bool:
    if not IS_WINDOWS:
        return False
    import winreg

    cleanup_all_fizz_autostart()
    if enabled:
        target = app_dir or Path(__file__).resolve().parent.parent
        launcher = target / "launcher.pyw"
        pythonw = _resolve_pythonw()
        ui_flag = "--silent" if start_minimized else "--open-ui"
        cmd = f'"{pythonw}" "{launcher}" --tray {ui_flag}'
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


def enable_dpi_awareness() -> None:
    """Enable Per-Monitor DPI Awareness v2 so tray icons, menus, and dialogs render sharply."""
    if not IS_WINDOWS:
        return
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=False)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
            return
    except Exception:
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=False)
        shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        return
    except Exception:
        pass
    try:
        ctypes.WinDLL("user32", use_last_error=False).SetProcessDPIAware()
    except Exception:
        pass


def _get_dpi_for_point(x: int, y: int) -> int:
    if not IS_WINDOWS:
        return 96
    from ctypes import wintypes

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    user32 = ctypes.WinDLL("user32", use_last_error=False)
    user32.MonitorFromPoint.argtypes = [POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=False)
        shcore.GetDpiForMonitor.argtypes = [
            wintypes.HMONITOR,
            ctypes.c_int,
            ctypes.POINTER(wintypes.UINT),
            ctypes.POINTER(wintypes.UINT),
        ]
        shcore.GetDpiForMonitor.restype = ctypes.c_long
        hmon = user32.MonitorFromPoint(POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
        dx = wintypes.UINT(96)
        dy = wintypes.UINT(96)
        if hmon and shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0:
            return max(96, int(dx.value))
    except Exception:
        pass
    try:
        user32.GetDpiForSystem.restype = wintypes.UINT
        return max(96, int(user32.GetDpiForSystem()))
    except Exception:
        return 96


def _compute_popup_pos(
    cursor_x: int,
    cursor_y: int,
    width: int,
    height: int,
    work_rect: tuple[int, int, int, int],
    gap: int,
) -> tuple[int, int]:
    wl, wt, wr, wb = work_rect
    x = max(wl + gap, min(wr - width - gap, cursor_x - width // 2))
    if cursor_y >= wb:
        y = wb - height - gap
    elif cursor_y <= wt:
        y = wt + gap
    else:
        y = cursor_y - height - gap
        if y < wt + gap:
            y = cursor_y + gap
    y = max(wt + gap, min(wb - height - gap, y))
    return (x, y)


def _argb(alpha: int, hex_rgb: str) -> int:
    h = hex_rgb.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return ((alpha & 0xFF) << 24) | (r << 16) | (g << 8) | b


def _colorref(hex_rgb: str) -> int:
    h = hex_rgb.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


class _GdiPlusRenderer:
    """Thin ctypes wrapper over built-in gdiplus.dll for anti-aliased rounded shapes and icons."""

    def __init__(self) -> None:
        from ctypes import wintypes

        class GdiplusStartupInput(ctypes.Structure):
            _fields_ = [
                ("GdiplusVersion", wintypes.UINT),
                ("DebugEventCallback", ctypes.c_void_p),
                ("SuppressBackgroundThread", wintypes.BOOL),
                ("SuppressExternalCodecs", wintypes.BOOL),
            ]

        self._dll = ctypes.WinDLL("gdiplus", use_last_error=False)
        d = self._dll
        f32 = ctypes.c_float
        vp = ctypes.c_void_p
        u32 = wintypes.DWORD
        i32 = ctypes.c_int

        d.GdiplusStartup.argtypes = [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(GdiplusStartupInput), vp]
        d.GdiplusStartup.restype = i32
        d.GdiplusShutdown.argtypes = [ctypes.c_size_t]
        d.GdiplusShutdown.restype = None
        d.GdipCreateFromHDC.argtypes = [wintypes.HDC, ctypes.POINTER(vp)]
        d.GdipCreateFromHDC.restype = i32
        d.GdipDeleteGraphics.argtypes = [vp]
        d.GdipDeleteGraphics.restype = i32
        d.GdipSetSmoothingMode.argtypes = [vp, i32]
        d.GdipSetSmoothingMode.restype = i32
        d.GdipSetPixelOffsetMode.argtypes = [vp, i32]
        d.GdipSetPixelOffsetMode.restype = i32
        d.GdipCreateSolidFill.argtypes = [u32, ctypes.POINTER(vp)]
        d.GdipCreateSolidFill.restype = i32
        d.GdipDeleteBrush.argtypes = [vp]
        d.GdipDeleteBrush.restype = i32
        d.GdipCreatePen1.argtypes = [u32, f32, i32, ctypes.POINTER(vp)]
        d.GdipCreatePen1.restype = i32
        d.GdipDeletePen.argtypes = [vp]
        d.GdipDeletePen.restype = i32
        d.GdipSetPenStartCap.argtypes = [vp, i32]
        d.GdipSetPenStartCap.restype = i32
        d.GdipSetPenEndCap.argtypes = [vp, i32]
        d.GdipSetPenEndCap.restype = i32
        d.GdipSetPenLineJoin.argtypes = [vp, i32]
        d.GdipSetPenLineJoin.restype = i32
        d.GdipCreatePath.argtypes = [i32, ctypes.POINTER(vp)]
        d.GdipCreatePath.restype = i32
        d.GdipDeletePath.argtypes = [vp]
        d.GdipDeletePath.restype = i32
        d.GdipAddPathArc.argtypes = [vp, f32, f32, f32, f32, f32, f32]
        d.GdipAddPathArc.restype = i32
        d.GdipClosePathFigure.argtypes = [vp]
        d.GdipClosePathFigure.restype = i32
        d.GdipFillPath.argtypes = [vp, vp, vp]
        d.GdipFillPath.restype = i32
        d.GdipDrawPath.argtypes = [vp, vp, vp]
        d.GdipDrawPath.restype = i32
        d.GdipFillEllipse.argtypes = [vp, vp, f32, f32, f32, f32]
        d.GdipFillEllipse.restype = i32
        d.GdipDrawEllipse.argtypes = [vp, vp, f32, f32, f32, f32]
        d.GdipDrawLine.argtypes = [vp, vp, f32, f32, f32, f32]
        d.GdipDrawLine.restype = i32
        d.GdipDrawArc.argtypes = [vp, vp, f32, f32, f32, f32, f32, f32]
        d.GdipDrawArc.restype = i32

        self._token = ctypes.c_size_t(0)
        si = GdiplusStartupInput(1, None, False, False)
        self.ok = d.GdiplusStartup(ctypes.byref(self._token), ctypes.byref(si), None) == 0

    def close(self) -> None:
        if self.ok and self._token.value:
            self._dll.GdiplusShutdown(self._token)
            self._token = ctypes.c_size_t(0)
            self.ok = False

    def create_graphics(self, hdc: int) -> ctypes.c_void_p:
        g = ctypes.c_void_p(0)
        self._dll.GdipCreateFromHDC(hdc, ctypes.byref(g))
        self._dll.GdipSetSmoothingMode(g, 4)   # SmoothingModeAntiAlias
        self._dll.GdipSetPixelOffsetMode(g, 4) # PixelOffsetModeHalf
        return g

    def delete_graphics(self, g: ctypes.c_void_p) -> None:
        if g.value:
            self._dll.GdipDeleteGraphics(g)

    def _round_rect_path(self, x: float, y: float, w: float, h: float, r: float) -> ctypes.c_void_p:
        p = ctypes.c_void_p(0)
        self._dll.GdipCreatePath(0, ctypes.byref(p))
        rad = max(0.5, min(r, w * 0.5, h * 0.5))
        d = rad * 2.0
        self._dll.GdipAddPathArc(p, x, y, d, d, 180.0, 90.0)
        self._dll.GdipAddPathArc(p, x + w - d, y, d, d, 270.0, 90.0)
        self._dll.GdipAddPathArc(p, x + w - d, y + h - d, d, d, 0.0, 90.0)
        self._dll.GdipAddPathArc(p, x, y + h - d, d, d, 90.0, 90.0)
        self._dll.GdipClosePathFigure(p)
        return p

    def make_pen(self, argb: int, width: float) -> ctypes.c_void_p:
        pen = ctypes.c_void_p(0)
        self._dll.GdipCreatePen1(argb, width, 2, ctypes.byref(pen))  # UnitPixel
        self._dll.GdipSetPenStartCap(pen, 2)  # LineCapRound
        self._dll.GdipSetPenEndCap(pen, 2)
        self._dll.GdipSetPenLineJoin(pen, 2)  # LineJoinRound
        return pen

    def fill_round_rect(self, g: ctypes.c_void_p, x: float, y: float, w: float, h: float, r: float, argb: int) -> None:
        p = self._round_rect_path(x, y, w, h, r)
        b = ctypes.c_void_p(0)
        self._dll.GdipCreateSolidFill(argb, ctypes.byref(b))
        self._dll.GdipFillPath(g, b, p)
        self._dll.GdipDeleteBrush(b)
        self._dll.GdipDeletePath(p)

    def stroke_round_rect(self, g: ctypes.c_void_p, x: float, y: float, w: float, h: float, r: float, argb: int, width: float) -> None:
        p = self._round_rect_path(x, y, w, h, r)
        pen = self.make_pen(argb, width)
        self._dll.GdipDrawPath(g, pen, p)
        self._dll.GdipDeletePen(pen)
        self._dll.GdipDeletePath(p)

    def fill_circle(self, g: ctypes.c_void_p, x: float, y: float, size: float, argb: int) -> None:
        b = ctypes.c_void_p(0)
        self._dll.GdipCreateSolidFill(argb, ctypes.byref(b))
        self._dll.GdipFillEllipse(g, b, x, y, size, size)
        self._dll.GdipDeleteBrush(b)

    def draw_line(self, g: ctypes.c_void_p, x1: float, y1: float, x2: float, y2: float, argb: int, width: float) -> None:
        pen = self.make_pen(argb, width)
        self._dll.GdipDrawLine(g, pen, x1, y1, x2, y2)
        self._dll.GdipDeletePen(pen)

    def draw_arc(self, g: ctypes.c_void_p, x: float, y: float, w: float, h: float, start: float, sweep: float, argb: int, width: float) -> None:
        pen = self.make_pen(argb, width)
        self._dll.GdipDrawArc(g, pen, x, y, w, h, start, sweep)
        self._dll.GdipDeletePen(pen)


class _TrayMenuLayout:
    """Scaled pixel layout matching index.html popover aesthetics."""

    def __init__(self, dpi: int) -> None:
        s = dpi / 96.0
        self.dpi = dpi
        self.scale = s
        self.width = round(232 * s)
        self.pad_x = round(6 * s)
        self.pad_y = round(6 * s)
        self.header_h = round(34 * s)
        self.row_h = round(34 * s)
        self.sep_h = round(9 * s)
        self.radius = round(9 * s)
        self.item_radius = round(6 * s)
        self.icon_size = round(14 * s)
        self.logo_size = round(18 * s)
        self.gap = round(8 * s)

        # Item tuples: (id, label) in vertical order
        self.rows: list[tuple[int, str, int, int]] = []
        y = self.header_h + self.sep_h
        for item_id, label in ((1001, "Open Fizz K617"), (1002, "Toggle LEDs"), (1003, "Start with Windows")):
            self.rows.append((item_id, label, y, y + self.row_h))
            y += self.row_h + round(2 * s)
        self.sep_y = y + round(4 * s)
        y += self.sep_h
        self.rows.append((1004, "Exit", y, y + self.row_h))
        y += self.row_h + self.pad_y
        self.height = y

    def hit_test(self, x: int, y: int) -> int:
        if x < self.pad_x or x > self.width - self.pad_x:
            return -1
        for i, (_item_id, _label, top, bottom) in enumerate(self.rows):
            if top <= y < bottom:
                return i
        return -1


def _load_bundled_fonts(fonts_dir: Path) -> list[tuple[str, int, object]]:
    """Load bundled TTFs from RAM via AddFontMemResourceEx so updater never hits WinError 32."""
    loaded: list[tuple[str, int, object]] = []
    if not IS_WINDOWS or not fonts_dir.exists():
        return loaded
    from ctypes import wintypes

    gdi32 = ctypes.WinDLL("gdi32", use_last_error=False)
    gdi32.AddFontMemResourceEx.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    gdi32.AddFontMemResourceEx.restype = wintypes.HANDLE
    for name in ("SpaceGrotesk-Regular.ttf", "SpaceGrotesk-Bold.ttf", "RobotoMono-Regular.ttf"):
        p = fonts_dir / name
        if not p.exists():
            continue
        data = p.read_bytes()
        buf = ctypes.create_string_buffer(data, len(data))
        count = wintypes.DWORD(0)
        handle = gdi32.AddFontMemResourceEx(buf, len(data), None, ctypes.byref(count))
        if handle and count.value > 0:
            loaded.append((name, int(handle), buf))
    return loaded


def _unload_bundled_fonts(fonts: list[tuple[str, int, object]]) -> None:
    if not IS_WINDOWS or not fonts:
        return
    from ctypes import wintypes

    gdi32 = ctypes.WinDLL("gdi32", use_last_error=False)
    gdi32.RemoveFontMemResourceEx.argtypes = [wintypes.HANDLE]
    gdi32.RemoveFontMemResourceEx.restype = wintypes.BOOL
    for _name, handle, _buf in fonts:
        gdi32.RemoveFontMemResourceEx(handle)


def _draw_menu_icon(
    gdip: _GdiPlusRenderer,
    g: ctypes.c_void_p,
    item_id: int,
    cx: float,
    cy: float,
    size: float,
    stroke: float,
    argb: int,
) -> None:
    # Map Lucide 24x24 coordinates directly into icon box to match index.html SVGs
    u = size / 24.0
    ox = cx - size * 0.5
    oy = cy - size * 0.5

    def px(x: float) -> float:
        return ox + x * u

    def py(y: float) -> float:
        return oy + y * u

    def line(x1: float, y1: float, x2: float, y2: float) -> None:
        gdip.draw_line(g, px(x1), py(y1), px(x2), py(y2), argb, stroke)

    if item_id == 1001:  # external-link (open app window)
        line(18, 13, 18, 19)
        line(18, 19, 16, 21)
        line(16, 21, 5, 21)
        line(5, 21, 3, 19)
        line(3, 19, 3, 8)
        line(3, 8, 5, 6)
        line(5, 6, 11, 6)
        line(15, 3, 21, 3)
        line(21, 3, 21, 9)
        line(10, 14, 21, 3)
    elif item_id == 1002:  # power (exact path from index.html)
        gdip.draw_arc(g, px(3), py(3), 18 * u, 18 * u, -45.0, 270.0, argb, stroke)
        line(12, 2, 12, 12)
    elif item_id == 1003:  # minimal 4-pane window grid
        line(4, 4, 10.5, 4)
        line(10.5, 4, 10.5, 10.5)
        line(10.5, 10.5, 4, 10.5)
        line(4, 10.5, 4, 4)
        line(13.5, 4, 20, 4)
        line(20, 4, 20, 10.5)
        line(20, 10.5, 13.5, 10.5)
        line(13.5, 10.5, 13.5, 4)
        line(4, 13.5, 10.5, 13.5)
        line(10.5, 13.5, 10.5, 20)
        line(10.5, 20, 4, 20)
        line(4, 20, 4, 13.5)
        line(13.5, 13.5, 20, 13.5)
        line(20, 13.5, 20, 20)
        line(20, 20, 13.5, 20)
        line(13.5, 20, 13.5, 13.5)
    elif item_id == 1004:  # log-out (exact path from index.html)
        line(9, 21, 5, 21)
        line(5, 21, 3, 19)
        line(3, 19, 3, 5)
        line(3, 5, 5, 3)
        line(5, 3, 9, 3)
        line(16, 17, 21, 12)
        line(21, 12, 16, 7)
        line(21, 12, 9, 12)


def _paint_menu_dc(
    hdc: int,
    layout: _TrayMenuLayout,
    gdip: _GdiPlusRenderer,
    hover_idx: int,
    autostart: bool,
    running: Optional[bool],
    icon_handle: Optional[int],
    font_regular: int,
    font_bold: int,
    font_mono: int,
    draw_border: bool = False,
) -> None:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=False)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=False)

    class RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    user32.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(RECT), wintypes.HBRUSH]
    user32.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(RECT), wintypes.UINT]
    user32.DrawIconEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.HICON, ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.HBRUSH, wintypes.DWORD]
    gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
    gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]

    s = layout.scale
    w = layout.width
    h = layout.height

    bg_brush = gdi32.CreateSolidBrush(_colorref("#1c1c1c"))
    user32.FillRect(hdc, ctypes.byref(RECT(0, 0, w, h)), bg_brush)
    gdi32.DeleteObject(bg_brush)

    g = gdip.create_graphics(hdc)
    try:
        # Subtle top header separator and bottom Exit separator
        sep_col = _argb(255, "#2a2a2a")
        gdip.draw_line(g, layout.pad_x + 4 * s, layout.header_h + 4 * s, w - layout.pad_x - 4 * s, layout.header_h + 4 * s, sep_col, max(1.0, s))
        gdip.draw_line(g, layout.pad_x + 4 * s, layout.sep_y, w - layout.pad_x - 4 * s, layout.sep_y, sep_col, max(1.0, s))

        # Status dot in header (matches topbar hw-status)
        if running is not None:
            dot_sz = 6.5 * s
            dot_col = _argb(255, "#30a46c" if running else "#d93036")
            gdip.fill_circle(g, w - 14 * s - dot_sz, (layout.header_h + 3 * s - dot_sz) * 0.5, dot_sz, dot_col)

        # Match index.html SVG weight (1.8px on 24x24 viewBox scaled to 14px ≈ 1.05px)
        stroke = max(1.0, (layout.icon_size / 24.0) * 1.9)
        for idx, (item_id, _label, top, bottom) in enumerate(layout.rows):
            is_hover = idx == hover_idx
            is_exit = item_id == 1004
            if is_hover:
                fill_hex = "#2a1718" if is_exit else "#272727"
                gdip.fill_round_rect(g, layout.pad_x, top, w - layout.pad_x * 2, bottom - top, layout.item_radius, _argb(255, fill_hex))

            icon_hex = "#f87171" if (is_exit and is_hover) else ("#ededed" if is_hover else "#9a9a9a")
            if item_id == 1002 and running is not None:
                icon_hex = "#30a46c" if running else "#f87171"
            _draw_menu_icon(gdip, g, item_id, layout.pad_x + 18 * s, (top + bottom) * 0.5, layout.icon_size, stroke, _argb(255, icon_hex))

            if item_id == 1003:  # App-style toggle switch for autostart
                sw_w = 32 * s
                sw_h = 17 * s
                sw_x = w - layout.pad_x - 10 * s - sw_w
                sw_y = (top + bottom - sw_h) * 0.5
                knob = 11 * s
                if autostart:
                    gdip.fill_round_rect(g, sw_x, sw_y, sw_w, sw_h, sw_h * 0.5, _argb(255, "#d93036"))
                    gdip.fill_circle(g, sw_x + sw_w - knob - 3 * s, sw_y + (sw_h - knob) * 0.5, knob, _argb(255, "#ffffff"))
                else:
                    gdip.fill_round_rect(g, sw_x, sw_y, sw_w, sw_h, sw_h * 0.5, _argb(255, "#2c2c2c"))
                    gdip.stroke_round_rect(g, sw_x, sw_y, sw_w, sw_h, sw_h * 0.5, _argb(255, "#3d3d3d"), max(1.0, s))
                    gdip.fill_circle(g, sw_x + 3 * s, sw_y + (sw_h - knob) * 0.5, knob, _argb(255, "#848484"))

        if draw_border:
            gdip.stroke_round_rect(g, 0.5, 0.5, w - 1.0, h - 1.0, layout.radius, _argb(255, "#3d3d3d"), max(1.0, s))
    finally:
        gdip.delete_graphics(g)

    # Header logo icon
    if icon_handle:
        logo_x = round(13 * s)
        logo_y = round((layout.header_h + 3 * s - layout.logo_size) * 0.5)
        user32.DrawIconEx(hdc, logo_x, logo_y, icon_handle, layout.logo_size, layout.logo_size, 0, None, 3)

    # ClearType text using bundled Space Grotesk / Roboto Mono fonts
    gdi32.SetBkMode(hdc, 1)  # TRANSPARENT
    DT_LEFT = 0x0000
    DT_RIGHT = 0x0002
    DT_VCENTER = 0x0004
    DT_SINGLELINE = 0x0020
    DT_NOPREFIX = 0x0800

    old_font = gdi32.SelectObject(hdc, font_bold)
    gdi32.SetTextColor(hdc, _colorref("#ededed"))
    tx = round(13 * s + layout.logo_size + 8 * s) if icon_handle else round(13 * s)
    hdr_rect = RECT(tx, round(2 * s), w - round(30 * s), layout.header_h + round(2 * s))
    user32.DrawTextW(hdc, "FIZZ K617", -1, ctypes.byref(hdr_rect), DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX)

    if running is not None:
        gdi32.SelectObject(hdc, font_mono)
        gdi32.SetTextColor(hdc, _colorref("#848484"))
        state_lbl = "ON" if running else "OFF"
        st_rect = RECT(w - round(60 * s), round(2 * s), w - round(26 * s), layout.header_h + round(2 * s))
        user32.DrawTextW(hdc, state_lbl, -1, ctypes.byref(st_rect), DT_RIGHT | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX)

    gdi32.SelectObject(hdc, font_regular)
    text_left = layout.pad_x + round(36 * s)
    for idx, (item_id, label, top, bottom) in enumerate(layout.rows):
        is_hover = idx == hover_idx
        is_exit = item_id == 1004
        if is_exit and is_hover:
            gdi32.SetTextColor(hdc, _colorref("#f87171"))
        elif is_hover:
            gdi32.SetTextColor(hdc, _colorref("#ffffff"))
        else:
            gdi32.SetTextColor(hdc, _colorref("#e5e5e5"))
        r_right = w - layout.pad_x - (round(50 * s) if item_id == 1003 else round(12 * s))
        row_rect = RECT(text_left, top, r_right, bottom)
        user32.DrawTextW(hdc, label, -1, ctypes.byref(row_rect), DT_LEFT | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX)

    gdi32.SelectObject(hdc, old_font)


def _create_menu_fonts(dpi: int, has_bold_face: bool) -> tuple[int, int, int]:
    from ctypes import wintypes

    gdi32 = ctypes.WinDLL("gdi32", use_last_error=False)
    gdi32.CreateFontW.restype = wintypes.HFONT
    CLEARTYPE_QUALITY = 5
    s = dpi / 96.0
    reg_face = "Space Grotesk"
    bold_face = "Space Grotesk Bold" if has_bold_face else "Space Grotesk"
    f_reg = gdi32.CreateFontW(-round(13.0 * s), 0, 0, 0, 500, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, reg_face)
    f_bold = gdi32.CreateFontW(-round(12.5 * s), 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, bold_face)
    f_mono = gdi32.CreateFontW(-round(10.5 * s), 0, 0, 0, 500, 0, 0, 0, 1, 0, 0, CLEARTYPE_QUALITY, 0, "Roboto Mono")
    return (f_reg, f_bold, f_mono)


def _apply_dwm_frame_style(hwnd: int, layout: _TrayMenuLayout) -> bool:
    """Apply Windows 11 hardware-antialiased rounded corners, dark shadow, and border."""
    try:
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=False)
        dwmapi.DwmSetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))  # DWMWA_USE_IMMERSIVE_DARK_MODE
        corner = ctypes.c_int(2)  # DWMWCP_ROUND
        hr_corner = dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
        border = ctypes.c_uint(_colorref("#3d3d3d"))
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))  # DWMWA_BORDER_COLOR
        if hr_corner == 0:
            return True
    except Exception:
        pass
    try:
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=False)
        user32 = ctypes.WinDLL("user32", use_last_error=False)
        rgn = gdi32.CreateRoundRectRgn(0, 0, layout.width + 1, layout.height + 1, layout.radius * 2, layout.radius * 2)
        user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:
        pass
    return False


class WindowsTrayIcon:
    def __init__(
        self,
        icon_path: Path,
        on_open: Callable[[], None],
        on_toggle_power: Callable[[], None],
        on_toggle_autostart: Callable[[], None],
        get_autostart: Callable[[], bool],
        on_exit: Callable[[], None],
        get_running: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._icon_path = icon_path
        self._on_open = on_open
        self._on_toggle_power = on_toggle_power
        self._on_toggle_autostart = on_toggle_autostart
        self._get_autostart = get_autostart
        self._get_running = get_running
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
                user32.PostMessageW(self._hwnd, 0x0010, 0, 0)  # WM_CLOSE
            except Exception:
                pass

    def _run_loop(self) -> None:
        from ctypes import wintypes

        enable_dpi_awareness()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

        WM_DESTROY = 0x0002
        WM_PAINT = 0x000F
        WM_CLOSE = 0x0010
        WM_ERASEBKGND = 0x0014
        WM_ACTIVATE = 0x0006
        WM_KILLFOCUS = 0x0008
        WM_KEYDOWN = 0x0100
        WM_MOUSEMOVE = 0x0200
        WM_LBUTTONUP = 0x0202
        WM_LBUTTONDBLCLK = 0x0203
        WM_RBUTTONUP = 0x0205
        WM_MOUSELEAVE = 0x02A3
        WM_USER = 0x0400
        WM_TRAY = WM_USER + 20

        NIM_ADD = 0x00000000
        NIM_DELETE = 0x00000002
        NIF_MESSAGE = 0x00000001
        NIF_ICON = 0x00000002
        NIF_TIP = 0x00000004

        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        IDI_APPLICATION = 32512

        WS_POPUP = 0x80000000
        WS_EX_TOPMOST = 0x00000008
        WS_EX_TOOLWINDOW = 0x00000080
        SW_HIDE = 0
        SW_SHOW = 5
        SWP_SHOWWINDOW = 0x0040
        HWND_TOPMOST = ctypes.c_void_p(-1)
        CS_DROPSHADOW = 0x00020000
        TME_LEAVE = 0x00000002
        MONITOR_DEFAULTTONEAREST = 2

        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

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

        class RECT(ctypes.Structure):
            _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [
                ("hdc", wintypes.HDC),
                ("fErase", wintypes.BOOL),
                ("rcPaint", RECT),
                ("fRestore", wintypes.BOOL),
                ("fIncUpdate", wintypes.BOOL),
                ("rgbReserved", ctypes.c_byte * 32),
            ]

        class TRACKMOUSEEVENT(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("hwndTrack", wintypes.HWND),
                ("dwHoverTime", wintypes.DWORD),
            ]

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD),
                ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.SetFocus.argtypes = [wintypes.HWND]
        user32.SetFocus.restype = wintypes.HWND
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT), wintypes.BOOL]
        user32.InvalidateRect.restype = wintypes.BOOL
        user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
        user32.BeginPaint.restype = wintypes.HDC
        user32.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
        user32.EndPaint.restype = wintypes.BOOL
        user32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
        user32.TrackMouseEvent.restype = wintypes.BOOL
        user32.MonitorFromPoint.argtypes = [POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        user32.LoadCursorW.restype = wintypes.HICON
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        user32.DestroyIcon.restype = wintypes.BOOL
        gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        gdi32.CreateCompatibleDC.restype = wintypes.HDC
        gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
        gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        gdi32.SelectObject.restype = wintypes.HGDIOBJ
        gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
        gdi32.BitBlt.restype = wintypes.BOOL
        gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        gdi32.DeleteDC.argtypes = [wintypes.HDC]

        fonts_dir = self._icon_path.parent / "fonts"
        loaded_fonts = _load_bundled_fonts(fonts_dir)
        has_bold_face = any("SpaceGrotesk-Bold" in name for name, _h, _b in loaded_fonts)
        gdip = _GdiPlusRenderer()

        menu_state = {
            "hwnd": None,
            "layout": _TrayMenuLayout(96),
            "fonts": (0, 0, 0),
            "logo_icon": None,
            "hover": -1,
            "tracking": False,
            "dwm_round": False,
            "autostart": False,
            "running": None,
            "visible": False,
        }

        def release_menu_resources() -> None:
            for hf in menu_state["fonts"]:
                if hf:
                    gdi32.DeleteObject(hf)
            menu_state["fonts"] = (0, 0, 0)
            if menu_state["logo_icon"]:
                user32.DestroyIcon(menu_state["logo_icon"])
                menu_state["logo_icon"] = None

        def ensure_menu_dpi(dpi: int) -> None:
            if menu_state["fonts"][0] and menu_state["layout"].dpi == dpi:
                return
            release_menu_resources()
            layout = _TrayMenuLayout(dpi)
            menu_state["layout"] = layout
            menu_state["fonts"] = _create_menu_fonts(dpi, has_bold_face)
            if self._icon_path.exists():
                menu_state["logo_icon"] = user32.LoadImageW(
                    None,
                    str(self._icon_path),
                    IMAGE_ICON,
                    layout.logo_size,
                    layout.logo_size,
                    LR_LOADFROMFILE,
                )

        def hide_menu() -> None:
            mhwnd = menu_state["hwnd"]
            if mhwnd and menu_state["visible"]:
                menu_state["visible"] = False
                menu_state["hover"] = -1
                menu_state["tracking"] = False
                user32.ShowWindow(mhwnd, SW_HIDE)

        def trigger_item(tray_hwnd: int, item_id: int) -> None:
            hide_menu()
            if item_id == 1001:
                threading.Thread(target=self._on_open, daemon=True).start()
            elif item_id == 1002:
                threading.Thread(target=self._on_toggle_power, daemon=True).start()
            elif item_id == 1003:
                threading.Thread(target=self._on_toggle_autostart, daemon=True).start()
            elif item_id == 1004:
                threading.Thread(target=self._on_exit, daemon=True).start()
                user32.PostMessageW(tray_hwnd, WM_CLOSE, 0, 0)

        hinst = kernel32.GetModuleHandleW(None)
        tray_hwnd_holder = [0]

        def menu_wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_ERASEBKGND:
                return 1
            if msg == WM_PAINT:
                ps = PAINTSTRUCT()
                hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
                try:
                    layout = menu_state["layout"]
                    mem_dc = gdi32.CreateCompatibleDC(hdc)
                    bmi = BITMAPINFOHEADER()
                    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                    bmi.biWidth = layout.width
                    bmi.biHeight = -layout.height
                    bmi.biPlanes = 1
                    bmi.biBitCount = 32
                    bits = ctypes.c_void_p(0)
                    hbmp = gdi32.CreateDIBSection(mem_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
                    if hbmp:
                        old_bmp = gdi32.SelectObject(mem_dc, hbmp)
                        f_reg, f_bold, f_mono = menu_state["fonts"]
                        _paint_menu_dc(
                            mem_dc,
                            layout,
                            gdip,
                            menu_state["hover"],
                            menu_state["autostart"],
                            menu_state["running"],
                            menu_state["logo_icon"],
                            f_reg,
                            f_bold,
                            f_mono,
                            draw_border=not menu_state["dwm_round"],
                        )
                        gdi32.BitBlt(hdc, 0, 0, layout.width, layout.height, mem_dc, 0, 0, 0x00CC0020)
                        gdi32.SelectObject(mem_dc, old_bmp)
                        gdi32.DeleteObject(hbmp)
                    gdi32.DeleteDC(mem_dc)
                finally:
                    user32.EndPaint(hwnd, ctypes.byref(ps))
                return 0
            if msg == WM_MOUSEMOVE:
                mx = ctypes.c_short(lparam & 0xFFFF).value
                my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                if not menu_state["tracking"]:
                    tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                    user32.TrackMouseEvent(ctypes.byref(tme))
                    menu_state["tracking"] = True
                idx = menu_state["layout"].hit_test(mx, my)
                if idx != menu_state["hover"]:
                    menu_state["hover"] = idx
                    user32.InvalidateRect(hwnd, None, False)
                return 0
            if msg == WM_MOUSELEAVE:
                menu_state["tracking"] = False
                if menu_state["hover"] != -1:
                    menu_state["hover"] = -1
                    user32.InvalidateRect(hwnd, None, False)
                return 0
            if msg == WM_LBUTTONUP:
                mx = ctypes.c_short(lparam & 0xFFFF).value
                my = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                idx = menu_state["layout"].hit_test(mx, my)
                if idx >= 0:
                    item_id = menu_state["layout"].rows[idx][0]
                    trigger_item(tray_hwnd_holder[0], item_id)
                return 0
            if msg == WM_KEYDOWN:
                rows = menu_state["layout"].rows
                if wparam == 0x1B:  # VK_ESCAPE
                    hide_menu()
                elif wparam == 0x26:  # VK_UP
                    cur = menu_state["hover"]
                    menu_state["hover"] = (cur - 1) % len(rows) if cur >= 0 else len(rows) - 1
                    user32.InvalidateRect(hwnd, None, False)
                elif wparam == 0x28:  # VK_DOWN
                    cur = menu_state["hover"]
                    menu_state["hover"] = (cur + 1) % len(rows) if cur >= 0 else 0
                    user32.InvalidateRect(hwnd, None, False)
                elif wparam in (0x0D, 0x20) and menu_state["hover"] >= 0:  # Enter / Space
                    trigger_item(tray_hwnd_holder[0], rows[menu_state["hover"]][0])
                return 0
            if msg == WM_ACTIVATE:
                if (wparam & 0xFFFF) == 0:  # WA_INACTIVE
                    hide_menu()
                return 0
            if msg == WM_KILLFOCUS:
                hide_menu()
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        menu_proc = WNDPROC(menu_wnd_proc)
        menu_class = "FizzK617TrayMenu"
        mwc = WNDCLASSW()
        mwc.style = CS_DROPSHADOW
        mwc.lpfnWndProc = menu_proc
        mwc.hInstance = hinst
        mwc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))  # IDC_ARROW
        mwc.lpszClassName = menu_class
        user32.RegisterClassW(ctypes.byref(mwc))

        menu_hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            menu_class,
            "Fizz K617 Menu",
            WS_POPUP,
            0,
            0,
            232,
            190,
            None,
            None,
            hinst,
            None,
        )
        menu_state["hwnd"] = menu_hwnd

        def show_menu() -> None:
            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            dpi = _get_dpi_for_point(pt.x, pt.y)
            ensure_menu_dpi(dpi)
            layout = menu_state["layout"]
            menu_state["autostart"] = bool(self._get_autostart())
            menu_state["running"] = bool(self._get_running()) if self._get_running is not None else None
            menu_state["hover"] = -1
            menu_state["dwm_round"] = _apply_dwm_frame_style(menu_hwnd, layout)

            hmon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                work = (mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom)
            else:
                work = (0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
            px, py = _compute_popup_pos(pt.x, pt.y, layout.width, layout.height, work, layout.gap)

            menu_state["visible"] = True
            user32.SetWindowPos(menu_hwnd, HWND_TOPMOST, px, py, layout.width, layout.height, SWP_SHOWWINDOW)
            user32.InvalidateRect(menu_hwnd, None, False)
            user32.SetForegroundWindow(menu_hwnd)
            user32.SetFocus(menu_hwnd)

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TRAY:
                if lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    hide_menu()
                    threading.Thread(target=self._on_open, daemon=True).start()
                    return 0
                if lparam == WM_RBUTTONUP:
                    show_menu()
                    return 0
            elif msg == WM_CLOSE:
                hide_menu()
                user32.DestroyWindow(menu_hwnd)
                user32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        class_name = "FizzK617TrayWindow"
        proc = WNDPROC(wnd_proc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = proc
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(0, class_name, "Fizz K617", 0, 0, 0, 0, 0, None, None, hinst, None)
        tray_hwnd_holder[0] = hwnd
        self._hwnd = hwnd

        # Load DPI-matched small icon so the taskbar icon itself stays crisp on HiDPI monitors
        sm_icon_px = 16
        try:
            user32.GetDpiForSystem.restype = wintypes.UINT
            user32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, wintypes.UINT]
            user32.GetSystemMetricsForDpi.restype = ctypes.c_int
            sm_icon_px = user32.GetSystemMetricsForDpi(49, user32.GetDpiForSystem())  # SM_CXSMICON
        except Exception:
            pass

        hicon = None
        if self._icon_path.exists():
            hicon = user32.LoadImageW(None, str(self._icon_path), IMAGE_ICON, sm_icon_px, sm_icon_px, LR_LOADFROMFILE)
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
            release_menu_resources()
            gdip.close()
            _unload_bundled_fonts(loaded_fonts)
            self._hwnd = None
