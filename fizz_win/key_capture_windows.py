import ctypes
import sys
import threading
from typing import Callable, Dict, List, Optional, Set

from .logger import get_logger
from .protocol import PID, VID, VK_TO_INDEX

IS_WINDOWS = sys.platform == "win32"
THREAD_PRIORITY_ABOVE_NORMAL = 1
_log = get_logger("key_capture")

RIM_TYPEKEYBOARD = 1
RID_INPUT = 0x10000003
RIDI_DEVICENAME = 0x20000007
RIDEV_INPUTSINK = 0x00000100
RI_KEY_BREAK = 0x0001
RI_KEY_E0 = 0x0002

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_INPUT = 0x00FF
HWND_MESSAGE = ctypes.c_void_p(-3)

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5


def device_path_matches_vid_pid(path: str, vid: int = VID, pid: int = PID) -> bool:
    low = path.lower()
    return f"vid_{vid:04x}" in low and f"pid_{pid:04x}" in low


def resolve_raw_vk(vkey: int, make_code: int, flags: int) -> int:
    """Resolve generic Raw Input modifier VKeys into left/right VKeys used by VK_TO_INDEX."""
    if vkey == VK_SHIFT:
        return VK_RSHIFT if make_code == 0x36 else VK_LSHIFT
    if vkey == VK_CONTROL:
        return VK_RCONTROL if (flags & RI_KEY_E0) else VK_LCONTROL
    if vkey == VK_MENU:
        return VK_RMENU if (flags & RI_KEY_E0) else VK_LMENU
    return vkey


def _set_current_thread_priority(level: int) -> None:
    if not IS_WINDOWS:
        return
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=False)
        kernel32.GetCurrentThread.restype = ctypes.c_void_p
        kernel32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
        kernel32.SetThreadPriority(kernel32.GetCurrentThread(), level)
    except Exception:
        pass


