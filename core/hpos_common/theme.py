"""Live desktop theme & accent engine for hpOS (GTK3/GTK4 settings, state.json, gsettings & shell reload)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable

from hpos_common.config import update_user_state

CommandRunner = Callable[[list[str], float], tuple[int, str, str]]

ACCENT_COLORS: dict[str, str] = {
    "blue": "#0a84ff",
    "purple": "#bf5af2",
    "pink": "#ff375f",
    "orange": "#ff9f0a",
    "green": "#30d158",
    "graphite": "#8e8e93",
}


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


def render_accent_css(accent: str) -> str:
    """Return dynamic CSS overrides for the chosen macOS accent color."""
    hex_color = ACCENT_COLORS.get(accent.strip().lower(), ACCENT_COLORS["blue"])
    return (
        f"button.hpos-pill:checked,\n"
        f"button.hpos-pill.suggested-action,\n"
        f"button.suggested-action,\n"
        f"button.hpos-nav-pill.active,\n"
        f"button.hpos-tile-active,\n"
        f"listbox.hpos-sidebar row:selected,\n"
        f"listbox.hpos-spotlight-list row:selected,\n"
        f"button.hpos-menu-item:hover,\n"
        f"switch:checked {{\n"
        f"  background-color: {hex_color};\n"
        f"  border-color: {hex_color};\n"
        f"}}\n"
        f"scale highlight,\n"
        f"progressbar progress,\n"
        f".hpos-dock-dot-active {{\n"
        f"  background-color: {hex_color};\n"
        f"}}\n"
        f"notebook > header tab:checked {{\n"
        f"  border-bottom-color: {hex_color};\n"
        f"}}\n"
    )


def render_gtk_settings_ini(theme: str) -> str:
    is_dark = theme == "dark"
    gtk_theme = "adw-gtk3-dark" if is_dark else "adw-gtk3"
    icon_theme = "Papirus-Dark" if is_dark else "Papirus-Light"
    prefer_dark = "1" if is_dark else "0"
    return (
        "[Settings]\n"
        f"gtk-theme-name={gtk_theme}\n"
        f"gtk-icon-theme-name={icon_theme}\n"
        "gtk-font-name=Inter 10\n"
        "gtk-cursor-theme-size=22\n"
        f"gtk-application-prefer-dark-theme={prefer_dark}\n"
    )


def apply_theme(
    theme: str,
    accent: str | None = None,
    home: Path | None = None,
    user_state_path: Path | None = None,
    runner: CommandRunner | None = None,
    restart_shell: bool = True,
) -> dict[str, Any]:
    """Persist theme (and optional accent) and apply across GTK3/GTK4, gsettings, and live hpOS surfaces."""
    norm = theme.strip().lower()
    if norm not in ("dark", "light"):
        raise ValueError(f"Unsupported theme: {theme!r} (expected 'dark' or 'light')")

    home_dir = home or Path.home()
    state_target = user_state_path or (home_dir / ".config" / "hpos" / "state.json")
    updates: dict[str, Any] = {"theme": norm}
    if accent is not None:
        acc_norm = accent.strip().lower()
        if acc_norm not in ACCENT_COLORS:
            raise ValueError(f"Unsupported accent: {accent!r}")
        updates["accent"] = acc_norm
    cfg = update_user_state("display", updates, user_path=state_target)

    ini_content = render_gtk_settings_ini(norm)
    written_files: list[str] = []
    for subdir in ("gtk-3.0", "gtk-4.0"):
        target = home_dir / ".config" / subdir / "settings.ini"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(ini_content, encoding="utf-8", newline="\n")
        written_files.append(str(target))

    active_runner = runner or _default_runner
    if restart_shell:
        color_scheme = "prefer-dark" if norm == "dark" else "prefer-light"
        gtk_theme = "adw-gtk3-dark" if norm == "dark" else "adw-gtk3"
        icon_theme = "Papirus-Dark" if norm == "dark" else "Papirus-Light"
        for key, val in (
            ("color-scheme", color_scheme),
            ("gtk-theme", gtk_theme),
            ("icon-theme", icon_theme),
        ):
            active_runner(["gsettings", "set", "org.gnome.desktop.interface", key, val], 3.0)

        if runner is None:
            for proc_pattern, launch_cmd in (
                ("hpos_dock.py", ["/usr/local/bin/hpos-dock"]),
                ("hpos_spotlight.py", ["/usr/local/bin/hpos-spotlight", "--daemon"]),
            ):
                active_runner(["pkill", "-f", proc_pattern], 2.0)
                try:
                    subprocess.Popen(
                        launch_cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                except OSError:
                    pass

    return {
        "theme": norm,
        "accent": updates.get("accent"),
        "written_files": written_files,
        "state_path": str(state_target),
        "config": cfg,
    }
