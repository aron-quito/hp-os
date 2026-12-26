#!/usr/bin/env python3
"""hpOS Control Center — macOS-style top-right popover (GTK4 Layer Shell)."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import get_runtime_dir, load_config
from hpos_common.connectivity import (
    get_active_wifi_ssid,
    get_bluetooth_enabled,
    get_wifi_enabled,
    is_dnd_enabled,
    is_night_shift_enabled,
    set_bluetooth_enabled,
    set_dnd,
    set_night_shift,
    set_wifi_enabled,
)
from hpos_common.theme import apply_theme
from tools.hpos_osd import compute_brightness_pct, parse_wpctl_volume


def _read_appnap_counts() -> dict[str, int]:
    p = get_runtime_dir() / "hpos-appnap-status.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data.get("counts", {})
    except (OSError, json.JSONDecodeError):
        return {}


def _read_brightness_pct() -> int:
    try:
        cur = int(subprocess.check_output(["brightnessctl", "get"], text=True, stderr=subprocess.DEVNULL).strip())
        mx = int(subprocess.check_output(["brightnessctl", "max"], text=True, stderr=subprocess.DEVNULL).strip())
        pct = compute_brightness_pct(cur, mx)
        if mx > 0:
            return max(5, min(100, pct))
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return 50


def _read_volume_pct() -> int:
    try:
        out = subprocess.check_output(
            ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], text=True, stderr=subprocess.DEVNULL
        ).strip()
        pct, _ = parse_wpctl_volume(out)
        return pct
    except (OSError, subprocess.SubprocessError):
        return 50


def _format_bat_header(bat: dict[str, Any]) -> str:
    pct = f"{bat['capacity_pct']}%" if bat.get("capacity_pct") is not None else "--%"
    watts = bat.get("power_watts")
    if watts is not None and watts > 0:
        return f"Centro de Control  •  {pct} ({watts:.1f} W)"
    if bat.get("on_ac") and str(bat.get("status", "")).lower() == "full":
        return f"Centro de Control  •  {pct} (AC)"
    return f"Centro de Control  •  {pct}"


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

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

    state: dict[str, Any] = {
        "wifi_on": get_wifi_enabled(),
        "wifi_ssid": get_active_wifi_ssid(),
        "bt_on": get_bluetooth_enabled(),
        "dnd_on": is_dnd_enabled(),
        "night_on": is_night_shift_enabled() or bool(cfg.get("display", {}).get("night_shift", False)),
        "active_mode": status["active_mode"],
    }

    app = Gtk.Application(application_id="org.hpos.ControlCenter")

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

        win = Gtk.ApplicationWindow(application=gtk_app, title="hpOS Control Center")
        win.set_default_size(330, 410)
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
        col.set_margin_top(12)
        col.set_margin_bottom(12)
        col.set_margin_start(12)
        col.set_margin_end(12)

        bat = status["battery"]
        hdr = Gtk.Label(label=_format_bat_header(bat), xalign=0)
        hdr.set_margin_bottom(2)
        col.append(hdr)

        # 2x2 Quick Toggle Grid
        def make_tile(title: str, subtitle: str) -> tuple[Gtk.Button, Gtk.Label]:
            btn = Gtk.Button()
            btn.add_css_class("hpos-tile")
            btn.set_hexpand(True)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            lbl_t = Gtk.Label(label=title, xalign=0)
            lbl_s = Gtk.Label(label=subtitle, xalign=0)
            lbl_s.add_css_class("hpos-subtitle")
            lbl_s.set_ellipsize(3)  # Pango.EllipsizeMode.END
            box.append(lbl_t)
            box.append(lbl_s)
            btn.set_child(box)
            return btn, lbl_s

        def set_tile_active(btn: Gtk.Button, active: bool) -> None:
            if active:
                btn.add_css_class("hpos-tile-active")
            else:
                btn.remove_css_class("hpos-tile-active")

        grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)

        wifi_sub_text = (state["wifi_ssid"] or "Activado") if state["wifi_on"] else "Desactivado"
        b_wifi, lbl_wifi_sub = make_tile("Wi-Fi", wifi_sub_text)
        set_tile_active(b_wifi, state["wifi_on"])

        b_bt, lbl_bt_sub = make_tile("Bluetooth", "Activo" if state["bt_on"] else "Apagado")
        set_tile_active(b_bt, state["bt_on"])

        b_dnd, lbl_dnd_sub = make_tile("No Molestar", "Activo" if state["dnd_on"] else "Desactivado")
        set_tile_active(b_dnd, state["dnd_on"])

        b_night, lbl_night_sub = make_tile("Night Shift", "4000K" if state["night_on"] else "Desactivado")
        set_tile_active(b_night, state["night_on"])

        def on_wifi_click(_b: Gtk.Button) -> None:
            target = not state["wifi_on"]
            state["wifi_on"] = target
            set_tile_active(b_wifi, target)
            lbl_wifi_sub.set_text("Conectando..." if target else "Desactivado")

            def _worker() -> None:
                set_wifi_enabled(target)
                ssid = get_active_wifi_ssid() if target else None
                state["wifi_ssid"] = ssid
                GLib.idle_add(lambda: (lbl_wifi_sub.set_text((ssid or "Activado") if target else "Desactivado"), False)[1])

            threading.Thread(target=_worker, daemon=True).start()

        def on_bt_click(_b: Gtk.Button) -> None:
            target = not state["bt_on"]
            state["bt_on"] = target
            set_tile_active(b_bt, target)
            lbl_bt_sub.set_text("Activo" if target else "Apagado")
            threading.Thread(target=lambda: set_bluetooth_enabled(target), daemon=True).start()

        def on_dnd_click(_b: Gtk.Button) -> None:
            target = not state["dnd_on"]
            state["dnd_on"] = target
            set_tile_active(b_dnd, target)
            lbl_dnd_sub.set_text("Activo" if target else "Desactivado")
            threading.Thread(target=lambda: set_dnd(target), daemon=True).start()

        def on_night_click(_b: Gtk.Button) -> None:
            target = not state["night_on"]
            state["night_on"] = target
            set_tile_active(b_night, target)
            lbl_night_sub.set_text("4000K" if target else "Desactivado")
            threading.Thread(target=lambda: set_night_shift(target), daemon=True).start()

        b_wifi.connect("clicked", on_wifi_click)
        b_bt.connect("clicked", on_bt_click)
        b_dnd.connect("clicked", on_dnd_click)
        b_night.connect("clicked", on_night_click)

        grid.attach(b_wifi, 0, 0, 1, 1)
        grid.attach(b_bt, 1, 0, 1, 1)
        grid.attach(b_dnd, 0, 1, 1, 1)
        grid.attach(b_night, 1, 1, 1, 1)
        col.append(grid)

        # Quick power mode switcher
        p_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        p_card.add_css_class("hpos-card")
        p_card.append(Gtk.Label(label="Perfil de energía", xalign=0))
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mode_buttons: dict[str, Gtk.Button] = {}

        def on_mode_click(_b: Gtk.Button, mk: str) -> None:
            state["active_mode"] = mk
            for key, btn in mode_buttons.items():
                if key == mk:
                    btn.add_css_class("suggested-action")
                else:
                    btn.remove_css_class("suggested-action")
            subprocess.Popen(["hpos-power", "--mode", mk], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        for m_key, m_lbl in [("eco", "Eco"), ("balanced", "Bal"), ("performance", "Perf")]:
            b = Gtk.Button(label=m_lbl)
            b.add_css_class("hpos-pill")
            b.set_hexpand(True)
            if state["active_mode"] == m_key:
                b.add_css_class("suggested-action")
            b.connect("clicked", on_mode_click, m_key)
            mode_buttons[m_key] = b
            p_row.append(b)
        p_card.append(p_row)
        col.append(p_card)

        # Brightness & Volume sliders with live % readout
        sl_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sl_card.add_css_class("hpos-card")

        init_bright = _read_brightness_pct()
        br_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        br_title = Gtk.Label(label="Brillo", xalign=0)
        br_title.set_hexpand(True)
        br_val = Gtk.Label(label=f"{init_bright}%")
        br_val.add_css_class("hpos-subtitle")
        br_hdr.append(br_title)
        br_hdr.append(br_val)
        sl_card.append(br_hdr)
        bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 5)
        bright.set_value(init_bright)

        def on_bright(s: Gtk.Scale) -> None:
            v = int(s.get_value())
            br_val.set_text(f"{v}%")
            subprocess.Popen(["brightnessctl", "set", f"{v}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        bright.connect("value-changed", on_bright)
        sl_card.append(bright)

        init_vol = _read_volume_pct()
        vl_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vl_title = Gtk.Label(label="Volumen", xalign=0)
        vl_title.set_hexpand(True)
        vl_val = Gtk.Label(label=f"{init_vol}%")
        vl_val.add_css_class("hpos-subtitle")
        vl_hdr.append(vl_title)
        vl_hdr.append(vl_val)
        sl_card.append(vl_hdr)
        vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        vol.set_value(init_vol)

        def on_vol(s: Gtk.Scale) -> None:
            v = int(s.get_value())
            vl_val.set_text(f"{v}%")
            subprocess.Popen(
                ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{v}%"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        vol.connect("value-changed", on_vol)
        sl_card.append(vol)
        col.append(sl_card)

        # App Nap summary + live theme toggle + Settings link
        nap_lbl = Gtk.Label(
            label=f"App Nap: {nap.get('NAPPING', 0)} en siesta, {nap.get('FROZEN', 0)} congeladas",
            xalign=0,
        )
        nap_lbl.add_css_class("hpos-subtitle")
        col.append(nap_lbl)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        next_theme = "light" if theme == "dark" else "dark"
        theme_label = "Modo Claro" if theme == "dark" else "Modo Oscuro"
        b_theme = Gtk.Button(label=theme_label)
        b_theme.add_css_class("hpos-pill")
        b_theme.connect("clicked", lambda _b: (apply_theme(next_theme), gtk_app.quit()))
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
