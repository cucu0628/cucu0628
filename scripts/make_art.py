#!/usr/bin/env python3
"""Turn assets/avatar.png into coloured ASCII art (assets/ascii-art.json).

Run locally whenever the avatar changes:  python3 scripts/make_art.py
Needs Pillow. The daily stats job only reads the JSON, so CI needs no Pillow.
"""
import colorsys
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "avatar.png"
OUT = ROOT / "assets" / "ascii-art.json"

COLS = 100
CELL_ASPECT = 0.6 * 6.4 / 7.68  # glyph width / line step of the art font in the card
RAMP = " .'`^\",:;Il!i><~+_-?][}{1)(|/tjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"


def adjust(rgb, mode):
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    if mode == "dark":
        l = max(l, 0.5)
    else:
        l = min(l, 0.38)
        s = min(1.0, s * 1.1)
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def main():
    img = Image.open(SRC).convert("RGB")
    w, h = img.size
    rows = round(COLS * CELL_ASPECT * h / w)
    small = img.resize((COLS, rows), Image.LANCZOS)
    bg = img.getpixel((5, 5))

    lines = []
    for y in range(rows):
        line = []
        for x in range(COLS):
            rgb = small.getpixel((x, y))
            dist = sum(abs(a - b) for a, b in zip(rgb, bg)) / 3
            lum = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255
            if dist < 14 or lum < 0.09:  # background and black outlines stay empty
                line.append([" ", None, None])
                continue
            ink = min(1.0, 0.08 + 1.1 * lum)
            ch = RAMP[max(1, min(len(RAMP) - 1, round(ink * (len(RAMP) - 1))))]
            line.append([ch, adjust(rgb, "dark"), adjust(rgb, "light")])
        lines.append(line)

    OUT.write_text(json.dumps({"cols": COLS, "rows": rows, "cells": lines}, separators=(",", ":")))
    for line in lines:
        print("".join(c[0] for c in line))


if __name__ == "__main__":
    main()
