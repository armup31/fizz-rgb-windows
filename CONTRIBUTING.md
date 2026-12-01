# Contributing to Fizz K617 RGB for Windows

Contributions, bug reports, and new lighting effects are welcome.

## Local Development

You can develop and test without a physical Redragon K617 connected by using mock mode:

```bash
python -m fizz_win.cli daemon start --mock --open-ui
```

Run the test suite before opening a pull request:

```bash
python -m unittest discover -s tests -v
```

## Adding a New Effect (Zero Existing Files Edited)

Effects live in modular files under `fizz_win/effects/` and auto-register via `@register_effect`.

To add a brand-new effect without touching any existing file:

1. Copy `fizz_win/effects/community/_example_effect.py` to `fizz_win/effects/community/my_effect.py` (files starting with `_` are ignored).
2. Subclass `BaseEffect`, decorate it with `@register_effect`, and set:
   - `id`, `name`, `category` (`"redragon"`, `"live"`, `"animation"`, `"reactive"`, `"theme"`, `"game"`, or `"custom"`)
   - `supports` (pick the narrowest capability preset from `fizz_win/effects/base.py` so only controls your effect actually uses are shown)
   - `tip` (short plain-word hover tooltip, <= 48 chars)
3. Implement `render(self, ctx)` returning 61 RGB tuples (use `OFF` for unlit keys), plus optional `reset()` and `on_key_press(led_index, now)`.
4. Restart Fizz K617. Your effect is auto-discovered by the UI, CLI, and unit tests.

## Code Style

- Keep runtime dependencies strictly at zero (Python 3 standard library only).
- Match the existing matte-graphite UI aesthetic and avoid browser-default form widgets.
