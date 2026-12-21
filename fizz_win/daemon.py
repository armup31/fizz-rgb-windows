import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import __version__
from .effects import EFFECT_CATALOG, EffectEngine
from .hid_windows import BaseHidTransport, MockHidTransport, WindowsHidTransport
from .key_capture_windows import WindowsKeyCapture
from .logger import get_log_path, get_logger
from .protocol import (
    KEY_COUNT,
    apply_tonality,
    encode_per_key_frame,
    layout_to_dict,
    parse_color,
    rgb_to_hex,
)
from .tray_windows import (
    WindowsTrayIcon,
    _resolve_pythonw,
    acquire_single_instance_mutex,
    ask_close_preference_windows,
    close_ui_windows,
    dedupe_autostart_on_boot,
    enable_dpi_awareness,
    get_windows_autostart,
    open_ui_window,
    release_single_instance_mutex,
    set_windows_autostart,
)
from .updater import GitHubUpdater

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 47617
TARGET_FPS = 30.0
RECONNECT_INTERVAL_S = 2.0
AUTHOR_URL = "https://infinite.is-a.dev"
IS_WINDOWS = sys.platform == "win32"
_log = get_logger("daemon")


def configure_windows_daemon_priority() -> None:
    """Prevent Windows EcoQoS/timer throttling and elevate daemon priority under game/CPU load."""
    if not IS_WINDOWS:
        return
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.SetPriorityClass.restype = wintypes.BOOL
        proc = kernel32.GetCurrentProcess()

        class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
            _fields_ = [
                ("Version", wintypes.ULONG),
                ("ControlMask", wintypes.ULONG),
                ("StateMask", wintypes.ULONG),
            ]

        kernel32.SetProcessInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.SetProcessInformation.restype = wintypes.BOOL

        # Opt out of EcoQoS CPU throttling (0x1) and Win11 background timer-resolution ignoring (0x4)
        ProcessPowerThrottling = 4
        for mask in (0x1 | 0x4, 0x1):
            state = PROCESS_POWER_THROTTLING_STATE(1, mask, 0)
            if kernel32.SetProcessInformation(proc, ProcessPowerThrottling, ctypes.byref(state), ctypes.sizeof(state)):
                break

        ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000
        kernel32.SetPriorityClass(proc, ABOVE_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass


def _set_windows_thread_priority(level: int) -> None:
    if not IS_WINDOWS:
        return
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=False)
        kernel32.GetCurrentThread.restype = ctypes.c_void_p
        kernel32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
        kernel32.SetThreadPriority(kernel32.GetCurrentThread(), level)
    except Exception:
        pass


def _enable_windows_high_res_timer() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        winmm = ctypes.WinDLL("winmm", use_last_error=False)
        winmm.timeBeginPeriod.argtypes = [ctypes.c_uint]
        winmm.timeBeginPeriod.restype = ctypes.c_uint
        return winmm.timeBeginPeriod(1) == 0
    except Exception:
        return False


def _disable_windows_high_res_timer() -> None:
    if not IS_WINDOWS:
        return
    try:
        winmm = ctypes.WinDLL("winmm", use_last_error=False)
        winmm.timeEndPeriod.argtypes = [ctypes.c_uint]
        winmm.timeEndPeriod.restype = ctypes.c_uint
        winmm.timeEndPeriod(1)
    except Exception:
        pass


def get_config_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "fizz-rgb"
    return Path.home() / ".config" / "fizz-rgb"


class SettingsStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (get_config_dir() / "settings.json")
        self._lock = threading.Lock()
        self.data: dict = {
            "closeBehavior": "ask",
            "windowWidth": 1100,
            "windowHeight": 740,
            "startMinimized": False,
        }
        self.load()

    def load(self) -> None:
        with self._lock:
            if not self.path.exists():
                return
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data.update(loaded)
            except Exception:
                pass

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def get_all(self) -> dict:
        with self._lock:
            out = dict(self.data)
        out["autostart"] = get_windows_autostart()
        return out

    def update(self, patch: dict) -> dict:
        dirty = False
        if "closeBehavior" in patch and patch["closeBehavior"] in ("ask", "tray", "exit"):
            with self._lock:
                self.data["closeBehavior"] = patch["closeBehavior"]
            dirty = True
        if "windowWidth" in patch and "windowHeight" in patch:
            try:
                w = max(560, min(3840, int(patch["windowWidth"])))
                h = max(440, min(2160, int(patch["windowHeight"])))
                with self._lock:
                    self.data["windowWidth"] = w
                    self.data["windowHeight"] = h
                dirty = True
            except Exception:
                pass
        if "dismissedUpdateSha" in patch:
            val = patch["dismissedUpdateSha"]
            with self._lock:
                self.data["dismissedUpdateSha"] = str(val).strip() if val else ""
            dirty = True
        if "startMinimized" in patch:
            with self._lock:
                self.data["startMinimized"] = bool(patch["startMinimized"])
            dirty = True
        if dirty:
            self.save()
        with self._lock:
            start_min = bool(self.data.get("startMinimized", False))
        if "autostart" in patch:
            set_windows_autostart(bool(patch["autostart"]), start_minimized=start_min)
        elif "startMinimized" in patch and get_windows_autostart():
            set_windows_autostart(True, start_minimized=start_min)
        return self.get_all()


class ProfileStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (get_config_dir() / "profiles.json")
        self._lock = threading.Lock()
        self.profiles: Dict[str, dict] = {}
        self.last_active: Optional[str] = None
        self.load()

    def load(self) -> None:
        with self._lock:
            if not self.path.exists():
                return
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.profiles = dict(data.get("profiles", {}))
                self.last_active = data.get("lastActive")
            except Exception:
                self.profiles = {}

    def save_to_disk(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"profiles": self.profiles, "lastActive": self.last_active}
            self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list_profiles(self) -> Dict[str, dict]:
        with self._lock:
            return dict(self.profiles)

    def upsert(self, name: str, entry: dict) -> None:
        with self._lock:
            self.profiles[name] = entry
        self.save_to_disk()

    def delete(self, name: str) -> bool:
        with self._lock:
            if name not in self.profiles:
                return False
            del self.profiles[name]
            if self.last_active == name:
                self.last_active = None
        self.save_to_disk()
        return True

    def set_last_active(self, name: Optional[str]) -> None:
        with self._lock:
            self.last_active = name
        self.save_to_disk()


