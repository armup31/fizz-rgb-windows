import math
from typing import List

from ..protocol import K617_LAYOUT, KEY_COUNT, MAX_X
from .base import (
    OFF,
    RGB,
    S_COLOR_ANIM,
    S_COLOR_DIR,
    S_FULL,
    S_FULL_DIR,
    S_SPEC_ANIM,
    S_SPEC_ANIM_DIR,
    S_SPEC_DIR_NOMONO,
    BaseEffect,
    EffectContext,
    add_rgb,
    hsv,
    lerp_rgb,
    register_effect,
    scale_rgb,
)


@register_effect
class FwWaterfall(BaseEffect):
    id = "fw-waterfall"
    name = "Waterfall"
    category = "animation"
    supports = S_SPEC_DIR_NOMONO
    tip = "Rainbow flowing top to bottom"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [hsv((k.row / 5.0) - ctx.sign * ctx.t * 0.35 + k.x * 0.02, 1.0, 1.0) for k in K617_LAYOUT]


@register_effect
class MatrixRain(BaseEffect):
    id = "matrix-rain"
    name = "Matrix Rain"
    category = "animation"
    supports = S_FULL
    default_color = "#00ff55"
    default_colorful = False
    tip = "Falling code trails with bright heads"

    def reset(self) -> None:
        self._cols = [self.rng.uniform(-6.0, 5.0) for _ in range(15)]
        self._speeds = [self.rng.uniform(2.5, 6.0) for _ in range(15)]

    def render(self, ctx: EffectContext) -> List[RGB]:
        for c_idx in range(15):
            self._cols[c_idx] += ctx.dt * ctx.state.speed * self._speeds[c_idx]
            if self._cols[c_idx] > 9.0:
                self._cols[c_idx] = self.rng.uniform(-4.0, -0.5)
        out: List[RGB] = []
        for k in K617_LAYOUT:
            col = min(14, int(k.x + k.width * 0.5))
            d = self._cols[col] - k.row
            base_col = hsv(col / 15.0 + ctx.t * 0.08, 1.0, 1.0) if ctx.state.colorful else ctx.state.color
            if 0.0 <= d < 0.7:
                out.append(lerp_rgb(base_col, (255, 255, 255), 0.72))
            elif 0.7 <= d < 4.5:
                out.append(scale_rgb(base_col, max(0.0, 1.0 - (d - 0.7) / 3.8)))
            else:
                out.append(OFF)
        return out


@register_effect
class DoomFire(BaseEffect):
    id = "doom-fire"
    name = "Doom PSX Fire"
    category = "animation"
    supports = S_COLOR_ANIM
    default_color = "#ff5500"
    tip = "Rising flames in your chosen color"

    def reset(self) -> None:
        self._grid = [[0.0 for _ in range(15)] for _ in range(6)]

    def render(self, ctx: EffectContext) -> List[RGB]:
        c = ctx.state.color
        palette = [OFF, scale_rgb(c, 0.28), scale_rgb(c, 0.65), c, lerp_rgb(c, (255, 230, 120), 0.55), lerp_rgb(c, (255, 255, 235), 0.85)]
        for x in range(15):
            self._grid[5][x] = 0.75 + 0.25 * self.rng.random()
        for y in range(5):
            for x in range(15):
                src_x = max(0, min(14, x + self.rng.choice([-1, 0, 0, 1])))
                self._grid[y][x] = max(0.0, self._grid[y + 1][src_x] - self.rng.uniform(0.08, 0.28))
        out: List[RGB] = []
        for k in K617_LAYOUT:
            val = self._grid[k.row][min(14, int(k.x + k.width * 0.5))] * 5.0
            idx = int(val)
            out.append(lerp_rgb(palette[min(idx, 5)], palette[min(idx + 1, 5)], val - idx))
        return out


