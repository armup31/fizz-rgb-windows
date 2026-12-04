import ctypes
import math
import sys
import threading
import time
from typing import List, Optional, Tuple

IS_WINDOWS = sys.platform == "win32"
RGB = Tuple[int, int, int]


class WindowsAudioSensor:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._peak = 0.0
        self._beat = 0.0
        self._bands: List[float] = [0.0] * 15
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._started = False
        self._active = False
        self._endpoint_count = 0
        self._last_access = 0.0

    def ensure_started(self) -> None:
        self._last_access = time.monotonic()
        if not self._started:
            self._started = True
            self._stop.clear()
            self._thread = threading.Thread(target=self._poll_loop, name="fizz-audio-sensor", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        with self._lock:
            return {
                "active": self._active,
                "endpoints": self._endpoint_count,
                "peak": round(self._peak, 3),
            }

    def sample(self, now: float) -> Tuple[float, float, List[float]]:
        self.ensure_started()
        with self._lock:
            if not IS_WINDOWS:
                sim_peak = max(0.0, min(1.0, 0.38 + 0.35 * math.sin(now * 6.2) * math.cos(now * 2.3)))
                sim_beat = 1.0 if math.sin(now * 6.2) > 0.88 else 0.0
                sim_bands = [
                    max(0.0, min(1.0, sim_peak * (0.6 + 0.4 * math.sin(now * 5.0 + i * 0.55))))
                    for i in range(15)
                ]
                return sim_peak, sim_beat, sim_bands
            return self._peak, self._beat, list(self._bands)

    def _poll_loop(self) -> None:
        if not IS_WINDOWS:
            return
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        def make_guid(s: str) -> GUID:
            h = s.strip("{}").replace("-", "")
            d1 = int(h[0:8], 16)
            d2 = int(h[8:12], 16)
            d3 = int(h[12:16], 16)
            d4 = (ctypes.c_ubyte * 8)(*[int(h[16 + i * 2 : 18 + i * 2], 16) for i in range(8)])
            return GUID(d1, d2, d3, d4)

        CLSID_MMDeviceEnumerator = make_guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
        IID_IMMDeviceEnumerator = make_guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        IID_IAudioMeterInformation = make_guid("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")

        ole32 = ctypes.WinDLL("ole32", use_last_error=False)
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None
        ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(GUID),
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        ole32.CoCreateInstance.restype = ctypes.c_long

        COINIT_MULTITHREADED = 0x0
        CLSCTX_ALL = 23
        eRender = 0
        DEVICE_STATE_ACTIVE = 0x00000001

        ole32.CoInitializeEx(None, COINIT_MULTITHREADED)

        def com_release(ptr_val: int) -> None:
            if ptr_val:
                try:
                    vtbl = ctypes.cast(ctypes.c_void_p(ptr_val), ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                    rel = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
                    rel(ctypes.c_void_p(ptr_val))
                except Exception:
                    pass

        def bind_all_meters() -> List[Tuple[int, object]]:
            meters: List[Tuple[int, object]] = []
            enum_ptr = ctypes.c_void_p(0)
            col_ptr = ctypes.c_void_p(0)
            try:
                hr = ole32.CoCreateInstance(
                    ctypes.byref(CLSID_MMDeviceEnumerator),
                    None,
                    CLSCTX_ALL,
                    ctypes.byref(IID_IMMDeviceEnumerator),
                    ctypes.byref(enum_ptr),
                )
                if hr < 0 or not enum_ptr.value:
                    return meters

                vtbl_enum = ctypes.cast(enum_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                enum_endpoints = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.c_int,
                    wintypes.DWORD,
                    ctypes.POINTER(ctypes.c_void_p),
                )(vtbl_enum[3])

                if enum_endpoints(enum_ptr, eRender, DEVICE_STATE_ACTIVE, ctypes.byref(col_ptr)) < 0 or not col_ptr.value:
                    return meters

                vtbl_col = ctypes.cast(col_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                get_count = ctypes.WINFUNCTYPE(
                    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT)
                )(vtbl_col[3])
                get_item = ctypes.WINFUNCTYPE(
                    ctypes.c_long, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)
                )(vtbl_col[4])

                count = wintypes.UINT(0)
                if get_count(col_ptr, ctypes.byref(count)) < 0:
                    return meters

                for i in range(count.value):
                    dev_ptr = ctypes.c_void_p(0)
                    if get_item(col_ptr, i, ctypes.byref(dev_ptr)) >= 0 and dev_ptr.value:
                        try:
                            vtbl_dev = ctypes.cast(dev_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                            activate = ctypes.WINFUNCTYPE(
                                ctypes.c_long,
                                ctypes.c_void_p,
                                ctypes.POINTER(GUID),
                                wintypes.DWORD,
                                ctypes.c_void_p,
                                ctypes.POINTER(ctypes.c_void_p),
                            )(vtbl_dev[3])
                            meter_ptr = ctypes.c_void_p(0)
                            if activate(dev_ptr, ctypes.byref(IID_IAudioMeterInformation), CLSCTX_ALL, None, ctypes.byref(meter_ptr)) >= 0 and meter_ptr.value:
                                vtbl_m = ctypes.cast(meter_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                                get_peak = ctypes.WINFUNCTYPE(
                                    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)
                                )(vtbl_m[3])
                                meters.append((int(meter_ptr.value), get_peak))
                        finally:
                            com_release(int(dev_ptr.value))
            finally:
                com_release(int(col_ptr.value or 0))
                com_release(int(enum_ptr.value or 0))
            return meters

        meters: List[Tuple[int, object]] = []
        try:
            last_rebind = 0.0
            prev_energy = 0.0
            auto_ceiling = 0.25
            hist = [0.0] * 15
            while not self._stop.is_set():
                now = time.monotonic()
                if now - self._last_access > 6.0:
                    self._stop.wait(0.25)
                    continue
                if (not meters and (now - last_rebind) > 1.5) or (now - last_rebind) > 8.0:
                    for ptr_val, _ in meters:
                        com_release(ptr_val)
                    meters = bind_all_meters()
                    last_rebind = now

                max_raw = 0.0
                ok_any = False
                for ptr_val, get_peak in meters:
                    val = ctypes.c_float(0.0)
                    try:
                        hr = get_peak(ctypes.c_void_p(ptr_val), ctypes.byref(val))
                        if hr >= 0:
                            ok_any = True
                            v = float(val.value)
                            if v > max_raw:
                                max_raw = v
                    except Exception:
                        pass

                if ok_any:
                    if max_raw > auto_ceiling:
                        auto_ceiling = max_raw
                    else:
                        auto_ceiling = max(0.18, auto_ceiling * 0.992)
                    norm = max(0.0, min(1.0, max_raw / auto_ceiling)) if max_raw > 0.002 else 0.0
                    delta = norm - prev_energy
                    prev_energy = prev_energy * 0.72 + norm * 0.28
                    beat = max(0.0, min(1.0, (delta - 0.08) * 4.2))
                    hist = [norm] + hist[:-1]
                    bands = []
                    for i in range(15):
                        dist_c = abs(i - 7) / 7.0
                        tap = hist[min(14, int(dist_c * 6))]
                        wobble = 0.78 + 0.22 * math.sin(now * 9.0 + i * 0.8)
                        bands.append(max(0.0, min(1.0, tap * (1.0 - dist_c * 0.3) * wobble)))
                    with self._lock:
                        self._active = True
                        self._endpoint_count = len(meters)
                        self._peak = norm
                        self._beat = max(self._beat * 0.72, beat)
                        self._bands = bands
                else:
                    for ptr_val, _ in meters:
                        com_release(ptr_val)
                    meters = []
                    with self._lock:
                        self._active = False
                        self._endpoint_count = 0
                        self._peak = 0.0
                        self._beat = 0.0
                        self._bands = [0.0] * 15
                self._stop.wait(1.0 / 50.0)
        finally:
            for ptr_val, _ in meters:
                com_release(ptr_val)
            ole32.CoUninitialize()


class WindowsScreenSensor:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_read = 0.0
        self._last_access = 0.0
        self._grid: List[List[RGB]] = [[(0, 0, 0)] * 15 for _ in range(5)]
        self._avg: RGB = (0, 0, 0)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._started = False

    def ensure_started(self) -> None:
        self._last_access = time.monotonic()
        if IS_WINDOWS and not self._started:
            self._started = True
            self._stop.clear()
            self._thread = threading.Thread(target=self._capture_loop, name="fizz-screen-sensor", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def sample(self, now: float) -> Tuple[List[List[RGB]], RGB]:
        if not IS_WINDOWS:
            if now - self._last_read < (1.0 / 24.0):
                return self._grid, self._avg
            self._last_read = now
            grid: List[List[RGB]] = []
            r_sum = g_sum = b_sum = 0
            for y in range(5):
                row: List[RGB] = []
                for x in range(15):
                    r = int(127 + 120 * math.sin(now * 1.1 + x * 0.35))
                    g = int(127 + 120 * math.sin(now * 0.9 + y * 0.6 + 2.0))
                    b = int(127 + 120 * math.sin(now * 1.3 + (x + y) * 0.25 + 4.0))
                    row.append((r, g, b))
                    r_sum += r
                    g_sum += g
                    b_sum += b
                grid.append(row)
            self._grid = grid
            self._avg = (r_sum // 75, g_sum // 75, b_sum // 75)
            return self._grid, self._avg

        # Capture runs off the render thread so GPU/DWM readback never stalls lighting
        self.ensure_started()
        with self._lock:
            return self._grid, self._avg

    def _capture_loop(self) -> None:
        if not IS_WINDOWS:
            return
        from ctypes import wintypes

        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=False)
            kernel32.GetCurrentThread.restype = ctypes.c_void_p
            kernel32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
            kernel32.SetThreadPriority(kernel32.GetCurrentThread(), -1)  # THREAD_PRIORITY_BELOW_NORMAL
        except Exception:
            pass

        user32 = ctypes.WinDLL("user32", use_last_error=False)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=False)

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

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = 15
        bmi.biHeight = -5
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = (ctypes.c_ubyte * (15 * 5 * 4))()
        HALFTONE = 4
        SRCCOPY = 0x00CC0020

        hdc_mem = None
        hbmp = None
        old_bmp = None

        def release_gdi() -> None:
            nonlocal hdc_mem, hbmp, old_bmp
            if hdc_mem and old_bmp:
                try:
                    gdi32.SelectObject(hdc_mem, old_bmp)
                except Exception:
                    pass
            if hbmp:
                try:
                    gdi32.DeleteObject(hbmp)
                except Exception:
                    pass
            if hdc_mem:
                try:
                    gdi32.DeleteDC(hdc_mem)
                except Exception:
                    pass
            hdc_mem = hbmp = old_bmp = None

        try:
            while not self._stop.is_set():
                if time.monotonic() - self._last_access > 6.0:
                    release_gdi()
                    self._stop.wait(0.25)
                    continue
                try:
                    sw = user32.GetSystemMetrics(0)
                    sh = user32.GetSystemMetrics(1)
                    if sw > 0 and sh > 0:
                        hdc_screen = user32.GetDC(None)
                        if hdc_screen:
                            try:
                                if not hdc_mem:
                                    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
                                    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, 15, 5)
                                    old_bmp = gdi32.SelectObject(hdc_mem, hbmp)
                                    gdi32.SetStretchBltMode(hdc_mem, HALFTONE)
                                if hdc_mem and hbmp:
                                    ok_blt = gdi32.StretchBlt(hdc_mem, 0, 0, 15, 5, hdc_screen, 0, 0, sw, sh, SRCCOPY)
                                    ok_dib = ok_blt and gdi32.GetDIBits(hdc_mem, hbmp, 0, 5, ctypes.byref(buf), ctypes.byref(bmi), 0)
                                    if ok_dib:
                                        grid: List[List[RGB]] = []
                                        r_sum = g_sum = b_sum = 0
                                        idx = 0
                                        for _ in range(5):
                                            row: List[RGB] = []
                                            for _ in range(15):
                                                b, g, r = int(buf[idx]), int(buf[idx + 1]), int(buf[idx + 2])
                                                idx += 4
                                                row.append((r, g, b))
                                                r_sum += r
                                                g_sum += g
                                                b_sum += b
                                            grid.append(row)
                                        with self._lock:
                                            self._grid = grid
                                            self._avg = (r_sum // 75, g_sum // 75, b_sum // 75)
                                    else:
                                        release_gdi()
                            finally:
                                user32.ReleaseDC(None, hdc_screen)
                except Exception:
                    release_gdi()
                self._stop.wait(1.0 / 24.0)
        finally:
            release_gdi()


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class WindowsSystemSensors:
    def __init__(self) -> None:
        self._last_idle = 0
        self._last_kernel = 0
        self._last_user = 0
        self._last_cpu_t = 0.0
        self._cpu_load = 0.25
        self._last_ram_t = 0.0
        self._ram_load = 0.45
        self._user32 = ctypes.WinDLL("user32", use_last_error=False) if IS_WINDOWS else None
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=False) if IS_WINDOWS else None

    def read_cpu(self, now: float) -> float:
        if now - self._last_cpu_t < 0.5:
            return self._cpu_load
        self._last_cpu_t = now
        if not IS_WINDOWS or self._kernel32 is None:
            self._cpu_load = max(0.05, min(0.95, 0.35 + 0.3 * math.sin(now * 0.7) * math.cos(now * 0.31)))
            return self._cpu_load
        try:
            idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
            if self._kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                i_val = (idle.dwHighDateTime << 32) | idle.dwLowDateTime
                k_val = (kernel.dwHighDateTime << 32) | kernel.dwLowDateTime
                u_val = (user.dwHighDateTime << 32) | user.dwLowDateTime
                di = i_val - self._last_idle
                dk = k_val - self._last_kernel
                du = u_val - self._last_user
                self._last_idle, self._last_kernel, self._last_user = i_val, k_val, u_val
                total = dk + du
                if total > 0:
                    self._cpu_load = max(0.0, min(1.0, 1.0 - (di / total)))
        except Exception:
            pass
        return self._cpu_load

    def read_ram(self, now: float) -> float:
        if now - self._last_ram_t < 1.0:
            return self._ram_load
        self._last_ram_t = now
        if not IS_WINDOWS or self._kernel32 is None:
            self._ram_load = max(0.1, min(0.9, 0.48 + 0.15 * math.sin(now * 0.3)))
            return self._ram_load
        try:
            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if self._kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                self._ram_load = max(0.0, min(1.0, stat.dwMemoryLoad / 100.0))
        except Exception:
            pass
        return self._ram_load

    def read_cursor_norm(self, now: float) -> Tuple[float, float]:
        if not IS_WINDOWS or self._user32 is None:
            return (0.5 + 0.42 * math.sin(now * 1.1), 0.5 + 0.4 * math.cos(now * 0.85))
        try:
            pt = _POINT()
            if self._user32.GetCursorPos(ctypes.byref(pt)):
                sw = max(1, self._user32.GetSystemMetrics(0))
                sh = max(1, self._user32.GetSystemMetrics(1))
                return (max(0.0, min(1.0, pt.x / sw)), max(0.0, min(1.0, pt.y / sh)))
        except Exception:
            pass
        return (0.5, 0.5)
