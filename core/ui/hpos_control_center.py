#!/usr/bin/env python3
"""hpOS Control Center — compact macOS-style top-right popover (GTK4 Layer Shell)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import get_runtime_dir, load_config, update_user_state


def _read_appnap_counts() -> dict[str, int]:
    p = get_runtime_dir() / "hpos-appnap-status.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data.get("counts", {})
    except (OSError, json.JSONDecodeError):
        return {}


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
    status = PowerGovernor().get_status(cfg)
    nap = _read_appnap_counts()

    app = Gtk.Application(application_id="org.hpos.ControlCenter")

    def on_activate(gtk_app: Gtk.Application) -> None:
        if css_file.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_file))
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        win = Gtk.ApplicationWindow(application=gtk_app, title="hpOS Control Center")
        win.set_default_size(310, 290)
        win.set_decorated(False)
        win.add_css_class("hpos-surface")

        if has_layer_shell:
            try:
                LayerShell.init_for_window(win)
                LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
                LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
                LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, True)
                LayerShell.set_margin(win, LayerShell.Edge.TOP, 34)
                LayerShell.set_margin(win, LayerShell.Edge.RIGHT, 10)
                LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.ON_DEMAND)
                LayerShell.set_namespace(win, "hpos-control-center")
            except Exception:
                pass

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        col.set_margin_top(10); col.set_margin_bottom(10)
        col.set_margin_start(10); col.set_margin_end(10)

        bat = status["battery"]
        hdr = Gtk.Label(label=f"Centro de Control  •  {bat['capacity_pct']}% ({bat['power_watts']} W)", xalign=0)
        col.append(hdr)

        # Quick power mode switcher
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for m_key, m_lbl in [("eco", "Eco"), ("balanced", "Bal"), ("performance", "Perf")]:
            b = Gtk.Button(label=m_lbl)
            b.add_css_class("hpos-pill")
            b.set_hexpand(True)
            if status["active_mode"] == m_key:
                b.add_css_class("suggested-action")
            b.connect("clicked", lambda _b, mk=m_key: subprocess.Popen(["hpos-power", "--mode", mk]))
            p_row.append(b)
        col.append(p_row)

        # Brightness slider
        col.append(Gtk.Label(label="Brillo de pantalla", xalign=0))
        bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 5)
        bright.set_value(50)
        bright.connect("value-changed", lambda s: subprocess.Popen(["brightnessctl", "set", f"{int(s.get_value())}%"]))
        col.append(bright)

        # Volume slider
        col.append(Gtk.Label(label="Volumen", xalign=0))
        vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        vol.set_value(60)
        vol.connect("value-changed", lambda s: subprocess.Popen(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{int(s.get_value())}%"]))
        col.append(vol)

        # App Nap summary + theme + Settings link
        nap_lbl = Gtk.Label(
            label=f"App Nap: {nap.get('NAPPING', 0)} en siesta, {nap.get('FROZEN', 0)} congeladas",
            xalign=0,
        )
        nap_lbl.add_css_class("hpos-subtitle")
        col.append(nap_lbl)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        b_theme = Gtk.Button(label="Tema")
        b_theme.add_css_class("hpos-pill")
        next_theme = "light" if theme == "dark" else "dark"
        b_theme.connect("clicked", lambda _b: (update_user_state("display", {"theme": next_theme}), gtk_app.quit()))
        b_set = Gtk.Button(label="Ajustes...")
        b_set.add_css_class("hpos-pill")
        b_set.set_hexpand(True)
        b_set.connect("clicked", lambda _b: (subprocess.Popen(["hpos-settings"]), gtk_app.quit()))
        foot.append(b_theme)
        foot.append(b_set)
        col.append(foot)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect(
            "key-pressed",
            lambda _c, keyval, _code, _s: (gtk_app.quit(), True)[1] if keyval == Gdk.KEY_Escape else False,
        )
        win.add_controller(key_ctrl)
        win.set_child(col)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
