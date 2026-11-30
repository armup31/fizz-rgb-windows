import colorsys
import datetime
import math
import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from .protocol import K617_LAYOUT, KEY_COUNT, MAX_ROWS, MAX_X, clamp_byte, parse_color
from .sensors_windows import WindowsAudioSensor, WindowsScreenSensor, WindowsSystemSensors

RGB = Tuple[int, int, int]
OFF: RGB = (0, 0, 0)


def hsv(h: float, s: float, v: float) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (clamp_byte(r * 255), clamp_byte(g * 255), clamp_byte(b * 255))


def lerp_rgb(a: RGB, b: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        clamp_byte(a[0] + (b[0] - a[0]) * t),
        clamp_byte(a[1] + (b[1] - a[1]) * t),
        clamp_byte(a[2] + (b[2] - a[2]) * t),
    )


def add_rgb(a: RGB, b: RGB) -> RGB:
    return (min(255, a[0] + b[0]), min(255, a[1] + b[1]), min(255, a[2] + b[2]))


def scale_rgb(c: RGB, factor: float) -> RGB:
    f = max(0.0, min(1.0, factor))
    return (clamp_byte(c[0] * f), clamp_byte(c[1] * f), clamp_byte(c[2] * f))


S_SPEC_DIR_NOMONO = ["speed", "brightness", "direction", "tonality_nomono", "vibrancy"]
S_SPEC_NOMONO = ["speed", "brightness", "tonality_nomono", "vibrancy"]
S_SPEC_ANIM = ["speed", "brightness", "tonality", "vibrancy"]
S_SPEC_ANIM_DIR = ["speed", "brightness", "direction", "tonality", "vibrancy"]
S_FULL_DIR = ["speed", "brightness", "spectrum", "color", "direction", "tonality", "vibrancy"]
S_FULL = ["speed", "brightness", "spectrum", "color", "tonality", "vibrancy"]
S_LIVE_FULL = ["brightness", "spectrum", "color", "tonality", "vibrancy"]
S_LIVE_VIDEO = ["brightness", "tonality", "vibrancy"]
S_COLOR_STATIC = ["brightness", "color"]
S_ZONE_STATIC = ["brightness", "spectrum", "color"]
S_COLOR_ANIM = ["speed", "brightness", "color"]
S_COLOR_DIR = ["speed", "brightness", "color", "direction"]
S_BRIGHT_ONLY = ["brightness"]
S_GAME = ["speed", "brightness"]
S_CUSTOM = ["brightness", "tonality", "vibrancy", "paint"]


