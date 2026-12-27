#!/usr/bin/env python3
"""hpOS Dock v2.0 — Vibrant macOS squircle pill dock with running indicators & focus-or-launch."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.config import load_config
from hpos_common.hyprland import HyprlandClient

# (label, icon_key, exec_cmd, class_pattern, focus_if_running)
PRIMARY_ITEMS: list[tuple[str, str, str, str, bool]] = [
    ("Finder", "finder", "/usr/bin/thunar", "thunar", True),
    ("Aplicaciones", "launchpad", "/usr/local/bin/hpos-launchpad", "org.hpos.launchpad", True),
    ("Firefox", "firefox", "/usr/bin/firefox", "firefox", True),
    ("Terminal", "terminal", "/usr/bin/foot", "foot", False),
    ("Monitor", "monitor", "/usr/local/bin/hpos-monitor", "org.hpos.monitor", True),
    ("Ajustes", "settings", "/usr/local/bin/hpos-settings", "org.hpos.settings", True),
]

UTILITY_ITEMS: list[tuple[str, str, str, str, bool]] = [
    ("Spotlight", "spotlight", "/usr/local/bin/hpos-spotlight --toggle", "", False),
    ("Instalar", "installer", "/usr/local/bin/hpos-installer", "org.hpos.installer", True),
    ("Guía", "welcome", "/usr/local/bin/hpos-welcome", "org.hpos.welcome", True),
]

PINNED_ITEMS = PRIMARY_ITEMS + UTILITY_ITEMS


def match_running_classes(clients: list[dict[str, Any]], class_patterns: list[str]) -> set[str]:
    """Return the subset of class_patterns matching at least one running Hyprland client."""
    normalized_clients = [
        str(c.get("class") or c.get("initialClass") or "").lower()
        for c in clients
        if isinstance(c, dict)
    ]
    running: set[str] = set()
    for pat in class_patterns:
        p = pat.strip().lower()
        if not p:
            continue
        if any(p in cls for cls in normalized_clients):
            running.add(pat)
    return running


def _find_window_address(clients: list[dict[str, Any]], class_pattern: str) -> str | None:
    p = class_pattern.strip().lower()
    if not p:
        return None
    for c in clients:
        if not isinstance(c, dict):
            continue
        cls = str(c.get("class") or c.get("initialClass") or "").lower()
        addr = c.get("address")
        if p in cls and addr:
            return str(addr)
    return None


def _launch(cmd: str) -> None:
    env = os.environ.copy()
    env.pop("LD_PRELOAD", None)
    subprocess.Popen(
        shlex.split(cmd),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=env,
    )


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk
    from ui.hpos_ui import load_app_icon, setup_hpos_theme

    try:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LayerShell
        has_layer_shell = True
    except (ValueError, ImportError):
        has_layer_shell = False

    cfg = load_config()
    dock_cfg = cfg.get("dock", {})
    icon_size = max(28, min(48, int(dock_cfg.get("icon_size", 38))))
    show_labels = bool(dock_cfg.get("show_labels", False))
    hypr = HyprlandClient()

    app = Gtk.Application(application_id="org.hpos.Dock")

    def on_activate(gtk_app: Gtk.Application) -> None:
        setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="hpOS Dock")
        win.set_decorated(False)
        win.set_resizable(False)
        win.add_css_class("hpos-dock-window")

        if has_layer_shell:
            try:
                LayerShell.init_for_window(win)
                LayerShell.set_layer(win, LayerShell.Layer.TOP)
                LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, True)
                LayerShell.set_margin(win, LayerShell.Edge.BOTTOM, 6)
                LayerShell.auto_exclusive_zone_enable(win)
                LayerShell.set_namespace(win, "hpos-dock")
            except Exception:
                pass

        pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        pill.add_css_class("hpos-dock-pill")

        dot_widgets: dict[str, Gtk.Box] = {}
        class_patterns = [pat for _, _, _, pat, _ in PINNED_ITEMS if pat]

        def on_item_clicked(_b: Gtk.Button, cmd: str, pat: str, focus_existing: bool) -> None:
            if focus_existing and pat and hypr.available:
                addr = _find_window_address(hypr.get_clients(), pat)
                if addr:
                    hypr.send(f"dispatch focuswindow address:{addr}")
                    return
            _launch(cmd)

        def add_items(items: list[tuple[str, str, str, str, bool]]) -> None:
            for label, icon_key, cmd, class_pat, focus_existing in items:
                btn = Gtk.Button()
                btn.set_tooltip_text(label)
                btn.add_css_class("hpos-dock-item")

                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                inner.set_halign(Gtk.Align.CENTER)
                img = load_app_icon(icon_key, size=icon_size)
                inner.append(img)
                if show_labels:
                    cap = Gtk.Label(label=label)
                    cap.add_css_class("hpos-dock-label")
                    inner.append(cap)
                dot = Gtk.Box()
                dot.set_halign(Gtk.Align.CENTER)
                dot.add_css_class("hpos-dock-dot")
                if class_pat:
                    dot_widgets[class_pat] = dot
                inner.append(dot)
                btn.set_child(inner)
                btn.connect("clicked", on_item_clicked, cmd, class_pat, focus_existing)
                pill.append(btn)

        add_items(PRIMARY_ITEMS)
        sep = Gtk.Box()
        sep.add_css_class("hpos-dock-sep")
        pill.append(sep)
        add_items(UTILITY_ITEMS)

        def refresh_dots() -> bool:
            if not hypr.available:
                return True
            running = match_running_classes(hypr.get_clients(), class_patterns)
            for pat, dot in dot_widgets.items():
                dot.add_css_class("hpos-dock-dot-active") if pat in running else dot.remove_css_class("hpos-dock-dot-active")
            return True

        refresh_dots()
        GLib.timeout_add_seconds(2, refresh_dots)

        win.set_child(pill)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
