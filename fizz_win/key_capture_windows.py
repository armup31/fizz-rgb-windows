import ctypes
import sys
import threading
import time
from typing import Callable, Dict, Set

from .protocol import VK_TO_INDEX

IS_WINDOWS = sys.platform == "win32"


class WindowsKeyCapture:
    def __init__(
        self,
        on_press: Callable[[int], None],
        on_release: Callable[[int], None] | None = None,
        poll_hz: float = 60.0,
    ) -> None:
        self._on_press = on_press
        self._on_release = on_release
        self._interval = 1.0 / max(10.0, poll_hz)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pressed: Set[int] = set()
        self._vk_map: Dict[int, int] = dict(VK_TO_INDEX)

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
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._pressed.clear()

    def _loop(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=False)
        get_async = user32.GetAsyncKeyState
        get_async.argtypes = [ctypes.c_int]
        get_async.restype = ctypes.c_short

        while not self._stop.is_set():
            for vk, led_idx in self._vk_map.items():
                down = bool(get_async(vk) & 0x8000)
                if down and vk not in self._pressed:
                    self._pressed.add(vk)
                    try:
                        self._on_press(led_idx)
                    except Exception:
                        pass
                elif not down and vk in self._pressed:
                    self._pressed.remove(vk)
                    if self._on_release:
                        try:
                            self._on_release(led_idx)
                        except Exception:
                            pass
            time.sleep(self._interval)