EFFECT_CATALOG: List[dict] = [
    {"id": "rd-stream", "name": "Go with the Stream", "category": "redragon", "supports": S_SPEC_DIR_NOMONO, "tip": "Rainbow wave scrolling across the board"},
    {"id": "rd-clouds", "name": "Clouds Fly", "category": "redragon", "supports": S_SPEC_DIR_NOMONO, "tip": "Soft diagonal rainbow bands drifting"},
    {"id": "rd-winding", "name": "Winding Paths", "category": "redragon", "supports": S_FULL_DIR, "tip": "Light snake winding row by row"},
    {"id": "rd-trial", "name": "The Trial of Light", "category": "redragon", "supports": S_FULL, "tip": "Alternating keys pulsing in a wave"},
    {"id": "rd-breathing", "name": "Breathing", "category": "redragon", "supports": S_FULL, "tip": "Whole keyboard fades in and out"},
    {"id": "rd-normally-on", "name": "Normally On", "category": "redragon", "supports": S_COLOR_STATIC, "tip": "Steady solid color on every key"},
    {"id": "rd-trace", "name": "Pass Without Trace", "category": "redragon", "supports": S_FULL, "tip": "Pressed key lights up then fades"},
    {"id": "rd-ripple", "name": "Ripple Graff", "category": "redragon", "supports": S_FULL, "tip": "Ring expands outward from pressed key"},
    {"id": "rd-swift", "name": "Swift Action", "category": "redragon", "supports": S_FULL, "tip": "Light shoots across the pressed row"},
    {"id": "rd-digital", "name": "Digital Times", "category": "redragon", "supports": S_FULL, "tip": "Falling rain columns down the keys"},
    {"id": "rd-blossom", "name": "Flowers Blooming", "category": "redragon", "supports": S_SPEC_DIR_NOMONO, "tip": "Rainbow rings blooming from the center"},
    {"id": "rd-snow", "name": "Snow Winter Jasmine", "category": "redragon", "supports": S_FULL, "tip": "Random keys sparkle like falling snow"},
    {"id": "rd-hurricane", "name": "Hurricane", "category": "redragon", "supports": S_SPEC_DIR_NOMONO, "tip": "Spinning rainbow wheel around the center"},
    {"id": "rd-accumulate", "name": "Accumulate", "category": "redragon", "supports": S_FULL, "tip": "Keys fill up one by one"},
    {"id": "rd-both-ways", "name": "Both Ways", "category": "redragon", "supports": S_FULL, "tip": "Twin beams split out from center"},
    {"id": "rd-surmount", "name": "Surmount", "category": "redragon", "supports": S_FULL, "tip": "Glowing bar scanning down the rows"},
    {"id": "rd-fast-furious", "name": "Fast and the Furious", "category": "redragon", "supports": S_FULL_DIR, "tip": "Fast pulse rushing in or out"},
    {"id": "rd-coastal", "name": "Coastal", "category": "redragon", "supports": S_ZONE_STATIC, "defaultColor": "#06b6d4", "defaultColorful": False, "tip": "Highlights WASD and main game keys"},
    {"id": "rd-sine-wave", "name": "Sine Wave", "category": "redragon", "supports": S_FULL_DIR, "tip": "Smooth curved wave rolling across keys"},
    {"id": "rd-spring", "name": "Colorful Spring", "category": "redragon", "supports": S_SPEC_NOMONO, "tip": "Whole board slowly cycles all colors"},

    {"id": "audio-vu", "name": "Audio VU Meter", "category": "live", "supports": S_LIVE_FULL, "defaultColorful": True, "tip": "Expands from center with PC audio"},
    {"id": "audio-pulse", "name": "Beat Pulse", "category": "live", "supports": S_LIVE_FULL, "defaultColorful": True, "tip": "Fires a shockwave on music beats"},
    {"id": "audio-spectrum", "name": "Audio Bars", "category": "live", "supports": S_LIVE_FULL, "defaultColorful": True, "tip": "Live equalizer bars reacting to sound"},
    {"id": "video-ambilight", "name": "Screen Ambilight", "category": "live", "supports": S_LIVE_VIDEO, "tip": "Mirrors live screen and video colors"},
    {"id": "video-edge", "name": "Cinema Scene Glow", "category": "live", "supports": S_LIVE_VIDEO, "tip": "Matches the main color on screen"},
    {"id": "mouse-radar", "name": "Mouse Spotlight", "category": "live", "supports": S_LIVE_FULL, "defaultColorful": True, "tip": "Glow follows your mouse cursor live"},
    {"id": "cpu-heatmap", "name": "CPU Thermal", "category": "live", "supports": S_BRIGHT_ONLY, "tip": "Shows live Windows CPU usage bar"},
    {"id": "ram-gauge", "name": "RAM Gauge", "category": "live", "supports": S_BRIGHT_ONLY, "tip": "Shows live Windows memory usage bar"},
    {"id": "binary-clock", "name": "Binary Clock", "category": "live", "supports": S_BRIGHT_ONLY, "tip": "Live time shown in binary dots"},

    {"id": "fw-waterfall", "name": "Waterfall", "category": "animation", "supports": S_SPEC_DIR_NOMONO, "tip": "Rainbow flowing top to bottom"},
    {"id": "matrix-rain", "name": "Matrix Rain", "category": "animation", "supports": S_FULL, "defaultColor": "#00ff55", "defaultColorful": False, "tip": "Falling code trails with bright heads"},
    {"id": "doom-fire", "name": "Doom PSX Fire", "category": "animation", "supports": S_COLOR_ANIM, "defaultColor": "#ff5500", "tip": "Rising flames in your chosen color"},
    {"id": "fireworks", "name": "Fireworks", "category": "animation", "supports": S_FULL, "defaultColor": "#ff6a2b", "defaultColorful": True, "tip": "Exploding spark rings across the board"},
    {"id": "dvd-bouncer", "name": "DVD Bouncer", "category": "animation", "supports": S_FULL, "defaultColor": "#00d4ff", "defaultColorful": True, "tip": "Glowing orb bouncing off the edges"},
    {"id": "minecraft-day-night", "name": "Minecraft Day/Night", "category": "animation", "supports": S_SPEC_ANIM, "tip": "Sun, moon, and sky day cycle"},
    {"id": "minecraft-clouds", "name": "Minecraft Clouds", "category": "animation", "supports": S_SPEC_ANIM_DIR, "tip": "White clouds drifting over blue sky"},
    {"id": "aquarium", "name": "Aquarium", "category": "animation", "supports": S_SPEC_ANIM_DIR, "tip": "Ocean water ripples with swimming fish"},
    {"id": "heart-ecg", "name": "Heart Rate ECG", "category": "animation", "supports": S_COLOR_DIR, "defaultColor": "#ef233c", "tip": "Sweeping heartbeat pulse monitor line"},
    {"id": "equalizer", "name": "Synth Equalizer", "category": "animation", "supports": S_FULL, "defaultColor": "#22c55e", "defaultColorful": True, "tip": "Animated rhythm bars bouncing up"},
    {"id": "rule-30", "name": "Rule 30", "category": "animation", "supports": S_FULL, "tip": "Scrolling chaotic cellular pattern"},
    {"id": "life-gol", "name": "Game of Life", "category": "animation", "supports": S_FULL, "tip": "Evolving cells that grow and reset"},
    {"id": "sonar-ping", "name": "Sonar Radar", "category": "animation", "supports": S_COLOR_DIR, "defaultColor": "#22c55e", "tip": "Spinning radar beam with target blips"},
    {"id": "lightning-storm", "name": "Thunderstorm", "category": "animation", "supports": S_COLOR_ANIM, "defaultColor": "#7dd3fc", "tip": "Sudden lightning bolts flashing down"},
    {"id": "plasma-field", "name": "Plasma Field", "category": "animation", "supports": S_SPEC_ANIM, "tip": "Smooth liquid rainbow energy field"},
    {"id": "blink", "name": "Blink", "category": "animation", "supports": S_FULL, "tip": "Board flashes on and off rhythmically"},
    {"id": "chase", "name": "Chase", "category": "animation", "supports": S_FULL_DIR, "tip": "Glowing comet racing across keys"},
    {"id": "wave", "name": "Wave", "category": "animation", "supports": S_FULL_DIR, "defaultColorful": False, "tip": "Rolling light tide across the board"},
    {"id": "typewriter", "name": "Typewriter", "category": "animation", "supports": S_FULL, "defaultColorful": False, "tip": "Cursor types across keys one by one"},
    {"id": "marquee", "name": "Marquee", "category": "animation", "supports": S_FULL_DIR, "tip": "Scrolling diagonal light stripes"},
    {"id": "flag-wave", "name": "Flag Wave", "category": "animation", "supports": S_SPEC_ANIM_DIR, "tip": "Waving tricolor banner with shimmer"},

    {"id": "reactive-ripple", "name": "Reactive Ripple", "category": "reactive", "supports": S_FULL, "tip": "Color wave bursts from each keypress"},
    {"id": "reactive-spark", "name": "Reactive Spark", "category": "reactive", "supports": S_FULL, "tip": "Every pressed key glows then cools"},
    {"id": "typing-heatmap", "name": "Typing Heatmap", "category": "reactive", "supports": S_BRIGHT_ONLY, "tip": "Most-typed keys glow hotter over time"},
    {"id": "kpm-tachometer", "name": "Typing Tachometer", "category": "reactive", "supports": S_BRIGHT_ONLY, "tip": "Bar fills faster as you type"},

    {"id": "theme-vaporwave", "name": "Vaporwave", "category": "theme", "supports": S_SPEC_ANIM, "tip": "Pink and cyan sunset gradient"},
    {"id": "theme-cyberpunk", "name": "Cyberpunk", "category": "theme", "supports": S_SPEC_ANIM_DIR, "tip": "Moving yellow and neon pink bands"},
    {"id": "theme-brasil", "name": "Brasil", "category": "theme", "supports": S_SPEC_ANIM_DIR, "tip": "Waving green, gold, and blue flag"},
    {"id": "theme-aurora", "name": "Aurora", "category": "theme", "supports": S_SPEC_ANIM, "tip": "Slow northern lights shifting colors"},
    {"id": "theme-lava", "name": "Lava Lamp", "category": "theme", "supports": S_SPEC_ANIM, "tip": "Warm drifting molten glow"},
    {"id": "theme-fps", "name": "FPS Zone", "category": "theme", "supports": S_ZONE_STATIC, "defaultColor": "#e62d2d", "defaultColorful": False, "tip": "Lights WASD, 1-5, Shift, Ctrl, Space"},
    {"id": "theme-moba", "name": "MOBA Zone", "category": "theme", "supports": S_ZONE_STATIC, "defaultColor": "#f5a519", "defaultColorful": False, "tip": "Lights QWER, DF, 1-6, and Tab"},
    {"id": "theme-coding", "name": "Coding Zone", "category": "theme", "supports": S_ZONE_STATIC, "defaultColor": "#dce1eb", "defaultColorful": False, "tip": "Lights modifiers, brackets, and Enter"},

    {"id": "game-pong", "name": "Pong", "category": "game", "supports": S_GAME, "keys": ["W", "S", "I", "K"], "tip": "Play 2-player Pong on the keys"},
    {"id": "game-snake", "name": "Snake", "category": "game", "supports": S_GAME, "keys": ["W", "A", "S", "D"], "tip": "Steer the snake with WASD"},
    {"id": "game-breakout", "name": "Breakout", "category": "game", "supports": S_GAME, "keys": ["A", "D"], "tip": "Bounce the ball to break bricks"},
    {"id": "game-whack", "name": "Whack-a-Mole", "category": "game", "supports": S_GAME, "keys": ["Any Key"], "tip": "Hit the yellow key before it moves"},
    {"id": "game-simon", "name": "Simon Says", "category": "game", "supports": S_GAME, "keys": ["Q", "P", "Z", "M"], "tip": "Repeat the flashing corner sequence"},

    {"id": "custom", "name": "Custom Per-Key", "category": "custom", "supports": S_CUSTOM, "tip": "Click or drag keys to paint"},
]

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

