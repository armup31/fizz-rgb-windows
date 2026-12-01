import math
from typing import List

from ..protocol import K617_LAYOUT, KEY_COUNT, MAX_X
from .base import (
    OFF,
    RGB,
    S_COLOR_STATIC,
    S_FULL,
    S_FULL_DIR,
    S_SPEC_DIR_NOMONO,
    S_SPEC_NOMONO,
    S_ZONE_STATIC,
    SERPENTINE_POS,
    BaseEffect,
    EffectContext,
    add_rgb,
    hsv,
    register_effect,
    render_zone,
    scale_rgb,
)


@register_effect
class RdStream(BaseEffect):
    id = "rd-stream"
    name = "Go with the Stream"
    category = "redragon"
    supports = S_SPEC_DIR_NOMONO
    tip = "Rainbow wave scrolling across the board"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [hsv((k.x / MAX_X) - ctx.sign * ctx.t * 0.25, 1.0, 1.0) for k in K617_LAYOUT]


@register_effect
class RdClouds(BaseEffect):
    id = "rd-clouds"
    name = "Clouds Fly"
    category = "redragon"
    supports = S_SPEC_DIR_NOMONO
    tip = "Soft diagonal rainbow bands drifting"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [
            hsv((k.x * 0.055 + k.row * 0.14) - ctx.sign * ctx.t * 0.22, 1.0, 0.72 + 0.28 * math.sin(k.x * 0.4 + ctx.t * 1.4))
            for k in K617_LAYOUT
        ]


@register_effect
class RdWinding(BaseEffect):
    id = "rd-winding"
    name = "Winding Paths"
    category = "redragon"
    supports = S_FULL_DIR
    tip = "Light snake winding row by row"

    def render(self, ctx: EffectContext) -> List[RGB]:
        head = (ctx.t * 18.0) % KEY_COUNT
        out: List[RGB] = []
        for k in K617_LAYOUT:
            p = SERPENTINE_POS[k.led_index]
            dist = (head - p) % KEY_COUNT if ctx.sign > 0 else (p - head) % KEY_COUNT
            glow = max(0.0, 1.0 - dist / 14.0) if dist < 14.0 else 0.0
            out.append(ctx.pick_color(p / KEY_COUNT + ctx.t * 0.15, glow))
        return out


@register_effect
class RdTrial(BaseEffect):
    id = "rd-trial"
    name = "The Trial of Light"
    category = "redragon"
    supports = S_FULL
    tip = "Alternating keys pulsing in a wave"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [
            ctx.pick_color((k.x / MAX_X) + ctx.t * 0.12, (0.5 + 0.5 * math.sin(ctx.t * 3.0 + (k.col + k.row) * 0.7)) ** 2)
            for k in K617_LAYOUT
        ]


@register_effect
class RdBreathing(BaseEffect):
    id = "rd-breathing"
    name = "Breathing"
    category = "redragon"
    supports = S_FULL
    tip = "Whole keyboard fades in and out"

    def render(self, ctx: EffectContext) -> List[RGB]:
        pulse = 0.5 + 0.5 * math.sin(ctx.t * 2.0)
        v = pulse * pulse
        c = hsv((ctx.t * 0.08) % 1.0, 1.0, v) if ctx.state.colorful else scale_rgb(ctx.state.color, v)
        return [c] * KEY_COUNT


@register_effect
class RdNormallyOn(BaseEffect):
    id = "rd-normally-on"
    name = "Normally On"
    category = "redragon"
    supports = S_COLOR_STATIC
    tip = "Steady solid color on every key"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [ctx.state.color] * KEY_COUNT


@register_effect
class RdTrace(BaseEffect):
    id = "rd-trace"
    name = "Pass Without Trace"
    category = "redragon"
    supports = S_FULL
    tip = "Pressed key lights up then fades"

    def reset(self) -> None:
        self._heat = [0.0] * KEY_COUNT

    def on_key_press(self, led_index: int, now: float) -> None:
        if 0 <= led_index < KEY_COUNT:
            self._heat[led_index] = 1.0

    def render(self, ctx: EffectContext) -> List[RGB]:
        out: List[RGB] = []
        for i in range(KEY_COUNT):
            self._heat[i] = max(0.0, self._heat[i] - ctx.dt * ctx.state.speed * 1.35)
            h = self._heat[i]
            if h <= 0.005:
                out.append(OFF)
            else:
                fg = hsv((i / KEY_COUNT) + ctx.t * 0.2, 1.0, 1.0) if ctx.state.colorful else ctx.state.color
                out.append(scale_rgb(fg, h))
        return out


