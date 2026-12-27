#!/usr/bin/env python3
"""hpOS Top-Left System Menu v2.0 — macOS Apple-menu equivalent popover."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

MENU_ITEMS: list[tuple[str, str] | None] = [
    ("Acerca de esta HP", "/usr/local/bin/hpos-settings --page about"),
    ("Ajustes del Sistema...", "/usr/local/bin/hpos-settings"),
    ("Monitor de Actividad", "/usr/local/bin/hpos-monitor"),
    ("Aplicaciones (Launchpad)", "/usr/local/bin/hpos-launchpad"),
    ("App Nap y Optimizador", "/usr/local/bin/hpos-settings --page appnap"),
    None,
    ("Instalar hpOS en disco...", "/usr/local/bin/hpos-installer"),
    ("Guía y Atajos de hpOS", "/usr/local/bin/hpos-welcome"),
    None,
    ("Suspender (Safe Sleep)", "systemctl suspend-then-hibernate"),
    ("Bloquear pantalla", "/usr/bin/hyprlock"),
    ("Reiniciar", "systemctl reboot"),
    ("Apagar", "systemctl poweroff"),
]


def _run(cmd: str) -> None:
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
    from ui.hpos_ui import claim_popover, release_popover

    if not claim_popover("menu"):
        return 0
    try:
        return _run_menu()
    finally:
        release_popover("menu")


def _run_menu() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk
    from ui.hpos_ui import attach_popover_autoclose, setup_hpos_theme

    try:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LayerShell
        has_layer_shell = True
    except (ValueError, ImportError):
        has_layer_shell = False

    app = Gtk.Application(application_id="org.hpos.Menu")

    def on_activate(gtk_app: Gtk.Application) -> None:
        setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="hpOS Menu")
        win.set_default_size(245, 220)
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
            btn = Gtk.Button()
            btn.add_css_class("hpos-menu-item")
            lbl = Gtk.Label(label=label, xalign=0)
            btn.set_child(lbl)
            btn.set_halign(Gtk.Align.FILL)
            btn.connect("clicked", lambda _b, c=cmd: (_run(c), gtk_app.quit()))
            box.append(btn)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect(
            "key-pressed",
            lambda _c, kv, _code, _s: (gtk_app.quit(), True)[1] if kv == Gdk.KEY_Escape else False,
        )
        win.add_controller(key_ctrl)
        attach_popover_autoclose(win, gtk_app)
        win.set_child(box)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
