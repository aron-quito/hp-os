"""Testable PipeWire/WirePlumber audio & MPRIS media service layer for hpOS."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from typing import Callable

from tools.hpos_osd import parse_wpctl_volume

CommandRunner = Callable[[list[str], float], tuple[int, str, str]]


@dataclass(frozen=True)
class AudioDevice:
    dev_id: str
    name: str
    is_default: bool
    kind: str  # "sink" | "source"


@dataclass(frozen=True)
class MediaStatus:
    status: str  # "Playing" | "Paused" | "Stopped"
    title: str
    artist: str
    player: str


def _default_runner(args: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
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


def parse_wpctl_status(output: str) -> tuple[list[AudioDevice], list[AudioDevice]]:
    """Parse `wpctl status` -> (sinks, sources) with default marker '*' detection."""
    sinks: list[AudioDevice] = []
    sources: list[AudioDevice] = []
    in_audio = False
    section: str | None = None

    for raw in output.splitlines():
        clean = raw.translate(str.maketrans({"│": " ", "├": " ", "└": " ", "─": " "})).strip()
        if not clean:
            if section in ("sink", "source"):
                section = None
            continue
        if clean == "Audio":
            in_audio = True
            section = None
            continue
        if clean in ("Video", "Settings"):
            in_audio = False
            section = None
            continue
        if not in_audio:
            continue
        if clean.startswith("Sinks:"):
            section = "sink"
            continue
        if clean.startswith("Sources:"):
            section = "source"
            continue
        if clean.endswith(":") and section in ("sink", "source"):
            section = None
            continue
        if section not in ("sink", "source"):
            continue

        m = re.match(r"^(\*)?\s*(\d+)\.\s+(.+)$", clean)
        if not m:
            continue
        is_def = m.group(1) == "*"
        dev_id = m.group(2)
        name = re.sub(r"\s*\[vol:.*$", "", m.group(3)).strip()
        dev = AudioDevice(dev_id=dev_id, name=name, is_default=is_def, kind=section)
        if section == "sink":
            sinks.append(dev)
        else:
            sources.append(dev)

    return sinks, sources


def list_audio_devices(
    runner: CommandRunner = _default_runner,
) -> tuple[list[AudioDevice], list[AudioDevice]]:
    rc, out, _ = runner(["wpctl", "status"], 5.0)
    if rc != 0:
        return [], []
    return parse_wpctl_status(out)


def set_default_audio_device(dev_id: str, runner: CommandRunner = _default_runner) -> bool:
    clean_id = dev_id.strip()
    if not clean_id.isdigit():
        return False
    rc, _, _ = runner(["wpctl", "set-default", clean_id], 4.0)
    return rc == 0


def get_audio_volume(
    target: str = "@DEFAULT_AUDIO_SINK@",
    runner: CommandRunner = _default_runner,
) -> tuple[int, bool]:
    rc, out, _ = runner(["wpctl", "get-volume", target], 4.0)
    if rc != 0:
        return 0, False
    return parse_wpctl_volume(out)


def set_audio_volume(
    pct: int,
    target: str = "@DEFAULT_AUDIO_SINK@",
    runner: CommandRunner = _default_runner,
) -> bool:
    clamped = max(0, min(100, int(pct)))
    rc, _, _ = runner(["wpctl", "set-volume", target, f"{clamped}%"], 4.0)
    return rc == 0


def toggle_audio_mute(
    target: str = "@DEFAULT_AUDIO_SINK@",
    runner: CommandRunner = _default_runner,
) -> bool:
    rc, _, _ = runner(["wpctl", "set-mute", target, "toggle"], 4.0)
    return rc == 0


def get_media_status(runner: CommandRunner = _default_runner) -> MediaStatus:
    fmt = "{{status}}\t{{title}}\t{{artist}}\t{{playerName}}"
    rc, out, _ = runner(["playerctl", "metadata", "--format", fmt], 3.0)
    if rc != 0 or not out.strip():
        return MediaStatus(status="Stopped", title="", artist="", player="")
    parts = out.splitlines()[0].split("\t")
    while len(parts) < 4:
        parts.append("")
    return MediaStatus(
        status=parts[0].strip() or "Stopped",
        title=parts[1].strip(),
        artist=parts[2].strip(),
        player=parts[3].strip(),
    )


def media_control(action: str, runner: CommandRunner = _default_runner) -> bool:
    if action not in ("play-pause", "next", "previous", "play", "pause", "stop"):
        return False
    rc, _, _ = runner(["playerctl", action], 3.0)
    return rc == 0
