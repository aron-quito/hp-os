#!/usr/bin/env python3
"""hpOS System Settings — macOS-inspired minimalist GTK4 control panel (v1.3)."""

from __future__ import annotations

import argparse
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import load_config, update_user_state
from hpos_common.connectivity import (
    BluetoothDevice,
    WifiNetwork,
    connect_bluetooth,
    connect_wifi,
    disconnect_bluetooth,
    disconnect_wifi,
    get_bluetooth_enabled,
    get_wifi_enabled,
    is_night_shift_enabled,
    list_bluetooth_devices,
    scan_wifi_networks,
    set_bluetooth_enabled,
    set_night_shift,
    set_wifi_enabled,
)
from hpos_common.hardware import read_cpu_status, read_zram_status
from hpos_common.hyprland import HyprlandClient
from hpos_common.theme import apply_theme
from optimizer.hpos_opt import export_antigravity_brief, optimize_app, revert_app, scan_apps


def _format_power(watts: float | None, on_ac: bool, status: str) -> str:
    if watts is not None and watts > 0:
        return f"{watts:.1f} W"
    if on_ac and str(status).lower() == "full":
        return "En corriente"
    return "-- W"


def _format_hours(hours: float | None, status: str) -> str:
    if hours is None:
        return "Completa" if str(status).lower() == "full" else "--"
    h = int(hours)
    m = int(round((hours - h) * 60))
    return f"{h}h {m:02d}m"


def render_trackpad_conf(trackpad_cfg: dict[str, Any]) -> str:
    """Generate ~/.config/hypr/hpos_input.lua from trackpad settings (Hyprland 0.57+ Lua)."""
    nat = "true" if trackpad_cfg.get("natural_scroll", True) else "false"
    tap = "true" if trackpad_cfg.get("tap_to_click", True) else "false"
    dwt = "true" if trackpad_cfg.get("disable_while_typing", True) else "false"
    sens = float(trackpad_cfg.get("sensitivity", 0.15))
    scroll = float(trackpad_cfg.get("scroll_factor", 0.6))
    return (
        "-- hpOS v1.3 — ELAN0709 I2C Precision Touchpad & 1:1 Wayland Gestures (Hyprland 0.57+ Lua)\n"
        "hl.config({\n"
        "    input = {\n"
        '        kb_layout    = "es,us",\n'
        "        follow_mouse = 1,\n"
        f"        sensitivity  = {sens:.2f},\n"
        "        touchpad = {\n"
        f"            natural_scroll       = {nat},\n"
        f"            tap_to_click         = {tap},\n"
        "            drag_lock            = false,\n"
        f"            disable_while_typing = {dwt},\n"
        f"            scroll_factor        = {scroll:.2f},\n"
        "        },\n"
        "    },\n"
        "})\n\n"
        'hl.gesture({ fingers = 3, direction = "horizontal", action = "workspace" })\n'
        'hl.gesture({ fingers = 4, direction = "horizontal", action = "workspace" })\n'
    )


def save_trackpad_settings(trackpad_cfg: dict[str, Any], target: Path | None = None) -> Path:
    """Persist trackpad config to state.json and ~/.config/hypr/hpos_input.lua."""
    update_user_state("trackpad", trackpad_cfg)
    conf_path = target or (Path.home() / ".config" / "hypr" / "hpos_input.lua")
    conf_path.parent.mkdir(parents=True, exist_ok=True)
    conf_path.write_text(render_trackpad_conf(trackpad_cfg), encoding="utf-8", newline="\n")
    HyprlandClient().reload()
    return conf_path


