from typing import List

from .base import RGB, S_CUSTOM, BaseEffect, EffectContext, register_effect


@register_effect
class CustomPerKey(BaseEffect):
    id = "custom"
    name = "Custom Per-Key"
    category = "custom"
    supports = S_CUSTOM
    tip = "Click or drag keys to paint"

    def render(self, ctx: EffectContext) -> List[RGB]:
        return list(ctx.state.custom_colors)
