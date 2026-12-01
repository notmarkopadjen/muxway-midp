#!/usr/bin/env python3
"""Draws the app's one-bit pictures into res/: the icon and the frames of
the wait bar (a box with a block running along inside it), and the test
skin of the wide device into tests/device/e90/. PNGs are written by hand so
nothing beyond Python is needed."""

import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "res"
E90 = ROOT / "tests" / "device" / "e90"

ICON = """
................
.##############.
.#............#.
.#.#..........#.
.#..#.........#.
.#...#........#.
.#..#.........#.
.#.#...#####..#.
.#............#.
.#............#.
.##############.
.#....#..#....#.
.#....#..#....#.
.##############.
................
................
"""

BAR_W, BAR_H, CELLS, BLOCK = 64, 9, 12, 3


def png(rows):
    w, h = len(rows[0]), len(rows)
    raw = b""
    for row in rows:
        bits = "".join("0" if c else "1" for c in row).ljust((w + 7) // 8 * 8, "1")
        raw += b"\x00" + int(bits, 2).to_bytes(len(bits) // 8, "big")

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 1, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def bar(at):
    cell = (BAR_W - 4) // CELLS
    px = [[0] * BAR_W for _ in range(BAR_H)]
    for x in range(BAR_W):
        px[0][x] = px[BAR_H - 1][x] = 1
    for y in range(BAR_H):
        px[y][0] = px[y][BAR_W - 1] = 1
    for c in range(at, min(at + BLOCK, CELLS)):
        for y in range(2, BAR_H - 2):
            for x in range(2 + c * cell, 2 + (c + 1) * cell):
                px[y][x] = 1
    return px


# The wide test device's skin: the screen's box and one box per button, no
# artwork. Every rectangle here is the same rectangle as in
# tests/device/e90/device.xml, which is what the emulator clicks against;
# change one and change the other. The soft keys' own labels are drawn by
# the emulator inside the screen, so the skin carries no text.
SKIN_W, SKIN_H = 820, 660
LCD = (10, 10, 800, 396)
BUTTONS = [
    (20, 412, 160, 40),    # SOFT1
    (640, 412, 160, 40),   # SOFT2
    (350, 412, 120, 24),   # UP
    (350, 468, 120, 24),   # DOWN
    (310, 440, 36, 24),    # LEFT
    (474, 440, 36, 24),    # RIGHT
    (350, 440, 120, 24),   # SELECT
]
KEYS = [(x, y, 100, 34) for y in (500, 538, 576, 614) for x in (240, 360, 480)]


def outline(px, box):
    x0, y0, w, h = box
    for x in range(x0, x0 + w):
        px[y0][x] = px[y0 + h - 1][x] = 1
    for y in range(y0, y0 + h):
        px[y][x0] = px[y][x0 + w - 1] = 1


def skin():
    px = [[0] * SKIN_W for _ in range(SKIN_H)]
    outline(px, (0, 0, SKIN_W, SKIN_H))
    for box in [LCD] + BUTTONS + KEYS:
        outline(px, box)
    return px


if __name__ == "__main__":
    RES.mkdir(exist_ok=True)
    icon = [[1 if c == "#" else 0 for c in row] for row in ICON.strip("\n").split("\n")]
    (RES / "icon.png").write_bytes(png(icon))
    for n in range(CELLS):
        (RES / f"wait{n}.png").write_bytes(png(bar(n)))
    E90.mkdir(parents=True, exist_ok=True)
    (E90 / "skin.png").write_bytes(png(skin()))
