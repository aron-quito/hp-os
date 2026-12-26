#!/usr/bin/env python3
"""hpOS Dock — Always-visible frosted glass macOS-style pill dock (GTK4 + Layer Shell)."""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.config import load_config

PINNED_ITEMS: list[tuple[str, str, str]] = [
    ("Finder", "system-file-manager", "/usr/bin/thunar"),
    ("Firefox", "firefox", "/usr/bin/firefox"),
    ("Terminal", "utilities-terminal", "/usr/bin/foot"),
    ("Spotlight", "system-search", "/usr/local/bin/hpos-spotlight --toggle"),
    ("Ajustes", "preferences-system", "/usr/local/bin/hpos-settings"),
    ("Instalar", "system-software-install", "/usr/local/bin/hpos-installer"),
    ("Guía", "help-about", "/usr/local/bin/hpos-welcome"),
]


def _launch(cmd: str) -> None:
    subprocess.Popen(
        shlex.split(cmd),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk

    try:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LayerShell
        has_layer_shell = True
    except (ValueError, ImportError):
        has_layer_shell = False

    cfg = load_config()
    theme = cfg.get("display", {}).get("theme", "dark")
    css_file = Path(__file__).resolve().parent / "styles" / f"hpos-{theme}.css"

    app = Gtk.Application(application_id="org.hpos.Dock")

    def on_activate(gtk_app: Gtk.Application) -> None:
        if css_file.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_file))
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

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
                LayerShell.set_namespace(win, "hpos-dock")
            except Exception:
                pass

        pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pill.add_css_class("hpos-dock-pill")

        for label, icon_name, cmd in PINNED_ITEMS:
            btn = Gtk.Button()
            btn.set_tooltip_text(label)
            btn.add_css_class("hpos-dock-item")

            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            inner.set_halign(Gtk.Align.CENTER)
            img = Gtk.Image.new_from_icon_name(icon_name)
            img.set_pixel_size(34)
            cap = Gtk.Label(label=label)
            cap.add_css_class("hpos-dock-label")
            inner.append(img)
            inner.append(cap)
            btn.set_child(inner)
            btn.connect("clicked", lambda _b, c=cmd: _launch(c))
            pill.append(btn)

        win.set_child(pill)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
