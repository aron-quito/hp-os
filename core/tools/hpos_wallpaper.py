#!/usr/bin/env python3
"""hpOS Wallpaper Generator — creates a macOS Sequoia-inspired 1366x768 PNG using pure stdlib."""

from __future__ import annotations

import argparse
import math
import struct
import zlib
from pathlib import Path


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def render_wallpaper_png(width: int = 1366, height: int = 768) -> bytes:
    """Render a sleek midnight-indigo / ocean-teal / twilight silk gradient PNG."""
    raw = bytearray()
    inv_w = 1.0 / max(1, width - 1)
    inv_h = 1.0 / max(1, height - 1)

    for y in range(height):
        raw.append(0)  # PNG filter type: None
        ny = y * inv_h
        # Smooth vertical backdrop (deep midnight blue -> slate teal -> indigo)
        base_r = 12.0 + 18.0 * ny
        base_g = 18.0 + 26.0 * (1.0 - abs(ny - 0.55) * 1.4)
        base_b = 42.0 + 38.0 * (1.0 - ny * 0.45)

        wave1_y = 0.58 + 0.14 * math.sin(ny * math.pi)
        for x in range(0, width):
            nx = x * inv_w

            # Two layered silk aurora bands (macOS Sonoma/Sequoia feel)
            curve_a = 0.48 + 0.16 * math.sin(nx * 3.14159 * 1.35 + 0.4)
            curve_b = 0.68 - 0.15 * math.cos(nx * 3.14159 * 1.15 - 0.2)

            d_a = abs(ny - curve_a)
            d_b = abs(ny - curve_b)
            glow_a = math.exp(-(d_a * d_a) / 0.022)
            glow_b = math.exp(-(d_b * d_b) / 0.030)

            # Soft top-right radial ambient glow
            dx = nx - 0.78
            dy = ny - 0.24
            halo = math.exp(-(dx * dx + dy * dy) / 0.14)

            # Warm subtle bottom-left accent
            dx2 = nx - 0.22
            dy2 = ny - (wave1_y + 0.20)
            warm = math.exp(-(dx2 * dx2 + dy2 * dy2) / 0.16)

            r = base_r + 20.0 * glow_a + 10.0 * glow_b + 66.0 * halo + 78.0 * warm
            g = base_g + 115.0 * glow_a + 68.0 * glow_b + 82.0 * halo + 38.0 * warm
            b = base_b + 148.0 * glow_a + 125.0 * glow_b + 132.0 * halo + 96.0 * warm

            raw.append(255 if r > 255 else (0 if r < 0 else int(r)))
            raw.append(255 if g > 255 else (0 if g < 0 else int(g)))
            raw.append(255 if b > 255 else (0 if b < 0 else int(b)))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hpos-wallpaper", description="Generate hpOS wallpaper PNG")
    parser.add_argument(
        "--output",
        default=str(Path.home() / ".config" / "hpos" / "wallpaper.png"),
        help="Destination PNG file path",
    )
    parser.add_argument("--width", type=int, default=1366)
    parser.add_argument("--height", type=int, default=768)
    args = parser.parse_args(argv)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(render_wallpaper_png(args.width, args.height))
    print(f"✓ Wallpaper generado: {out} ({args.width}x{args.height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
