"""Configuration and state persistence for hpOS."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

DEFAULT_SYSTEM_CONFIG_PATH = Path("/etc/hpos/config.json")


def get_user_config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "hpos"


def get_user_state_path() -> Path:
    return get_user_config_dir() / "state.json"


def get_runtime_dir() -> Path:
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg:
        return Path(xdg)
    return Path(f"/tmp/hpos-{os.getuid() if hasattr(os, 'getuid') else 'user'}")


DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "power": {
        "mode": "auto",  # auto | eco | balanced | performance
        "low_battery_threshold": 20,
        "auto_eco_on_low_battery": True,
        "hibernate_delay": "2h",
    },
    "appnap": {
        "enabled": True,
        "exempt_classes": [
            "foot",
            "kitty",
            "alacritty",
            "waybar",
            "nwg-dock-hyprland",
            "hpos-spotlight",
            "hpos-settings",
            "hpos-control-center",
            "hpos-quicklook",
        ],
        "notify_unoptimized": True,
    },
    "display": {
        "animation_preset": "fluid",  # fluid | snappy | battery
        "theme": "dark",  # dark | light
        "accent": "blue",  # blue | purple | pink | orange | green | graphite
        "wallpaper": "sequoia",  # sequoia | sonoma | ventura | monterey | graphite | dawn
        "night_shift": False,
        "night_shift_temp": 4000,
        "psr_enabled": True,
    },
    "dock": {
        "icon_size": 38,
        "show_labels": False,
    },
    "keyboard": {
        "layout": "es,us",
    },
    "network": {
        "wifi_power_mode": "efficiency",  # efficiency | stability
    },
    "trackpad": {
        "natural_scroll": True,
        "tap_to_click": True,
        "sensitivity": 0.15,
        "scroll_factor": 0.6,
        "disable_while_typing": True,
    },
    "notified_apps": [],
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def load_config(
    system_path: Path | None = None,
    user_path: Path | None = None,
) -> dict[str, Any]:
    """Load merged config (defaults <- /etc/hpos/config.json <- user state.json)."""
    sys_cfg = _read_json(system_path or DEFAULT_SYSTEM_CONFIG_PATH)
    usr_cfg = _read_json(user_path or get_user_state_path())
    return _deep_merge(_deep_merge(DEFAULT_CONFIG, sys_cfg), usr_cfg)


def save_user_state(data: dict[str, Any], user_path: Path | None = None) -> Path:
    """Atomically write user state JSON with LF line endings."""
    target = user_path or get_user_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    payload = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=False) + "\n"
    tmp.write_text(payload, encoding="utf-8", newline="\n")
    tmp.replace(target)
    return target


def update_user_state(
    section: str,
    updates: dict[str, Any],
    user_path: Path | None = None,
) -> dict[str, Any]:
    """Update a single nested section in user state and persist it."""
    path = user_path or get_user_state_path()
    current = _read_json(path)
    merged = _deep_merge(current, {section: updates})
    save_user_state(merged, user_path=path)
    return load_config(user_path=path)


def mark_app_notified(app_id: str, user_path: Path | None = None) -> bool:
    """Record that an app triggered an unoptimized notification. Returns True if newly added."""
    path = user_path or get_user_state_path()
    current = _read_json(path)
    seen = list(current.get("notified_apps", []))
    norm = app_id.strip().lower()
    if not norm or norm in seen:
        return False
    seen.append(norm)
    current["notified_apps"] = sorted(set(seen))
    save_user_state(current, user_path=path)
    return True
