"""
Example custom effect template.

To create your own effect:
1. Copy this file into `fizz_win/effects/community/my_effect.py` (no leading underscore!).
2. Change `id`, `name`, `tip`, and `render(self, ctx)`.
3. Restart Fizz K617. Your effect appears automatically in the UI and CLI!
"""

import math
from typing import List

from fizz_win.effects.base import (
    OFF,
    RGB,
    S_FULL,
    BaseEffect,
    EffectContext,
    register_effect,
)
from fizz_win.protocol import K617_LAYOUT, MAX_X


@register_effect
class ExamplePulseEffect(BaseEffect):
    id = "example-pulse"
    name = "Example Pulse"
    category = "animation"
    supports = S_FULL
    tip = "Simple diagonal brightness wave"

    def render(self, ctx: EffectContext) -> List[RGB]:
        out: List[RGB] = []
        for k in K617_LAYOUT:
            wave = 0.5 + 0.5 * math.sin((k.x / MAX_X) * 6.0 - ctx.t * 3.0)
            out.append(ctx.pick_color(k.x / MAX_X + ctx.t * 0.1, wave) if wave > 0.05 else OFF)
        return out