@register_effect
class Fireworks(BaseEffect):
    id = "fireworks"
    name = "Fireworks"
    category = "animation"
    supports = S_FULL
    default_color = "#ff6a2b"
    default_colorful = True
    tip = "Exploding spark rings across the board"

    def reset(self) -> None:
        self._bursts: List[dict] = []

    def render(self, ctx: EffectContext) -> List[RGB]:
        if self.rng.random() < ctx.dt * ctx.state.speed * 1.4 and len(self._bursts) < 4:
            self._bursts.append({"x": self.rng.uniform(1.5, 13.5), "y": self.rng.uniform(0.5, 3.5), "r": 0.0, "hue": self.rng.random()})
        for fw in self._bursts:
            fw["r"] += ctx.dt * ctx.state.speed * 7.5
        self._bursts = [fw for fw in self._bursts if fw["r"] < 7.5]
        out = [OFF] * KEY_COUNT
        for i, k in enumerate(K617_LAYOUT):
            cx = k.x + k.width * 0.5
            col = OFF
            for fw in self._bursts:
                dist = math.hypot(cx - fw["x"], (k.row - fw["y"]) * 1.6)
                ring = max(0.0, 1.0 - abs(dist - fw["r"]) * 1.1)
                fade = max(0.0, 1.0 - fw["r"] / 7.5)
                if ring * fade > 0.02:
                    c_fw = hsv(fw["hue"], 0.95, ring * fade) if ctx.state.colorful else scale_rgb(ctx.state.color, ring * fade)
                    col = add_rgb(col, c_fw)
            out[i] = col
        return out


@register_effect
class DvdBouncer(BaseEffect):
    id = "dvd-bouncer"
    name = "DVD Bouncer"
    category = "animation"
    supports = S_FULL
    default_color = "#00d4ff"
    default_colorful = True
    tip = "Glowing orb bouncing off the edges"

    def reset(self) -> None:
        self._x, self._y = 4.0, 2.0
        self._vx, self._vy = 4.2, 2.6
        self._hue = 0.0

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._x += self._vx * ctx.dt * ctx.state.speed
        self._y += self._vy * ctx.dt * ctx.state.speed
        bounced = False
        if self._x < 0.5 or self._x > 14.5:
            self._vx = -self._vx
            self._x = max(0.5, min(14.5, self._x))
            bounced = True
        if self._y < 0.2 or self._y > 4.2:
            self._vy = -self._vy
            self._y = max(0.2, min(4.2, self._y))
            bounced = True
        if bounced:
            self._hue = (self._hue + 0.19) % 1.0
        out: List[RGB] = []
        for k in K617_LAYOUT:
            d = math.hypot((k.x + k.width * 0.5) - self._x, (k.row - self._y) * 1.5)
            glow = max(0.0, 1.0 - d * 0.45)
            out.append(ctx.pick_color(self._hue, glow * glow) if glow > 0.02 else OFF)
        return out


@register_effect
class MinecraftDayNight(BaseEffect):
    id = "minecraft-day-night"
    name = "Minecraft Day/Night"
    category = "animation"
    supports = S_SPEC_ANIM
    tip = "Sun, moon, and sky day cycle"

    def render(self, ctx: EffectContext) -> List[RGB]:
        phase = (ctx.t * 0.06) % 1.0
        is_day = phase < 0.55
        sky_day, sky_sunset, sky_night = (60, 150, 255), (255, 110, 45), (8, 12, 38)
        sky = sky_day if phase < 0.45 else (lerp_rgb(sky_day, sky_sunset, (phase - 0.45) / 0.15) if phase < 0.6 else (lerp_rgb(sky_sunset, sky_night, (phase - 0.6) / 0.12) if phase < 0.72 else (sky_night if phase < 0.9 else lerp_rgb(sky_night, sky_day, (phase - 0.9) / 0.1))))
        out: List[RGB] = []
        for k in K617_LAYOUT:
            cx = k.x + k.width * 0.5
            if k.row == 4:
                out.append((38, 125, 38) if is_day else (15, 52, 22))
            else:
                orb_x = (phase * 2.0 * 15.0) % 15.0
                orb_y = 0.6 + abs(orb_x - 7.5) * 0.22
                out.append(((255, 235, 90) if is_day else (210, 225, 255)) if math.hypot(cx - orb_x, (k.row - orb_y) * 1.6) < 1.35 else sky)
        return out


@register_effect
class MinecraftClouds(BaseEffect):
    id = "minecraft-clouds"
    name = "Minecraft Clouds"
    category = "animation"
    supports = S_SPEC_ANIM_DIR
    tip = "White clouds drifting over blue sky"

    def render(self, ctx: EffectContext) -> List[RGB]:
        out: List[RGB] = []
        for k in K617_LAYOUT:
            cx = (k.x - ctx.sign * ctx.t * 1.8) % 15.0
            if k.row == 4:
                out.append((44, 138, 44))
            elif (k.row in (0, 1) and (1.5 < cx < 5.5 or 9.0 < cx < 13.0)) or (k.row == 2 and 6.0 < cx < 9.5):
                out.append((235, 244, 255))
            else:
                out.append((58, 148, 255))
        return out


