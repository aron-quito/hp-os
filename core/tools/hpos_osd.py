#!/usr/bin/env python3
"""hpOS OSD — Zero-daemon macOS-style volume & brightness HUD via notify-send / mako."""

from __future__ import annotations

import argparse
import subprocess
import sys
from typing import Callable

CommandRunner = Callable[[list[str], float], tuple[int, str, str]]


def _default_runner(args: list[str], timeout: float = 4.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def parse_wpctl_volume(output: str) -> tuple[int, bool]:
    """Parse `wpctl get-volume @DEFAULT_AUDIO_SINK@` -> (percent 0..100, muted)."""
    muted = "[MUTED]" in output.upper()
    pct = 0
    for tok in output.replace("[MUTED]", " ").replace("[muted]", " ").split():
        try:
            pct = max(0, min(100, int(round(float(tok) * 100))))
            break
        except ValueError:
            continue
    return pct, muted


def compute_brightness_pct(cur: int, mx: int) -> int:
    """Compute brightness percentage clamped to [0, 100]."""
    if mx <= 0:
        return 0
    return max(0, min(100, int(round((cur / mx) * 100))))


def _send_osd(title: str, value: int, body: str = "", runner: CommandRunner = _default_runner) -> bool:
    cmd = [
        "notify-send",
        "-a",
        "hpOS",
        "-u",
        "low",
        "-t",
        "1400",
        "-h",
        "string:x-canonical-private-synchronous:hpos-osd",
        "-h",
        f"int:value:{max(0, min(100, value))}",
        title,
    ]
    if body:
        cmd.append(body)
    rc, _, _ = runner(cmd, 3.0)
    return rc == 0


def handle_volume(action: str, runner: CommandRunner = _default_runner) -> tuple[int, bool]:
    if action == "up":
        runner(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"], 3.0)
    elif action == "down":
        runner(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"], 3.0)
    elif action == "mute":
        runner(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"], 3.0)
    _, out, _ = runner(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], 3.0)
    pct, muted = parse_wpctl_volume(out)
    if muted:
        _send_osd("Volumen", 0, "Silenciado", runner=runner)
    else:
        _send_osd("Volumen", pct, f"{pct}%", runner=runner)
    return pct, muted


def handle_brightness(action: str, runner: CommandRunner = _default_runner) -> int:
    if action == "up":
        runner(["brightnessctl", "set", "5%+"], 3.0)
    elif action == "down":
        runner(["brightnessctl", "set", "5%-"], 3.0)
    _, cur_s, _ = runner(["brightnessctl", "get"], 3.0)
    _, mx_s, _ = runner(["brightnessctl", "max"], 3.0)
    try:
        pct = compute_brightness_pct(int(cur_s.strip()), int(mx_s.strip()))
    except ValueError:
        pct = 0
    _send_osd("Brillo", pct, f"{pct}%", runner=runner)
    return pct


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hpos-osd", description="hpOS lightweight OSD notifier")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--volume-up", action="store_true")
    group.add_argument("--volume-down", action="store_true")
    group.add_argument("--volume-mute", action="store_true")
    group.add_argument("--brightness-up", action="store_true")
    group.add_argument("--brightness-down", action="store_true")
    args = parser.parse_args(argv)

    if args.volume_up:
        handle_volume("up")
    elif args.volume_down:
        handle_volume("down")
    elif args.volume_mute:
        handle_volume("mute")
    elif args.brightness_up:
        handle_brightness("up")
    elif args.brightness_down:
        handle_brightness("down")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
