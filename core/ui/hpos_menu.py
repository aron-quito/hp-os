#!/usr/bin/env python3
"""hpOS Top-Left System Menu — macOS Apple-menu equivalent popover."""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.config import load_config

MENU_ITEMS: list[tuple[str, str] | None] = [
    ("Acerca de esta HP", "/usr/local/bin/hpos-settings --page about"),
    ("Ajustes del Sistema...", "/usr/local/bin/hpos-settings"),
    ("App Nap y Optimizador", "/usr/local/bin/hpos-settings --page appnap"),
    ("Instalar hpOS en disco...", "/usr/local/bin/hpos-installer"),
    ("Guía y Atajos de hpOS", "/usr/local/bin/hpos-welcome"),
    None,
    ("Suspender (Safe Sleep)", "systemctl suspend-then-hibernate"),
    ("Bloquear pantalla", "/usr/bin/hyprlock"),
    ("Reiniciar", "systemctl reboot"),
    ("Apagar", "systemctl poweroff"),
]


def _run(cmd: str) -> None:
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

    app = Gtk.Application(application_id="org.hpos.Menu")

    def on_activate(gtk_app: Gtk.Application) -> None:
        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None:
            gtk_settings.set_property("gtk-application-prefer-dark-theme", theme == "dark")

        if css_file.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_file))
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
            )

        win = Gtk.ApplicationWindow(application=gtk_app, title="hpOS Menu")
        win.set_default_size(240, 200)
        win.set_decorated(False)
        win.add_css_class("hpos-surface")

        if has_layer_shell:
            try:
                LayerShell.init_for_window(win)
                LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
                LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
                LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
                LayerShell.set_margin(win, LayerShell.Edge.TOP, 34)
                LayerShell.set_margin(win, LayerShell.Edge.LEFT, 8)
                LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.ON_DEMAND)
                LayerShell.set_namespace(win, "hpos-menu")
            except Exception:
                pass

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)

        for entry in MENU_ITEMS:
            if entry is None:
                box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
                continue
            label, cmd = entry
            btn = Gtk.Button(label=label)
            btn.add_css_class("hpos-menu-item")
            btn.set_halign(Gtk.Align.FILL)
            btn.connect("clicked", lambda _b, c=cmd: (_run(c), gtk_app.quit()))
            box.append(btn)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect(
            "key-pressed",
            lambda _c, kv, _code, _s: (gtk_app.quit(), True)[1] if kv == Gdk.KEY_Escape else False,
        )
        win.add_controller(key_ctrl)
        win.set_child(box)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
