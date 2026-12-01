import math
from typing import List

from ..protocol import K617_LAYOUT, KEY_COUNT, MAX_X
from .base import OFF, RGB, S_BRIGHT_ONLY, S_FULL, BaseEffect, EffectContext, add_rgb, hsv, lerp_rgb, register_effect, scale_rgb


@register_effect
class ReactiveRipple(BaseEffect):
    id = "reactive-ripple"
    name = "Reactive Ripple"
    category = "reactive"
    supports = S_FULL
    tip = "Color wave bursts from each keypress"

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
class ReactiveSpark(BaseEffect):
    id = "reactive-spark"
    name = "Reactive Spark"
    category = "reactive"
    supports = S_FULL
    tip = "Every pressed key glows then cools"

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
class TypingHeatmap(BaseEffect):
    id = "typing-heatmap"
    name = "Typing Heatmap"
    category = "reactive"
    supports = S_BRIGHT_ONLY
    tip = "Most-typed keys glow hotter over time"

    def reset(self) -> None:
        self._counts = [0.0] * KEY_COUNT

    def on_key_press(self, led_index: int, now: float) -> None:
        if 0 <= led_index < KEY_COUNT:
            self._counts[led_index] = min(20.0, self._counts[led_index] + 1.5)

    def render(self, ctx: EffectContext) -> List[RGB]:
        out: List[RGB] = []
        for i in range(KEY_COUNT):
            self._counts[i] = max(0.0, self._counts[i] - ctx.dt * 0.08)
            h = min(1.0, self._counts[i] / 8.0)
            out.append(OFF if h < 0.02 else (lerp_rgb((30, 120, 230), (255, 195, 30), h * 2.0) if h < 0.5 else lerp_rgb((255, 195, 30), (255, 35, 35), (h - 0.5) * 2.0)))
        return out


@register_effect
class KpmTachometer(BaseEffect):
    id = "kpm-tachometer"
    name = "Typing Tachometer"
    category = "reactive"
    supports = S_BRIGHT_ONLY
    tip = "Bar fills faster as you type"

    def reset(self) -> None:
        self._stamps: List[float] = []

    def on_key_press(self, led_index: int, now: float) -> None:
        self._stamps.append(now)
        if len(self._stamps) > 60:
            self._stamps = self._stamps[-60:]

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._stamps = [ts for ts in self._stamps if ctx.now - ts <= 2.5]
        level = min(1.0, (len(self._stamps) / 2.5) / 8.0)
        if level <= 0.01:
            return [OFF] * KEY_COUNT
        return [
            ((35, 210, 90) if ((k.x + k.width * 0.5) / MAX_X) < 0.55 else ((245, 190, 25) if ((k.x + k.width * 0.5) / MAX_X) < 0.82 else (245, 40, 45)))
            if ((k.x + k.width * 0.5) / MAX_X) <= level
            else OFF
            for k in K617_LAYOUT
        ]
