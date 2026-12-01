import math
from typing import List

from ..protocol import K617_LAYOUT, KEY_COUNT, MAX_ROWS
from .base import OFF, RGB, S_GAME, BaseEffect, EffectContext, register_effect, scale_rgb


@register_effect
class GamePong(BaseEffect):
    id = "game-pong"
    name = "Pong"
    category = "game"
    supports = S_GAME
    keys = ["W", "S", "I", "K"]
    tip = "Play 2-player Pong on the keys"

    def reset(self) -> None:
        self._l = 2.0
        self._r = 2.0
        self._bx, self._by = 7.0, 2.0
        self._vx, self._vy = 5.0, 2.5

    def on_key_press(self, led_index: int, now: float) -> None:
        if 0 <= led_index < KEY_COUNT:
            kid = K617_LAYOUT[led_index].key_id
            if kid == "W":
                self._l = max(0.5, self._l - 1.0)
            elif kid == "S":
                self._l = min(3.5, self._l + 1.0)
            elif kid in ("I", "O"):
                self._r = max(0.5, self._r - 1.0)
            elif kid in ("K", "L"):
                self._r = min(3.5, self._r + 1.0)

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._bx += self._vx * ctx.dt * ctx.state.speed
        self._by += self._vy * ctx.dt * ctx.state.speed
        if self._by <= 0.1 or self._by >= 3.9:
            self._vy = -self._vy
            self._by = max(0.1, min(3.9, self._by))
        if self._bx <= 1.2:
            if abs(self._by - self._l) <= 1.1:
                self._vx = abs(self._vx)
            else:
                self.reset()
        elif self._bx >= 13.8:
            if abs(self._by - self._r) <= 1.1:
                self._vx = -abs(self._vx)
            else:
                self.reset()
        out = [OFF] * KEY_COUNT
        for i, k in enumerate(K617_LAYOUT):
            cx = k.x + k.width * 0.5
            if cx < 1.5 and abs(k.row - self._l) <= 0.9:
                out[i] = (45, 210, 245)
            elif cx > 13.5 and abs(k.row - self._r) <= 0.9:
                out[i] = (235, 55, 75)
            elif math.hypot(cx - self._bx, (k.row - self._by) * 1.3) < 0.9:
                out[i] = (255, 255, 255)
        return out


@register_effect
class GameSnake(BaseEffect):
    id = "game-snake"
    name = "Snake"
    category = "game"
    supports = S_GAME
    keys = ["W", "A", "S", "D"]
    tip = "Steer the snake with WASD"

    def reset(self) -> None:
        self._snake = [(4, 2), (3, 2), (2, 2)]
        self._dir = (1, 0)
        self._food = (10, 2)
        self._acc = 0.0

    def on_key_press(self, led_index: int, now: float) -> None:
        if 0 <= led_index < KEY_COUNT:
            kid = K617_LAYOUT[led_index].key_id
            dx, dy = self._dir
            if kid == "W" and dy != 1:
                self._dir = (0, -1)
            elif kid == "S" and dy != -1:
                self._dir = (0, 1)
            elif kid == "A" and dx != 1:
                self._dir = (-1, 0)
            elif kid == "D" and dx != -1:
                self._dir = (1, 0)

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._acc += ctx.dt * ctx.state.speed * 4.5
        while self._acc >= 1.0:
            self._acc -= 1.0
            hx, hy = self._snake[0]
            dx, dy = self._dir
            nx, ny = (hx + dx) % 14, (hy + dy) % MAX_ROWS
            if (nx, ny) in self._snake:
                self.reset()
                break
            self._snake.insert(0, (nx, ny))
            if (nx, ny) == self._food:
                self._food = (self.rng.randint(0, 13), self.rng.randint(0, 4))
            else:
                self._snake.pop()
        out = [OFF] * KEY_COUNT
        for i, k in enumerate(K617_LAYOUT):
            pos = (min(13, int(k.x)), k.row)
            if pos == self._food:
                out[i] = (240, 45, 55)
            elif pos == self._snake[0]:
                out[i] = (180, 255, 120)
            elif pos in self._snake:
                out[i] = (25, 195, 75)
        return out


