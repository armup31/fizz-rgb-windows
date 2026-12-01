import datetime
import math
from typing import List

from ..protocol import K617_LAYOUT, KEY_COUNT, MAX_X
from .base import (
    OFF,
    RGB,
    S_BRIGHT_ONLY,
    S_LIVE_FULL,
    S_LIVE_VIDEO,
    BaseEffect,
    EffectContext,
    add_rgb,
    lerp_rgb,
    register_effect,
)


@register_effect
class AudioVu(BaseEffect):
    id = "audio-vu"
    name = "Audio VU Meter"
    category = "live"
    supports = S_LIVE_FULL
    default_colorful = True
    tip = "Expands from center with PC audio"

    def render(self, ctx: EffectContext) -> List[RGB]:
        peak, _, _ = ctx.audio.sample(ctx.now)
        return [
            ctx.pick_color(0.35 - (abs((k.x + k.width * 0.5) - 7.5) / 7.5) * 0.35, 1.0)
            if (abs((k.x + k.width * 0.5) - 7.5) / 7.5) <= peak
            else OFF
            for k in K617_LAYOUT
        ]


@register_effect
class AudioPulse(BaseEffect):
    id = "audio-pulse"
    name = "Beat Pulse"
    category = "live"
    supports = S_LIVE_FULL
    default_colorful = True
    tip = "Fires a shockwave on music beats"

    def reset(self) -> None:
        self._rings: List[dict] = []

    def render(self, ctx: EffectContext) -> List[RGB]:
        peak, beat, _ = ctx.audio.sample(ctx.now)
        if beat > 0.3 and (not self._rings or self._rings[-1]["r"] > 1.8):
            self._rings.append({"r": 0.0, "hue": (ctx.now * 0.25) % 1.0, "amp": min(1.0, 0.5 + beat)})
        for ring in self._rings:
            ring["r"] += ctx.dt * 16.0
        self._rings = [r for r in self._rings if r["r"] < 11.0]
        out = [OFF] * KEY_COUNT
        for i, k in enumerate(K617_LAYOUT):
            d = math.hypot((k.x + k.width * 0.5) - 7.5, (k.row - 2.0) * 1.5)
            col = OFF
            if d < 1.8 and peak > 0.05:
                col = add_rgb(col, ctx.pick_color(ctx.now * 0.15, peak))
            for ring in self._rings:
                band = max(0.0, 1.0 - abs(d - ring["r"]) * 0.85) * max(0.0, 1.0 - ring["r"] / 11.0) * ring["amp"]
                if band > 0.02:
                    col = add_rgb(col, ctx.pick_color(ring["hue"], band))
            out[i] = col
        return out


@register_effect
class AudioSpectrum(BaseEffect):
    id = "audio-spectrum"
    name = "Audio Bars"
    category = "live"
    supports = S_LIVE_FULL
    default_colorful = True
    tip = "Live equalizer bars reacting to sound"

    def render(self, ctx: EffectContext) -> List[RGB]:
        _, _, bands = ctx.audio.sample(ctx.now)
        out: List[RGB] = []
        for k in K617_LAYOUT:
            lvl = bands[min(14, int(k.x + k.width * 0.5))] * 5.0
            h = 4 - k.row
            out.append(ctx.pick_color(0.35 - h * 0.08, 1.0) if h < lvl else OFF)
        return out


@register_effect
class VideoAmbilight(BaseEffect):
    id = "video-ambilight"
    name = "Screen Ambilight"
    category = "live"
    supports = S_LIVE_VIDEO
    tip = "Mirrors live screen and video colors"

    def render(self, ctx: EffectContext) -> List[RGB]:
        grid, _ = ctx.screen.sample(ctx.now)
        return [grid[min(4, k.row)][min(14, int(k.x + k.width * 0.5))] for k in K617_LAYOUT]


@register_effect
class VideoEdge(BaseEffect):
    id = "video-edge"
    name = "Cinema Scene Glow"
    category = "live"
    supports = S_LIVE_VIDEO
    tip = "Matches the main color on screen"

    def reset(self) -> None:
        self._smooth: RGB = OFF

    def render(self, ctx: EffectContext) -> List[RGB]:
        _, avg = ctx.screen.sample(ctx.now)
        self._smooth = lerp_rgb(self._smooth, avg, 0.2)
        return [self._smooth] * KEY_COUNT


@register_effect
class MouseRadar(BaseEffect):
    id = "mouse-radar"
    name = "Mouse Spotlight"
    category = "live"
    supports = S_LIVE_FULL
    default_colorful = True
    tip = "Glow follows your mouse cursor live"

    def render(self, ctx: EffectContext) -> List[RGB]:
        nx, ny = ctx.sys.read_cursor_norm(ctx.now)
        mx, my = nx * 15.0, ny * 4.0
        out: List[RGB] = []
        for k in K617_LAYOUT:
            d = math.hypot((k.x + k.width * 0.5) - mx, (k.row - my) * 1.6)
            glow = max(0.0, 1.0 - d / 3.2)
            out.append(ctx.pick_color(nx + ny * 0.3, glow * glow) if glow > 0.02 else OFF)
        return out


@register_effect
class CpuHeatmap(BaseEffect):
    id = "cpu-heatmap"
    name = "CPU Thermal"
    category = "live"
    supports = S_BRIGHT_ONLY
    tip = "Shows live Windows CPU usage bar"

    def render(self, ctx: EffectContext) -> List[RGB]:
        load = ctx.sys.read_cpu(ctx.now)
        return [lerp_rgb((25, 185, 85), (245, 45, 35), (k.x + k.width * 0.5) / MAX_X) if ((k.x + k.width * 0.5) / MAX_X) <= load else OFF for k in K617_LAYOUT]


@register_effect
class RamGauge(BaseEffect):
    id = "ram-gauge"
    name = "RAM Gauge"
    category = "live"
    supports = S_BRIGHT_ONLY
    tip = "Shows live Windows memory usage bar"

    def render(self, ctx: EffectContext) -> List[RGB]:
        load = ctx.sys.read_ram(ctx.now)
        return [lerp_rgb((20, 185, 225), (245, 65, 45), (k.x + k.width * 0.5) / MAX_X) if ((k.x + k.width * 0.5) / MAX_X) <= load else OFF for k in K617_LAYOUT]


@register_effect
class BinaryClock(BaseEffect):
    id = "binary-clock"
    name = "Binary Clock"
    category = "live"
    supports = S_BRIGHT_ONLY
    tip = "Live time shown in binary dots"

    def render(self, ctx: EffectContext) -> List[RGB]:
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
