#!/usr/bin/env python3
"""hpOS Control Center v2.0 — macOS-style top-right popover (solid opaque, media, toggles, sliders)."""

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
from hpos_common.audio import get_media_status, media_control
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
from ui.hpos_ui import attach_popover_autoclose, claim_popover, release_popover, setup_hpos_theme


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
        if mx > 0:
            return max(5, min(100, compute_brightness_pct(cur, mx)))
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
    if not claim_popover("control-center"):
        return 0
    try:
        return _run_control_center()
    finally:
        release_popover("control-center")


def _run_control_center() -> int:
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
    status = PowerGovernor().get_status(cfg)
    nap = _read_appnap_counts()
    media = get_media_status()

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
        theme, _accent = setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="hpOS Control Center")
        win.set_default_size(340, 490)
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

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        col.set_margin_top(12)
        col.set_margin_bottom(12)
        col.set_margin_start(12)
        col.set_margin_end(12)

        hdr = Gtk.Label(label=_format_bat_header(status["battery"]), xalign=0)
        col.append(hdr)

        def make_tile(title: str, subtitle: str) -> tuple[Gtk.Button, Gtk.Label]:
            btn = Gtk.Button()
            btn.add_css_class("hpos-tile")
            btn.set_hexpand(True)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            lbl_t = Gtk.Label(label=title, xalign=0)
            lbl_s = Gtk.Label(label=subtitle, xalign=0)
            lbl_s.add_css_class("hpos-subtitle")
            lbl_s.set_ellipsize(3)
            box.append(lbl_t)
            box.append(lbl_s)
            btn.set_child(box)
            return btn, lbl_s

        def set_tile_active(btn: Gtk.Button, active: bool) -> None:
            btn.add_css_class("hpos-tile-active") if active else btn.remove_css_class("hpos-tile-active")

        # macOS 2-column top layout
        top_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_grid.set_homogeneous(True)

        # Left column: Wi-Fi, Bluetooth, Night Shift stacked inside a card
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        wifi_sub = (state["wifi_ssid"] or "Activado") if state["wifi_on"] else "Desactivado"
        b_wifi, lbl_wifi_sub = make_tile("Wi-Fi", wifi_sub)
        set_tile_active(b_wifi, state["wifi_on"])

        b_bt, lbl_bt_sub = make_tile("Bluetooth", "Activo" if state["bt_on"] else "Apagado")
        set_tile_active(b_bt, state["bt_on"])

        b_night, lbl_night_sub = make_tile("Night Shift", "4000K" if state["night_on"] else "Apagado")
        set_tile_active(b_night, state["night_on"])

        left_col.append(b_wifi)
        left_col.append(b_bt)
        left_col.append(b_night)

        # Right column: DND + Screenshot + Lock
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b_dnd, lbl_dnd_sub = make_tile("No Molestar", "Activo" if state["dnd_on"] else "Apagado")
        b_dnd.set_vexpand(True)
        set_tile_active(b_dnd, state["dnd_on"])

        quick_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        quick_row.set_homogeneous(True)
        b_shot = Gtk.Button(label="Captura")
        b_shot.add_css_class("hpos-tile")
        b_shot.set_tooltip_text("Captura de selección (Super+Shift+4)")
        b_shot.connect(
            "clicked",
            lambda _b: (
                subprocess.Popen(
                    ["sh", "-c", 'sleep 0.25 && grim -g "$(slurp)" - | wl-copy && notify-send -a hpOS "Selección copiada"'],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                ),
                gtk_app.quit(),
            ),
        )
        b_lock = Gtk.Button(label="Bloquear")
        b_lock.add_css_class("hpos-tile")
        b_lock.set_tooltip_text("Bloquear pantalla (Super+L)")
        b_lock.connect(
            "clicked",
            lambda _b: (
                subprocess.Popen(["/usr/bin/hyprlock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True),
                gtk_app.quit(),
            ),
        )
        quick_row.append(b_shot)
        quick_row.append(b_lock)

        right_col.append(b_dnd)
        right_col.append(quick_row)

        top_grid.append(left_col)
        top_grid.append(right_col)
        col.append(top_grid)

        def on_wifi(_b: Any) -> None:
            target = not state["wifi_on"]
            state["wifi_on"] = target
            set_tile_active(b_wifi, target)
            lbl_wifi_sub.set_text("Conectando..." if target else "Desactivado")
            def _w() -> None:
                set_wifi_enabled(target)
                ssid = get_active_wifi_ssid() if target else None
                state["wifi_ssid"] = ssid
                GLib.idle_add(lambda: (lbl_wifi_sub.set_text((ssid or "Activado") if target else "Desactivado"), False)[1])
            threading.Thread(target=_w, daemon=True).start()

        def on_bt(_b: Any) -> None:
            target = not state["bt_on"]
            state["bt_on"] = target
            set_tile_active(b_bt, target)
            lbl_bt_sub.set_text("Activo" if target else "Apagado")
            threading.Thread(target=lambda: set_bluetooth_enabled(target), daemon=True).start()

        def on_dnd(_b: Any) -> None:
            target = not state["dnd_on"]
            state["dnd_on"] = target
            set_tile_active(b_dnd, target)
            lbl_dnd_sub.set_text("Activo" if target else "Apagado")
            threading.Thread(target=lambda: set_dnd(target), daemon=True).start()

        def on_night(_b: Any) -> None:
            target = not state["night_on"]
            state["night_on"] = target
            set_tile_active(b_night, target)
            lbl_night_sub.set_text("4000K" if target else "Apagado")
            temp_k = int(cfg.get("display", {}).get("night_shift_temp", 4000))
            threading.Thread(target=lambda: set_night_shift(target, temp_k=temp_k), daemon=True).start()

        b_wifi.connect("clicked", on_wifi)
        b_bt.connect("clicked", on_bt)
        b_dnd.connect("clicked", on_dnd)
        b_night.connect("clicked", on_night)

        # Media Player Card (MPRIS via playerctl)
        m_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        m_card.add_css_class("hpos-card")
        m_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        m_info.set_hexpand(True)
        lbl_m_title = Gtk.Label(label=media.title or "Sin reproducción", xalign=0)
        lbl_m_title.set_ellipsize(3)
        lbl_m_artist = Gtk.Label(label=media.artist or (media.player or "Multimedia"), xalign=0)
        lbl_m_artist.add_css_class("hpos-subtitle")
        lbl_m_artist.set_ellipsize(3)
        m_info.append(lbl_m_title)
        m_info.append(lbl_m_artist)
        m_card.append(m_info)

        def refresh_media_later() -> None:
            def _w() -> None:
                m = get_media_status()
                GLib.idle_add(lambda: (lbl_m_title.set_text(m.title or "Sin reproducción"), lbl_m_artist.set_text(m.artist or (m.player or "Multimedia")), False)[2])
            threading.Thread(target=_w, daemon=True).start()

        for act, glyph in (("previous", "⏮"), ("play-pause", "⏯"), ("next", "⏭")):
            mb = Gtk.Button(label=glyph)
            mb.add_css_class("hpos-pill")
            mb.connect("clicked", lambda _b, a=act: (media_control(a), refresh_media_later()))
            m_card.append(mb)
        col.append(m_card)

        # Brightness & Volume sliders
        sl_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sl_card.add_css_class("hpos-card")

        init_bright = _read_brightness_pct()
        br_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        br_t = Gtk.Label(label="Pantalla", xalign=0)
        br_t.set_hexpand(True)
        br_v = Gtk.Label(label=f"{init_bright}%")
        br_v.add_css_class("hpos-subtitle")
        br_hdr.append(br_t)
        br_hdr.append(br_v)
        sl_card.append(br_hdr)
        bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 5)
        bright.set_value(init_bright)
        bright.connect("value-changed", lambda s: (br_v.set_text(f"{int(s.get_value())}%"), subprocess.Popen(["brightnessctl", "set", f"{int(s.get_value())}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        sl_card.append(bright)

        init_vol = _read_volume_pct()
        vl_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vl_t = Gtk.Label(label="Sonido", xalign=0)
        vl_t.set_hexpand(True)
        vl_v = Gtk.Label(label=f"{init_vol}%")
        vl_v.add_css_class("hpos-subtitle")
        vl_hdr.append(vl_t)
        vl_hdr.append(vl_v)
        sl_card.append(vl_hdr)
        vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        vol.set_value(init_vol)
        vol.connect("value-changed", lambda s: (vl_v.set_text(f"{int(s.get_value())}%"), subprocess.Popen(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{int(s.get_value())}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        sl_card.append(vol)
        col.append(sl_card)

        # Power profile switcher
        p_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        p_card.add_css_class("hpos-card")
        p_card.append(Gtk.Label(label="Perfil de energía", xalign=0))
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mode_buttons: dict[str, Gtk.Button] = {}

        def on_mode(_b: Any, mk: str) -> None:
            state["active_mode"] = mk
            for k, btn in mode_buttons.items():
                btn.add_css_class("suggested-action") if k == mk else btn.remove_css_class("suggested-action")
            subprocess.Popen(["hpos-power", "--mode", mk], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        for mk, ml in (("eco", "Eco"), ("balanced", "Bal"), ("performance", "Perf")):
            b = Gtk.Button(label=ml)
            b.add_css_class("hpos-pill")
            b.set_hexpand(True)
            if state["active_mode"] == mk:
                b.add_css_class("suggested-action")
            b.connect("clicked", on_mode, mk)
            mode_buttons[mk] = b
            p_row.append(b)
        p_card.append(p_row)
        col.append(p_card)

        nap_lbl = Gtk.Label(
            label=f"App Nap: {nap.get('NAPPING', 0)} en siesta, {nap.get('FROZEN', 0)} congeladas",
            xalign=0,
        )
        nap_lbl.add_css_class("hpos-subtitle")
        col.append(nap_lbl)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        next_theme = "light" if theme == "dark" else "dark"
        b_theme = Gtk.Button(label="Claro" if theme == "dark" else "Oscuro")
        b_theme.add_css_class("hpos-pill")
        b_theme.connect("clicked", lambda _b: (apply_theme(next_theme), gtk_app.quit()))
        b_mon = Gtk.Button(label="Monitor")
        b_mon.add_css_class("hpos-pill")
        b_mon.connect("clicked", lambda _b: (subprocess.Popen(["/usr/local/bin/hpos-monitor"], start_new_session=True), gtk_app.quit()))
        b_set = Gtk.Button(label="Ajustes...")
        b_set.add_css_class("hpos-pill")
        b_set.set_hexpand(True)
        b_set.connect("clicked", lambda _b: (subprocess.Popen(["/usr/local/bin/hpos-settings"], start_new_session=True), gtk_app.quit()))
        foot.append(b_theme)
        foot.append(b_mon)
        foot.append(b_set)
        col.append(foot)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", lambda _c, kv, _code, _s: (gtk_app.quit(), True)[1] if kv == Gdk.KEY_Escape else False)
        win.add_controller(key_ctrl)
        attach_popover_autoclose(win, gtk_app)
        win.set_child(col)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
