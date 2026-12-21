import colorsys
import random
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple, Type

from ..protocol import K617_LAYOUT, KEY_COUNT, MAX_ROWS, MAX_X, clamp_byte

RGB = Tuple[int, int, int]
OFF: RGB = (0, 0, 0)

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

_SERPENTINE_ORDER: List[int] = []
for _r in range(MAX_ROWS):
    _row_indices = [k.led_index for k in K617_LAYOUT if k.row == _r]
    if _r % 2 == 1:
        _row_indices.reverse()
    _SERPENTINE_ORDER.extend(_row_indices)
SERPENTINE_POS = {idx: pos for pos, idx in enumerate(_SERPENTINE_ORDER)}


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
    overlay: str = "none"
    custom_colors: List[RGB] = field(default_factory=lambda: [OFF] * KEY_COUNT)


@dataclass
class EffectContext:
    now: float
    dt: float
    t: float
    sign: float
    state: EffectState
    rng: random.Random
    sys: object
    audio: object
    screen: object
    fft_audio: object = None

    def pick_color(self, hue: float, val: float = 1.0) -> RGB:
        if val <= 0.004:
            return OFF
        if self.state.colorful:
            return hsv(hue, 1.0, val)
        return scale_rgb(self.state.color, val)


class BaseEffect:
    id: str = ""
    name: str = ""
    category: str = "animation"
    supports: List[str] = S_FULL
    tip: str = ""
    keys: Optional[List[str]] = None
    default_color: Optional[str] = None
    default_colorful: Optional[bool] = None

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.reset()

    def reset(self) -> None:
        pass

    def on_key_press(self, led_index: int, now: float) -> None:
        pass

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [ctx.state.color] * KEY_COUNT

    @classmethod
    def metadata(cls) -> dict:
        meta: dict = {
            "id": cls.id,
            "name": cls.name,
            "category": cls.category,
            "supports": list(cls.supports),
            "tip": cls.tip,
            "reactive": cls.on_key_press is not BaseEffect.on_key_press,
        }
        if cls.keys is not None:
            meta["keys"] = list(cls.keys)
        if cls.default_color is not None:
            meta["defaultColor"] = cls.default_color
        if cls.default_colorful is not None:
            meta["defaultColorful"] = cls.default_colorful
        return meta


EFFECT_REGISTRY: List[Type[BaseEffect]] = []
EFFECT_CLASSES: Dict[str, Type[BaseEffect]] = {}


def register_effect(cls: Type[BaseEffect]) -> Type[BaseEffect]:
    if not cls.id:
        raise ValueError(f"Effect class {cls.__name__} must define a non-empty 'id'")
    if cls.id in EFFECT_CLASSES:
        EFFECT_REGISTRY[:] = [c for c in EFFECT_REGISTRY if c.id != cls.id]
    EFFECT_REGISTRY.append(cls)
    EFFECT_CLASSES[cls.id] = cls
    return cls


def render_zone(keys: set[str], ctx: EffectContext) -> List[RGB]:
    out: List[RGB] = []
    for k in K617_LAYOUT:
        if k.key_id in keys:
            out.append(hsv((k.x / MAX_X) - ctx.t * 0.2, 1.0, 1.0) if ctx.state.colorful else ctx.state.color)
        else:
            out.append(OFF)
    return out
