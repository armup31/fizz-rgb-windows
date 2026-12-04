import colorsys
from dataclasses import dataclass
from typing import Dict, List, Tuple

VID = 0x258A
PID = 0x0049
VENDOR_INTERFACE = 1

PERKEY_PACKET_LEN = 382
PERKEY_HEADER = bytes([0x08, 0x0A, 0x7A, 0x01])
SINODRAGON_LED_COUNT = 96

HANDSHAKE_REPORT_05 = bytes([0x05, 0x83, 0xB6, 0x00, 0x00, 0x00])
FW_EFFECT_MODES: Dict[str, int] = {
    "fw-static": 0x01,
    "fw-rainbow": 0x03,
    "fw-wheel": 0x06,
    "fw-star-twinkle": 0x08,
    "fw-snake": 0x0A,
    "fw-sine-wave": 0x0D,
    "fw-waterfall": 0x10,
    "fw-rainbow-blossom": 0x11,
}

NAMED_COLORS: Dict[str, Tuple[int, int, int]] = {
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "blue": (0, 0, 255),
    "white": (255, 255, 255),
    "black": (0, 0, 0),
    "off": (0, 0, 0),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "yellow": (255, 255, 0),
    "orange": (255, 110, 0),
    "purple": (150, 0, 255),
    "pink": (255, 40, 140),
    "lime": (120, 255, 0),
    "teal": (0, 200, 170),
    "gold": (255, 195, 0),
    "coral": (255, 90, 75),
    "mint": (80, 255, 180),
    "indigo": (75, 0, 200),
}


@dataclass(frozen=True)
class KeyDef:
    led_index: int
    key_id: str
    label: str
    row: int
    col: int
    x: float
    width: float
    sinodragon_pos: int
    vk: int
    verified: bool = True


_RAW_ROWS = [
    [
        ("Escape", "Esc", 1.0, 1, 0x1B, True),
        ("1", "1", 1.0, 7, 0x31, True),
        ("2", "2", 1.0, 13, 0x32, True),
        ("3", "3", 1.0, 19, 0x33, True),
        ("4", "4", 1.0, 25, 0x34, True),
        ("5", "5", 1.0, 31, 0x35, True),
        ("6", "6", 1.0, 37, 0x36, True),
        ("7", "7", 1.0, 43, 0x37, True),
        ("8", "8", 1.0, 49, 0x38, True),
        ("9", "9", 1.0, 55, 0x39, True),
        ("0", "0", 1.0, 61, 0x30, True),
        ("Minus", "-", 1.0, 67, 0xBD, True),
        ("Equal", "=", 1.0, 73, 0xBB, True),
        ("Backspace", "Bksp", 2.0, 79, 0x08, True),
    ],
    [
        ("Tab", "Tab", 1.5, 2, 0x09, True),
        ("Q", "Q", 1.0, 8, 0x51, True),
        ("W", "W", 1.0, 14, 0x57, True),
        ("E", "E", 1.0, 20, 0x45, True),
        ("R", "R", 1.0, 26, 0x52, True),
        ("T", "T", 1.0, 32, 0x54, True),
        ("Y", "Y", 1.0, 38, 0x59, True),
        ("U", "U", 1.0, 44, 0x55, True),
        ("I", "I", 1.0, 50, 0x49, True),
        ("O", "O", 1.0, 56, 0x4F, True),
        ("P", "P", 1.0, 62, 0x50, True),
        ("LBracket", "[", 1.0, 68, 0xDB, True),
        ("RBracket", "]", 1.0, 74, 0xDD, True),
        ("Backslash", "\\", 1.5, 80, 0xDC, True),
    ],
    [
        ("CapsLock", "Caps", 1.75, 3, 0x14, True),
        ("A", "A", 1.0, 9, 0x41, True),
        ("S", "S", 1.0, 15, 0x53, True),
        ("D", "D", 1.0, 21, 0x44, True),
        ("F", "F", 1.0, 27, 0x46, True),
        ("G", "G", 1.0, 33, 0x47, True),
        ("H", "H", 1.0, 39, 0x48, True),
        ("J", "J", 1.0, 45, 0x4A, True),
        ("K", "K", 1.0, 51, 0x4B, True),
        ("L", "L", 1.0, 57, 0x4C, True),
        ("Semicolon", ";", 1.0, 63, 0xBA, True),
        ("Quote", "'", 1.0, 69, 0xDE, True),
        ("Enter", "Enter", 2.25, 81, 0x0D, True),
    ],
    [
        ("LShift", "Shift", 2.25, 4, 0xA0, True),
        ("Z", "Z", 1.0, 10, 0x5A, True),
        ("X", "X", 1.0, 16, 0x58, True),
        ("C", "C", 1.0, 22, 0x43, True),
        ("V", "V", 1.0, 28, 0x56, True),
        ("B", "B", 1.0, 34, 0x42, True),
        ("N", "N", 1.0, 40, 0x4E, True),
        ("M", "M", 1.0, 46, 0x4D, True),
        ("Comma", ",", 1.0, 52, 0xBC, True),
        ("Period", ".", 1.0, 58, 0xBE, True),
        ("Slash", "/", 1.0, 64, 0xBF, True),
        ("RShift", "Shift", 2.75, 82, 0xA1, True),
    ],
    [
        ("LCtrl", "Ctrl", 1.25, 5, 0xA2, True),
        ("LSuper", "Win", 1.25, 11, 0x5B, True),
        ("LAlt", "Alt", 1.25, 17, 0xA4, True),
        ("Space", "Space", 6.25, 35, 0x20, True),
        ("RAlt", "Alt", 1.25, 53, 0xA5, True),
        ("Fn", "Fn", 1.25, 59, 0x00, True),
        ("Menu", "Menu", 1.25, 77, 0x5D, True),
        ("RCtrl", "Ctrl", 1.25, 83, 0xA3, True),
    ],
]