EFFECT_BY_ID: Dict[str, dict] = {item["id"]: item for item in EFFECT_CATALOG}
EFFECT_IDS = set(EFFECT_BY_ID.keys())

_SERPENTINE_ORDER: List[int] = []
for _r in range(MAX_ROWS):
    _row_indices = [k.led_index for k in K617_LAYOUT if k.row == _r]
    if _r % 2 == 1:
        _row_indices.reverse()
    _SERPENTINE_ORDER.extend(_row_indices)
_SERPENTINE_POS = {idx: pos for pos, idx in enumerate(_SERPENTINE_ORDER)}


@dataclass
class EffectState:
    effect_id: str = "rd-stream"
    speed: float = 1.0
    brightness: float = 1.0
    color: RGB = (217, 48, 54)
    colorful: bool = True
    direction: str = "right"
    tonality: str = "original"
    vibrancy: float = 1.0
    custom_colors: List[RGB] = field(default_factory=lambda: [OFF] * KEY_COUNT)


class EffectEngine:
    def __init__(self) -> None:
        self.state = EffectState()
        self._start = time.monotonic()
        self._last_tick = self._start
        self._rng = random.Random(617)
        self._sys = WindowsSystemSensors()
        self._audio = WindowsAudioSensor()
        self._screen = WindowsScreenSensor()
        self._last_rendered: List[RGB] = [OFF] * KEY_COUNT
        self._transition_from: List[RGB] = [OFF] * KEY_COUNT
        self._transition_start: float | None = None
        self._transition_pending: bool = False
        self._transition_duration: float = 0.42
        self._init_buffers()

    def shutdown(self) -> None:
        self._audio.stop()

    def audio_status(self) -> dict:
        return self._audio.status()

    def _init_buffers(self) -> None:
        self._stars: List[float] = [self._rng.random() for _ in range(KEY_COUNT)]
        self._star_hues: List[float] = [self._rng.random() for _ in range(KEY_COUNT)]
        self._matrix_cols = [self._rng.uniform(-6.0, 5.0) for _ in range(15)]
        self._matrix_speeds = [self._rng.uniform(2.5, 6.0) for _ in range(15)]
        self._fire_grid = [[0.0 for _ in range(15)] for _ in range(6)]
        self._fireworks: List[dict] = []
        self._dvd_x, self._dvd_y = 4.0, 2.0
        self._dvd_vx, self._dvd_vy = 4.2, 2.6
        self._dvd_hue = 0.0
        self._fish = [
            {"x": 2.0, "y": 1.0, "vx": 2.4, "color": (255, 130, 30)},
            {"x": 11.0, "y": 3.0, "vx": -1.8, "color": (255, 220, 60)},
        ]
        self._rule30_rows = [[1 if x == 7 else 0 for x in range(15)] for _ in range(5)]
        self._rule30_acc = 0.0
        self._gol_grid = [[1 if self._rng.random() < 0.35 else 0 for _ in range(15)] for _ in range(5)]
        self._gol_acc = 0.0
        self._gol_gen = 0
        self._ripples: List[dict] = []
        self._row_beams: List[dict] = []
        self._key_heat: List[float] = [0.0] * KEY_COUNT
        self._typing_counts: List[float] = [0.0] * KEY_COUNT
        self._kpm_timestamps: List[float] = []
        self._accum_step = 0.0
        self._beat_rings: List[dict] = []
        self._video_smooth: RGB = (0, 0, 0)
        self._lightning_flash: List[float] = [0.0] * KEY_COUNT
        self._lightning_cooldown = 0.4
        self._sonar_blips: List[dict] = []
        self._reset_pong()
        self._reset_snake()
        self._reset_breakout()
        self._reset_whack()
        self._reset_simon()

    def _reset_pong(self) -> None:
        self._pong_l = 2.0
        self._pong_r = 2.0
        self._pong_bx, self._pong_by = 7.0, 2.0
        self._pong_vx, self._pong_vy = 5.0, 2.5

    def _reset_snake(self) -> None:
        self._snake = [(4, 2), (3, 2), (2, 2)]
        self._snake_dir = (1, 0)
        self._snake_food = (10, 2)
        self._snake_acc = 0.0

    def _reset_breakout(self) -> None:
        self._brk_pad = 7.0
        self._brk_bx, self._brk_by = 7.0, 3.2
        self._brk_vx, self._brk_vy = 4.2, -3.4
        self._brk_bricks = {(x, y) for y in (0, 1) for x in range(14)}

    def _reset_whack(self) -> None:
        self._whack_target = self._rng.randrange(KEY_COUNT)
        self._whack_timer = 1.8
        self._whack_flash = 0.0

    def _reset_simon(self) -> None:
        self._simon_seq = [self._rng.randrange(4), self._rng.randrange(4)]
        self._simon_phase = "show"
        self._simon_idx = 0
        self._simon_timer = 0.6
        self._simon_input = 0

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
                if resolved == "game-pong":
                    self._reset_pong()
                elif resolved == "game-snake":
                    self._reset_snake()
                elif resolved == "game-breakout":
                    self._reset_breakout()
                elif resolved == "game-whack":
                    self._reset_whack()
                elif resolved == "game-simon":
                    self._reset_simon()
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

    def _pick_color(self, hue: float, val: float = 1.0) -> RGB:
        if val <= 0.004:
            return OFF
        if self.state.colorful:
            return hsv(hue, 1.0, val)
        return scale_rgb(self.state.color, val)

    def on_key_press(self, led_index: int, now: float | None = None) -> None:
        if not (0 <= led_index < KEY_COUNT):
            return
        ts = now if now is not None else time.monotonic()
        k = K617_LAYOUT[led_index]
        cx = k.x + k.width * 0.5
        cy = float(k.row)
        self._ripples.append({"x": cx, "y": cy, "r": 0.0, "hue": self._rng.random()})
        if len(self._ripples) > 12:
            self._ripples = self._ripples[-12:]
        self._row_beams.append({"x": cx, "row": k.row, "r": 0.0, "hue": self._rng.random()})
        if len(self._row_beams) > 10:
            self._row_beams = self._row_beams[-10:]
        self._key_heat[led_index] = 1.0
        self._typing_counts[led_index] = min(20.0, self._typing_counts[led_index] + 1.5)
        self._kpm_timestamps.append(ts)
        if len(self._kpm_timestamps) > 60:
            self._kpm_timestamps = self._kpm_timestamps[-60:]

        kid = k.key_id
        eid = self.state.effect_id
        if eid == "game-pong":
            if kid == "W":
                self._pong_l = max(0.5, self._pong_l - 1.0)
            elif kid == "S":
                self._pong_l = min(3.5, self._pong_l + 1.0)
            elif kid in ("I", "O"):
                self._pong_r = max(0.5, self._pong_r - 1.0)
            elif kid in ("K", "L"):
                self._pong_r = min(3.5, self._pong_r + 1.0)
        elif eid == "game-snake":
            dx, dy = self._snake_dir
            if kid == "W" and dy != 1:
                self._snake_dir = (0, -1)
            elif kid == "S" and dy != -1:
                self._snake_dir = (0, 1)
            elif kid == "A" and dx != 1:
                self._snake_dir = (-1, 0)
            elif kid == "D" and dx != -1:
                self._snake_dir = (1, 0)
        elif eid == "game-breakout":
            if kid == "A":
                self._brk_pad = max(1.5, self._brk_pad - 1.5)
            elif kid == "D":
                self._brk_pad = min(13.5, self._brk_pad + 1.5)
        elif eid == "game-whack":
            if led_index == self._whack_target:
                self._whack_flash = 0.25
                self._whack_target = self._rng.randrange(KEY_COUNT)
                self._whack_timer = 1.6
        elif eid == "game-simon" and self._simon_phase == "input":
            quad = (0 if cx < 7.5 else 1) + (0 if k.row < 2.5 else 2)
            if quad == self._simon_seq[self._simon_input]:
                self._simon_input += 1
                if self._simon_input >= len(self._simon_seq):
                    self._simon_seq.append(self._rng.randrange(4))
                    self._simon_phase = "show"
                    self._simon_idx = 0
                    self._simon_timer = 0.65
                    self._simon_input = 0
            else:
                self._reset_simon()

    def render(self, now: float | None = None) -> List[RGB]:
        if now is None:
            now = time.monotonic()
        frame = self._render_effect(now)
        return self._apply_transition(frame, now)

    def _render_effect(self, now: float) -> List[RGB]:
        dt = min(0.1, max(0.001, now - self._last_tick))
        self._last_tick = now
        t = (now - self._start) * self.state.speed
        sign = 1.0 if self.state.direction == "right" else -1.0
        eid = self.state.effect_id

        if eid == "rd-normally-on":
            return [self.state.color] * KEY_COUNT
        if eid == "custom":
            return list(self.state.custom_colors)
        if eid == "rd-stream":
            return [hsv((k.x / MAX_X) - sign * t * 0.25, 1.0, 1.0) for k in K617_LAYOUT]
        if eid == "rd-clouds":
            return [
                hsv((k.x * 0.055 + k.row * 0.14) - sign * t * 0.22, 1.0, 0.72 + 0.28 * math.sin(k.x * 0.4 + t * 1.4))
                for k in K617_LAYOUT
            ]
        if eid == "rd-winding":
            head = (t * 18.0) % KEY_COUNT
            out: List[RGB] = []
            for k in K617_LAYOUT:
                p = _SERPENTINE_POS[k.led_index]
                dist = (head - p) % KEY_COUNT if sign > 0 else (p - head) % KEY_COUNT
                glow = max(0.0, 1.0 - dist / 14.0) if dist < 14.0 else 0.0
                out.append(self._pick_color(p / KEY_COUNT + t * 0.15, glow))
            return out
        if eid == "rd-trial":
            return [
                self._pick_color((k.x / MAX_X) + t * 0.12, (0.5 + 0.5 * math.sin(t * 3.0 + (k.col + k.row) * 0.7)) ** 2)
                for k in K617_LAYOUT
            ]
        if eid == "rd-breathing":
            pulse = 0.5 + 0.5 * math.sin(t * 2.0)
            v = pulse * pulse
            c = hsv((t * 0.08) % 1.0, 1.0, v) if self.state.colorful else scale_rgb(self.state.color, v)
            return [c] * KEY_COUNT
        if eid in ("rd-trace", "reactive-spark"):
            out = []
            for i in range(KEY_COUNT):
                self._key_heat[i] = max(0.0, self._key_heat[i] - dt * self.state.speed * 1.35)
                h = self._key_heat[i]
                if h <= 0.005:
                    out.append(OFF)
                else:
                    fg = hsv((i / KEY_COUNT) + t * 0.2, 1.0, 1.0) if self.state.colorful else self.state.color
                    out.append(scale_rgb(fg, h))
            return out
        if eid in ("rd-ripple", "reactive-ripple"):
            for rp in self._ripples:
                rp["r"] += dt * self.state.speed * 14.0
            self._ripples = [rp for rp in self._ripples if rp["r"] < 18.0]
            out = [OFF] * KEY_COUNT
            for i, k in enumerate(K617_LAYOUT):
                cx = k.x + k.width * 0.5
                col = OFF
                for rp in self._ripples:
                    dist = math.hypot(cx - rp["x"], (k.row - rp["y"]) * 1.4)
                    ring = max(0.0, 1.0 - abs(dist - rp["r"]) * 0.95)
                    fade = max(0.0, 1.0 - rp["r"] / 18.0)
                    if ring * fade > 0.02:
                        c = hsv(rp["hue"], 1.0, ring * fade) if self.state.colorful else scale_rgb(self.state.color, ring * fade)
                        col = add_rgb(col, c)
                out[i] = col
            return out
        if eid == "rd-swift":
            for bm in self._row_beams:
                bm["r"] += dt * self.state.speed * 18.0
            self._row_beams = [bm for bm in self._row_beams if bm["r"] < 16.0]
            out = [OFF] * KEY_COUNT
            for i, k in enumerate(K617_LAYOUT):
                cx = k.x + k.width * 0.5
                col = OFF
                for bm in self._row_beams:
                    if k.row == bm["row"]:
                        dist = abs(cx - bm["x"])
                        band = max(0.0, 1.0 - abs(dist - bm["r"]) * 0.75)
                        fade = max(0.0, 1.0 - bm["r"] / 16.0)
                        if band * fade > 0.02:
                            c = hsv(bm["hue"], 1.0, band * fade) if self.state.colorful else scale_rgb(self.state.color, band * fade)
                            col = add_rgb(col, c)
                out[i] = col
            return out
        if eid == "rd-digital":
            for c_idx in range(15):
                self._matrix_cols[c_idx] += dt * self.state.speed * self._matrix_speeds[c_idx]
                if self._matrix_cols[c_idx] > 8.5:
                    self._matrix_cols[c_idx] = self._rng.uniform(-4.0, -0.5)
            out = []
            for k in K617_LAYOUT:
                col = min(14, int(k.x + k.width * 0.5))
                d = self._matrix_cols[col] - k.row
                out.append(self._pick_color(col / 15.0 + t * 0.1, 1.0 - d / 3.6) if 0.0 <= d < 3.6 else OFF)
            return out
        if eid == "rd-blossom":
            return [hsv(math.hypot((k.x + k.width * 0.5) - 7.5, (k.row - 2.0) * 1.8) * 0.09 - sign * t * 0.35, 1.0, 1.0) for k in K617_LAYOUT]
        if eid == "rd-snow":
            out = []
            for i in range(KEY_COUNT):
                self._stars[i] -= dt * self.state.speed * 0.7
                if self._stars[i] <= 0.0 and self._rng.random() < dt * 2.6:
                    self._stars[i] = 1.0
                    self._star_hues[i] = self._rng.random()
                v = max(0.0, self._stars[i])
                if v <= 0.01:
                    out.append(OFF)
                elif self.state.colorful:
                    out.append(hsv(self._star_hues[i], 0.35, v * v))
                else:
                    out.append(scale_rgb(self.state.color, v * v))
            return out
        if eid == "rd-hurricane":
            return [hsv((math.atan2(k.row - 2.0, (k.x + k.width * 0.5) - 7.5) / (2.0 * math.pi)) + sign * t * 0.35, 1.0, 1.0) for k in K617_LAYOUT]
        if eid == "rd-accumulate":
            self._accum_step = (self._accum_step + dt * self.state.speed * 14.0) % (KEY_COUNT + 12)
            filled = int(self._accum_step)
            return [self._pick_color(i / KEY_COUNT + t * 0.08, 1.0) if i < filled else OFF for i in range(KEY_COUNT)]
        if eid == "rd-both-ways":
            pos = (t * 6.5) % 8.5
            return [
                self._pick_color(abs((k.x + k.width * 0.5) - 7.5) * 0.09 + t * 0.15, max(0.0, 1.0 - abs(abs((k.x + k.width * 0.5) - 7.5) - pos) * 0.6))
                for k in K617_LAYOUT
            ]
        if eid == "rd-surmount":
            scan_y = (t * 3.0) % 5.0
            return [
                self._pick_color(k.row * 0.18 + t * 0.1, max(0.0, 1.0 - min(abs(k.row - scan_y), 5.0 - abs(k.row - scan_y)) * 0.72))
                for k in K617_LAYOUT
            ]
        if eid == "rd-fast-furious":
            pulse = (t * 9.0) % 10.0
            target = pulse if sign > 0 else (10.0 - pulse)
            return [
                self._pick_color(math.hypot((k.x + k.width * 0.5) - 7.5, (k.row - 2.0) * 1.5) * 0.12 - t * 0.3, max(0.0, 1.0 - abs(math.hypot((k.x + k.width * 0.5) - 7.5, (k.row - 2.0) * 1.5) - target) * 0.6))
                for k in K617_LAYOUT
            ]
        if eid == "rd-coastal":
            return self._render_zone({"W", "A", "S", "D", "Escape", "1", "2", "3", "4", "Space", "LShift", "LCtrl"}, t)
        if eid == "rd-sine-wave":
            return [
                self._pick_color(t * 0.15 + k.x * 0.05, max(0.0, 1.0 - abs(k.row - (2.0 + 1.8 * math.sin(k.x * 0.55 - sign * t * 3.0))) * 0.7))
                for k in K617_LAYOUT
            ]
        if eid == "rd-spring":
            return [hsv((t * 0.12) % 1.0, 1.0, 1.0)] * KEY_COUNT
        if eid == "fw-waterfall":
            return [hsv((k.row / 5.0) - sign * t * 0.35 + k.x * 0.02, 1.0, 1.0) for k in K617_LAYOUT]

        if eid == "audio-vu":
            peak, _, _ = self._audio.sample(now)
            out = []
            for k in K617_LAYOUT:
                dist = abs((k.x + k.width * 0.5) - 7.5) / 7.5
                out.append(self._pick_color(0.35 - dist * 0.35, 1.0) if dist <= peak else OFF)
            return out
        if eid == "audio-pulse":
            peak, beat, _ = self._audio.sample(now)
            if beat > 0.3 and (not self._beat_rings or self._beat_rings[-1]["r"] > 1.8):
                self._beat_rings.append({"r": 0.0, "hue": (now * 0.25) % 1.0, "amp": min(1.0, 0.5 + beat)})
            for ring in self._beat_rings:
                ring["r"] += dt * 16.0
            self._beat_rings = [r for r in self._beat_rings if r["r"] < 11.0]
            out = [OFF] * KEY_COUNT
            for i, k in enumerate(K617_LAYOUT):
                d = math.hypot((k.x + k.width * 0.5) - 7.5, (k.row - 2.0) * 1.5)
                col = OFF
                if d < 1.8 and peak > 0.05:
                    col = add_rgb(col, self._pick_color(now * 0.15, peak))
                for ring in self._beat_rings:
                    band = max(0.0, 1.0 - abs(d - ring["r"]) * 0.85) * max(0.0, 1.0 - ring["r"] / 11.0) * ring["amp"]
                    if band > 0.02:
                        col = add_rgb(col, self._pick_color(ring["hue"], band))
                out[i] = col
            return out
        if eid == "audio-spectrum":
            _, _, bands = self._audio.sample(now)
            out = []
            for k in K617_LAYOUT:
                b_idx = min(14, int(k.x + k.width * 0.5))
                lvl = bands[b_idx] * 5.0
                h = 4 - k.row
                out.append(self._pick_color(0.35 - h * 0.08, 1.0) if h < lvl else OFF)
            return out
        if eid == "video-ambilight":
            grid, _ = self._screen.sample(now)
            return [grid[min(4, k.row)][min(14, int(k.x + k.width * 0.5))] for k in K617_LAYOUT]
        if eid == "video-edge":
            _, avg = self._screen.sample(now)
            self._video_smooth = lerp_rgb(self._video_smooth, avg, 0.2)
            return [self._video_smooth] * KEY_COUNT
        if eid == "mouse-radar":
            nx, ny = self._sys.read_cursor_norm(now)
            mx, my = nx * 15.0, ny * 4.0
            out = []
            for k in K617_LAYOUT:
                d = math.hypot((k.x + k.width * 0.5) - mx, (k.row - my) * 1.6)
                glow = max(0.0, 1.0 - d / 3.2)
                out.append(self._pick_color(nx + ny * 0.3, glow * glow) if glow > 0.02 else OFF)
            return out
        if eid == "cpu-heatmap":
            load = self._sys.read_cpu(now)
            return [lerp_rgb((25, 185, 85), (245, 45, 35), (k.x + k.width * 0.5) / MAX_X) if ((k.x + k.width * 0.5) / MAX_X) <= load else OFF for k in K617_LAYOUT]
        if eid == "ram-gauge":
            load = self._sys.read_ram(now)
            return [lerp_rgb((20, 185, 225), (245, 65, 45), (k.x + k.width * 0.5) / MAX_X) if ((k.x + k.width * 0.5) / MAX_X) <= load else OFF for k in K617_LAYOUT]
        if eid == "binary-clock":
            now_dt = datetime.datetime.now()
            bits_rows = [(now_dt.hour, (240, 60, 60)), (now_dt.minute, (45, 220, 110)), (now_dt.second, (60, 160, 250))]
            out = [OFF] * KEY_COUNT
            for row_idx, (val, col_rgb) in enumerate(bits_rows):
                for bit in range(6):
                    if (val >> (5 - bit)) & 1:
                        for k in K617_LAYOUT:
                            if k.row == row_idx + 1 and k.col == 4 + bit:
                                out[k.led_index] = col_rgb
            return out

        if eid == "matrix-rain":
            for c_idx in range(15):
                self._matrix_cols[c_idx] += dt * self.state.speed * self._matrix_speeds[c_idx]
                if self._matrix_cols[c_idx] > 9.0:
                    self._matrix_cols[c_idx] = self._rng.uniform(-4.0, -0.5)
            out = []
            for k in K617_LAYOUT:
                col = min(14, int(k.x + k.width * 0.5))
                d = self._matrix_cols[col] - k.row
                base_col = hsv(col / 15.0 + t * 0.08, 1.0, 1.0) if self.state.colorful else self.state.color
                if 0.0 <= d < 0.7:
                    out.append(lerp_rgb(base_col, (255, 255, 255), 0.72))
                elif 0.7 <= d < 4.5:
                    fade = max(0.0, 1.0 - (d - 0.7) / 3.8)
                    out.append(scale_rgb(base_col, fade))
                else:
                    out.append(OFF)
            return out
        if eid == "doom-fire":
            c = self.state.color
            palette = [
                OFF,
                scale_rgb(c, 0.28),
                scale_rgb(c, 0.65),
                c,
                lerp_rgb(c, (255, 230, 120), 0.55),
                lerp_rgb(c, (255, 255, 235), 0.85),
            ]
            for x in range(15):
                self._fire_grid[5][x] = 0.75 + 0.25 * self._rng.random()
            for y in range(5):
                for x in range(15):
                    src_x = max(0, min(14, x + self._rng.choice([-1, 0, 0, 1])))
                    self._fire_grid[y][x] = max(0.0, self._fire_grid[y + 1][src_x] - self._rng.uniform(0.08, 0.28))
            out = []
            for k in K617_LAYOUT:
                gx = min(14, int(k.x + k.width * 0.5))
                val = self._fire_grid[k.row][gx] * (len(palette) - 1)
                idx = int(val)
                out.append(lerp_rgb(palette[min(idx, 5)], palette[min(idx + 1, 5)], val - idx))
            return out
        if eid == "fireworks":
            if self._rng.random() < dt * self.state.speed * 1.4 and len(self._fireworks) < 4:
                self._fireworks.append({"x": self._rng.uniform(1.5, 13.5), "y": self._rng.uniform(0.5, 3.5), "r": 0.0, "hue": self._rng.random()})
            for fw in self._fireworks:
                fw["r"] += dt * self.state.speed * 7.5
            self._fireworks = [fw for fw in self._fireworks if fw["r"] < 7.5]
            out = [OFF] * KEY_COUNT
            for i, k in enumerate(K617_LAYOUT):
                cx = k.x + k.width * 0.5
                col = OFF
                for fw in self._fireworks:
                    dist = math.hypot(cx - fw["x"], (k.row - fw["y"]) * 1.6)
                    ring = max(0.0, 1.0 - abs(dist - fw["r"]) * 1.1)
                    fade = max(0.0, 1.0 - fw["r"] / 7.5)
                    if ring * fade > 0.02:
                        c_fw = hsv(fw["hue"], 0.95, ring * fade) if self.state.colorful else scale_rgb(self.state.color, ring * fade)
                        col = add_rgb(col, c_fw)
                out[i] = col
            return out
        if eid == "dvd-bouncer":
            self._dvd_x += self._dvd_vx * dt * self.state.speed
            self._dvd_y += self._dvd_vy * dt * self.state.speed
            bounced = False
            if self._dvd_x < 0.5 or self._dvd_x > 14.5:
                self._dvd_vx = -self._dvd_vx
                self._dvd_x = max(0.5, min(14.5, self._dvd_x))
                bounced = True
            if self._dvd_y < 0.2 or self._dvd_y > 4.2:
                self._dvd_vy = -self._dvd_vy
                self._dvd_y = max(0.2, min(4.2, self._dvd_y))
                bounced = True
            if bounced:
                self._dvd_hue = (self._dvd_hue + 0.19) % 1.0
            out = []
            for k in K617_LAYOUT:
                d = math.hypot((k.x + k.width * 0.5) - self._dvd_x, (k.row - self._dvd_y) * 1.5)
                glow = max(0.0, 1.0 - d * 0.45)
                out.append(self._pick_color(self._dvd_hue, glow * glow) if glow > 0.02 else OFF)
            return out
        if eid == "minecraft-day-night":
            phase = (t * 0.06) % 1.0
            is_day = phase < 0.55
            sky_day, sky_sunset, sky_night = (60, 150, 255), (255, 110, 45), (8, 12, 38)
            sky = sky_day if phase < 0.45 else (lerp_rgb(sky_day, sky_sunset, (phase - 0.45) / 0.15) if phase < 0.6 else (lerp_rgb(sky_sunset, sky_night, (phase - 0.6) / 0.12) if phase < 0.72 else (sky_night if phase < 0.9 else lerp_rgb(sky_night, sky_day, (phase - 0.9) / 0.1))))
            out = []
            for k in K617_LAYOUT:
                cx = k.x + k.width * 0.5
                if k.row == 4:
                    out.append((38, 125, 38) if is_day else (15, 52, 22))
                else:
                    orb_x = (phase * 2.0 * 15.0) % 15.0
                    orb_y = 0.6 + abs(orb_x - 7.5) * 0.22
                    out.append(((255, 235, 90) if is_day else (210, 225, 255)) if math.hypot(cx - orb_x, (k.row - orb_y) * 1.6) < 1.35 else sky)
            return out
        if eid == "minecraft-clouds":
            out = []
            for k in K617_LAYOUT:
                cx = (k.x - sign * t * 1.8) % 15.0
                if k.row == 4:
                    out.append((44, 138, 44))
                elif (k.row in (0, 1) and (1.5 < cx < 5.5 or 9.0 < cx < 13.0)) or (k.row == 2 and 6.0 < cx < 9.5):
                    out.append((235, 244, 255))
                else:
                    out.append((58, 148, 255))
            return out
        if eid == "aquarium":
            for f in self._fish:
                f["x"] = (f["x"] + sign * f["vx"] * dt * self.state.speed) % 15.0
            out = []
            for k in K617_LAYOUT:
                cx = k.x + k.width * 0.5
                caustic = 0.5 + 0.5 * math.sin(cx * 0.7 - sign * t * 2.1 + k.row)
                base = lerp_rgb((0, 35, 95), (0, 130, 185), caustic * (1.0 - k.row * 0.14))
                if k.row == 4:
                    base = lerp_rgb((150, 125, 65), base, 0.35)
                for f in self._fish:
                    if math.hypot(cx - f["x"], (k.row - f["y"]) * 1.6) < 1.2:
                        base = f["color"]
                out.append(base)
            return out
        if eid == "heart-ecg":
            scan = (sign * t * 8.0) % 15.0
            out = []
            for k in K617_LAYOUT:
                cx = k.x + k.width * 0.5
                beat_y = 0.4 if 5.0 < cx < 6.0 else (3.8 if 6.0 <= cx < 7.0 else (1.6 if 7.0 <= cx < 8.0 else 2.0))
                trail = ((scan - cx) % 15.0) if sign > 0 else ((cx - scan) % 15.0)
                fade = max(0.0, 1.0 - trail / 7.5)
                on_line = max(0.0, 1.0 - abs(k.row - beat_y) * 0.9)
                v = fade * on_line
                out.append(scale_rgb(self.state.color, v) if v > 0.02 else OFF)
            return out
        if eid == "equalizer":
            out = []
            for k in K617_LAYOUT:
                band = int(k.x)
                lvl = 2.5 + 2.2 * math.sin(t * 4.5 + band * 0.85) * math.cos(t * 1.9 + band * 0.4)
                h = 4 - k.row
                out.append(self._pick_color(0.35 - h * 0.08, 1.0) if h <= lvl else OFF)
            return out
        if eid == "rule-30":
            self._rule30_acc += dt * self.state.speed * 4.0
            while self._rule30_acc >= 1.0:
                self._rule30_acc -= 1.0
                prev = self._rule30_rows[-1]
                nxt = [prev[(x - 1) % 15] ^ (prev[x] | prev[(x + 1) % 15]) for x in range(15)]
                self._rule30_rows = self._rule30_rows[1:] + [nxt]
            return [self._pick_color(k.row * 0.12 + t * 0.05, 1.0) if self._rule30_rows[k.row][min(14, int(k.x + k.width * 0.5))] else OFF for k in K617_LAYOUT]
        if eid == "life-gol":
            self._gol_acc += dt * self.state.speed * 4.0
            while self._gol_acc >= 1.0:
                self._gol_acc -= 1.0
                self._gol_gen += 1
                nxt_grid = [[0] * 15 for _ in range(5)]
                alive_total = 0
                for y in range(5):
                    for x in range(15):
                        n = sum(
                            self._gol_grid[(y + dy) % 5][(x + dx) % 15]
                            for dy in (-1, 0, 1)
                            for dx in (-1, 0, 1)
                            if not (dx == 0 and dy == 0)
                        )
                        cur = self._gol_grid[y][x]
                        nxt_grid[y][x] = 1 if (cur and n in (2, 3)) or (not cur and n == 3) else 0
                        alive_total += nxt_grid[y][x]
                if alive_total < 4 or self._gol_gen % 45 == 0:
                    nxt_grid = [[1 if self._rng.random() < 0.35 else 0 for _ in range(15)] for _ in range(5)]
                self._gol_grid = nxt_grid
            return [self._pick_color((k.x / MAX_X) + t * 0.06, 1.0) if self._gol_grid[k.row][min(14, int(k.x + k.width * 0.5))] else OFF for k in K617_LAYOUT]
        if eid == "sonar-ping":
            beam = (sign * t * 2.4) % (2.0 * math.pi)
            if self._rng.random() < dt * self.state.speed * 1.2 and len(self._sonar_blips) < 4:
                self._sonar_blips.append({"x": self._rng.uniform(1.0, 14.0), "y": self._rng.uniform(0.0, 4.0), "v": 1.0})
            for b in self._sonar_blips:
                b["v"] -= dt * 0.65
            self._sonar_blips = [b for b in self._sonar_blips if b["v"] > 0.02]
            out = []
            for k in K617_LAYOUT:
                cx = k.x + k.width * 0.5
                ang = math.atan2(k.row - 2.0, cx - 7.5) % (2.0 * math.pi)
                diff = (beam - ang) % (2.0 * math.pi) if sign > 0 else (ang - beam) % (2.0 * math.pi)
                trail = max(0.0, 1.0 - diff / 1.4)
                col = scale_rgb(self.state.color, trail * trail) if trail > 0.02 else OFF
                for b in self._sonar_blips:
                    if math.hypot(cx - b["x"], (k.row - b["y"]) * 1.4) < 1.0:
                        col = add_rgb(col, scale_rgb((255, 255, 255), b["v"]))
                out.append(col)
            return out
        if eid == "lightning-storm":
            self._lightning_cooldown -= dt * self.state.speed
            if self._lightning_cooldown <= 0.0:
                self._lightning_cooldown = self._rng.uniform(0.6, 2.2)
                col_x = self._rng.uniform(1.0, 13.5)
                for row_i in range(5):
                    col_x = max(0.5, min(14.5, col_x + self._rng.uniform(-1.6, 1.6)))
                    for k in K617_LAYOUT:
                        if k.row == row_i and abs((k.x + k.width * 0.5) - col_x) < 1.2:
                            self._lightning_flash[k.led_index] = 1.0
            out = []
            for i in range(KEY_COUNT):
                self._lightning_flash[i] = max(0.0, self._lightning_flash[i] - dt * 3.8)
                v = self._lightning_flash[i]
                if v <= 0.02:
                    out.append(OFF)
                elif v > 0.72:
                    out.append(lerp_rgb(self.state.color, (255, 255, 255), (v - 0.72) / 0.28))
                else:
                    out.append(scale_rgb(self.state.color, v))
            return out
        if eid == "plasma-field":
            out = []
            for k in K617_LAYOUT:
                cx = k.x + k.width * 0.5
                v1 = math.sin(cx * 0.45 + t * 1.8)
                v2 = math.sin(k.row * 0.9 - t * 1.4)
                v3 = math.sin((cx + k.row) * 0.4 + t * 1.2)
                v4 = math.sin(math.hypot(cx - 7.5, (k.row - 2.0) * 1.6) * 0.6 - t * 2.0)
                out.append(hsv(((v1 + v2 + v3 + v4) * 0.125 + 0.5) % 1.0, 0.95, 1.0))
            return out
        if eid == "blink":
            on = int(t * 2.5) % 2 == 0
            c = hsv((t * 0.2) % 1.0, 1.0, 1.0) if self.state.colorful else self.state.color
            return [c if on else OFF] * KEY_COUNT
        if eid == "chase":
            head = (t * 22.0) % KEY_COUNT
            return [
                self._pick_color(i / KEY_COUNT, max(0.0, 1.0 - (((head - i) % KEY_COUNT if sign > 0 else (i - head) % KEY_COUNT) / 10.0)))
                if ((head - i) % KEY_COUNT if sign > 0 else (i - head) % KEY_COUNT) < 10.0
                else OFF
                for i in range(KEY_COUNT)
            ]
        if eid == "wave":
            return [self._pick_color((k.x / MAX_X) - sign * t * 0.2, (0.5 + 0.5 * math.sin(k.x * 0.55 - sign * t * 3.5)) ** 2) for k in K617_LAYOUT]
        if eid == "typewriter":
            pos = int(t * 16.0) % KEY_COUNT
            return [(255, 255, 255) if i == pos else (self._pick_color(i / KEY_COUNT, 0.4) if i < pos else OFF) for i in range(KEY_COUNT)]
        if eid == "marquee":
            return [self._pick_color((int((k.x - sign * t * 5.0) * 0.8) % 3) / 3.0 + t * 0.05, 1.0) if int((k.x - sign * t * 5.0) * 0.8) % 3 == 0 else OFF for k in K617_LAYOUT]
        if eid == "flag-wave":
            return [scale_rgb((255, 115, 20) if k.row <= 1 else ((240, 240, 245) if k.row == 2 else (25, 175, 65)), 0.72 + 0.28 * math.sin((k.x + k.width * 0.5) * 0.7 - sign * t * 4.0)) for k in K617_LAYOUT]
        if eid == "typing-heatmap":
            out = []
            for i in range(KEY_COUNT):
                self._typing_counts[i] = max(0.0, self._typing_counts[i] - dt * 0.08)
                h = min(1.0, self._typing_counts[i] / 8.0)
                out.append(OFF if h < 0.02 else (lerp_rgb((30, 120, 230), (255, 195, 30), h * 2.0) if h < 0.5 else lerp_rgb((255, 195, 30), (255, 35, 35), (h - 0.5) * 2.0)))
            return out
        if eid == "kpm-tachometer":
            self._kpm_timestamps = [ts for ts in self._kpm_timestamps if now - ts <= 2.5]
            level = min(1.0, (len(self._kpm_timestamps) / 2.5) / 8.0)
            if level <= 0.01:
                return [OFF] * KEY_COUNT
            return [
                ((35, 210, 90) if ((k.x + k.width * 0.5) / MAX_X) < 0.55 else ((245, 190, 25) if ((k.x + k.width * 0.5) / MAX_X) < 0.82 else (245, 40, 45)))
                if ((k.x + k.width * 0.5) / MAX_X) <= level
                else OFF
                for k in K617_LAYOUT
            ]

        if eid == "theme-vaporwave":
            return [lerp_rgb((255, 35, 170), (20, 225, 255), 0.5 + 0.5 * math.sin(t * 1.5 + (k.x / MAX_X) * 3.0 + k.row * 0.4)) for k in K617_LAYOUT]
        if eid == "theme-cyberpunk":
            return [(255, 215, 0) if math.sin(k.x * 0.8 - sign * t * 3.0 + k.row * 0.6) > 0.1 else (235, 20, 110) for k in K617_LAYOUT]
        if eid == "theme-brasil":
            out = []
            for k in K617_LAYOUT:
                cx = k.x + k.width * 0.5
                wave = 0.25 * math.sin(cx * 0.6 - sign * t * 3.2)
                if math.hypot((cx - 7.5) * 0.55, (k.row + wave) - 2.0) < 1.15:
                    out.append((15, 65, 225))
                elif abs(cx - 7.5) / 5.5 + abs((k.row + wave) - 2.0) / 1.9 < 1.15:
                    out.append((255, 215, 0))
                else:
                    out.append((0, 168, 60))
            return out
        if eid == "theme-aurora":
            return [lerp_rgb((10, 210, 130), (110, 55, 235), 0.5 + 0.5 * math.sin(k.x * 0.45 + t * 0.9 + math.cos(k.row * 0.8 - t * 0.6))) for k in K617_LAYOUT]
        if eid == "theme-lava":
            return [lerp_rgb((80, 12, 8), (255, 95, 15), 0.5 + 0.5 * math.sin(k.x * 0.45 + t * 0.8) * math.cos(k.row * 0.9 - t * 0.55)) for k in K617_LAYOUT]
        if eid == "theme-fps":
            return self._render_zone({"W", "A", "S", "D", "Q", "E", "R", "F", "1", "2", "3", "4", "5", "LShift", "LCtrl", "Space"}, t)
        if eid == "theme-moba":
            return self._render_zone({"Q", "W", "E", "R", "D", "F", "1", "2", "3", "4", "5", "6", "Tab", "Space"}, t)
        if eid == "theme-coding":
            return self._render_zone({"Tab", "CapsLock", "LShift", "RShift", "LCtrl", "RCtrl", "LAlt", "RAlt", "Enter", "Backspace", "LBracket", "RBracket", "Semicolon", "Slash"}, t)

        if eid == "game-pong":
            self._pong_bx += self._pong_vx * dt * self.state.speed
            self._pong_by += self._pong_vy * dt * self.state.speed
            if self._pong_by <= 0.1 or self._pong_by >= 3.9:
                self._pong_vy = -self._pong_vy
                self._pong_by = max(0.1, min(3.9, self._pong_by))
            if self._pong_bx <= 1.2:
                if abs(self._pong_by - self._pong_l) <= 1.1:
                    self._pong_vx = abs(self._pong_vx)
                else:
                    self._reset_pong()
            elif self._pong_bx >= 13.8:
                if abs(self._pong_by - self._pong_r) <= 1.1:
                    self._pong_vx = -abs(self._pong_vx)
                else:
                    self._reset_pong()
            out = [OFF] * KEY_COUNT
            for i, k in enumerate(K617_LAYOUT):
                cx = k.x + k.width * 0.5
                if cx < 1.5 and abs(k.row - self._pong_l) <= 0.9:
                    out[i] = (45, 210, 245)
                elif cx > 13.5 and abs(k.row - self._pong_r) <= 0.9:
                    out[i] = (235, 55, 75)
                elif math.hypot(cx - self._pong_bx, (k.row - self._pong_by) * 1.3) < 0.9:
                    out[i] = (255, 255, 255)
            return out
        if eid == "game-snake":
            self._snake_acc += dt * self.state.speed * 4.5
            while self._snake_acc >= 1.0:
                self._snake_acc -= 1.0
                hx, hy = self._snake[0]
                dx, dy = self._snake_dir
                nx, ny = (hx + dx) % 14, (hy + dy) % MAX_ROWS
                if (nx, ny) in self._snake:
                    self._reset_snake()
                    break
                self._snake.insert(0, (nx, ny))
                if (nx, ny) == self._snake_food:
                    self._snake_food = (self._rng.randint(0, 13), self._rng.randint(0, 4))
                else:
                    self._snake.pop()
            out = [OFF] * KEY_COUNT
            for i, k in enumerate(K617_LAYOUT):
                pos = (min(13, int(k.x)), k.row)
                if pos == self._snake_food:
                    out[i] = (240, 45, 55)
                elif pos == self._snake[0]:
                    out[i] = (180, 255, 120)
                elif pos in self._snake:
                    out[i] = (25, 195, 75)
            return out
        if eid == "game-breakout":
            self._brk_bx += self._brk_vx * dt * self.state.speed
            self._brk_by += self._brk_vy * dt * self.state.speed
            if self._brk_bx <= 0.4 or self._brk_bx >= 14.4:
                self._brk_vx = -self._brk_vx
                self._brk_bx = max(0.4, min(14.4, self._brk_bx))
            if self._brk_by <= 0.1:
                self._brk_vy = abs(self._brk_vy)
            elif self._brk_by >= 3.85:
                if abs(self._brk_bx - self._brk_pad) <= 2.2:
                    self._brk_vy = -abs(self._brk_vy)
                else:
                    self._reset_breakout()
            hit = (min(13, int(self._brk_bx)), int(round(self._brk_by)))
            if hit in self._brk_bricks:
                self._brk_bricks.remove(hit)
                self._brk_vy = -self._brk_vy
                if not self._brk_bricks:
                    self._reset_breakout()
            out = [OFF] * KEY_COUNT
            for i, k in enumerate(K617_LAYOUT):
                cx = k.x + k.width * 0.5
                gx = min(13, int(k.x))
                if (gx, k.row) in self._brk_bricks:
                    out[i] = (235, 95, 35) if k.row == 0 else (245, 195, 35)
                elif k.row == 4 and abs(cx - self._brk_pad) <= 2.2:
                    out[i] = (225, 230, 240)
                elif math.hypot(cx - self._brk_bx, (k.row - self._brk_by) * 1.3) < 0.85:
                    out[i] = (255, 255, 255)
            return out
        if eid == "game-whack":
            self._whack_timer -= dt * self.state.speed
            self._whack_flash = max(0.0, self._whack_flash - dt)
            if self._whack_timer <= 0.0:
                self._whack_target = self._rng.randrange(KEY_COUNT)
                self._whack_timer = 1.8
            out = [(14, 42, 18) if self._whack_flash > 0 else OFF] * KEY_COUNT
            out[self._whack_target] = (245, 190, 20)
            return out
        if eid == "game-simon":
            quad_colors = [(230, 45, 45), (35, 190, 80), (45, 130, 245), (245, 200, 25)]
            active_quad = -1
            if self._simon_phase == "show":
                self._simon_timer -= dt * self.state.speed
                if self._simon_timer > 0.2:
                    active_quad = self._simon_seq[self._simon_idx]
                if self._simon_timer <= 0.0:
                    self._simon_idx += 1
                    if self._simon_idx >= len(self._simon_seq):
                        self._simon_phase = "input"
                        self._simon_input = 0
                    else:
                        self._simon_timer = 0.65
            out = []
            for k in K617_LAYOUT:
                cx = k.x + k.width * 0.5
                q = (0 if cx < 7.5 else 1) + (0 if k.row < 2.5 else 2)
                c = quad_colors[q]
                out.append(c if q == active_quad else scale_rgb(c, 0.16))
            return out

        return [self.state.color] * KEY_COUNT

    def _render_zone(self, keys: set[str], t: float) -> List[RGB]:
        out: List[RGB] = []
        for k in K617_LAYOUT:
            if k.key_id in keys:
                out.append(hsv((k.x / MAX_X) - t * 0.2, 1.0, 1.0) if self.state.colorful else self.state.color)
            else:
                out.append(OFF)
        return out