class FizzDaemon:
    def __init__(
        self,
        transport: Optional[BaseHidTransport] = None,
        profile_store: Optional[ProfileStore] = None,
        settings_store: Optional[SettingsStore] = None,
        fps: float = TARGET_FPS,
        updater: Optional[GitHubUpdater] = None,
        auto_check_updates: bool = False,
    ) -> None:
        self.transport = transport or WindowsHidTransport()
        self.profiles = profile_store or ProfileStore()
        self.settings = settings_store or SettingsStore()
        self.updater = updater or GitHubUpdater()
        self._auto_check_updates = auto_check_updates
        self.engine = EffectEngine()
        self.fps = fps
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._render_thread: Optional[threading.Thread] = None
        self._last_frame_rgb: List[Tuple[int, int, int]] = [(0, 0, 0)] * KEY_COUNT
        self._last_wire_frame: Optional[bytes] = None
        self._last_reconnect = 0.0
        self._fps_actual = 0.0
        self._running = True
        self._key_capture = WindowsKeyCapture(
            on_press=self._handle_key_press,
            on_press_batch=self._handle_key_press_batch,
        )
        self._on_shutdown_cb: Optional[Callable[[], None]] = None
        self._on_restart_cb: Optional[Callable[[], None]] = None
        self._shutting_down = False
        self._close_prompt_lock = threading.Lock()

    def set_shutdown_callback(self, cb: Callable[[], None]) -> None:
        self._on_shutdown_cb = cb

    def set_restart_callback(self, cb: Callable[[], None]) -> None:
        self._on_restart_cb = cb

    def request_shutdown(self) -> None:
        self._shutting_down = True
        if self._on_shutdown_cb:
            threading.Thread(target=self._on_shutdown_cb, daemon=True).start()

    def update_status(self) -> dict:
        dismissed_sha = self.settings.get_all().get("dismissedUpdateSha") or None
        return self.updater.status(dismissed_sha=dismissed_sha)

    def check_for_updates(self) -> dict:
        self.updater.check()
        return self.update_status()

    def dismiss_update(self) -> dict:
        st = self.update_status()
        remote_full = st.get("remoteShaFull")
        if remote_full:
            self.settings.update({"dismissedUpdateSha": remote_full})
        return self.update_status()

    def apply_update(self) -> dict:
        result = self.updater.apply()
        if result.get("ok"):
            self.settings.update({"dismissedUpdateSha": ""})
            if self._on_restart_cb:
                result["restarting"] = True
                self._shutting_down = True
                threading.Thread(target=self._on_restart_cb, daemon=True).start()
            else:
                result["restarting"] = False
        return result

    def handle_ui_closed(self, payload: Optional[dict] = None) -> dict:
        if payload and "windowWidth" in payload and "windowHeight" in payload:
            self.settings.update(payload)
        if self._shutting_down:
            return {"action": "exit"}
        if not self._close_prompt_lock.acquire(blocking=False):
            return {"action": "pending"}
        try:
            behavior = self.settings.get_all().get("closeBehavior", "ask")
            if behavior == "ask":
                behavior = ask_close_preference_windows()
                self.settings.update({"closeBehavior": behavior})
            if behavior == "exit":
                self.request_shutdown()
                return {"action": "exit"}
            return {"action": "tray"}
        finally:
            self._close_prompt_lock.release()

    def _sync_key_capture(self) -> None:
        self._key_capture.set_active(self._running and self.engine.needs_key_capture())

    def _handle_key_press(self, led_index: int) -> None:
        with self._lock:
            self.engine.on_key_press(led_index)
        self._wake_event.set()

    def _handle_key_press_batch(self, indices: List[int]) -> None:
        now = time.perf_counter()
        with self._lock:
            for led_index in indices:
                self.engine.on_key_press(led_index, now=now)
        self._wake_event.set()

    def start(self) -> None:
        self.transport.connect()
        if self.profiles.last_active and self.profiles.last_active in self.profiles.profiles:
            self.activate_profile(self.profiles.last_active)
        self._sync_key_capture()
        self._key_capture.start()
        self._stop_event.clear()
        self._wake_event.clear()
        self._render_thread = threading.Thread(target=self._loop, name="fizz-render-loop", daemon=True)
        self._render_thread.start()
        if self._auto_check_updates:
            self.updater.check_async()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        self._key_capture.stop()
        if self._render_thread and self._render_thread.is_alive():
            self._render_thread.join(timeout=1.5)
        self.engine.shutdown()
        self.transport.disconnect()

    def _loop(self) -> None:
        _set_windows_thread_priority(2)  # THREAD_PRIORITY_HIGHEST
        timer_enabled = _enable_windows_high_res_timer()
        frame_interval = 1.0 / max(1.0, self.fps)
        next_tick = time.perf_counter()
        last_send_time = 0.0
        last_loop_start = next_tick
        try:
            while not self._stop_event.is_set():
                self._wake_event.clear()
                tick_start = time.perf_counter()
                loop_dt = tick_start - last_loop_start
                last_loop_start = tick_start
                if loop_dt > 0.001:
                    inst_fps = min(120.0, 1.0 / loop_dt)
                    self._fps_actual = inst_fps if self._fps_actual == 0.0 else (self._fps_actual * 0.85 + inst_fps * 0.15)
                if not self.transport.is_connected():
                    if tick_start - self._last_reconnect >= RECONNECT_INTERVAL_S:
                        self._last_reconnect = tick_start
                        self.transport.connect()

                with self._lock:
                    raw_rgb = self.engine.render(tick_start) if self._running else [(0, 0, 0)] * KEY_COUNT
                    st = self.engine.state
                    tonality = st.tonality
                    vibrancy = st.vibrancy
                    brightness = st.brightness
                    prev_wire = self._last_wire_frame

                skip_transform = (
                    tonality == "original"
                    and abs(vibrancy - 1.0) < 1e-6
                    and abs(brightness - 1.0) < 1e-6
                )
                display_rgb = (
                    raw_rgb
                    if skip_transform
                    else [apply_tonality(c, tonality, vibrancy, brightness) for c in raw_rgb]
                )
                wire = encode_per_key_frame(display_rgb)
                self._last_frame_rgb = display_rgb

                if self.transport.is_connected() and wire != prev_wire:
                    if self.transport.send_feature_report(wire):
                        with self._lock:
                            if self._last_wire_frame == prev_wire:
                                self._last_wire_frame = wire
                        last_send_time = time.perf_counter()

                now = time.perf_counter()
                next_tick += frame_interval
                if next_tick < now - frame_interval:
                    next_tick = now
                sleep_for = next_tick - now
                if sleep_for > 0:
                    woke = self._wake_event.wait(sleep_for)
                    if woke and not self._stop_event.is_set():
                        # Cap USB report rate at target FPS even on rapid keypress/UI wakeups
                        since_send = time.perf_counter() - last_send_time
                        if since_send < frame_interval:
                            self._stop_event.wait(frame_interval - since_send)
                        next_tick = time.perf_counter()
        finally:
            if timer_enabled:
                _disable_windows_high_res_timer()

    def status(self) -> dict:
        connected = self.transport.is_connected()
        device = self.transport.device_info()
        last_error = getattr(self.transport, "last_error", None)
        audio = self.engine.audio_status()
        with self._lock:
            st = self.engine.state
            return {
                "version": __version__,
                "connected": connected,
                "device": device,
                "lastError": last_error,
                "running": self._running,
                "audio": audio,
                "effect": {
                    "id": st.effect_id,
                    "speed": st.speed,
                    "brightness": st.brightness,
                    "color": rgb_to_hex(st.color),
                    "colorful": st.colorful,
                    "direction": st.direction,
                    "tonality": st.tonality,
                    "vibrancy": st.vibrancy,
                    "overlay": st.overlay,
                },
            }

    def diagnostics(self) -> dict:
        connected = self.transport.is_connected()
        device = self.transport.device_info() or {}
        screen = self.engine.screen_status()
        fft = self.engine.fft_audio_status()
        return {
            "version": __version__,
            "platform": sys.platform,
            "logPath": str(get_log_path()),
            "connected": connected,
            "devicePath": device.get("path"),
            "fpsTarget": self.fps,
            "fpsActual": round(self._fps_actual, 1),
            "framesSent": int(getattr(self.transport, "frames_sent", 0)),
            "framesFailed": int(getattr(self.transport, "frames_failed", 0)),
            "lastHidError": getattr(self.transport, "last_error", None),
            "screenBackend": screen.get("backend"),
            "screenError": screen.get("error"),
            "fftActive": fft.get("active"),
            "fftSampleRate": fft.get("sampleRate"),
            "fftError": fft.get("error"),
            "keyCaptureActive": self._key_capture._active.is_set(),
            "keyCaptureEvents": self._key_capture.events_received,
            "keyCaptureDevice": self._key_capture.last_device_path,
            "keyCaptureError": self._key_capture.last_error,
        }

    def toggle_power(self) -> dict:
        with self._lock:
            self._running = not self._running
            self._last_wire_frame = None
            self._sync_key_capture()
        self._wake_event.set()
        return self.status()

    def current_frame_hex(self) -> List[str]:
        return [rgb_to_hex(c) for c in self._last_frame_rgb]

    def run_effect(self, params: dict) -> dict:
        with self._lock:
            kwargs = {}
            if "effect" in params:
                kwargs["effect_id"] = params["effect"]
            if "speed" in params:
                kwargs["speed"] = params["speed"]
            if "brightness" in params:
                kwargs["brightness"] = params["brightness"]
            if "color" in params and params["color"]:
                kwargs["color"] = parse_color(str(params["color"]))
            if "colorful" in params:
                kwargs["colorful"] = bool(params["colorful"])
            if "direction" in params:
                kwargs["direction"] = params["direction"]
            if "tonality" in params:
                kwargs["tonality"] = params["tonality"]
            if "vibrancy" in params:
                kwargs["vibrancy"] = params["vibrancy"]
            if "overlay" in params:
                kwargs["overlay"] = params["overlay"]
            prev_id = self.engine.state.effect_id
            self.engine.configure(**kwargs)
            if "effect" in params and self.engine.state.effect_id == prev_id:
                self.engine.trigger_transition()
            self._running = True
            self._last_wire_frame = None
            self._sync_key_capture()
        self._wake_event.set()
        return self.status()

    def stop_effect(self) -> dict:
        with self._lock:
            self._running = False
            self._last_wire_frame = None
            self._sync_key_capture()
        self._wake_event.set()
        return self.status()

    def set_solid(self, color_str: str) -> dict:
        rgb = parse_color(color_str)
        with self._lock:
            self.engine.configure(effect_id="rd-normally-on", color=rgb, colorful=False)
            self._running = True
            self._last_wire_frame = None
            self._sync_key_capture()
        self._wake_event.set()
        return self.status()

    def set_perkey(self, colors_hex: Optional[List[str]] = None, updates: Optional[Dict[str, str]] = None) -> dict:
        with self._lock:
            if colors_hex and len(colors_hex) == KEY_COUNT:
                self.engine.set_custom_frame([parse_color(c) for c in colors_hex])
            if updates:
                for idx_str, hex_val in updates.items():
                    self.engine.set_custom_key(int(idx_str), parse_color(hex_val))
            self.engine.configure(effect_id="custom")
            self._running = True
            self._last_wire_frame = None
            self._sync_key_capture()
        self._wake_event.set()
        return self.status()

    def save_profile(self, name: str, custom: Optional[dict] = None) -> dict:
        with self._lock:
            st = self.engine.state
            entry = custom or {
                "effect": st.effect_id,
                "speed": st.speed,
                "brightness": st.brightness,
                "color": rgb_to_hex(st.color),
                "colorful": st.colorful,
                "direction": st.direction,
                "tonality": st.tonality,
                "vibrancy": st.vibrancy,
                "overlay": st.overlay,
                "customColors": [rgb_to_hex(c) for c in st.custom_colors],
            }
        self.profiles.upsert(name, entry)
        self.profiles.set_last_active(name)
        return {"name": name, "profile": entry}

    def activate_profile(self, name: str) -> dict:
        profs = self.profiles.list_profiles()
        if name not in profs:
            raise KeyError(f"Profile not found: {name}")
        entry = profs[name]
        if "customColors" in entry and len(entry["customColors"]) == KEY_COUNT:
            with self._lock:
                self.engine.set_custom_frame([parse_color(c) for c in entry["customColors"]])
        self.profiles.set_last_active(name)
        patch = dict(entry)
        patch.setdefault("overlay", "none")
        res = self.run_effect(patch)
        with self._lock:
            self.engine.trigger_transition()
        return res

    def delete_profile(self, name: str) -> bool:
        return self.profiles.delete(name)


