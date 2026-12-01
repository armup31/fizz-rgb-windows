import math
from typing import List

from ..protocol import K617_LAYOUT, MAX_X
from .base import RGB, S_SPEC_ANIM, S_SPEC_ANIM_DIR, S_ZONE_STATIC, BaseEffect, EffectContext, lerp_rgb, register_effect, render_zone


@register_effect
class ThemeVaporwave(BaseEffect):
    id = "theme-vaporwave"
    name = "Vaporwave"
    category = "theme"
    supports = S_SPEC_ANIM
    tip = "Pink and cyan sunset gradient"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [lerp_rgb((255, 35, 170), (20, 225, 255), 0.5 + 0.5 * math.sin(ctx.t * 1.5 + (k.x / MAX_X) * 3.0 + k.row * 0.4)) for k in K617_LAYOUT]


@register_effect
class ThemeCyberpunk(BaseEffect):
    id = "theme-cyberpunk"
    name = "Cyberpunk"
    category = "theme"
    supports = S_SPEC_ANIM_DIR
    tip = "Moving yellow and neon pink bands"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [(255, 215, 0) if math.sin(k.x * 0.8 - ctx.sign * ctx.t * 3.0 + k.row * 0.6) > 0.1 else (235, 20, 110) for k in K617_LAYOUT]


@register_effect
class ThemeBrasil(BaseEffect):
    id = "theme-brasil"
    name = "Brasil"
    category = "theme"
    supports = S_SPEC_ANIM_DIR
    tip = "Waving green, gold, and blue flag"

    def render(self, ctx: EffectContext) -> List[RGB]:
        out: List[RGB] = []
        for k in K617_LAYOUT:
            cx = k.x + k.width * 0.5
            wave = 0.25 * math.sin(cx * 0.6 - ctx.sign * ctx.t * 3.2)
            if math.hypot((cx - 7.5) * 0.55, (k.row + wave) - 2.0) < 1.15:
                out.append((15, 65, 225))
            elif abs(cx - 7.5) / 5.5 + abs((k.row + wave) - 2.0) / 1.9 < 1.15:
                out.append((255, 215, 0))
            else:
                out.append((0, 168, 60))
        return out


@register_effect
class ThemeAurora(BaseEffect):
    id = "theme-aurora"
    name = "Aurora"
    category = "theme"
    supports = S_SPEC_ANIM
    tip = "Slow northern lights shifting colors"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [lerp_rgb((10, 210, 130), (110, 55, 235), 0.5 + 0.5 * math.sin(k.x * 0.45 + ctx.t * 0.9 + math.cos(k.row * 0.8 - ctx.t * 0.6))) for k in K617_LAYOUT]


@register_effect
class ThemeLava(BaseEffect):
    id = "theme-lava"
    name = "Lava Lamp"
    category = "theme"
    supports = S_SPEC_ANIM
    tip = "Warm drifting molten glow"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return [lerp_rgb((80, 12, 8), (255, 95, 15), 0.5 + 0.5 * math.sin(k.x * 0.45 + ctx.t * 0.8) * math.cos(k.row * 0.9 - ctx.t * 0.55)) for k in K617_LAYOUT]


@register_effect
class ThemeFps(BaseEffect):
    id = "theme-fps"
    name = "FPS Zone"
    category = "theme"
    supports = S_ZONE_STATIC
    default_color = "#e62d2d"
    default_colorful = False
    tip = "Lights WASD, 1-5, Shift, Ctrl, Space"
    _KEYS = {"W", "A", "S", "D", "Q", "E", "R", "F", "1", "2", "3", "4", "5", "LShift", "LCtrl", "Space"}

    def render(self, ctx: EffectContext) -> List[RGB]:
        return render_zone(self._KEYS, ctx)


@register_effect
class ThemeMoba(BaseEffect):
    id = "theme-moba"
    name = "MOBA Zone"
    category = "theme"
    supports = S_ZONE_STATIC
    default_color = "#f5a519"
    default_colorful = False
    tip = "Lights QWER, DF, 1-6, and Tab"
    _KEYS = {"Q", "W", "E", "R", "D", "F", "1", "2", "3", "4", "5", "6", "Tab", "Space"}

    def render(self, ctx: EffectContext) -> List[RGB]:
        return render_zone(self._KEYS, ctx)


@register_effect
class ThemeCoding(BaseEffect):
    id = "theme-coding"
    name = "Coding Zone"
    category = "theme"
    supports = S_ZONE_STATIC
    default_color = "#dce1eb"
    default_colorful = False
    tip = "Lights modifiers, brackets, and Enter"
    _KEYS = {"Tab", "CapsLock", "LShift", "RShift", "LCtrl", "RCtrl", "LAlt", "RAlt", "Enter", "Backspace", "LBracket", "RBracket", "Semicolon", "Slash"}

    def render(self, ctx: EffectContext) -> List[RGB]:
        return render_zone(self._KEYS, ctx)
