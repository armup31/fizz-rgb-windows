import importlib
import importlib.util
import random
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..protocol import K617_LAYOUT, KEY_COUNT, parse_color
from ..sensors_windows import WindowsAudioSensor, WindowsFftAudioSensor, WindowsScreenSensor, WindowsSystemSensors
from .base import (
    EFFECT_CLASSES,
    EFFECT_REGISTRY,
    OFF,
    RGB,
    BaseEffect,
    EffectContext,
    EffectState,
    add_rgb,
    lerp_rgb,
    register_effect,
    scale_rgb,
)

# Load built-in category modules in display order
_BUILTIN_MODULES = (
    "redragon",
    "live",
    "animations",
    "reactive",
    "themes",
    "games",
    "custom",
)

OVERLAY_IDS: Dict[str, str] = {
    "ripple": "reactive-ripple",
    "spark": "reactive-spark",
    "trace": "rd-trace",
    "swift": "rd-swift",
}
OVERLAY_BASE_DIM = 0.55


def _load_all_effect_modules() -> None:
    for mod_name in _BUILTIN_MODULES:
        importlib.import_module(f".{mod_name}", __name__)

    # Auto-discover any community drop-in .py files (ignoring files starting with "_")
    community_dir = Path(__file__).parent / "community"
    if community_dir.exists():
        for py_file in sorted(community_dir.glob("*.py")):
            if py_file.name.startswith("_"):
                continue
            spec = importlib.util.spec_from_file_location(f"fizz_win.effects.community.{py_file.stem}", py_file)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                try:
                    spec.loader.exec_module(module)
                except Exception:
                    pass


_load_all_effect_modules()

EFFECT_CATALOG: List[dict] = [cls.metadata() for cls in EFFECT_REGISTRY]
EFFECT_BY_ID: Dict[str, dict] = {item["id"]: item for item in EFFECT_CATALOG}
EFFECT_IDS = set(EFFECT_BY_ID.keys())

ALIASES: Dict[str, str] = {
    "solid": "rd-normally-on",
    "fw-static": "rd-normally-on",
    "rainbow": "rd-stream",
    "fw-rainbow": "rd-stream",
    "fw-snake": "rd-winding",
    "fw-sine-wave": "rd-sine-wave",
    "fw-star-twinkle": "rd-snow",
    "fw-rainbow-blossom": "rd-blossom",
    "fw-wheel": "rd-hurricane",
    "waterfall": "fw-waterfall",
    "breathing": "rd-breathing",
    "sine-wave": "rd-sine-wave",
    "star-twinkle": "rd-snow",
    "wheel": "rd-hurricane",
    "rainbow-blossom": "rd-blossom",
    "vaporwave": "theme-vaporwave",
    "cyberpunk": "theme-cyberpunk",
    "brasil": "theme-brasil",
}