def build_http_server(daemon: FizzDaemon, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    web_dir = Path(__file__).parent / "web"
    index_path = web_dir / "index.html"
    logo_png = web_dir / "logo.png"
    logo_ico = web_dir / "logo.ico"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def _send_bytes(self, code: int, content_type: str, data: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, code: int, data: object) -> None:
            self._send_bytes(code, "application/json; charset=utf-8", json.dumps(data).encode("utf-8"))

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", index_path.read_bytes())
                return
            if path == "/logo.png" and logo_png.exists():
                self._send_bytes(HTTPStatus.OK, "image/png", logo_png.read_bytes())
                return
            if path in ("/logo.ico", "/favicon.ico") and logo_ico.exists():
                self._send_bytes(HTTPStatus.OK, "image/x-icon", logo_ico.read_bytes())
                return
            if path.startswith("/fonts/"):
                font_name = Path(path).name
                font_file = web_dir / "fonts" / font_name
                if font_file.exists() and font_file.suffix.lower() == ".ttf":
                    self._send_bytes(HTTPStatus.OK, "font/ttf", font_file.read_bytes())
                    return
            if path == "/api/status":
                self._send_json(HTTPStatus.OK, daemon.status())
                return
            if path == "/api/settings":
                self._send_json(HTTPStatus.OK, daemon.settings.get_all())
                return
            if path == "/api/layout":
                self._send_json(HTTPStatus.OK, {"keys": layout_to_dict()})
                return
            if path == "/api/effects":
                self._send_json(HTTPStatus.OK, {"effects": EFFECT_CATALOG})
                return
            if path == "/api/frame":
                self._send_json(HTTPStatus.OK, {"colors": daemon.current_frame_hex()})
                return
            if path == "/api/profiles":
                self._send_json(
                    HTTPStatus.OK,
                    {"profiles": daemon.profiles.list_profiles(), "lastActive": daemon.profiles.last_active},
                )
                return
            if path == "/api/update":
                self._send_json(HTTPStatus.OK, daemon.update_status())
                return
            if path == "/api/diagnostics":
                self._send_json(HTTPStatus.OK, daemon.diagnostics())
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            try:
                body = self._read_json()
                if path == "/api/effect/run":
                    self._send_json(HTTPStatus.OK, daemon.run_effect(body))
                    return
                if path == "/api/effect/stop":
                    self._send_json(HTTPStatus.OK, daemon.stop_effect())
                    return
                if path == "/api/solid":
                    self._send_json(HTTPStatus.OK, daemon.set_solid(str(body.get("color", "#d93036"))))
                    return
                if path == "/api/perkey":
                    self._send_json(
                        HTTPStatus.OK,
                        daemon.set_perkey(colors_hex=body.get("colors"), updates=body.get("updates")),
                    )
                    return
                if path == "/api/settings":
                    self._send_json(HTTPStatus.OK, daemon.settings.update(body))
                    return
                if path == "/api/ui-closed":
                    self._send_json(HTTPStatus.OK, daemon.handle_ui_closed(body))
                    return
                if path == "/api/open-author":
                    webbrowser.open(AUTHOR_URL)
                    self._send_json(HTTPStatus.OK, {"ok": True, "url": AUTHOR_URL})
                    return
                if path == "/api/shutdown":
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    daemon.request_shutdown()
                    return
                if path == "/api/profiles/save":
                    name = str(body.get("name", "")).strip()
                    if not name:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Profile name is required"})
                        return
                    self._send_json(HTTPStatus.OK, daemon.save_profile(name, body.get("profile")))
                    return
                if path == "/api/profiles/activate":
                    name = str(body.get("name", "")).strip()
                    self._send_json(HTTPStatus.OK, daemon.activate_profile(name))
                    return
                if path == "/api/profiles/delete":
                    name = str(body.get("name", "")).strip()
                    self._send_json(HTTPStatus.OK, {"deleted": daemon.delete_profile(name)})
                    return
                if path == "/api/key-sim":
                    idx = int(body.get("ledIndex", -1))
                    daemon._handle_key_press(idx)
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                if path == "/api/update/check":
                    self._send_json(HTTPStatus.OK, daemon.check_for_updates())
                    return
                if path == "/api/update/dismiss":
                    self._send_json(HTTPStatus.OK, daemon.dismiss_update())
                    return
                if path == "/api/update/apply":
                    self._send_json(HTTPStatus.OK, daemon.apply_update())
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return ThreadingHTTPServer((host, port), Handler)


def is_daemon_running(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/status", timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def run_daemon(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    mock: bool = False,
    with_tray: bool = False,
    open_ui: bool = False,
) -> None:
    url = f"http://{host}:{port}"
    if not acquire_single_instance_mutex():
        if open_ui and is_daemon_running(host, port):
            st = SettingsStore().get_all()
            open_ui_window(url, st.get("windowWidth", 1100), st.get("windowHeight", 740))
        return

    if is_daemon_running(host, port):
        release_single_instance_mutex()
        if open_ui:
            st = SettingsStore().get_all()
            open_ui_window(url, st.get("windowWidth", 1100), st.get("windowHeight", 740))
        return

    dedupe_autostart_on_boot()
    enable_dpi_awareness()
    configure_windows_daemon_priority()
    _log.info("Starting Fizz K617 daemon v%s (mock=%s, tray=%s, open_ui=%s)", __version__, mock, with_tray, open_ui)

    transport: BaseHidTransport = MockHidTransport() if mock else WindowsHidTransport()
    daemon = FizzDaemon(transport=transport, auto_check_updates=True)
    daemon.start()
    server = build_http_server(daemon, host=host, port=port)

    tray: Optional[WindowsTrayIcon] = None

    def shutdown_all() -> None:
        daemon._shutting_down = True
        close_ui_windows()
        if tray:
            tray.stop()
        server.shutdown()

    def restart_all() -> None:
        time.sleep(0.15)
        launcher = Path(__file__).resolve().parent.parent / "launcher.pyw"
        relaunch_cmd = [_resolve_pythonw() if IS_WINDOWS else sys.executable, str(launcher)]
        if mock:
            relaunch_cmd.append("--mock")
        if with_tray:
            relaunch_cmd.append("--tray")
        relaunch_cmd.append("--open-ui")
        status_url = f"{url}/api/status"
        pending = daemon.updater.consume_pending_apply()
        pending_dir_str, deferred_pairs, marker_path_str = pending if pending else (None, [], None)
        marker_sha = daemon.updater.status().get("remoteShaFull") if marker_path_str else None
        helper = (
            "import pathlib, shutil, subprocess, time, urllib.request\n"
            "for _ in range(30):\n"
            "    try:\n"
            f"        urllib.request.urlopen({status_url!r}, timeout=0.3).close()\n"
            "        time.sleep(0.2)\n"
            "    except Exception:\n"
            "        break\n"
            "time.sleep(0.3)\n"
            f"deferred = {deferred_pairs!r}\n"
            "all_ok = True\n"
            "for src, dst in deferred:\n"
            "    try:\n"
            "        pathlib.Path(dst).parent.mkdir(parents=True, exist_ok=True)\n"
            "        shutil.copy2(src, dst)\n"
            "    except Exception:\n"
            "        all_ok = False\n"
            f"if all_ok and {marker_path_str!r} and {marker_sha!r}:\n"
            "    try:\n"
            f"        pathlib.Path({marker_path_str!r}).write_text({marker_sha!r} + '\\n', encoding='utf-8')\n"
            "    except Exception:\n"
            "        pass\n"
            f"if all_ok and {pending_dir_str!r}:\n"
            f"    shutil.rmtree({pending_dir_str!r}, ignore_errors=True)\n"
            f"subprocess.Popen({relaunch_cmd!r}, close_fds=True)\n"
        )
        creation_flags = 0
        if IS_WINDOWS:
            creation_flags = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        try:
            subprocess.Popen(
                [sys.executable, "-c", helper],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=creation_flags,
            )
        except Exception:
            pass
        shutdown_all()

    daemon.set_shutdown_callback(shutdown_all)
    daemon.set_restart_callback(restart_all)

    if with_tray:
        icon_path = Path(__file__).parent / "web" / "logo.ico"
        tray = WindowsTrayIcon(
            icon_path=icon_path,
            on_open=lambda: open_ui_window(url, daemon.settings.get_all().get("windowWidth", 1100), daemon.settings.get_all().get("windowHeight", 740)),
            on_toggle_power=daemon.toggle_power,
            on_toggle_autostart=lambda: daemon.settings.update({"autostart": not get_windows_autostart()}),
            get_autostart=get_windows_autostart,
            on_exit=shutdown_all,
            get_running=lambda: daemon._running,
        )
        tray.start()

    if open_ui:
        threading.Thread(target=lambda: open_ui_window(url, daemon.settings.get_all().get("windowWidth", 1100), daemon.settings.get_all().get("windowHeight", 740))).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if tray:
            tray.stop()
        server.server_close()
        daemon.stop()
        release_single_instance_mutex()
