import ctypes
import sys
import threading
from typing import Callable, Dict, List, Set

from .protocol import VK_TO_INDEX

IS_WINDOWS = sys.platform == "win32"
THREAD_PRIORITY_ABOVE_NORMAL = 1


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
    ) -> None:
        self._on_press = on_press
        self._on_press_batch = on_press_batch
        self._on_release = on_release
        self._interval = 1.0 / max(10.0, poll_hz)
        self._stop = threading.Event()
        self._active = threading.Event()
        self._active.set()
        self._thread: threading.Thread | None = None
        self._pressed: Set[int] = set()
        self._vk_map: Dict[int, int] = dict(VK_TO_INDEX)

    def set_active(self, active: bool) -> None:
        if active:
            self._active.set()
        else:
            self._active.clear()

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
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._pressed.clear()

    def _loop(self) -> None:
        _set_current_thread_priority(THREAD_PRIORITY_ABOVE_NORMAL)
        user32 = ctypes.WinDLL("user32", use_last_error=False)
        get_async = user32.GetAsyncKeyState
        get_async.argtypes = [ctypes.c_int]
        get_async.restype = ctypes.c_short

        while not self._stop.is_set():
            if not self._active.is_set():
                self._pressed.clear()
                self._active.wait(0.25)
                continue

            pressed_batch: List[int] = []
            for vk, led_idx in self._vk_map.items():
                down = bool(get_async(vk) & 0x8000)
                if down and vk not in self._pressed:
                    self._pressed.add(vk)
                    pressed_batch.append(led_idx)
                elif not down and vk in self._pressed:
                    self._pressed.remove(vk)
                    if self._on_release:
                        try:
                            self._on_release(led_idx)
                        except Exception:
                            pass

            if pressed_batch:
                if self._on_press_batch is not None:
                    try:
                        self._on_press_batch(pressed_batch)
                    except Exception:
                        pass
                else:
                    for led_idx in pressed_batch:
                        try:
                            self._on_press(led_idx)
                        except Exception:
                            pass

            self._stop.wait(self._interval)