@register_effect
class GameBreakout(BaseEffect):
    id = "game-breakout"
    name = "Breakout"
    category = "game"
    supports = S_GAME
    keys = ["A", "D"]
    tip = "Bounce the ball to break bricks"

    def reset(self) -> None:
        self._pad = 7.0
        self._bx, self._by = 7.0, 3.2
        self._vx, self._vy = 4.2, -3.4
        self._bricks = {(x, y) for y in (0, 1) for x in range(14)}

    def on_key_press(self, led_index: int, now: float) -> None:
        if 0 <= led_index < KEY_COUNT:
            kid = K617_LAYOUT[led_index].key_id
            if kid == "A":
                self._pad = max(1.5, self._pad - 1.5)
            elif kid == "D":
                self._pad = min(13.5, self._pad + 1.5)

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._bx += self._vx * ctx.dt * ctx.state.speed
        self._by += self._vy * ctx.dt * ctx.state.speed
        if self._bx <= 0.4 or self._bx >= 14.4:
            self._vx = -self._vx
            self._bx = max(0.4, min(14.4, self._bx))
        if self._by <= 0.1:
            self._vy = abs(self._vy)
        elif self._by >= 3.85:
            if abs(self._bx - self._pad) <= 2.2:
                self._vy = -abs(self._vy)
            else:
                self.reset()
        hit = (min(13, int(self._bx)), int(round(self._by)))
        if hit in self._bricks:
            self._bricks.remove(hit)
            self._vy = -self._vy
            if not self._bricks:
                self.reset()
        out = [OFF] * KEY_COUNT
        for i, k in enumerate(K617_LAYOUT):
            cx = k.x + k.width * 0.5
            gx = min(13, int(k.x))
            if (gx, k.row) in self._bricks:
                out[i] = (235, 95, 35) if k.row == 0 else (245, 195, 35)
            elif k.row == 4 and abs(cx - self._pad) <= 2.2:
                out[i] = (225, 230, 240)
            elif math.hypot(cx - self._bx, (k.row - self._by) * 1.3) < 0.85:
                out[i] = (255, 255, 255)
        return out


@register_effect
class GameWhack(BaseEffect):
    id = "game-whack"
    name = "Whack-a-Mole"
    category = "game"
    supports = S_GAME
    keys = ["Any Key"]
    tip = "Hit the yellow key before it moves"

    def reset(self) -> None:
        self._target = self.rng.randrange(KEY_COUNT)
        self._timer = 1.8
        self._flash = 0.0

    def on_key_press(self, led_index: int, now: float) -> None:
        if led_index == self._target:
            self._flash = 0.25
            self._target = self.rng.randrange(KEY_COUNT)
            self._timer = 1.6

    def render(self, ctx: EffectContext) -> List[RGB]:
        self._timer -= ctx.dt * ctx.state.speed
        self._flash = max(0.0, self._flash - ctx.dt)
        if self._timer <= 0.0:
            self._target = self.rng.randrange(KEY_COUNT)
            self._timer = 1.8
        out = [(14, 42, 18) if self._flash > 0 else OFF] * KEY_COUNT
        out[self._target] = (245, 190, 20)
        return out


@register_effect
class GameSimon(BaseEffect):
    id = "game-simon"
    name = "Simon Says"
    category = "game"
    supports = S_GAME
    keys = ["Q", "P", "Z", "M"]
    tip = "Repeat the flashing corner sequence"

    def reset(self) -> None:
        self._seq = [self.rng.randrange(4), self.rng.randrange(4)]
        self._phase = "show"
        self._idx = 0
        self._timer = 0.6
        self._input = 0

    def on_key_press(self, led_index: int, now: float) -> None:
        if self._phase == "input" and 0 <= led_index < KEY_COUNT:
            k = K617_LAYOUT[led_index]
            cx = k.x + k.width * 0.5
            quad = (0 if cx < 7.5 else 1) + (0 if k.row < 2.5 else 2)
            if quad == self._seq[self._input]:
                self._input += 1
                if self._input >= len(self._seq):
                    self._seq.append(self.rng.randrange(4))
                    self._phase = "show"
                    self._idx = 0
                    self._timer = 0.65
                    self._input = 0
            else:
                self.reset()

    def render(self, ctx: EffectContext) -> List[RGB]:
        quad_colors = [(230, 45, 45), (35, 190, 80), (45, 130, 245), (245, 200, 25)]
        active_quad = -1
        if self._phase == "show":
            self._timer -= ctx.dt * ctx.state.speed
            if self._timer > 0.2:
                active_quad = self._seq[self._idx]
            if self._timer <= 0.0:
                self._idx += 1
                if self._idx >= len(self._seq):
                    self._phase = "input"
                    self._input = 0
                else:
                    self._timer = 0.65
        out: List[RGB] = []
        for k in K617_LAYOUT:
            cx = k.x + k.width * 0.5
            q = (0 if cx < 7.5 else 1) + (0 if k.row < 2.5 else 2)
            c = quad_colors[q]
            out.append(c if q == active_quad else scale_rgb(c, 0.16))
        return out