@register_effect
class Aquarium(BaseEffect):
    id = "aquarium"
    name = "Aquarium"
    category = "animation"
    supports = S_SPEC_ANIM_DIR
    tip = "Ocean water ripples with swimming fish"

    def reset(self) -> None:
        self._fish = [
            {"x": 2.0, "y": 1.0, "vx": 2.4, "color": (255, 130, 30)},
            {"x": 11.0, "y": 3.0, "vx": -1.8, "color": (255, 220, 60)},
        ]

    def render(self, ctx: EffectContext) -> List[RGB]:
        for f in self._fish:
            f["x"] = (f["x"] + ctx.sign * f["vx"] * ctx.dt * ctx.state.speed) % 15.0
        out: List[RGB] = []
        for k in K617_LAYOUT:
            cx = k.x + k.width * 0.5
            caustic = 0.5 + 0.5 * math.sin(cx * 0.7 - ctx.sign * ctx.t * 2.1 + k.row)
            base = lerp_rgb((0, 35, 95), (0, 130, 185), caustic * (1.0 - k.row * 0.14))
            if k.row == 4:
                base = lerp_rgb((150, 125, 65), base, 0.35)
            for f in self._fish:
                if math.hypot(cx - f["x"], (k.row - f["y"]) * 1.6) < 1.2:
                    base = f["color"]
            out.append(base)
        return out


@register_effect
class HeartEcg(BaseEffect):
    id = "heart-ecg"
    name = "Heart Rate ECG"
    category = "animation"
    supports = S_COLOR_DIR
    default_color = "#ef233c"
    tip = "Sweeping heartbeat pulse monitor line"

    def render(self, ctx: EffectContext) -> List[RGB]:
        scan = (ctx.sign * ctx.t * 8.0) % 15.0
        out: List[RGB] = []
        for k in K617_LAYOUT:
            cx = k.x + k.width * 0.5
            beat_y = 0.4 if 5.0 < cx < 6.0 else (3.8 if 6.0 <= cx < 7.0 else (1.6 if 7.0 <= cx < 8.0 else 2.0))
            trail = ((scan - cx) % 15.0) if ctx.sign > 0 else ((cx - scan) % 15.0)
            v = max(0.0, 1.0 - trail / 7.5) * max(0.0, 1.0 - abs(k.row - beat_y) * 0.9)
            out.append(scale_rgb(ctx.state.color, v) if v > 0.02 else OFF)
        return out


@register_effect
class Equalizer(BaseEffect):
    id = "equalizer"
    name = "Synth Equalizer"
    category = "animation"
    supports = S_FULL
    default_color = "#22c55e"
    default_colorful = True
    tip = "Animated rhythm bars bouncing up"

    def render(self, ctx: EffectContext) -> List[RGB]:
        out: List[RGB] = []
        for k in K617_LAYOUT:
            band = int(k.x)
            lvl = 2.5 + 2.2 * math.sin(ctx.t * 4.5 + band * 0.85) * math.cos(ctx.t * 1.9 + band * 0.4)
            h = 4 - k.row
            out.append(ctx.pick_color(0.35 - h * 0.08, 1.0) if h <= lvl else OFF)
        return out


@register_effect
class Rule30(BaseEffect):
    id = "rule-30"
    name = "Rule 30"
    category = "animation"
    supports = S_FULL
    tip = "Scrolling chaotic cellular pattern"

    def reset(self) -> None:
        self._rows = [[1 if x == 7 else 0 for x in range(15)] for _ in range(5)]
        self._acc = 0.0

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._acc += ctx.dt * ctx.state.speed * 4.0
        while self._acc >= 1.0:
            self._acc -= 1.0
            prev = self._rows[-1]
            self._rows = self._rows[1:] + [[prev[(x - 1) % 15] ^ (prev[x] | prev[(x + 1) % 15]) for x in range(15)]]
        return [ctx.pick_color(k.row * 0.12 + ctx.t * 0.05, 1.0) if self._rows[k.row][min(14, int(k.x + k.width * 0.5))] else OFF for k in K617_LAYOUT]