@register_effect
class RdRipple(BaseEffect):
    id = "rd-ripple"
    name = "Ripple Graff"
    category = "redragon"
    supports = S_FULL
    tip = "Ring expands outward from pressed key"

    def reset(self) -> None:
        self._ripples: List[dict] = []

    def on_key_press(self, led_index: int, now: float) -> None:
        if 0 <= led_index < KEY_COUNT:
            k = K617_LAYOUT[led_index]
            self._ripples.append({"x": k.x + k.width * 0.5, "y": float(k.row), "r": 0.0, "hue": self.rng.random()})
            if len(self._ripples) > 12:
                self._ripples = self._ripples[-12:]

    def render(self, ctx: EffectContext) -> List[RGB]:
        for rp in self._ripples:
            rp["r"] += ctx.dt * ctx.state.speed * 14.0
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
                    c = hsv(rp["hue"], 1.0, ring * fade) if ctx.state.colorful else scale_rgb(ctx.state.color, ring * fade)
                    col = add_rgb(col, c)
            out[i] = col
        return out


@register_effect
class RdSwift(BaseEffect):
    id = "rd-swift"
    name = "Swift Action"
    category = "redragon"
    supports = S_FULL
    tip = "Light shoots across the pressed row"

    def reset(self) -> None:
        self._beams: List[dict] = []

    def on_key_press(self, led_index: int, now: float) -> None:
        if 0 <= led_index < KEY_COUNT:
            k = K617_LAYOUT[led_index]
            self._beams.append({"x": k.x + k.width * 0.5, "row": k.row, "r": 0.0, "hue": self.rng.random()})
            if len(self._beams) > 10:
                self._beams = self._beams[-10:]

    def render(self, ctx: EffectContext) -> List[RGB]:
        for bm in self._beams:
            bm["r"] += ctx.dt * ctx.state.speed * 18.0
        self._beams = [bm for bm in self._beams if bm["r"] < 16.0]
        out = [OFF] * KEY_COUNT
        for i, k in enumerate(K617_LAYOUT):
            cx = k.x + k.width * 0.5
            col = OFF
            for bm in self._beams:
                if k.row == bm["row"]:
                    dist = abs(cx - bm["x"])
                    band = max(0.0, 1.0 - abs(dist - bm["r"]) * 0.75)
                    fade = max(0.0, 1.0 - bm["r"] / 16.0)
                    if band * fade > 0.02:
                        c = hsv(bm["hue"], 1.0, band * fade) if ctx.state.colorful else scale_rgb(ctx.state.color, band * fade)
                        col = add_rgb(col, c)
            out[i] = col
        return out


@register_effect
class RdDigital(BaseEffect):
    id = "rd-digital"
    name = "Digital Times"
    category = "redragon"
    supports = S_FULL
    tip = "Falling rain columns down the keys"

    def reset(self) -> None:
        self._cols = [self.rng.uniform(-6.0, 5.0) for _ in range(15)]
        self._speeds = [self.rng.uniform(2.5, 6.0) for _ in range(15)]

    def render(self, ctx: EffectContext) -> List[RGB]:
        for c_idx in range(15):
            self._cols[c_idx] += ctx.dt * ctx.state.speed * self._speeds[c_idx]
            if self._cols[c_idx] > 8.5:
                self._cols[c_idx] = self.rng.uniform(-4.0, -0.5)
        out: List[RGB] = []
        for k in K617_LAYOUT:
            col = min(14, int(k.x + k.width * 0.5))
            d = self._cols[col] - k.row
            out.append(ctx.pick_color(col / 15.0 + ctx.t * 0.1, 1.0 - d / 3.6) if 0.0 <= d < 3.6 else OFF)
        return out


@register_effect
class RdBlossom(BaseEffect):
    id = "rd-blossom"
    name = "Flowers Blooming"
    category = "redragon"
    supports = S_SPEC_DIR_NOMONO
    tip = "Rainbow rings blooming from the center"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [hsv(math.hypot((k.x + k.width * 0.5) - 7.5, (k.row - 2.0) * 1.8) * 0.09 - ctx.sign * ctx.t * 0.35, 1.0, 1.0) for k in K617_LAYOUT]


@register_effect
class RdSnow(BaseEffect):
    id = "rd-snow"
    name = "Snow Winter Jasmine"
    category = "redragon"
    supports = S_FULL
    tip = "Random keys sparkle like falling snow"

    def reset(self) -> None:
        self._stars = [self.rng.random() for _ in range(KEY_COUNT)]
        self._hues = [self.rng.random() for _ in range(KEY_COUNT)]

    def render(self, ctx: EffectContext) -> List[RGB]:
        out: List[RGB] = []
        for i in range(KEY_COUNT):
            self._stars[i] -= ctx.dt * ctx.state.speed * 0.7
            if self._stars[i] <= 0.0 and self.rng.random() < ctx.dt * 2.6:
                self._stars[i] = 1.0
                self._hues[i] = self.rng.random()
            v = max(0.0, self._stars[i])
            if v <= 0.01:
                out.append(OFF)
            elif ctx.state.colorful:
                out.append(hsv(self._hues[i], 0.35, v * v))
            else:
                out.append(scale_rgb(ctx.state.color, v * v))
        return out


