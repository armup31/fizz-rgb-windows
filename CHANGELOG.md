# Changelog

## 1.0.0 - 2026-11-30

- Initial Windows open-source release of Fizz K617 RGB Controller, ported from [MrSchrodingers/fizz-rgb](https://github.com/MrSchrodingers/fizz-rgb).
- Native Win32 HID driver (`hid.dll` + `setupapi.dll`) targeting USB `258A:0049` with automatic 382-byte feature report collection scoring and verified `Esc` (`1`), `Menu` (`77`), and `RCtrl` (`83`) LED mappings plus `fizz.bat scan-leds`.
- 68 lighting modes covering all 20 official Redragon K617 effects, 9 live audio/video/system modes (multi-endpoint WASAPI audio, 15x5 GDI screen ambilight, mouse spotlight, CPU/RAM meters), 21 animations, 4 reactive modes, 8 themes, 5 playable keyboard games, and a custom per-key painter.
- Per-effect capability matrix hiding redundant controls, plain-word hover tooltips on every effect tile, true black `(0, 0, 0)` idle state on reactive and sparse modes, and a 0.42s luminous wavefront sweep on mode switches.
- Native Windows system tray integration with 64-bit safe UI window shutdown on Exit, priority `00_FizzK617` registry startup via `launcher.pyw`, automatic duplicate startup cleanup, Win32 single-instance mutex, and persistent window size restoration.
- Offline bundled Space Grotesk and Roboto Mono typography with locked-down desktop app window.