def _launch_gtk(initial_page: str = "battery") -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    cfg = load_config()
    theme = cfg.get("display", {}).get("theme", "dark")
    css_file = Path(__file__).resolve().parent / "styles" / f"hpos-{theme}.css"

    app = Gtk.Application(application_id="org.hpos.Settings")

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

        win = Gtk.ApplicationWindow(application=gtk_app, title="Ajustes del Sistema — hpOS")
        win.set_default_size(840, 520)

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        sidebar = Gtk.ListBox()
        sidebar.add_css_class("hpos-sidebar")
        sidebar.set_size_request(210, -1)

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_hexpand(True)
        stack.set_vexpand(True)

        pages = [
            ("battery", "⚡  Batería y Energía"),
            ("appnap", "🌙  App Nap y Optimizador"),
            ("trackpad", "🖱  Trackpad y Gestos"),
            ("display", "🖥  Pantalla y Animaciones"),
            ("network", "📶  Red y Bluetooth"),
            ("about", "💻  Acerca de esta HP"),
        ]

        def wrap_card(title: str, subtitle: str, body: Gtk.Widget) -> Gtk.Box:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.add_css_class("hpos-card")
            t = Gtk.Label(label=title, xalign=0)
            t.add_css_class("hpos-title")
            s = Gtk.Label(label=subtitle, xalign=0)
            s.add_css_class("hpos-subtitle")
            card.append(t)
            card.append(s)
            card.append(body)
            return card

        def make_page_box() -> Gtk.Box:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            box.set_margin_top(16)
            box.set_margin_bottom(16)
            box.set_margin_start(20)
            box.set_margin_end(20)
            return box

        # Panel 1: Battery & Power
        p_bat = make_page_box()
        gov = PowerGovernor()
        st = gov.get_status(cfg)

        def _bat_text(cur_st: dict[str, Any]) -> str:
            bat = cur_st["battery"]
            bat_pct = f"{bat['capacity_pct']}%" if bat["capacity_pct"] is not None else "--%"
            bat_pwr = _format_power(bat["power_watts"], bool(bat.get("on_ac")), str(bat["status"]))
            bat_est = _format_hours(bat["estimated_hours"], str(bat["status"]))
            return f"Carga: {bat_pct}  •  Estado: {bat['status']}  •  Consumo: {bat_pwr}  •  Est.: {bat_est}"

        bat_info = Gtk.Label(label=_bat_text(st), xalign=0)
        mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        mode_buttons: dict[str, Gtk.Button] = {}

        def on_power_mode(_b: Gtk.Button, mk: str) -> None:
            for k, btn in mode_buttons.items():
                if k == mk:
                    btn.add_css_class("suggested-action")
                else:
                    btn.remove_css_class("suggested-action")
            subprocess.Popen(["hpos-power", "--mode", mk], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        for m_key, m_lbl in [
            ("eco", "Ahorro (7W)"),
            ("balanced", "Equilibrado (10W)"),
            ("performance", "Rendimiento (15W)"),
            ("auto", "Auto"),
        ]:
            btn = Gtk.Button(label=m_lbl)
            btn.add_css_class("hpos-pill")
            if st["configured_mode"] == m_key:
                btn.add_css_class("suggested-action")
            btn.connect("clicked", on_power_mode, m_key)
            mode_buttons[m_key] = btn
            mode_row.append(btn)

        b_refresh_bat = Gtk.Button(label="Actualizar estado")
        b_refresh_bat.add_css_class("hpos-pill")
        b_refresh_bat.set_halign(Gtk.Align.START)
        b_refresh_bat.connect("clicked", lambda _b: bat_info.set_text(_bat_text(gov.get_status(load_config()))))

        bat_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        bat_body.append(bat_info)
        bat_body.append(mode_row)
        bat_body.append(b_refresh_bat)
        p_bat.append(wrap_card("Batería y Energía", "Intel i3-10110U RAPL/EPP • Safe Sleep S3 → Hibernate 2h", bat_body))
        stack.add_named(p_bat, "battery")

        # Panel 2: App Nap & Optimizer
        p_nap = make_page_box()
        nap_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        apps_found = scan_apps()
        for a in apps_found[:20]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = Gtk.Label(label=f"{a.name} [{a.toolkit}] — {a.status}", xalign=0)
            lbl.set_hexpand(True)
            row.append(lbl)
            if a.status != "optimized":
                b_opt = Gtk.Button(label="Optimizar")
                b_opt.connect("clicked", lambda _b, aid=a.app_id: optimize_app(aid))
                row.append(b_opt)
            else:
                b_rev = Gtk.Button(label="Revertir")
                b_rev.connect("clicked", lambda _b, aid=a.app_id: revert_app(aid))
                row.append(b_rev)
            b_ag = Gtk.Button(label="Antigravity")
            b_ag.connect("clicked", lambda _b, aid=a.app_id: export_antigravity_brief(aid))
            row.append(b_ag)
            nap_list.append(row)
        nap_scroll = Gtk.ScrolledWindow()
        nap_scroll.set_vexpand(True)
        nap_scroll.set_min_content_height(320)
        nap_scroll.set_child(nap_list)
        p_nap.append(wrap_card("App Nap y Optimizador de Terceros", "Perfiles Wayland/VA-API + cgroups v2 + exportación Antigravity", nap_scroll))
        stack.add_named(p_nap, "appnap")

        # Panel 3: Trackpad & Gestures
        p_tp = make_page_box()
        tp_cfg = dict(cfg.get("trackpad", {}))
        tp_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sw_nat = Gtk.CheckButton(label="Desplazamiento natural (estilo macOS)")
        sw_nat.set_active(bool(tp_cfg.get("natural_scroll", True)))
        sw_tap = Gtk.CheckButton(label="Tocar para hacer clic (tap-to-click)")
        sw_tap.set_active(bool(tp_cfg.get("tap_to_click", True)))
        sw_dwt = Gtk.CheckButton(label="Desactivar mientras escribo")
        sw_dwt.set_active(bool(tp_cfg.get("disable_while_typing", True)))

        sens_val = float(tp_cfg.get("sensitivity", 0.15))
        sens_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_sens_t = Gtk.Label(label="Sensibilidad del puntero", xalign=0)
        lbl_sens_t.set_hexpand(True)
        lbl_sens_v = Gtk.Label(label=f"{sens_val:.2f}")
        lbl_sens_v.add_css_class("hpos-subtitle")
        sens_hdr.append(lbl_sens_t)
        sens_hdr.append(lbl_sens_v)
        sc_sens = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -0.5, 0.8, 0.05)
        sc_sens.set_value(sens_val)
        sc_sens.connect("value-changed", lambda s: lbl_sens_v.set_text(f"{s.get_value():.2f}"))

        scroll_val = float(tp_cfg.get("scroll_factor", 0.6))
        scr_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_scr_t = Gtk.Label(label="Velocidad de desplazamiento", xalign=0)
        lbl_scr_t.set_hexpand(True)
        lbl_scr_v = Gtk.Label(label=f"{scroll_val:.2f}")
        lbl_scr_v.add_css_class("hpos-subtitle")
        scr_hdr.append(lbl_scr_t)
        scr_hdr.append(lbl_scr_v)
        sc_scroll = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.2, 1.5, 0.05)
        sc_scroll.set_value(scroll_val)
        sc_scroll.connect("value-changed", lambda s: lbl_scr_v.set_text(f"{s.get_value():.2f}"))

        lbl_tp_status = Gtk.Label(label="Gestos 1:1: 3 y 4 dedos izq/der = cambiar espacio de trabajo", xalign=0)
        lbl_tp_status.add_css_class("hpos-subtitle")

        btn_save_tp = Gtk.Button(label="Guardar y recargar Hyprland")
        btn_save_tp.add_css_class("hpos-pill")
        btn_save_tp.add_css_class("suggested-action")
        btn_save_tp.set_halign(Gtk.Align.START)

        def on_save_tp(_b: Gtk.Button) -> None:
            save_trackpad_settings({
                **tp_cfg,
                "natural_scroll": sw_nat.get_active(),
                "tap_to_click": sw_tap.get_active(),
                "disable_while_typing": sw_dwt.get_active(),
                "sensitivity": round(float(sc_sens.get_value()), 2),
                "scroll_factor": round(float(sc_scroll.get_value()), 2),
            })
            lbl_tp_status.set_text("✓ Configuración guardada y Hyprland recargado.")

        btn_save_tp.connect("clicked", on_save_tp)
        tp_body.append(sw_nat)
        tp_body.append(sw_tap)
        tp_body.append(sw_dwt)
        tp_body.append(sens_hdr)
        tp_body.append(sc_sens)
        tp_body.append(scr_hdr)
        tp_body.append(sc_scroll)
        tp_body.append(lbl_tp_status)
        tp_body.append(btn_save_tp)
        p_tp.append(wrap_card("Trackpad ELAN0709 (I2C Precision)", "Gestos multitáctiles nativos en Wayland", tp_body))
        stack.add_named(p_tp, "trackpad")

        # Panel 4: Display & Animations
        p_disp = make_page_box()
        disp_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        theme_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        theme_buttons: dict[str, Gtk.Button] = {}
        lbl_disp_msg = Gtk.Label(label="", xalign=0)
        lbl_disp_msg.add_css_class("hpos-subtitle")

        def on_theme_click(_b: Gtk.Button, tk: str) -> None:
            for k, btn in theme_buttons.items():
                if k == tk:
                    btn.add_css_class("suggested-action")
                else:
                    btn.remove_css_class("suggested-action")
            apply_theme(tk)
            lbl_disp_msg.set_text(f"✓ Tema '{tk}' aplicado. Reabre Ajustes si deseas ver el borde actualizado.")

        for t_key, t_lbl in [("dark", "Modo Oscuro"), ("light", "Modo Claro")]:
            b = Gtk.Button(label=t_lbl)
            b.add_css_class("hpos-pill")
            if theme == t_key:
                b.add_css_class("suggested-action")
            b.connect("clicked", on_theme_click, t_key)
            theme_buttons[t_key] = b
            theme_row.append(b)

        night_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        night_lbl = Gtk.Label(label="Night Shift (filtro cálido 4000K)", xalign=0)
        night_lbl.set_hexpand(True)
        sw_night = Gtk.Switch()
        sw_night.set_active(is_night_shift_enabled() or bool(cfg.get("display", {}).get("night_shift", False)))
        sw_night.connect(
            "state-set",
            lambda _sw, active: (threading.Thread(target=lambda: set_night_shift(bool(active)), daemon=True).start(), False)[1],
        )
        night_row.append(night_lbl)
        night_row.append(sw_night)

        psr_btn = Gtk.Button(label="Alternar Intel PSR (si hay parpadeo)")
        psr_btn.add_css_class("hpos-pill")
        psr_btn.set_halign(Gtk.Align.START)
        psr_btn.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--psr-toggle", "off"]))

        disp_body.append(theme_row)
        disp_body.append(night_row)
        disp_body.append(psr_btn)
        disp_body.append(lbl_disp_msg)
        p_disp.append(wrap_card("Pantalla y Animaciones (1366×768 @ 60 Hz)", "Intel UHD i915 con FBC, PSR, DC5/DC6 y GuC/HuC", disp_body))
        stack.add_named(p_disp, "display")

        # Panel 5: Network & Bluetooth (full async nmcli + bluetoothctl + RTL8821CE)
        p_net = make_page_box()
        net_scroll = Gtk.ScrolledWindow()
        net_scroll.set_vexpand(True)
        net_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        net_scroll.set_child(p_net)

        # Wi-Fi Card
        wifi_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        wifi_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        wifi_lbl = Gtk.Label(label="Radio Wi-Fi", xalign=0)
        wifi_lbl.set_hexpand(True)
        sw_wifi = Gtk.Switch()
        sw_wifi.set_active(get_wifi_enabled())
        b_scan_wifi = Gtk.Button(label="Buscar redes")
        b_scan_wifi.add_css_class("hpos-pill")
        wifi_hdr.append(wifi_lbl)
        wifi_hdr.append(sw_wifi)
        wifi_hdr.append(b_scan_wifi)
        wifi_body.append(wifi_hdr)

        lbl_wifi_msg = Gtk.Label(label="Pulsa 'Buscar redes' para escanear.", xalign=0)
        lbl_wifi_msg.add_css_class("hpos-subtitle")
        wifi_body.append(lbl_wifi_msg)

        wifi_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        wifi_body.append(wifi_list_box)

        pw_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pw_box.set_visible(False)
        pw_entry = Gtk.Entry()
        pw_entry.set_visibility(False)
        pw_entry.set_hexpand(True)
        pw_entry.set_placeholder_text("Contraseña Wi-Fi...")
        pw_ok = Gtk.Button(label="OK")
        pw_ok.add_css_class("hpos-pill")
        pw_ok.add_css_class("suggested-action")
        pw_cancel = Gtk.Button(label="Cancelar")
        pw_cancel.add_css_class("hpos-pill")
        pw_box.append(pw_entry)
        pw_box.append(pw_ok)
        pw_box.append(pw_cancel)
        wifi_body.append(pw_box)

        selected_ssid: dict[str, str] = {"ssid": ""}

        def clear_box(box: Gtk.Box) -> None:
            while (child := box.get_first_child()) is not None:
                box.remove(child)

        def populate_wifi(networks: list[WifiNetwork]) -> None:
            clear_box(wifi_list_box)
            if not networks:
                empty = Gtk.Label(label="No se encontraron redes Wi-Fi.", xalign=0)
                empty.add_css_class("hpos-subtitle")
                wifi_list_box.append(empty)
                return
            for net in networks[:12]:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                sec_badge = "🔒" if net.security and net.security.lower() not in ("open", "--") else "○"
                active_tag = "  •  Conectada" if net.in_use else ""
                lbl = Gtk.Label(label=f"{sec_badge}  {net.ssid}  ({net.signal}%){active_tag}", xalign=0)
                lbl.set_hexpand(True)
                lbl.set_ellipsize(3)
                row.append(lbl)
                if net.in_use:
                    b_disc = Gtk.Button(label="Desconectar")
                    b_disc.add_css_class("hpos-pill")

                    def on_disc(_b: Gtk.Button) -> None:
                        lbl_wifi_msg.set_text("Desconectando...")

                        def _w() -> None:
                            ok, msg = disconnect_wifi()
                            GLib.idle_add(lambda: (lbl_wifi_msg.set_text(msg if ok else f"Error: {msg}"), False)[1])
                            if ok:
                                nets = scan_wifi_networks(rescan=False)
                                GLib.idle_add(lambda: (populate_wifi(nets), False)[1])

                        threading.Thread(target=_w, daemon=True).start()

                    b_disc.connect("clicked", on_disc)
                    row.append(b_disc)
                else:
                    b_conn = Gtk.Button(label="Conectar")
                    b_conn.add_css_class("hpos-pill")

                    def on_conn(_b: Gtk.Button, n: WifiNetwork = net) -> None:
                        is_secured = bool(n.security and n.security.lower() not in ("open", "--"))
                        if is_secured:
                            selected_ssid["ssid"] = n.ssid
                            pw_entry.set_text("")
                            pw_entry.set_placeholder_text(f"Contraseña para {n.ssid}...")
                            pw_box.set_visible(True)
                            pw_entry.grab_focus()
                        else:
                            lbl_wifi_msg.set_text(f"Conectando a {n.ssid}...")

                            def _w() -> None:
                                ok, msg = connect_wifi(n.ssid)
                                GLib.idle_add(lambda: (lbl_wifi_msg.set_text(msg), False)[1])
                                if ok:
                                    nets = scan_wifi_networks(rescan=False)
                                    GLib.idle_add(lambda: (populate_wifi(nets), False)[1])

                            threading.Thread(target=_w, daemon=True).start()

                    b_conn.connect("clicked", on_conn)
                    row.append(b_conn)
                wifi_list_box.append(row)

        def refresh_wifi(rescan: bool = True) -> None:
            lbl_wifi_msg.set_text("Escaneando redes Wi-Fi...")

            def _w() -> None:
                nets = scan_wifi_networks(rescan=rescan)
                GLib.idle_add(
                    lambda: (
                        populate_wifi(nets),
                        lbl_wifi_msg.set_text(f"{len(nets)} red(es) encontrada(s)."),
                        False,
                    )[2]
                )

            threading.Thread(target=_w, daemon=True).start()

        def submit_wifi_pw(_w: Any) -> None:
            ssid = selected_ssid.get("ssid", "")
            pw = pw_entry.get_text()
            pw_box.set_visible(False)
            if not ssid:
                return
            lbl_wifi_msg.set_text(f"Conectando a {ssid}...")

            def _worker() -> None:
                ok, msg = connect_wifi(ssid, password=pw)
                GLib.idle_add(lambda: (lbl_wifi_msg.set_text(msg), False)[1])
                if ok:
                    nets = scan_wifi_networks(rescan=False)
                    GLib.idle_add(lambda: (populate_wifi(nets), False)[1])

            threading.Thread(target=_worker, daemon=True).start()

        pw_ok.connect("clicked", submit_wifi_pw)
        pw_entry.connect("activate", submit_wifi_pw)
        pw_cancel.connect("clicked", lambda _b: pw_box.set_visible(False))
        b_scan_wifi.connect("clicked", lambda _b: refresh_wifi(rescan=True))
        sw_wifi.connect(
            "state-set",
            lambda _sw, active: (
                threading.Thread(
                    target=lambda: (
                        set_wifi_enabled(bool(active)),
                        GLib.idle_add(lambda: (refresh_wifi(rescan=True) if active else clear_box(wifi_list_box), False)[1]),
                    ),
                    daemon=True,
                ).start(),
                False,
            )[1],
        )
        p_net.append(wrap_card("Wi-Fi", "Realtek RTL8821CE (nmcli)", wifi_body))

        # Bluetooth Card
        bt_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bt_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bt_lbl = Gtk.Label(label="Bluetooth", xalign=0)
        bt_lbl.set_hexpand(True)
        sw_bt = Gtk.Switch()
        sw_bt.set_active(get_bluetooth_enabled())
        b_scan_bt = Gtk.Button(label="Actualizar dispositivos")
        b_scan_bt.add_css_class("hpos-pill")
        bt_hdr.append(bt_lbl)
        bt_hdr.append(sw_bt)
        bt_hdr.append(b_scan_bt)
        bt_body.append(bt_hdr)

        lbl_bt_msg = Gtk.Label(label="Pulsa 'Actualizar dispositivos' para listar.", xalign=0)
        lbl_bt_msg.add_css_class("hpos-subtitle")
        bt_body.append(lbl_bt_msg)

        bt_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        bt_body.append(bt_list_box)

        def populate_bt(devices: list[BluetoothDevice]) -> None:
            clear_box(bt_list_box)
            if not devices:
                empty = Gtk.Label(label="Sin dispositivos Bluetooth detectados.", xalign=0)
                empty.add_css_class("hpos-subtitle")
                bt_list_box.append(empty)
                return
            for dev in devices:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                state_txt = "Conectado" if dev.connected else ("Emparejado" if dev.paired else "Disponible")
                info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                info_col.set_hexpand(True)
                l_name = Gtk.Label(label=f"{dev.name}  •  {state_txt}", xalign=0)
                l_mac = Gtk.Label(label=dev.mac, xalign=0)
                l_mac.add_css_class("hpos-subtitle")
                info_col.append(l_name)
                info_col.append(l_mac)
                row.append(info_col)

                btn_bt = Gtk.Button(label="Desconectar" if dev.connected else "Conectar")
                btn_bt.add_css_class("hpos-pill")

                def on_bt_action(_b: Gtk.Button, d: BluetoothDevice = dev) -> None:
                    lbl_bt_msg.set_text(f"{'Desconectando' if d.connected else 'Conectando'} {d.name}...")

                    def _w() -> None:
                        if d.connected:
                            ok, msg = disconnect_bluetooth(d.mac)
                        else:
                            ok, msg = connect_bluetooth(d.mac, pair_first=not d.paired)
                        devs = list_bluetooth_devices()
                        GLib.idle_add(
                            lambda: (
                                lbl_bt_msg.set_text(msg if ok else f"Error: {msg}"),
                                populate_bt(devs),
                                False,
                            )[2]
                        )

                    threading.Thread(target=_w, daemon=True).start()

                btn_bt.connect("clicked", on_bt_action)
                row.append(btn_bt)
                bt_list_box.append(row)

        def refresh_bt() -> None:
            lbl_bt_msg.set_text("Consultando dispositivos Bluetooth...")

            def _w() -> None:
                devs = list_bluetooth_devices()
                GLib.idle_add(
                    lambda: (
                        populate_bt(devs),
                        lbl_bt_msg.set_text(f"{len(devs)} dispositivo(s)."),
                        False,
                    )[2]
                )

            threading.Thread(target=_w, daemon=True).start()

        b_scan_bt.connect("clicked", lambda _b: refresh_bt())
        sw_bt.connect(
            "state-set",
            lambda _sw, active: (
                threading.Thread(target=lambda: set_bluetooth_enabled(bool(active)), daemon=True).start(),
                False,
            )[1],
        )
        p_net.append(wrap_card("Bluetooth", "Realtek BT 4.2 (bluetoothctl)", bt_body))

        # RTL8821CE Power Mode Card
        rtl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_eff = Gtk.Button(label="Eficiencia (ASPM/LPS ON)")
        b_eff.add_css_class("hpos-pill")
        b_stb = Gtk.Button(label="Estabilidad (ASPM/LPS OFF)")
        b_stb.add_css_class("hpos-pill")
        b_eff.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--wifi-safe-mode", "off"]))
        b_stb.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--wifi-safe-mode", "on"]))
        rtl_row.append(b_eff)
        rtl_row.append(b_stb)
        p_net.append(wrap_card("Energía RTL8821CE", "Ajusta ASPM/LPS si experimentas cortes de Wi-Fi", rtl_row))
        stack.add_named(net_scroll, "network")

        # Panel 6: About
        p_about = make_page_box()
        zram = read_zram_status()
        cpu = read_cpu_status()
        about_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for line in [
            "HP Laptop 15-dw1xxx  •  hpOS 1.3 (Arch Linux + Hyprland 0.57+)",
            f"CPU: Intel Core i3-10110U ({cpu.freq_mhz or '--'} MHz, {cpu.temp_celsius or '--'} °C)",
            "GPU: Intel UHD Graphics (8086:9B41) — 1366×768 @ 60 Hz",
            f"RAM: 4 GB DDR4-2667 + zram zstd ({zram.disksize_mb} MB, ratio {zram.compression_ratio or 'N/A'}x)",
            "Almacenamiento: KIOXIA 256 GB NVMe (Btrfs zstd:1 + APST)",
        ]:
            about_body.append(Gtk.Label(label=line, xalign=0))
        b_doc = Gtk.Button(label="Ejecutar hpOS Doctor")
        b_doc.add_css_class("hpos-pill")
        b_doc.set_halign(Gtk.Align.START)
        b_doc.connect("clicked", lambda _b: subprocess.Popen(["foot", "-e", "sh", "-c", "hpos-doctor; read -p 'Enter...' _"]))
        about_body.append(b_doc)
        p_about.append(wrap_card("Acerca de esta HP", "Sistema operativo afinado para máxima batería y fluidez", about_body))
        stack.add_named(p_about, "about")

        for pid, label in pages:
            lbl = Gtk.Label(label=label, xalign=0)
            row = Gtk.ListBoxRow()
            row.set_child(lbl)
            sidebar.append(row)

        def on_row(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
            if row is not None:
                stack.set_visible_child_name(pages[row.get_index()][0])

        sidebar.connect("row-selected", on_row)
        initial_idx = next((i for i, (k, _) in enumerate(pages) if k == initial_page), 0)
        sidebar.select_row(sidebar.get_row_at_index(initial_idx))

        root.append(sidebar)
        root.append(stack)
        win.set_child(root)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hpos-settings", description="hpOS System Settings")
    parser.add_argument("--page", default="battery", choices=["battery", "appnap", "trackpad", "display", "network", "about"])
    parser.add_argument("--set-theme", choices=["dark", "light"])
    args = parser.parse_args(argv)

    if args.set_theme:
        apply_theme(args.set_theme)
        print(f"hpOS tema actualizado a: {args.set_theme}")
        return 0

    return _launch_gtk(initial_page=args.page)


if __name__ == "__main__":
    raise SystemExit(main())
