import ctypes
import math
import struct
import sys
import threading
import time
from typing import List, Optional, Tuple

from .logger import get_logger

IS_WINDOWS = sys.platform == "win32"
RGB = Tuple[int, int, int]
_log = get_logger("sensors")


def _com_vtable(ptr_val: int):
    return ctypes.cast(ctypes.c_void_p(ptr_val), ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents


def _com_release(ptr_val: int) -> None:
    if ptr_val:
        try:
            rel = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(_com_vtable(ptr_val)[2])
            rel(ctypes.c_void_p(ptr_val))
        except Exception:
            pass


class _FftAnalyzer:
    """Zero-dependency radix-2 Cooley-Tukey FFT binned into 15 log-spaced audio bands."""

    def __init__(self, fft_size: int = 1024, sample_rate: int = 48000, band_count: int = 15) -> None:
        self.n = fft_size
        self.sample_rate = max(8000, sample_rate)
        self.band_count = band_count
        bits = fft_size.bit_length() - 1
        self._bitrev = [int(f"{i:0{bits}b}"[::-1], 2) for i in range(fft_size)]
        self._window = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (fft_size - 1)) for i in range(fft_size)]
        self._twiddles: List[List[Tuple[float, float]]] = []
        size = 2
        while size <= fft_size:
            half = size >> 1
            step = -2.0 * math.pi / size
            self._twiddles.append([(math.cos(step * k), math.sin(step * k)) for k in range(half)])
            size <<= 1
        self._band_bins = self._build_band_bins()
        self._band_ceil = [0.06] * band_count
        self._smooth_bands = [0.0] * band_count
        self._prev_bass = 0.0
        self._beat = 0.0

    def set_sample_rate(self, sr: int) -> None:
        sr = max(8000, int(sr))
        if sr != self.sample_rate:
            self.sample_rate = sr
            self._band_bins = self._build_band_bins()

    def _build_band_bins(self) -> List[Tuple[int, int]]:
        f_min = 45.0
        f_max = min(14000.0, self.sample_rate * 0.45)
        bin_hz = self.sample_rate / float(self.n)
        max_bin = (self.n >> 1) - 1
        bins: List[Tuple[int, int]] = []
        for i in range(self.band_count):
            lo_f = f_min * ((f_max / f_min) ** (i / self.band_count))
            hi_f = f_min * ((f_max / f_min) ** ((i + 1) / self.band_count))
            b0 = max(1, min(max_bin, int(lo_f / bin_hz)))
            b1 = max(b0 + 1, min(max_bin + 1, int(math.ceil(hi_f / bin_hz))))
            bins.append((b0, b1))
        return bins

    def process(self, samples: List[float]) -> Tuple[float, float, List[float], float, float, float]:
        n = self.n
        if len(samples) < n:
            samples = [0.0] * (n - len(samples)) + samples
        elif len(samples) > n:
            samples = samples[-n:]

        # Skip FFT completely when buffer is silent
        max_abs = max(abs(x) for x in samples)
        if max_abs < 1e-4:
            self._smooth_bands = [b * 0.72 for b in self._smooth_bands]
            self._beat *= 0.65
            self._prev_bass *= 0.75
            bass = sum(self._smooth_bands[0:4]) / 4.0
            mid = sum(self._smooth_bands[4:10]) / 6.0
            treble = sum(self._smooth_bands[10:15]) / 5.0
            peak = max(self._smooth_bands) if self._smooth_bands else 0.0
            return peak, self._beat, list(self._smooth_bands), bass, mid, treble

        bitrev = self._bitrev
        win = self._window
        re = [samples[bitrev[i]] * win[bitrev[i]] for i in range(n)]
        im = [0.0] * n
        size = 2
        stage = 0
        while size <= n:
            half = size >> 1
            tw = self._twiddles[stage]
            for start in range(0, n, size):
                for k in range(half):
                    wr, wi = tw[k]
                    i1 = start + k
                    i2 = i1 + half
                    xr, xi = re[i2], im[i2]
                    tr = wr * xr - wi * xi
                    ti = wr * xi + wi * xr
                    re[i2] = re[i1] - tr
                    im[i2] = im[i1] - ti
                    re[i1] += tr
                    im[i1] += ti
            size <<= 1
            stage += 1

        inv = 2.0 / n
        raw_bands: List[float] = []
        norm_bands: List[float] = []
        for i, (b0, b1) in enumerate(self._band_bins):
            acc = 0.0
            for b in range(b0, b1):
                acc += math.hypot(re[b], im[b]) * inv
            val = acc / max(1, b1 - b0)
            # Mild perceptual treble lift since music energy rolls off with frequency
            val *= 1.0 + (i / max(1, self.band_count - 1)) * 2.2
            raw_bands.append(val)
            ceil = max(0.035, self._band_ceil[i] * 0.992)
            if val > ceil:
                ceil = val
            self._band_ceil[i] = ceil
            norm = max(0.0, min(1.0, val / ceil)) if val > 0.001 else 0.0
            prev = self._smooth_bands[i]
            smoothed = prev * 0.35 + norm * 0.65 if norm > prev else prev * 0.72 + norm * 0.28
            self._smooth_bands[i] = smoothed
            norm_bands.append(smoothed)

        bass = sum(norm_bands[0:4]) / 4.0
        mid = sum(norm_bands[4:10]) / 6.0
        treble = sum(norm_bands[10:15]) / 5.0
        delta = bass - self._prev_bass
        self._prev_bass = self._prev_bass * 0.68 + bass * 0.32
        onset = max(0.0, min(1.0, (delta - 0.08) * 4.0))
        self._beat = max(self._beat * 0.70, onset)
        peak = max(norm_bands) if norm_bands else 0.0
        return peak, self._beat, norm_bands, bass, mid, treble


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


