#!/usr/bin/env python3
"""hpOS Wallpaper Generator — 6 macOS-inspired 1366x768 PNG presets using pure stdlib."""

from __future__ import annotations

import argparse
import math
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.config import update_user_state

WALLPAPER_PRESETS: dict[str, dict[str, Any]] = {
    "sequoia": {
        "label": "Sequoia Midnight",
        "swatch": "#1b4965",
        "base": (12.0, 18.0, 42.0),
        "base_mod": (18.0, 26.0, 38.0),
        "band_a": (20.0, 115.0, 148.0),
        "band_b": (10.0, 68.0, 125.0),
        "halo": (66.0, 82.0, 132.0),
        "warm": (78.0, 38.0, 96.0),
    },
    "sonoma": {
        "label": "Sonoma Horizon",
        "swatch": "#1d7a6e",
        "base": (10.0, 28.0, 34.0),
        "base_mod": (14.0, 36.0, 28.0),
        "band_a": (26.0, 128.0, 108.0),
        "band_b": (16.0, 86.0, 96.0),
        "halo": (142.0, 110.0, 56.0),
        "warm": (36.0, 92.0, 72.0),
    },
    "ventura": {
        "label": "Ventura Sunset",
        "swatch": "#d96b43",
        "base": (18.0, 24.0, 68.0),
        "base_mod": (26.0, 20.0, 46.0),
        "band_a": (175.0, 78.0, 52.0),
        "band_b": (42.0, 96.0, 158.0),
        "halo": (198.0, 132.0, 62.0),
        "warm": (150.0, 58.0, 86.0),
    },
    "monterey": {
        "label": "Monterey Silk",
        "swatch": "#7b3fa0",
        "base": (22.0, 12.0, 44.0),
        "base_mod": (28.0, 16.0, 38.0),
        "band_a": (132.0, 42.0, 168.0),
        "band_b": (58.0, 48.0, 148.0),
        "halo": (182.0, 68.0, 142.0),
        "warm": (88.0, 32.0, 128.0),
    },
    "graphite": {
        "label": "Graphite Pro",
        "swatch": "#4a4e57",
        "base": (20.0, 22.0, 26.0),
        "base_mod": (18.0, 18.0, 22.0),
        "band_a": (44.0, 48.0, 56.0),
        "band_b": (32.0, 34.0, 42.0),
        "halo": (58.0, 62.0, 72.0),
        "warm": (36.0, 38.0, 46.0),
    },
    "dawn": {
        "label": "Light Dawn",
        "swatch": "#a8c8f0",
        "base": (212.0, 224.0, 240.0),
        "base_mod": (24.0, 18.0, 12.0),
        "band_a": (-28.0, -8.0, 14.0),
        "band_b": (18.0, 12.0, 8.0),
        "halo": (38.0, 24.0, -14.0),
        "warm": (32.0, -12.0, -18.0),
    },
}


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def render_wallpaper_png(width: int = 1366, height: int = 768, preset: str = "sequoia") -> bytes:
    """Render a sleek macOS-inspired silk gradient PNG for the chosen preset."""
    p = WALLPAPER_PRESETS.get(preset, WALLPAPER_PRESETS["sequoia"])
    br0, bg0, bb0 = p["base"]
    bmr, bmg, bmb = p["base_mod"]
    ar, ag, ab = p["band_a"]
    br_, bg_, bb_ = p["band_b"]
    hr, hg, hb = p["halo"]
    wr, wg, wb = p["warm"]

    raw = bytearray()
    inv_w = 1.0 / max(1, width - 1)
    inv_h = 1.0 / max(1, height - 1)

    for y in range(height):
        raw.append(0)  # PNG filter type: None
        ny = y * inv_h
        base_r = br0 + bmr * ny
        base_g = bg0 + bmg * (1.0 - abs(ny - 0.55) * 1.4)
        base_b = bb0 + bmb * (1.0 - ny * 0.45)

        wave1_y = 0.58 + 0.14 * math.sin(ny * math.pi)
        for x in range(width):
            nx = x * inv_w

            curve_a = 0.48 + 0.16 * math.sin(nx * 3.14159 * 1.35 + 0.4)
            curve_b = 0.68 - 0.15 * math.cos(nx * 3.14159 * 1.15 - 0.2)

            d_a = abs(ny - curve_a)
            d_b = abs(ny - curve_b)
            glow_a = math.exp(-(d_a * d_a) / 0.022)
            glow_b = math.exp(-(d_b * d_b) / 0.030)

            dx = nx - 0.78
            dy = ny - 0.24
            halo = math.exp(-(dx * dx + dy * dy) / 0.14)

            dx2 = nx - 0.22
            dy2 = ny - (wave1_y + 0.20)
            warm = math.exp(-(dx2 * dx2 + dy2 * dy2) / 0.16)

            r = base_r + ar * glow_a + br_ * glow_b + hr * halo + wr * warm
            g = base_g + ag * glow_a + bg_ * glow_b + hg * halo + wg * warm
            b = base_b + ab * glow_a + bb_ * glow_b + hb * halo + wb * warm

            raw.append(255 if r > 255 else (0 if r < 0 else int(r)))
            raw.append(255 if g > 255 else (0 if g < 0 else int(g)))
            raw.append(255 if b > 255 else (0 if b < 0 else int(b)))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def apply_wallpaper(
    preset_or_path: str,
    home: Path | None = None,
    user_state_path: Path | None = None,
    restart_swaybg: bool = True,
    width: int = 1366,
    height: int = 768,
) -> Path:
    """Render a preset (or copy a custom PNG) to ~/.config/hpos/wallpaper.png and refresh swaybg."""
    home_dir = home or Path.home()
    out = home_dir / ".config" / "hpos" / "wallpaper.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    state_target = user_state_path or (home_dir / ".config" / "hpos" / "state.json")

    candidate = Path(preset_or_path)
    if preset_or_path in WALLPAPER_PRESETS:
        out.write_bytes(render_wallpaper_png(width=width, height=height, preset=preset_or_path))
        update_user_state("display", {"wallpaper": preset_or_path}, user_path=state_target)
    elif candidate.is_file():
        shutil.copyfile(candidate, out)
        update_user_state("display", {"wallpaper": str(candidate)}, user_path=state_target)
    else:
        raise ValueError(f"Unknown wallpaper preset or missing file: {preset_or_path}")

    if restart_swaybg and shutil.which("gsettings"):
        uri = f"file://{out}"
        for key in ("picture-uri", "picture-uri-dark"):
            subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.background", key, uri],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )

    if restart_swaybg and shutil.which("swaybg"):
        subprocess.run(["pkill", "-x", "swaybg"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        subprocess.Popen(
            ["swaybg", "-i", str(out), "-m", "fill"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hpos-wallpaper", description="Generate hpOS wallpaper PNG")
    parser.add_argument(
        "--output",
        default=str(Path.home() / ".config" / "hpos" / "wallpaper.png"),
        help="Destination PNG file path",
    )
    parser.add_argument("--preset", default="sequoia", choices=sorted(WALLPAPER_PRESETS.keys()))
    parser.add_argument("--width", type=int, default=1366)
    parser.add_argument("--height", type=int, default=768)
    args = parser.parse_args(argv)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(render_wallpaper_png(args.width, args.height, preset=args.preset))
    print(f"✓ Wallpaper '{args.preset}' generado: {out} ({args.width}x{args.height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