class EffectEngine:
    def __init__(self) -> None:
        self.state = EffectState()
        self._start = time.perf_counter()
        self._last_tick = self._start
        self._rng = random.Random(617)
        self._sys = WindowsSystemSensors()
        self._audio = WindowsAudioSensor()
        self._fft_audio = WindowsFftAudioSensor()
        self._screen = WindowsScreenSensor()
        self._instances: Dict[str, BaseEffect] = {
            eid: cls(self._rng) for eid, cls in EFFECT_CLASSES.items()
        }
        self._overlays: Dict[str, BaseEffect] = {
            name: EFFECT_CLASSES[eid](self._rng)
            for name, eid in OVERLAY_IDS.items()
            if eid in EFFECT_CLASSES
        }
        self._last_rendered: List[RGB] = [OFF] * KEY_COUNT
        self._transition_from: List[RGB] = [OFF] * KEY_COUNT
        self._transition_start: Optional[float] = None
        self._transition_pending: bool = False
        self._transition_duration: float = 0.42

    def shutdown(self) -> None:
        self._audio.stop()
        self._fft_audio.stop()
        self._screen.stop()

    def _active_is_reactive(self) -> bool:
        active = self._instances.get(self.state.effect_id)
        return active is not None and type(active).on_key_press is not BaseEffect.on_key_press

    def _active_overlay(self) -> Optional[BaseEffect]:
        if self.state.overlay == "none" or self._active_is_reactive():
            return None
        return self._overlays.get(self.state.overlay)

    def needs_key_capture(self) -> bool:
        return self._active_is_reactive() or self._active_overlay() is not None

    def audio_status(self) -> dict:
        return self._audio.status()

    def fft_audio_status(self) -> dict:
        return self._fft_audio.status()

    def screen_status(self) -> dict:
        return self._screen.status()

    def resolve_effect_id(self, name: str) -> str:
        low = name.strip().lower()
        return ALIASES.get(low, low)

    def configure(self, **kwargs) -> None:
        if "effect_id" in kwargs and kwargs["effect_id"]:
            resolved = self.resolve_effect_id(str(kwargs["effect_id"]))
            if resolved in EFFECT_IDS and resolved != self.state.effect_id:
                self.state.effect_id = resolved
                self.trigger_transition()
                meta = EFFECT_BY_ID[resolved]
                sup = meta["supports"]
                if "tonality_nomono" in sup and self.state.tonality == "mono":
                    self.state.tonality = "original"
                if "tonality" not in sup and "tonality_nomono" not in sup:
                    self.state.tonality = "original"
                    self.state.vibrancy = 1.0
                if "defaultColor" in meta and "color" not in kwargs:
                    self.state.color = parse_color(meta["defaultColor"])
                if "defaultColorful" in meta and "colorful" not in kwargs:
                    self.state.colorful = bool(meta["defaultColorful"])
                if meta["category"] == "game":
                    self._instances[resolved].reset()
        if "speed" in kwargs and kwargs["speed"] is not None:
            self.state.speed = max(0.2, min(4.0, float(kwargs["speed"])))
        if "brightness" in kwargs and kwargs["brightness"] is not None:
            self.state.brightness = max(0.0, min(1.0, float(kwargs["brightness"])))
        if "color" in kwargs and kwargs["color"] is not None:
            self.state.color = tuple(kwargs["color"])
        if "colorful" in kwargs and kwargs["colorful"] is not None:
            self.state.colorful = bool(kwargs["colorful"])
        if "direction" in kwargs and kwargs["direction"] in ("left", "right"):
            self.state.direction = kwargs["direction"]
        if "tonality" in kwargs and kwargs["tonality"] in ("original", "vivid", "neon", "pastel", "mono"):
            sup = EFFECT_BY_ID[self.state.effect_id]["supports"]
            if kwargs["tonality"] == "mono" and "tonality_nomono" in sup:
                self.state.tonality = "original"
            else:
                self.state.tonality = kwargs["tonality"]
        if "vibrancy" in kwargs and kwargs["vibrancy"] is not None:
            self.state.vibrancy = max(0.4, min(2.0, float(kwargs["vibrancy"])))
        if "overlay" in kwargs and kwargs["overlay"] is not None:
            ov = str(kwargs["overlay"]).strip().lower()
            if ov == "none" or ov in self._overlays:
                if ov != self.state.overlay and ov in self._overlays:
                    self._overlays[ov].reset()
                self.state.overlay = ov

    def trigger_transition(self) -> None:
        self._transition_from = list(self._last_rendered)
        self._transition_start = None
        self._transition_pending = True

    def _apply_transition(self, target: List[RGB], now: float) -> List[RGB]:
        if self._transition_pending:
            self._transition_start = now
            self._transition_pending = False
        if self._transition_start is None:
            self._last_rendered = target
            return target
        elapsed = now - self._transition_start
        if elapsed < 0.0 or elapsed >= self._transition_duration:
            self._transition_start = None
            self._last_rendered = target
            return target
        p = elapsed / self._transition_duration
        eased = 1.0 - (1.0 - p) ** 3
        sweep_x = eased * 18.0 - 1.5
        edge_fade = 1.0 - max(0.0, (p - 0.72) / 0.28)
        flare_color = lerp_rgb((255, 255, 255), self.state.color, 0.35)
        blended: List[RGB] = []
        for i, k in enumerate(K617_LAYOUT):
            cx = k.x + k.width * 0.5
            dist = cx - sweep_x
            if dist < -1.4:
                base = target[i]
            elif dist > 1.4:
                base = scale_rgb(self._transition_from[i], 0.65)
            else:
                mix = max(0.0, min(1.0, (1.4 - dist) / 2.8))
                base = lerp_rgb(self._transition_from[i], target[i], mix)
            glow = max(0.0, 1.0 - abs(dist) / 1.7) * edge_fade
            if glow > 0.02:
                blended.append(add_rgb(base, scale_rgb(flare_color, glow * 0.92)))
            else:
                blended.append(base)
        self._last_rendered = blended
        return blended

    def set_custom_key(self, led_index: int, rgb: RGB) -> None:
        if 0 <= led_index < KEY_COUNT:
            self.state.custom_colors[led_index] = rgb

    def set_custom_frame(self, colors: List[RGB]) -> None:
        if len(colors) == KEY_COUNT:
            self.state.custom_colors = list(colors)

    def on_key_press(self, led_index: int, now: Optional[float] = None) -> None:
        if not (0 <= led_index < KEY_COUNT):
            return
        ts = now if now is not None else time.perf_counter()
        active = self._instances.get(self.state.effect_id)
        if active is not None and type(active).on_key_press is not BaseEffect.on_key_press:
            active.on_key_press(led_index, ts)
            return
        overlay = self._active_overlay()
        if overlay is not None:
            overlay.on_key_press(led_index, ts)

    def render(self, now: Optional[float] = None) -> List[RGB]:
        if now is None:
            now = time.perf_counter()
        dt = min(0.1, max(0.001, now - self._last_tick))
        self._last_tick = now
        ctx = EffectContext(
            now=now,
            dt=dt,
            t=(now - self._start) * self.state.speed,
            sign=1.0 if self.state.direction == "right" else -1.0,
            state=self.state,
            rng=self._rng,
            sys=self._sys,
            audio=self._audio,
            screen=self._screen,
            fft_audio=self._fft_audio,
        )
        effect = self._instances.get(self.state.effect_id)
        frame = effect.render(ctx) if effect is not None else [self.state.color] * KEY_COUNT
        overlay = self._active_overlay()
        if overlay is not None:
            ov_frame = overlay.render(ctx)
            frame = [add_rgb(scale_rgb(frame[i], OVERLAY_BASE_DIM), ov_frame[i]) for i in range(KEY_COUNT)]
        return self._apply_transition(frame, now)
