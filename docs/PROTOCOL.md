# Redragon Fizz K617 USB/HID Wire Protocol

Verified from [MrSchrodingers/fizz-rgb](https://github.com/MrSchrodingers/fizz-rgb/blob/main/docs/reverse-engineering/protocol.md) and [packages/core/src/protocol-encoder.ts](https://github.com/MrSchrodingers/fizz-rgb/blob/main/packages/core/src/protocol-encoder.ts).

## Device Identification

| Property | Value |
| --- | --- |
| Vendor ID (VID) | `0x258A` |
| Product ID (PID) | `0x0049` |
| MCU | Sinowealth SH68F90A / BYK916 |
| Target Interface | Interface 1 (`MI_01`, vendor HID, not Interface 0 boot keyboard) |
| Transport | HID Feature Report (`HidD_SetFeature` on Windows) |

## Per-Key 382-Byte Feature Report (Sinodragon Protocol)

| Byte Range | Length | Contents |
| --- | --- | --- |
| `0..3` | 4 | Header: `0x08, 0x0A, 0x7A, 0x01` (Report ID `0x08`) |
| `4..291` | 288 | 96 RGB triplets (`R, G, B`) at offset `4 + pos * 3` |
| `292..381` | 90 | Zero padding (`0x00`) |

- No checksum is required.
- Frames are streamed at 30 fps and coalesced when unchanged.

## Windows HID Collection Selection

On Windows, USB interface `MI_01` exposes multiple HID Top-Level Collections (TLCs) with distinct `FeatureReportByteLength` values. `fizz_win/hid_windows.py` enumerates all `258A:0049` paths via `SetupDiGetClassDevsW` and `HidP_GetCaps`, scoring candidates in priority order:

1. `FeatureReportByteLength == 382`
2. Path contains `mi_01`
3. `UsagePage >= 0xFF00` (vendor-defined)
4. `FeatureReportByteLength >= 382`

## 61-Key Sinodragon Matrix Positions

- **Row 0**: `Esc=1, 1=7, 2=13, 3=19, 4=25, 5=31, 6=37, 7=43, 8=49, 9=55, 0=61, -=67, ==73, Bksp=79`
- **Row 1**: `Tab=2, Q=8, W=14, E=20, R=26, T=32, Y=38, U=44, I=50, O=56, P=62, [=68, ]=74, \=80`
- **Row 2**: `Caps=3, A=9, S=15, D=21, F=27, G=33, H=39, J=45, K=51, L=57, ;=63, '=69, Enter=81`
- **Row 3**: `LShift=4, Z=10, X=16, C=22, V=28, B=34, N=40, M=46, ,=52, .=58, /=64, RShift=82`
- **Row 4**: `LCtrl=5, LSuper=11, LAlt=17, Space=35, RAlt=53, Fn=59, Menu=77, RCtrl=83`

*(Legacy unused slots `0`, `65`, `71`, and `89` are mirrored alongside `Esc=1`, `Menu=77`, and `RCtrl=83` for cross-revision compatibility. Run `fizz.bat scan-leds` to inspect raw matrix positions on custom PCBs.)*