class WindowsKeyCapture:
    def __init__(
        self,
        on_press: Callable[[int], None],
        on_release: Callable[[int], None] | None = None,
        poll_hz: float = 60.0,
        on_press_batch: Callable[[List[int]], None] | None = None,
        vid: int = VID,
        pid: int = PID,
    ) -> None:
        self._on_press = on_press
        self._on_press_batch = on_press_batch
        self._on_release = on_release
        self._vid = vid
        self._pid = pid
        self._stop = threading.Event()
        self._active = threading.Event()
        self._active.set()
        self._thread: threading.Thread | None = None
        self._hwnd: Optional[int] = None
        self._pressed: Set[int] = set()
        self._vk_map: Dict[int, int] = dict(VK_TO_INDEX)
        self.events_received = 0
        self.last_device_path: Optional[str] = None
        self.last_error: Optional[str] = None

    def set_active(self, active: bool) -> None:
        if active:
            self._active.set()
        else:
            self._active.clear()
            self._pressed.clear()

    def start(self) -> bool:
        if not IS_WINDOWS:
            return False
        if self._thread and self._thread.is_alive():
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="fizz-key-capture", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        self._active.set()
        hwnd = self._hwnd
        if IS_WINDOWS and hwnd:
            try:
                from ctypes import wintypes

                user32 = ctypes.WinDLL("user32", use_last_error=False)
                user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                user32.PostMessageW.restype = wintypes.BOOL
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._hwnd = None
        self._pressed.clear()

    def _emit_key_event(self, vk: int, is_up: bool) -> None:
        if not self._active.is_set():
            return
        led_idx = self._vk_map.get(vk)
        if led_idx is None:
            return
        if not is_up and vk not in self._pressed:
            self._pressed.add(vk)
            if self._on_press_batch is not None:
                try:
                    self._on_press_batch([led_idx])
                except Exception:
                    pass
            else:
                try:
                    self._on_press(led_idx)
                except Exception:
                    pass
        elif is_up and vk in self._pressed:
            self._pressed.remove(vk)
            if self._on_release:
                try:
                    self._on_release(led_idx)
                except Exception:
                    pass

    def _loop(self) -> None:
        from ctypes import wintypes

        _set_current_thread_priority(THREAD_PRIORITY_ABOVE_NORMAL)
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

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

        class RAWINPUTDEVICE(ctypes.Structure):
            _fields_ = [
                ("usUsagePage", wintypes.USHORT),
                ("usUsage", wintypes.USHORT),
                ("dwFlags", wintypes.DWORD),
                ("hwndTarget", wintypes.HWND),
            ]

        class RAWINPUTHEADER(ctypes.Structure):
            _fields_ = [
                ("dwType", wintypes.DWORD),
                ("dwSize", wintypes.DWORD),
                ("hDevice", wintypes.HANDLE),
                ("wParam", wintypes.WPARAM),
            ]

        class RAWKEYBOARD(ctypes.Structure):
            _fields_ = [
                ("MakeCode", wintypes.USHORT),
                ("Flags", wintypes.USHORT),
                ("Reserved", wintypes.USHORT),
                ("VKey", wintypes.USHORT),
                ("Message", wintypes.UINT),
                ("ExtraInformation", wintypes.ULONG),
            ]

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
        user32.RegisterRawInputDevices.restype = wintypes.BOOL
        user32.GetRawInputData.argtypes = [
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.UINT),
            wintypes.UINT,
        ]
        user32.GetRawInputData.restype = wintypes.UINT
        user32.GetRawInputDeviceInfoW.argtypes = [
            wintypes.HANDLE,
            wintypes.UINT,
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.UINT),
        ]
        user32.GetRawInputDeviceInfoW.restype = wintypes.UINT

        header_size = ctypes.sizeof(RAWINPUTHEADER)
        kbd_size = ctypes.sizeof(RAWKEYBOARD)
        device_cache: Dict[int, bool] = {}

        def is_target_device(hdevice: int) -> bool:
            if not hdevice:
                return False
            cached = device_cache.get(hdevice)
            if cached is not None:
                return cached
            char_count = wintypes.UINT(0)
            res = user32.GetRawInputDeviceInfoW(hdevice, RIDI_DEVICENAME, None, ctypes.byref(char_count))
            if res == 0xFFFFFFFF or char_count.value == 0:
                return False
            name_buf = ctypes.create_unicode_buffer(char_count.value + 1)
            res = user32.GetRawInputDeviceInfoW(hdevice, RIDI_DEVICENAME, name_buf, ctypes.byref(char_count))
            if res == 0xFFFFFFFF:
                return False
            match = device_path_matches_vid_pid(name_buf.value, self._vid, self._pid)
            device_cache[hdevice] = match
            if match:
                self.last_device_path = name_buf.value
                _log.info("Matched K617 Raw Input device: %s", name_buf.value)
            return match

        def handle_raw_input(lparam: int) -> None:
            if not self._active.is_set():
                return
            size = wintypes.UINT(0)
            if user32.GetRawInputData(lparam, RID_INPUT, None, ctypes.byref(size), header_size) == 0xFFFFFFFF:
                return
            if size.value < header_size + kbd_size:
                return
            buf = (ctypes.c_ubyte * size.value)()
            got = user32.GetRawInputData(lparam, RID_INPUT, buf, ctypes.byref(size), header_size)
            if got == 0xFFFFFFFF or got < header_size + kbd_size:
                return
            hdr = RAWINPUTHEADER.from_buffer_copy(buf, 0)
            if hdr.dwType != RIM_TYPEKEYBOARD:
                return
            if not is_target_device(int(hdr.hDevice or 0)):
                return
            kb = RAWKEYBOARD.from_buffer_copy(buf, header_size)
            if kb.VKey == 0xFF:
                return
            self.events_received += 1
            vk = resolve_raw_vk(int(kb.VKey), int(kb.MakeCode), int(kb.Flags))
            self._emit_key_event(vk, bool(kb.Flags & RI_KEY_BREAK))

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_INPUT:
                handle_raw_input(lparam)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        hinst = kernel32.GetModuleHandleW(None)
        class_name = "FizzK617RawInputWindow"
        proc = WNDPROC(wnd_proc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = proc
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(0, class_name, "FizzK617RawInput", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None)
        if not hwnd:
            self.last_error = f"CreateWindowExW failed (err={ctypes.get_last_error()})"
            _log.error(self.last_error)
            return
        self._hwnd = hwnd
        if self._stop.is_set():
            user32.DestroyWindow(hwnd)
            self._hwnd = None
            return

        rid = RAWINPUTDEVICE()
        rid.usUsagePage = 0x01  # Generic Desktop Controls
        rid.usUsage = 0x06      # Keyboard
        rid.dwFlags = RIDEV_INPUTSINK
        rid.hwndTarget = hwnd
        if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE)):
            self.last_error = f"RegisterRawInputDevices failed (err={ctypes.get_last_error()})"
            _log.error(self.last_error)
            user32.DestroyWindow(hwnd)
            self._hwnd = None
            return
        self.last_error = None

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self._hwnd = None