@register_effect
class LifeGol(BaseEffect):
    id = "life-gol"
    name = "Game of Life"
    category = "animation"
    supports = S_FULL
    tip = "Evolving cells that grow and reset"

    def reset(self) -> None:
        self._grid = [[1 if self.rng.random() < 0.35 else 0 for _ in range(15)] for _ in range(5)]
        self._acc = 0.0
        self._gen = 0

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._acc += ctx.dt * ctx.state.speed * 4.0
        while self._acc >= 1.0:
            self._acc -= 1.0
            self._gen += 1
            nxt = [[0] * 15 for _ in range(5)]
            alive = 0
            for y in range(5):
                for x in range(15):
                    n = sum(self._grid[(y + dy) % 5][(x + dx) % 15] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if not (dx == 0 and dy == 0))
                    cur = self._grid[y][x]
                    nxt[y][x] = 1 if (cur and n in (2, 3)) or (not cur and n == 3) else 0
                    alive += nxt[y][x]
            if alive < 4 or self._gen % 45 == 0:
                nxt = [[1 if self.rng.random() < 0.35 else 0 for _ in range(15)] for _ in range(5)]
            self._grid = nxt
        return [ctx.pick_color((k.x / MAX_X) + ctx.t * 0.06, 1.0) if self._grid[k.row][min(14, int(k.x + k.width * 0.5))] else OFF for k in K617_LAYOUT]


@register_effect
class SonarPing(BaseEffect):
    id = "sonar-ping"
    name = "Sonar Radar"
    category = "animation"
    supports = S_COLOR_DIR
    default_color = "#22c55e"
    tip = "Spinning radar beam with target blips"

    def reset(self) -> None:
        self._blips: List[dict] = []

    def render(self, ctx: EffectContext) -> List[RGB]:
        beam = (ctx.sign * ctx.t * 2.4) % (2.0 * math.pi)
        if self.rng.random() < ctx.dt * ctx.state.speed * 1.2 and len(self._blips) < 4:
            self._blips.append({"x": self.rng.uniform(1.0, 14.0), "y": self.rng.uniform(0.0, 4.0), "v": 1.0})
        for b in self._blips:
            b["v"] -= ctx.dt * 0.65
        self._blips = [b for b in self._blips if b["v"] > 0.02]
        out: List[RGB] = []
        for k in K617_LAYOUT:
            cx = k.x + k.width * 0.5
            ang = math.atan2(k.row - 2.0, cx - 7.5) % (2.0 * math.pi)
            diff = (beam - ang) % (2.0 * math.pi) if ctx.sign > 0 else (ang - beam) % (2.0 * math.pi)
            trail = max(0.0, 1.0 - diff / 1.4)
            col = scale_rgb(ctx.state.color, trail * trail) if trail > 0.02 else OFF
            for b in self._blips:
                if math.hypot(cx - b["x"], (k.row - b["y"]) * 1.4) < 1.0:
                    col = add_rgb(col, scale_rgb((255, 255, 255), b["v"]))
            out.append(col)
        return out


@register_effect
class LightningStorm(BaseEffect):
    id = "lightning-storm"
    name = "Thunderstorm"
    category = "animation"
    supports = S_COLOR_ANIM
    default_color = "#7dd3fc"
    tip = "Sudden lightning bolts flashing down"

    def reset(self) -> None:
        self._flash = [0.0] * KEY_COUNT
        self._cooldown = 0.4

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._cooldown -= ctx.dt * ctx.state.speed
        if self._cooldown <= 0.0:
            self._cooldown = self.rng.uniform(0.6, 2.2)
            col_x = self.rng.uniform(1.0, 13.5)
            for row_i in range(5):
                col_x = max(0.5, min(14.5, col_x + self.rng.uniform(-1.6, 1.6)))
                for k in K617_LAYOUT:
                    if k.row == row_i and abs((k.x + k.width * 0.5) - col_x) < 1.2:
                        self._flash[k.led_index] = 1.0
        out: List[RGB] = []
        for i in range(KEY_COUNT):
            self._flash[i] = max(0.0, self._flash[i] - ctx.dt * 3.8)
            v = self._flash[i]
            if v <= 0.02:
                out.append(OFF)
            elif v > 0.72:
                out.append(lerp_rgb(ctx.state.color, (255, 255, 255), (v - 0.72) / 0.28))
            else:
                out.append(scale_rgb(ctx.state.color, v))
        return out


