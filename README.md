<p align="center">
  <img src="logo.png" alt="Fizz K617 Logo" width="96" height="96">
</p>

<h1 align="center">Fizz K617 RGB for Windows</h1>

<p align="center">
  A zero-dependency Windows RGB controller for the <strong>Redragon Fizz K617</strong> (USB <code>258A:0049</code>, Sinowealth SH68F90A), ported from and inspired by <a href="https://github.com/MrSchrodingers/fizz-rgb">MrSchrodingers/fizz-rgb</a>.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-181818?style=flat-square" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/python-3.10%2B-181818?style=flat-square" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-zero%20(stdlib)-181818?style=flat-square" alt="Zero Dependencies">
  <img src="https://img.shields.io/badge/license-MIT-d93036?style=flat-square" alt="MIT License">
</p>

---

## Why This Exists

The official Redragon Windows software for the K617 Fizz is restrictive and lacks community-built animations, reactive effects, and scripting support. This project is a native Windows port inspired by [MrSchrodingers/fizz-rgb](https://github.com/MrSchrodingers/fizz-rgb) (Linux), rebuilt to talk directly to Windows `hid.dll`, `setupapi.dll`, `user32.dll`, and `shell32.dll` using only the Python 3 standard library.

## Features

- **68 Lighting Modes** streamed at 30 fps over the 382-byte Sinodragon per-key HID feature report:
  - **20 Official Redragon Modes**: Go with the Stream, Clouds Fly, Winding Paths, The Trial of Light, Breathing, Normally On, Pass Without Trace, Ripple Graff, Swift Action, Digital Times, Flowers Blooming, Snow Winter Jasmine, Hurricane, Accumulate, Both Ways, Surmount, Fast and the Furious, Coastal, Sine Wave, Colorful Spring.
  - **9 Live Audio, Video & System Modes**: Audio VU Meter, Beat Pulse, Audio Bars (live multi-endpoint Windows WASAPI audio capture with auto-gain), Screen Ambilight, Cinema Scene Glow (live 15x5 GDI desktop/video capture), Mouse Spotlight (`GetCursorPos`), CPU Thermal (`GetSystemTimes`), RAM Gauge (`GlobalMemoryStatusEx`), Binary Clock.
  - **21 Host-Streamed Animations**: Waterfall, Matrix Rain, Doom PSX Fire, Fireworks, DVD Bouncer, Minecraft Day/Night, Minecraft Clouds, Aquarium, Heart Rate ECG, Synth Equalizer, Rule 30, Game of Life, Sonar Radar, Thunderstorm, Plasma Field, Blink, Chase, Wave, Typewriter, Marquee, Flag Wave.
  - **4 Reactive Modes**: Reactive Ripple, Reactive Spark, Typing Heatmap, Typing Tachometer (global keypress detection via `user32.dll` `GetAsyncKeyState`, no admin privileges required, unlit keys stay pure black).
  - **8 Themes & Gaming Zones**: Vaporwave, Cyberpunk, Brasil, Aurora, Lava Lamp, FPS Zone, MOBA Zone, Coding Zone.
  - **5 Playable Keyboard Games**: Pong (`W/S` vs `I/K`), Snake (`WASD`), Breakout (`A/D`), Whack-a-Mole, Simon Says (`Q/P/Z/M`).
  - **Custom Per-Key Painter**: Click or drag directly across the 61-key board with Undo (`Ctrl+Z`), Fill, Clear, and `.fizzpattern.json` export/import.
- **Luminous Sweep Transition**: Smooth 0.42s left-to-right wavefront wipes across the keyboard whenever you switch modes or apply a profile.
- **Native Windows Desktop Integration**:
  - System tray icon with right-click controls (`Open`, `Toggle LEDs`, `Start with Windows`, `Exit`) that cleanly closes both the UI window and daemon.
  - Priority Windows startup (`HKCU\...\Run` as `00_FizzK617` via `launcher.pyw`) with automatic duplicate cleanup and a Win32 single-instance mutex.
  - One-time close prompt (`Minimize to tray` vs `Exit completely`) configurable in Settings.
  - Remembers your last resized window dimensions across launches and automatic Windows startup.
  - Bundled offline typography (`Space Grotesk` + `Roboto Mono`) and locked-down app window without browser clutter.
- **Zero External Packages**: No `pip install`, no Node.js, and no Visual Studio C++ Build Tools required.

## Quick Start

### Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer
- Redragon Fizz K617 wired keyboard (`VID 0x258A`, `PID 0x0049`)

### Setup

1. Clone or download this repository.
2. Close the official Redragon software so it does not hold the HID interface.
3. Verify your keyboard is detected:
   ```bat
   fizz.bat probe
   ```
4. Launch the app by double-clicking **`FizzRGB.bat`**.
5. Optional: toggle **Run on Windows startup** inside Settings (gear icon) or run `install-autostart.bat`.

## CLI Usage

```bat
fizz.bat status
fizz.bat probe
fizz.bat set #d93036
fizz.bat effect list
fizz.bat effect run matrix-rain --speed 1.4 --brightness 0.9
fizz.bat effect run rd-ripple --color #8b5cf6 --tonality neon
fizz.bat effect stop
fizz.bat profile save gaming
fizz.bat profile activate gaming
fizz.bat daemon start --mock --open-ui
fizz.bat daemon stop
fizz.bat autostart on
fizz.bat scan-leds --start 60 --end 95
```

## Project Structure

```text
fizz-k617-windows/
├── fizz_win/
│   ├── protocol.py              # Verified 382-byte Sinodragon encoder & 61-key layout
│   ├── hid_windows.py           # Native Win32 hid.dll / setupapi.dll transport & mock driver
│   ├── key_capture_windows.py   # Global keypress polling via user32.dll GetAsyncKeyState
│   ├── tray_windows.py          # Native Windows tray icon, startup entry, & app launcher
│   ├── sensors_windows.py       # Native Win32 WASAPI audio, GDI 15x5 screen, CPU, RAM, & mouse
│   ├── effects/                 # Modular auto-discovered effects package (68 modes)
│   │   ├── base.py              # BaseEffect, EffectContext, & @register_effect
│   │   ├── redragon.py          # 20 official Redragon modes
│   │   ├── live.py              # 9 live audio, screen ambilight, & system modes
│   │   ├── animations.py        # 21 host-streamed animations
│   │   ├── reactive.py          # 4 reactive typing modes
│   │   ├── themes.py            # 8 themes & gaming zones
│   │   ├── games.py             # 5 playable keyboard games
│   │   ├── custom.py            # Custom per-key painter
│   │   └── community/           # Drop new .py effects here (auto-loaded on start)
│   ├── daemon.py                # Background render loop, HTTP API, profiles, & settings
│   ├── cli.py                   # Command-line interface
│   └── web/
│       ├── index.html           # Hardware studio UI
│       ├── logo.png / logo.ico  # App & system tray icons
│       └── fonts/               # Bundled Space Grotesk & Roboto Mono fonts
├── tests/
│   └── test_protocol_and_effects.py
├── docs/
│   └── PROTOCOL.md              # USB/HID wire protocol specification
├── launcher.pyw                 # Direct windowless Python launcher
├── FizzRGB.bat                  # One-click desktop app launcher
├── fizz.bat                     # CLI wrapper
├── stop-daemon.bat              # Clean daemon shutdown
├── install-autostart.bat        # Windows Startup folder installer
└── uninstall-autostart.bat      # Windows Startup folder remover
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Troubleshooting

- **Keyboard not detected**: Run `fizz.bat probe` to inspect every `258A:0049` HID collection. Close the official Redragon software before launching `FizzRGB.bat`.
- **Stopping the background process**: Right-click the Fizz K617 icon in the Windows system tray and click **Exit**, use **Quit App & Daemon** in Settings, or run `stop-daemon.bat`.
- **Custom PCB LED positions**: Run `fizz.bat scan-leds --start 0 --end 95` (with the daemon stopped) to step through raw matrix slots if a board revision differs from `fizz_win/protocol.py`.

## Credits & Acknowledgements

- Windows port & studio UI by **[IИFINITE_.](https://infinite.is-a.dev)**
- Original Linux project & protocol documentation: **[MrSchrodingers/fizz-rgb](https://github.com/MrSchrodingers/fizz-rgb)** (huge credit to the original author for reverse-engineering the K617 Fizz and building the Linux daemon, animations, and games)
- Sinodragon per-key protocol reference: [EvanSunde/Sinodragon](https://github.com/EvanSunde/Sinodragon)
- Reverse engineering methodology: [morluto/rea](https://github.com/morluto/rea)

## License

Released under the [MIT License](LICENSE).
