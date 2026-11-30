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

## Adding a New Effect

1. Add an entry to `EFFECT_CATALOG` in `fizz_win/effects.py` with the narrowest valid `supports` list (do not expose `color`, `spectrum`, `direction`, `speed`, or `mono` unless the effect actually uses them).
2. Implement the render branch in `EffectEngine._render_effect` returning `61` RGB tuples (`(0, 0, 0)` for unlit keys).
3. Verify all tests pass (`test_all_56_effects_render_61_valid_rgb_tuples` and `test_capability_matrix_logic`).

## Code Style

- Keep runtime dependencies strictly at zero (Python 3 standard library only).
- Match the existing matte-graphite UI aesthetic and avoid browser-default form widgets.