@register_effect
class PlasmaField(BaseEffect):
    id = "plasma-field"
    name = "Plasma Field"
    category = "animation"
    supports = S_SPEC_ANIM
    tip = "Smooth liquid rainbow energy field"

    def render(self, ctx: EffectContext) -> List[RGB]:
        out: List[RGB] = []
        for k in K617_LAYOUT:
            cx = k.x + k.width * 0.5
            s = math.sin(cx * 0.45 + ctx.t * 1.8) + math.sin(k.row * 0.9 - ctx.t * 1.4) + math.sin((cx + k.row) * 0.4 + ctx.t * 1.2) + math.sin(math.hypot(cx - 7.5, (k.row - 2.0) * 1.6) * 0.6 - ctx.t * 2.0)
            out.append(hsv((s * 0.125 + 0.5) % 1.0, 0.95, 1.0))
        return out


@register_effect
class Blink(BaseEffect):
    id = "blink"
    name = "Blink"
    category = "animation"
    supports = S_FULL
    tip = "Board flashes on and off rhythmically"

    def render(self, ctx: EffectContext) -> List[RGB]:
        on = int(ctx.t * 2.5) % 2 == 0
        c = hsv((ctx.t * 0.2) % 1.0, 1.0, 1.0) if ctx.state.colorful else ctx.state.color
        return [c if on else OFF] * KEY_COUNT


@register_effect
class Chase(BaseEffect):
    id = "chase"
    name = "Chase"
    category = "animation"
    supports = S_FULL_DIR
    tip = "Glowing comet racing across keys"

    def render(self, ctx: EffectContext) -> List[RGB]:
        head = (ctx.t * 22.0) % KEY_COUNT
        return [
            ctx.pick_color(i / KEY_COUNT, max(0.0, 1.0 - (((head - i) % KEY_COUNT if ctx.sign > 0 else (i - head) % KEY_COUNT) / 10.0)))
            if ((head - i) % KEY_COUNT if ctx.sign > 0 else (i - head) % KEY_COUNT) < 10.0
            else OFF
            for i in range(KEY_COUNT)
        ]


@register_effect
class Wave(BaseEffect):
    id = "wave"
    name = "Wave"
    category = "animation"
    supports = S_FULL_DIR
    default_colorful = False
    tip = "Rolling light tide across the board"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [ctx.pick_color((k.x / MAX_X) - ctx.sign * ctx.t * 0.2, (0.5 + 0.5 * math.sin(k.x * 0.55 - ctx.sign * ctx.t * 3.5)) ** 2) for k in K617_LAYOUT]


@register_effect
class Typewriter(BaseEffect):
    id = "typewriter"
    name = "Typewriter"
    category = "animation"
    supports = S_FULL
    default_colorful = False
    tip = "Cursor types across keys one by one"

    def render(self, ctx: EffectContext) -> List[RGB]:
        pos = int(ctx.t * 16.0) % KEY_COUNT
        return [(255, 255, 255) if i == pos else (ctx.pick_color(i / KEY_COUNT, 0.4) if i < pos else OFF) for i in range(KEY_COUNT)]


@register_effect
class Marquee(BaseEffect):
    id = "marquee"
    name = "Marquee"
    category = "animation"
    supports = S_FULL_DIR
    tip = "Scrolling diagonal light stripes"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [ctx.pick_color((int((k.x - ctx.sign * ctx.t * 5.0) * 0.8) % 3) / 3.0 + ctx.t * 0.05, 1.0) if int((k.x - ctx.sign * ctx.t * 5.0) * 0.8) % 3 == 0 else OFF for k in K617_LAYOUT]


@register_effect
class FlagWave(BaseEffect):
    id = "flag-wave"
    name = "Flag Wave"
    category = "animation"
    supports = S_SPEC_ANIM_DIR
    tip = "Waving tricolor banner with shimmer"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [scale_rgb((255, 115, 20) if k.row <= 1 else ((240, 240, 245) if k.row == 2 else (25, 175, 65)), 0.72 + 0.28 * math.sin((k.x + k.width * 0.5) * 0.7 - ctx.sign * ctx.t * 4.0)) for k in K617_LAYOUT]