K617_LAYOUT: List[KeyDef] = []
_idx = 0
for _r, _row_items in enumerate(_RAW_ROWS):
    _x = 0.0
    for _c, (_kid, _lbl, _w, _pos, _vk, _ver) in enumerate(_row_items):
        K617_LAYOUT.append(
            KeyDef(
                led_index=_idx,
                key_id=_kid,
                label=_lbl,
                row=_r,
                col=_c,
                x=_x,
                width=_w,
                sinodragon_pos=_pos,
                vk=_vk,
                verified=_ver,
            )
        )
        _x += _w
        _idx += 1

KEY_COUNT = len(K617_LAYOUT)
LED_INDEX_TO_POS: List[int] = [k.sinodragon_pos for k in K617_LAYOUT]
KEY_ID_TO_INDEX: Dict[str, int] = {k.key_id: k.led_index for k in K617_LAYOUT}
VK_TO_INDEX: Dict[int, int] = {k.vk: k.led_index for k in K617_LAYOUT if k.vk != 0}
MAX_X = 15.0
MAX_ROWS = 5


def clamp_byte(val: float) -> int:
    if val <= 0:
        return 0
    if val >= 255:
        return 255
    return int(round(val))


def parse_color(value: str) -> Tuple[int, int, int]:
    cleaned = value.strip().lower()
    if cleaned in NAMED_COLORS:
        return NAMED_COLORS[cleaned]
    if cleaned.startswith("#"):
        cleaned = cleaned[1:]
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        raise ValueError(f"Invalid color: {value}")
    return (
        int(cleaned[0:2], 16),
        int(cleaned[2:4], 16),
        int(cleaned[4:6], 16),
    )


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        clamp_byte(rgb[0]), clamp_byte(rgb[1]), clamp_byte(rgb[2])
    )


def apply_tonality(
    rgb: Tuple[int, int, int],
    tonality: str = "original",
    vibrancy: float = 1.0,
    brightness: float = 1.0,
) -> Tuple[int, int, int]:
    br = max(0.0, min(1.0, brightness))
    if br <= 0.0 or (rgb[0] == 0 and rgb[1] == 0 and rgb[2] == 0):
        return (0, 0, 0)

    t = tonality.lower()
    if t == "original" and abs(vibrancy - 1.0) < 1e-6:
        if abs(br - 1.0) < 1e-6:
            return (clamp_byte(rgb[0]), clamp_byte(rgb[1]), clamp_byte(rgb[2]))
        return (clamp_byte(rgb[0] * br), clamp_byte(rgb[1] * br), clamp_byte(rgb[2] * br))

    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    h, s, v = colorsys.rgb_to_hsv(r, g, b)

    if t == "vivid":
        s = min(1.0, s * 1.25)
        v = min(1.0, v * 1.08)
    elif t == "neon":
        s = min(1.0, s * 1.45)
        v = min(1.0, pow(v, 0.85) * 1.15)
    elif t == "pastel":
        s = s * 0.55
        v = min(1.0, v * 0.85 + 0.15) if v > 0.02 else 0.0
    elif t == "mono":
        s = 0.0

    s = max(0.0, min(1.0, s * max(0.4, min(2.0, vibrancy))))
    v = max(0.0, min(1.0, v * br))

    rr, gg, bb = colorsys.hsv_to_rgb(h, s, v)
    return (clamp_byte(rr * 255.0), clamp_byte(gg * 255.0), clamp_byte(bb * 255.0))


def encode_per_key_frame(
    colors: List[Tuple[int, int, int]],
    tonality: str = "original",
    vibrancy: float = 1.0,
    brightness: float = 1.0,
) -> bytes:
    if len(colors) != KEY_COUNT:
        raise ValueError(f"Expected {KEY_COUNT} RGB tuples, got {len(colors)}")

    buf = bytearray(PERKEY_PACKET_LEN)
    buf[0:4] = PERKEY_HEADER

    skip_transform = (
        tonality == "original"
        and abs(vibrancy - 1.0) < 1e-6
        and abs(brightness - 1.0) < 1e-6
    )

    extra_mirrors = {
        1: (0,),
        77: (65,),
        83: (71, 89),
    }

    for led_idx, raw_rgb in enumerate(colors):
        pos = LED_INDEX_TO_POS[led_idx]
        if pos < 0 or pos >= SINODRAGON_LED_COUNT:
            continue
        rgb = (
            raw_rgb
            if skip_transform
            else apply_tonality(raw_rgb, tonality, vibrancy, brightness)
        )
        r_b, g_b, b_b = clamp_byte(rgb[0]), clamp_byte(rgb[1]), clamp_byte(rgb[2])
        offset = 4 + pos * 3
        buf[offset] = r_b
        buf[offset + 1] = g_b
        buf[offset + 2] = b_b
        for mirror_pos in extra_mirrors.get(pos, ()):
            m_off = 4 + mirror_pos * 3
            buf[m_off] = r_b
            buf[m_off + 1] = g_b
            buf[m_off + 2] = b_b

    return bytes(buf)


def layout_to_dict() -> List[dict]:
    return [
        {
            "ledIndex": k.led_index,
            "id": k.key_id,
            "label": k.label,
            "row": k.row,
            "col": k.col,
            "x": k.x,
            "width": k.width,
            "pos": k.sinodragon_pos,
            "verified": k.verified,
        }
        for k in K617_LAYOUT
    ]