@register_effect
class RdHurricane(BaseEffect):
    id = "rd-hurricane"
    name = "Hurricane"
    category = "redragon"
    supports = S_SPEC_DIR_NOMONO
    tip = "Spinning rainbow wheel around the center"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [hsv((math.atan2(k.row - 2.0, (k.x + k.width * 0.5) - 7.5) / (2.0 * math.pi)) + ctx.sign * ctx.t * 0.35, 1.0, 1.0) for k in K617_LAYOUT]


@register_effect
class RdAccumulate(BaseEffect):
    id = "rd-accumulate"
    name = "Accumulate"
    category = "redragon"
    supports = S_FULL
    tip = "Keys fill up one by one"

    def reset(self) -> None:
        self._step = 0.0

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._step = (self._step + ctx.dt * ctx.state.speed * 14.0) % (KEY_COUNT + 12)
        filled = int(self._step)
        return [ctx.pick_color(i / KEY_COUNT + ctx.t * 0.08, 1.0) if i < filled else OFF for i in range(KEY_COUNT)]


@register_effect
class RdBothWays(BaseEffect):
    id = "rd-both-ways"
    name = "Both Ways"
    category = "redragon"
    supports = S_FULL
    tip = "Twin beams split out from center"

    def render(self, ctx: EffectContext) -> List[RGB]:
        pos = (ctx.t * 6.5) % 8.5
        return [
            ctx.pick_color(abs((k.x + k.width * 0.5) - 7.5) * 0.09 + ctx.t * 0.15, max(0.0, 1.0 - abs(abs((k.x + k.width * 0.5) - 7.5) - pos) * 0.6))
            for k in K617_LAYOUT
        ]


@register_effect
class RdSurmount(BaseEffect):
    id = "rd-surmount"
    name = "Surmount"
    category = "redragon"
    supports = S_FULL
    tip = "Glowing bar scanning down the rows"

    def render(self, ctx: EffectContext) -> List[RGB]:
        scan_y = (ctx.t * 3.0) % 5.0
        return [
            ctx.pick_color(k.row * 0.18 + ctx.t * 0.1, max(0.0, 1.0 - min(abs(k.row - scan_y), 5.0 - abs(k.row - scan_y)) * 0.72))
            for k in K617_LAYOUT
        ]


@register_effect
class RdFastFurious(BaseEffect):
    id = "rd-fast-furious"
    name = "Fast and the Furious"
    category = "redragon"
    supports = S_FULL_DIR
    tip = "Fast pulse rushing in or out"

    def render(self, ctx: EffectContext) -> List[RGB]:
        pulse = (ctx.t * 9.0) % 10.0
        target = pulse if ctx.sign > 0 else (10.0 - pulse)
        return [
            ctx.pick_color(
                math.hypot((k.x + k.width * 0.5) - 7.5, (k.row - 2.0) * 1.5) * 0.12 - ctx.t * 0.3,
                max(0.0, 1.0 - abs(math.hypot((k.x + k.width * 0.5) - 7.5, (k.row - 2.0) * 1.5) - target) * 0.6),
            )
            for k in K617_LAYOUT
        ]


@register_effect
class RdCoastal(BaseEffect):
    id = "rd-coastal"
    name = "Coastal"
    category = "redragon"
    supports = S_ZONE_STATIC
    default_color = "#06b6d4"
    default_colorful = False
    tip = "Highlights WASD and main game keys"
    _KEYS = {"W", "A", "S", "D", "Escape", "1", "2", "3", "4", "Space", "LShift", "LCtrl"}

    def render(self, ctx: EffectContext) -> List[RGB]:
        return render_zone(self._KEYS, ctx)


@register_effect
class RdSineWave(BaseEffect):
    id = "rd-sine-wave"
    name = "Sine Wave"
    category = "redragon"
    supports = S_FULL_DIR
    tip = "Smooth curved wave rolling across keys"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [
            ctx.pick_color(ctx.t * 0.15 + k.x * 0.05, max(0.0, 1.0 - abs(k.row - (2.0 + 1.8 * math.sin(k.x * 0.55 - ctx.sign * ctx.t * 3.0))) * 0.7))
            for k in K617_LAYOUT
        ]


@register_effect
class RdSpring(BaseEffect):
    id = "rd-spring"
    name = "Colorful Spring"
    category = "redragon"
    supports = S_SPEC_NOMONO
    tip = "Whole board slowly cycles all colors"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [hsv((ctx.t * 0.12) % 1.0, 1.0, 1.0)] * KEY_COUNT