class WindowsFftAudioSensor:
    """Real WASAPI loopback PCM capture analyzed via pure-Python radix-2 FFT."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._started = False
        self._active = False
        self._sample_rate = 0
        self._peak = 0.0
        self._beat = 0.0
        self._bass = 0.0
        self._mid = 0.0
        self._treble = 0.0
        self._bands: List[float] = [0.0] * 15
        self._last_access = 0.0
        self.last_error: Optional[str] = None

    def ensure_started(self) -> None:
        self._last_access = time.monotonic()
        if not self._started:
            self._started = True
            self._stop.clear()
            self._thread = threading.Thread(target=self._capture_loop, name="fizz-audio-fft", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        with self._lock:
            return {
                "active": self._active,
                "sampleRate": self._sample_rate,
                "peak": round(self._peak, 3),
                "error": self.last_error,
            }

    def sample(self, now: float) -> Tuple[float, float, List[float], float, float, float]:
        self.ensure_started()
        if not IS_WINDOWS:
            bands = [
                max(0.0, min(1.0, 0.45 + 0.42 * math.sin(now * (3.0 + i * 0.45) + i * 0.7)))
                for i in range(15)
            ]
            bass = sum(bands[0:4]) / 4.0
            mid = sum(bands[4:10]) / 6.0
            treble = sum(bands[10:15]) / 5.0
            beat = 1.0 if bass > 0.72 else 0.0
            return max(bands), beat, bands, bass, mid, treble
        with self._lock:
            return self._peak, self._beat, list(self._bands), self._bass, self._mid, self._treble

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

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        def make_guid(s: str) -> GUID:
            h = s.strip("{}").replace("-", "")
            return GUID(
                int(h[0:8], 16),
                int(h[8:12], 16),
                int(h[12:16], 16),
                (ctypes.c_ubyte * 8)(*[int(h[16 + i * 2 : 18 + i * 2], 16) for i in range(8)]),
            )

        CLSID_MMDeviceEnumerator = make_guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
        IID_IMMDeviceEnumerator = make_guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        IID_IAudioClient = make_guid("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
        IID_IAudioCaptureClient = make_guid("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
        CLSCTX_ALL = 23
        AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
        AUDCLNT_BUFFERFLAGS_SILENT = 0x00000002

        ole32 = ctypes.WinDLL("ole32", use_last_error=False)
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []
        ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(GUID),
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        ole32.CoCreateInstance.restype = ctypes.c_long
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoInitializeEx(None, 0)

        analyzer = _FftAnalyzer(fft_size=1024, sample_rate=48000, band_count=15)
        ring: List[float] = [0.0] * 1024

        audio_client = 0
        capture_client = 0
        channels = 2
        bits = 32
        is_float = True
        sample_rate = 48000
        last_bind = 0.0

        def release_stream() -> None:
            nonlocal audio_client, capture_client
            if audio_client:
                try:
                    vt = _com_vtable(audio_client)
                    ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vt[11])(ctypes.c_void_p(audio_client))  # Stop
                except Exception:
                    pass
            _com_release(capture_client)
            _com_release(audio_client)
            capture_client = 0
            audio_client = 0

        def bind_loopback() -> bool:
            nonlocal audio_client, capture_client, channels, bits, is_float, sample_rate
            release_stream()
            enum_p = ctypes.c_void_p(0)
            dev_p = ctypes.c_void_p(0)
            pwfx = ctypes.c_void_p(0)
            try:
                hr = ole32.CoCreateInstance(
                    ctypes.byref(CLSID_MMDeviceEnumerator),
                    None,
                    CLSCTX_ALL,
                    ctypes.byref(IID_IMMDeviceEnumerator),
                    ctypes.byref(enum_p),
                )
                if hr < 0 or not enum_p.value:
                    self.last_error = f"MMDeviceEnumerator failed (0x{hr & 0xFFFFFFFF:X})"
                    return False
                get_def = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(_com_vtable(enum_p.value)[4])
                hr = get_def(enum_p, 0, 1, ctypes.byref(dev_p))  # eRender, eMultimedia
                if hr < 0 or not dev_p.value:
                    self.last_error = f"GetDefaultAudioEndpoint failed (0x{hr & 0xFFFFFFFF:X})"
                    return False

                cli_p = ctypes.c_void_p(0)
                activate = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(_com_vtable(dev_p.value)[3])
                hr = activate(dev_p, ctypes.byref(IID_IAudioClient), CLSCTX_ALL, None, ctypes.byref(cli_p))
                if hr < 0 or not cli_p.value:
                    self.last_error = f"Activate IAudioClient failed (0x{hr & 0xFFFFFFFF:X})"
                    return False
                audio_client = int(cli_p.value)

                get_mix = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(_com_vtable(audio_client)[8])
                hr = get_mix(ctypes.c_void_p(audio_client), ctypes.byref(pwfx))
                if hr < 0 or not pwfx.value:
                    self.last_error = f"GetMixFormat failed (0x{hr & 0xFFFFFFFF:X})"
                    release_stream()
                    return False

                fmt_bytes = ctypes.string_at(pwfx.value, 40)
                w_tag, n_ch, n_sr, _n_avg, _n_align, n_bits, cb_size = struct.unpack_from("<HHIIHHH", fmt_bytes, 0)
                channels = max(1, int(n_ch))
                sample_rate = max(8000, int(n_sr))
                bits = int(n_bits)
                if w_tag == 0xFFFE and cb_size >= 22:
                    sub_d1 = struct.unpack_from("<I", fmt_bytes, 24)[0]
                    is_float = sub_d1 == 3
                else:
                    is_float = w_tag == 3
                if not ((is_float and bits == 32) or (not is_float and bits == 16)):
                    self.last_error = f"Unsupported mix format (float={is_float}, bits={bits})"
                    release_stream()
                    return False

                init_fn = ctypes.WINFUNCTYPE(
                    ctypes.c_long, ctypes.c_void_p, ctypes.c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_void_p, ctypes.c_void_p
                )(_com_vtable(audio_client)[3])
                hr = init_fn(ctypes.c_void_p(audio_client), 0, AUDCLNT_STREAMFLAGS_LOOPBACK, 1000000, 0, pwfx, None)
                if hr < 0:
                    self.last_error = f"IAudioClient::Initialize failed (0x{hr & 0xFFFFFFFF:X})"
                    release_stream()
                    return False

                cap_p = ctypes.c_void_p(0)
                get_svc = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(_com_vtable(audio_client)[14])
                hr = get_svc(ctypes.c_void_p(audio_client), ctypes.byref(IID_IAudioCaptureClient), ctypes.byref(cap_p))
                if hr < 0 or not cap_p.value:
                    self.last_error = f"GetService(IAudioCaptureClient) failed (0x{hr & 0xFFFFFFFF:X})"
                    release_stream()
                    return False
                capture_client = int(cap_p.value)

                start_fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(_com_vtable(audio_client)[10])
                hr = start_fn(ctypes.c_void_p(audio_client))
                if hr < 0:
                    self.last_error = f"IAudioClient::Start failed (0x{hr & 0xFFFFFFFF:X})"
                    release_stream()
                    return False

                analyzer.set_sample_rate(sample_rate)
                self.last_error = None
                _log.info("WASAPI loopback FFT active (%d Hz, %d ch, %d-bit %s)", sample_rate, channels, bits, "float" if is_float else "pcm")
                return True
            except Exception as exc:
                self.last_error = str(exc)
                _log.warning("WASAPI loopback bind failed: %s", exc)
                release_stream()
                return False
            finally:
                if pwfx.value:
                    ole32.CoTaskMemFree(pwfx)
                _com_release(int(dev_p.value or 0))
                _com_release(int(enum_p.value or 0))

        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if now - self._last_access > 6.0:
                    release_stream()
                    with self._lock:
                        self._active = False
                    self._stop.wait(0.25)
                    continue

                if not capture_client:
                    if now - last_bind > 1.5:
                        last_bind = now
                        bind_loopback()
                    if not capture_client:
                        with self._lock:
                            self._active = False
                            self._sample_rate = 0
                            self._peak = 0.0
                            self._beat = 0.0
                            self._bass = self._mid = self._treble = 0.0
                            self._bands = [0.0] * 15
                        self._stop.wait(0.15)
                        continue

                try:
                    vt_cap = _com_vtable(capture_client)
                    get_next_sz = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT))(vt_cap[5])
                    get_buf = ctypes.WINFUNCTYPE(
                        ctypes.c_long,
                        ctypes.c_void_p,
                        ctypes.POINTER(ctypes.c_void_p),
                        ctypes.POINTER(wintypes.UINT),
                        ctypes.POINTER(wintypes.DWORD),
                        ctypes.POINTER(ctypes.c_uint64),
                        ctypes.POINTER(ctypes.c_uint64),
                    )(vt_cap[3])
                    rel_buf = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.UINT)(vt_cap[4])

                    new_samples: List[float] = []
                    for _ in range(8):
                        pkt_frames = wintypes.UINT(0)
                        hr = get_next_sz(ctypes.c_void_p(capture_client), ctypes.byref(pkt_frames))
                        if hr < 0:
                            raise RuntimeError(f"GetNextPacketSize 0x{hr & 0xFFFFFFFF:X}")
                        if pkt_frames.value == 0:
                            break
                        data_ptr = ctypes.c_void_p(0)
                        n_frames = wintypes.UINT(0)
                        flags = wintypes.DWORD(0)
                        hr = get_buf(ctypes.c_void_p(capture_client), ctypes.byref(data_ptr), ctypes.byref(n_frames), ctypes.byref(flags), None, None)
                        if hr < 0:
                            raise RuntimeError(f"GetBuffer 0x{hr & 0xFFFFFFFF:X}")
                        frames = int(n_frames.value)
                        try:
                            if flags.value & AUDCLNT_BUFFERFLAGS_SILENT or not data_ptr.value:
                                new_samples.extend([0.0] * frames)
                            else:
                                byte_len = frames * channels * (4 if is_float else 2)
                                raw = ctypes.string_at(data_ptr.value, byte_len)
                                if is_float:
                                    vals = struct.unpack(f"<{frames * channels}f", raw)
                                    inv_ch = 1.0 / channels
                                    for i in range(0, len(vals), channels):
                                        new_samples.append(sum(vals[i : i + channels]) * inv_ch)
                                else:
                                    vals = struct.unpack(f"<{frames * channels}h", raw)
                                    inv_scale = 1.0 / (32768.0 * channels)
                                    for i in range(0, len(vals), channels):
                                        new_samples.append(sum(vals[i : i + channels]) * inv_scale)
                        finally:
                            rel_buf(ctypes.c_void_p(capture_client), n_frames)

                    if new_samples:
                        if len(new_samples) >= 1024:
                            ring = new_samples[-1024:]
                        else:
                            ring = ring[len(new_samples) :] + new_samples
                    peak, beat, bands, bass, mid, treble = analyzer.process(ring)
                    with self._lock:
                        self._active = True
                        self._sample_rate = sample_rate
                        self._peak = peak
                        self._beat = beat
                        self._bass = bass
                        self._mid = mid
                        self._treble = treble
                        self._bands = bands
                except Exception as exc:
                    self.last_error = str(exc)
                    _log.warning("WASAPI loopback stream error: %s", exc)
                    release_stream()
                    with self._lock:
                        self._active = False
                self._stop.wait(1.0 / 35.0)
        finally:
            release_stream()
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
        self.backend = "sim" if not IS_WINDOWS else "idle"
        self.last_error: Optional[str] = None

    def ensure_started(self) -> None:
        self._last_access = time.monotonic()
        if IS_WINDOWS and not self._started:
            self._started = True
            self._stop.clear()
            self._thread = threading.Thread(target=self._capture_loop, name="fizz-screen-sensor", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        return {"backend": self.backend, "error": self.last_error}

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

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        def make_guid(s: str) -> GUID:
            h = s.strip("{}").replace("-", "")
            return GUID(
                int(h[0:8], 16),
                int(h[8:12], 16),
                int(h[12:16], 16),
                (ctypes.c_ubyte * 8)(*[int(h[16 + i * 2 : 18 + i * 2], 16) for i in range(8)]),
            )

        class DXGI_SAMPLE_DESC(ctypes.Structure):
            _fields_ = [("Count", wintypes.UINT), ("Quality", wintypes.UINT)]

        class D3D11_TEXTURE2D_DESC(ctypes.Structure):
            _fields_ = [
                ("Width", wintypes.UINT),
                ("Height", wintypes.UINT),
                ("MipLevels", wintypes.UINT),
                ("ArraySize", wintypes.UINT),
                ("Format", wintypes.UINT),
                ("SampleDesc", DXGI_SAMPLE_DESC),
                ("Usage", wintypes.UINT),
                ("BindFlags", wintypes.UINT),
                ("CPUAccessFlags", wintypes.UINT),
                ("MiscFlags", wintypes.UINT),
            ]

        class D3D11_MAPPED_SUBRESOURCE(ctypes.Structure):
            _fields_ = [("pData", ctypes.c_void_p), ("RowPitch", wintypes.UINT), ("DepthPitch", wintypes.UINT)]

        class DXGI_OUTDUPL_FRAME_INFO(ctypes.Structure):
            _fields_ = [("raw", ctypes.c_ubyte * 64)]

        IID_IDXGIDevice = make_guid("{54EC77FA-1377-44E6-8C32-88FD5F44C84C}")
        IID_IDXGIOutput1 = make_guid("{00CDDEA8-939B-4B83-A340-A685226666CC}")
        IID_ID3D11Texture2D = make_guid("{6F15AAF2-D208-4E89-9AB4-489535D34F9C}")
        DXGI_ERROR_WAIT_TIMEOUT = 0x887A0027

        d3d_dev = 0
        d3d_ctx = 0
        dxgi_dup = 0
        staging = 0
        staging_w = 0
        staging_h = 0
        staging_fmt = 0
        next_dxgi_retry = 0.0

        def release_dxgi() -> None:
            nonlocal d3d_dev, d3d_ctx, dxgi_dup, staging, staging_w, staging_h, staging_fmt
            _com_release(staging)
            _com_release(dxgi_dup)
            _com_release(d3d_ctx)
            _com_release(d3d_dev)
            staging = dxgi_dup = d3d_ctx = d3d_dev = 0
            staging_w = staging_h = staging_fmt = 0

        def init_dxgi() -> bool:
            nonlocal d3d_dev, d3d_ctx, dxgi_dup
            release_dxgi()
            dxgi_dev = 0
            adap = 0
            out0 = 0
            out1 = 0
            try:
                d3d11 = ctypes.WinDLL("d3d11", use_last_error=False)
                dev_p = ctypes.c_void_p(0)
                ctx_p = ctypes.c_void_p(0)
                fl = ctypes.c_uint(0)
                hr = d3d11.D3D11CreateDevice(None, 1, None, 0, None, 0, 7, ctypes.byref(dev_p), ctypes.byref(fl), ctypes.byref(ctx_p))
                if hr < 0 or not dev_p.value or not ctx_p.value:
                    self.last_error = f"D3D11CreateDevice failed (0x{hr & 0xFFFFFFFF:X})"
                    return False
                d3d_dev = int(dev_p.value)
                d3d_ctx = int(ctx_p.value)

                qi = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
                p = ctypes.c_void_p(0)
                if qi(_com_vtable(d3d_dev)[0])(ctypes.c_void_p(d3d_dev), ctypes.byref(IID_IDXGIDevice), ctypes.byref(p)) < 0 or not p.value:
                    raise RuntimeError("QI IDXGIDevice failed")
                dxgi_dev = int(p.value)

                p = ctypes.c_void_p(0)
                if ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(_com_vtable(dxgi_dev)[7])(ctypes.c_void_p(dxgi_dev), ctypes.byref(p)) < 0 or not p.value:
                    raise RuntimeError("GetAdapter failed")
                adap = int(p.value)

                p = ctypes.c_void_p(0)
                if ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))(_com_vtable(adap)[7])(ctypes.c_void_p(adap), 0, ctypes.byref(p)) < 0 or not p.value:
                    raise RuntimeError("EnumOutputs(0) failed")
                out0 = int(p.value)

                p = ctypes.c_void_p(0)
                if qi(_com_vtable(out0)[0])(ctypes.c_void_p(out0), ctypes.byref(IID_IDXGIOutput1), ctypes.byref(p)) < 0 or not p.value:
                    raise RuntimeError("QI IDXGIOutput1 failed")
                out1 = int(p.value)

                p = ctypes.c_void_p(0)
                hr = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(_com_vtable(out1)[22])(ctypes.c_void_p(out1), ctypes.c_void_p(d3d_dev), ctypes.byref(p))
                if hr < 0 or not p.value:
                    raise RuntimeError(f"DuplicateOutput failed (0x{hr & 0xFFFFFFFF:X})")
                dxgi_dup = int(p.value)
                self.backend = "dxgi"
                self.last_error = None
                _log.info("Screen capture using DXGI Desktop Duplication")
                return True
            except Exception as exc:
                self.last_error = str(exc)
                _log.warning("DXGI init unavailable, falling back to GDI: %s", exc)
                release_dxgi()
                return False
            finally:
                _com_release(out1)
                _com_release(out0)
                _com_release(adap)
                _com_release(dxgi_dev)

        def capture_dxgi() -> bool:
            nonlocal staging, staging_w, staging_h, staging_fmt
            fi = DXGI_OUTDUPL_FRAME_INFO()
            res_p = ctypes.c_void_p(0)
            vt_dup = _com_vtable(dxgi_dup)
            acquire = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(DXGI_OUTDUPL_FRAME_INFO), ctypes.POINTER(ctypes.c_void_p))(vt_dup[8])
            release_frame = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vt_dup[14])
            hr = acquire(ctypes.c_void_p(dxgi_dup), 25, ctypes.byref(fi), ctypes.byref(res_p))
            if (hr & 0xFFFFFFFF) == DXGI_ERROR_WAIT_TIMEOUT:
                return True  # No new frame; keep cached grid at near-0% CPU
            if hr < 0 or not res_p.value:
                raise RuntimeError(f"AcquireNextFrame 0x{hr & 0xFFFFFFFF:X}")
            tex = 0
            try:
                p = ctypes.c_void_p(0)
                qi = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(_com_vtable(int(res_p.value))[0])
                if qi(res_p, ctypes.byref(IID_ID3D11Texture2D), ctypes.byref(p)) < 0 or not p.value:
                    raise RuntimeError("QI ID3D11Texture2D failed")
                tex = int(p.value)
                desc = D3D11_TEXTURE2D_DESC()
                ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(D3D11_TEXTURE2D_DESC))(_com_vtable(tex)[10])(ctypes.c_void_p(tex), ctypes.byref(desc))
                w, h, fmt = int(desc.Width), int(desc.Height), int(desc.Format)
                if w <= 0 or h <= 0 or fmt not in (87, 28):
                    raise RuntimeError(f"Unsupported DXGI frame {w}x{h} fmt={fmt}")
                if not staging or w != staging_w or h != staging_h or fmt != staging_fmt:
                    _com_release(staging)
                    staging = 0
                    sdesc = D3D11_TEXTURE2D_DESC(w, h, 1, 1, fmt, DXGI_SAMPLE_DESC(1, 0), 3, 0, 0x20000, 0)
                    sp = ctypes.c_void_p(0)
                    hr2 = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(D3D11_TEXTURE2D_DESC), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(_com_vtable(d3d_dev)[5])(ctypes.c_void_p(d3d_dev), ctypes.byref(sdesc), None, ctypes.byref(sp))
                    if hr2 < 0 or not sp.value:
                        raise RuntimeError(f"CreateTexture2D staging failed (0x{hr2 & 0xFFFFFFFF:X})")
                    staging = int(sp.value)
                    staging_w, staging_h, staging_fmt = w, h, fmt

                vt_ctx = _com_vtable(d3d_ctx)
                ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(vt_ctx[47])(ctypes.c_void_p(d3d_ctx), ctypes.c_void_p(staging), ctypes.c_void_p(tex))
                mapped = D3D11_MAPPED_SUBRESOURCE()
                hr3 = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT, wintypes.UINT, wintypes.UINT, ctypes.POINTER(D3D11_MAPPED_SUBRESOURCE))(vt_ctx[14])(ctypes.c_void_p(d3d_ctx), ctypes.c_void_p(staging), 0, 1, 0, ctypes.byref(mapped))
                if hr3 < 0 or not mapped.pData:
                    raise RuntimeError(f"Map failed (0x{hr3 & 0xFFFFFFFF:X})")
                try:
                    pitch = int(mapped.RowPitch)
                    base = int(mapped.pData)
                    row_bytes = w * 4
                    is_bgra = fmt == 87
                    # Sample 2x2 points per cell across only 10 scanlines (fast even at 4K)
                    sample_xs = [(int((cx + 0.3) * w / 15) * 4, int((cx + 0.7) * w / 15) * 4) for cx in range(15)]
                    grid: List[List[RGB]] = []
                    r_sum = g_sum = b_sum = 0
                    for cy in range(5):
                        s0 = ctypes.string_at(base + int((cy + 0.3) * h / 5) * pitch, row_bytes)
                        s1 = ctypes.string_at(base + int((cy + 0.7) * h / 5) * pitch, row_bytes)
                        row: List[RGB] = []
                        for x0, x1 in sample_xs:
                            if is_bgra:
                                r = (s0[x0 + 2] + s0[x1 + 2] + s1[x0 + 2] + s1[x1 + 2]) >> 2
                                g = (s0[x0 + 1] + s0[x1 + 1] + s1[x0 + 1] + s1[x1 + 1]) >> 2
                                b = (s0[x0] + s0[x1] + s1[x0] + s1[x1]) >> 2
                            else:
                                r = (s0[x0] + s0[x1] + s1[x0] + s1[x1]) >> 2
                                g = (s0[x0 + 1] + s0[x1 + 1] + s1[x0 + 1] + s1[x1 + 1]) >> 2
                                b = (s0[x0 + 2] + s0[x1 + 2] + s1[x0 + 2] + s1[x1 + 2]) >> 2
                            row.append((r, g, b))
                            r_sum += r
                            g_sum += g
                            b_sum += b
                        grid.append(row)
                    with self._lock:
                        self._grid = grid
                        self._avg = (r_sum // 75, g_sum // 75, b_sum // 75)
                finally:
                    ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT)(vt_ctx[15])(ctypes.c_void_p(d3d_ctx), ctypes.c_void_p(staging), 0)
                return True
            finally:
                _com_release(tex)
                _com_release(int(res_p.value))
                release_frame(ctypes.c_void_p(dxgi_dup))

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
                now = time.monotonic()
                if now - self._last_access > 6.0:
                    release_dxgi()
                    release_gdi()
                    self.backend = "idle"
                    self._stop.wait(0.25)
                    continue

                if not dxgi_dup and now >= next_dxgi_retry:
                    if not init_dxgi():
                        next_dxgi_retry = now + 10.0

                if dxgi_dup:
                    try:
                        if capture_dxgi():
                            self._stop.wait(1.0 / 24.0)
                            continue
                    except Exception as exc:
                        self.last_error = str(exc)
                        _log.warning("DXGI capture lost, switching to GDI: %s", exc)
                        release_dxgi()
                        next_dxgi_retry = now + 10.0

                self.backend = "gdi"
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
                                        grid = []
                                        r_sum = g_sum = b_sum = 0
                                        idx = 0
                                        for _ in range(5):
                                            row = []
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
                except Exception as exc:
                    self.last_error = str(exc)
                    release_gdi()
                self._stop.wait(1.0 / 24.0)
        finally:
            release_dxgi()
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
