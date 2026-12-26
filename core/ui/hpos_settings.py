#!/usr/bin/env python3
"""hpOS System Settings v2.0 — Complete 12-panel macOS Sequoia-style GTK4 control panel."""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.audio import (
    get_audio_volume,
    list_audio_devices,
    set_audio_volume,
    set_default_audio_device,
    toggle_audio_mute,
)
from hpos_common.config import get_runtime_dir, load_config, update_user_state
from hpos_common.connectivity import (
    BluetoothDevice,
    WifiNetwork,
    connect_bluetooth,
    connect_wifi,
    disconnect_bluetooth,
    disconnect_wifi,
    forget_wifi,
    get_bluetooth_enabled,
    get_wifi_details,
    get_wifi_enabled,
    is_night_shift_enabled,
    list_bluetooth_devices,
    list_network_interfaces,
    remove_bluetooth,
    scan_bluetooth_discover,
    scan_wifi_networks,
    set_bluetooth_enabled,
    set_night_shift,
    set_wifi_enabled,
)
from hpos_common.hardware import read_cpu_status, read_zram_status
from hpos_common.hyprland import HyprlandClient
from hpos_common.system_info import (
    get_timezone,
    list_disk_usage,
    read_memory_info,
    set_timezone,
)
from hpos_common.theme import ACCENT_COLORS, apply_theme
from optimizer.hpos_opt import export_antigravity_brief, optimize_app, revert_app, scan_apps
from tools.hpos_doctor import run_audit
from tools.hpos_wallpaper import WALLPAPER_PRESETS, apply_wallpaper
from ui.hpos_ui import (
    build_macos_titlebar,
    build_settings_row,
    build_settings_section,
    load_app_icon,
    setup_hpos_theme,
)

TIMEZONES = [
    "America/Guayaquil",
    "America/Bogota",
    "America/Lima",
    "America/Mexico_City",
    "America/Argentina/Buenos_Aires",
    "America/Santiago",
    "America/New_York",
    "Europe/Madrid",
    "UTC",
]

KB_LAYOUTS = ["es,us", "es", "us", "latam"]

PAGE_ALIASES = {
    "trackpad": "input",
    "keyboard": "input",
    "wallpaper": "appearance",
    "theme": "appearance",
    "date": "storage",
    "doctor": "about",
}

SETTINGS_PAGES: list[tuple[str, str, str, str]] = [
    ("wifi", "Wi-Fi", "Wi", "#0a84ff"),
    ("bluetooth", "Bluetooth", "BT", "#007aff"),
    ("network", "Red", "Rd", "#32ade6"),
    ("sound", "Sonido", "Sn", "#ff375f"),
    ("display", "Pantalla", "Pt", "#5e5ce6"),
    ("appearance", "Apariencia y Fondo", "Ap", "#bf5af2"),
    ("dock", "Escritorio y Dock", "Dk", "#5856d6"),
    ("battery", "Batería y Energía", "Bt", "#30d158"),
    ("appnap", "App Nap y Apps", "AN", "#ff9f0a"),
    ("input", "Trackpad y Teclado", "Tk", "#8e8e93"),
    ("storage", "Almacenamiento y Fecha", "Al", "#64d2ff"),
    ("about", "Acerca de esta HP", "HP", "#48484a"),
]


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


def render_trackpad_conf(trackpad_cfg: dict[str, Any], kb_layout: str = "es,us") -> str:
    """Generate ~/.config/hypr/hpos_input.lua from trackpad & keyboard settings (Hyprland 0.57+ Lua)."""
    nat = "true" if trackpad_cfg.get("natural_scroll", True) else "false"
    tap = "true" if trackpad_cfg.get("tap_to_click", True) else "false"
    dwt = "true" if trackpad_cfg.get("disable_while_typing", True) else "false"
    sens = float(trackpad_cfg.get("sensitivity", 0.15))
    scroll = float(trackpad_cfg.get("scroll_factor", 0.6))
    layout = (kb_layout or "es,us").strip()
    return (
        "-- hpOS v2.0 — ELAN0709 I2C Precision Touchpad & 1:1 Wayland Gestures (Hyprland 0.57+ Lua)\n"
        "hl.config({\n"
        "    input = {\n"
        f'        kb_layout    = "{layout}",\n'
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


def save_trackpad_settings(
    trackpad_cfg: dict[str, Any],
    target: Path | None = None,
    kb_layout: str = "es,us",
) -> Path:
    """Persist trackpad & keyboard config to state.json and ~/.config/hypr/hpos_input.lua."""
    update_user_state("trackpad", trackpad_cfg)
    update_user_state("keyboard", {"layout": kb_layout})
    conf_path = target or (Path.home() / ".config" / "hypr" / "hpos_input.lua")
    conf_path.parent.mkdir(parents=True, exist_ok=True)
    conf_path.write_text(render_trackpad_conf(trackpad_cfg, kb_layout=kb_layout), encoding="utf-8", newline="\n")
    HyprlandClient().reload()
    return conf_path


def _read_appnap_counts() -> dict[str, int]:
    p = get_runtime_dir() / "hpos-appnap-status.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data.get("counts", {})
    except (OSError, json.JSONDecodeError):
        return {}


def _launch_gtk(initial_page: str = "battery") -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    initial_page = PAGE_ALIASES.get(initial_page, initial_page)
    cfg = load_config()
    active_theme, active_accent = setup_hpos_theme()

    app = Gtk.Application(application_id="org.hpos.Settings")

    def on_activate(gtk_app: Gtk.Application) -> None:
        win = Gtk.ApplicationWindow(application=gtk_app, title="Ajustes del Sistema — hpOS")
        win.set_default_size(940, 580)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.append(build_macos_titlebar(win, "Ajustes del Sistema", "hpOS v2.0 • HP Laptop 15-dw1xxx"))

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        body.set_vexpand(True)

        # Left Searchable Sidebar (macOS Sequoia style)
        sidebar_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sidebar_pane.add_css_class("hpos-sidebar-pane")
        sidebar_pane.set_size_request(238, -1)

        search_entry = Gtk.SearchEntry()
        search_entry.set_placeholder_text("Buscar ajustes...")
        search_entry.add_css_class("hpos-sidebar-search")
        sidebar_pane.append(search_entry)

        sb_scroll = Gtk.ScrolledWindow()
        sb_scroll.set_vexpand(True)
        sb_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        sidebar = Gtk.ListBox()
        sidebar.add_css_class("hpos-sidebar")
        sb_scroll.set_child(sidebar)
        sidebar_pane.append(sb_scroll)

        row_meta: list[tuple[Any, str, str]] = []
        for pid, label, badge_txt, color in SETTINGS_PAGES:
            row = Gtk.ListBoxRow()
            rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            badge = Gtk.Label(label=badge_txt)
            badge.set_halign(Gtk.Align.CENTER)
            badge.set_valign(Gtk.Align.CENTER)
            badge.set_size_request(24, 24)
            badge.add_css_class("hpos-icon-badge")
            prov = Gtk.CssProvider()
            css = f".sb-{pid} {{ background-color: {color}; color: #ffffff; border-radius: 6px; font-size: 10px; font-weight: 700; }}".encode("utf-8")
            try:
                prov.load_from_data(css)
            except TypeError:
                prov.load_from_string(css.decode("utf-8"))
            badge.add_css_class(f"sb-{pid}")
            badge.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
            lbl = Gtk.Label(label=label, xalign=0)
            lbl.set_hexpand(True)
            lbl.set_ellipsize(3)
            rbox.append(badge)
            rbox.append(lbl)
            row.set_child(rbox)
            sidebar.append(row)
            row_meta.append((row, pid, label.lower()))

        def filter_sidebar(entry: Any) -> None:
            q = entry.get_text().strip().lower()
            for row, pid, lbl in row_meta:
                row.set_visible(not q or q in lbl or q in pid)

        search_entry.connect("search-changed", filter_sidebar)

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_hexpand(True)
        stack.set_vexpand(True)

        def make_scrolled_page() -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
            sc = Gtk.ScrolledWindow()
            sc.set_vexpand(True)
            sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            box.set_margin_top(16)
            box.set_margin_bottom(18)
            box.set_margin_start(22)
            box.set_margin_end(22)
            sc.set_child(box)
            return sc, box

        def clear_box(box: Gtk.Box) -> None:
            while (ch := box.get_first_child()) is not None:
                box.remove(ch)

        # ---- 1. WI-FI ----
        sc_wifi, p_wifi = make_scrolled_page()
        sec_w, grp_w = build_settings_section("WI-FI — REALTEK RTL8821CE")
        sw_wifi = Gtk.Switch()
        sw_wifi.set_active(get_wifi_enabled())
        b_scan_wifi = Gtk.Button(label="Buscar redes")
        b_scan_wifi.add_css_class("hpos-pill")
        wifi_ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        wifi_ctrl_row.append(b_scan_wifi)
        wifi_ctrl_row.append(sw_wifi)
        grp_w.append(build_settings_row("Radio Wi-Fi", "Conectar a redes inalámbricas (nmcli)", wifi_ctrl_row, "Wi", "#0a84ff", divider=True))
        wifi_active_lbl = Gtk.Label(label="Comprobando conexión activa...", xalign=0)
        wifi_active_lbl.add_css_class("hpos-subtitle")
        wifi_active_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        wifi_active_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        wifi_active_box.set_hexpand(True)
        wifi_active_lbl.set_hexpand(True)
        wifi_active_box.append(wifi_active_lbl)
        wifi_active_box.append(wifi_active_btns)
        grp_w.append(build_settings_row("Estado actual", "", wifi_active_box, divider=False))
        p_wifi.append(sec_w)

        sec_wn, grp_wn = build_settings_section("REDES DISPONIBLES")
        lbl_wifi_msg = Gtk.Label(label="Pulsa 'Buscar redes' para escanear.", xalign=0)
        lbl_wifi_msg.add_css_class("hpos-subtitle")
        lbl_wifi_msg.set_margin_start(12)
        lbl_wifi_msg.set_margin_top(8)
        lbl_wifi_msg.set_margin_bottom(4)
        grp_wn.append(lbl_wifi_msg)

        pw_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pw_box.set_margin_start(12)
        pw_box.set_margin_end(12)
        pw_box.set_margin_bottom(8)
        pw_box.set_visible(False)
        pw_entry = Gtk.Entry()
        pw_entry.set_visibility(False)
        pw_entry.set_hexpand(True)
        pw_entry.set_placeholder_text("Contraseña Wi-Fi...")
        pw_ok = Gtk.Button(label="Conectar")
        pw_ok.add_css_class("hpos-pill")
        pw_ok.add_css_class("suggested-action")
        pw_cancel = Gtk.Button(label="Cancelar")
        pw_cancel.add_css_class("hpos-pill")
        pw_box.append(pw_entry)
        pw_box.append(pw_ok)
        pw_box.append(pw_cancel)
        grp_wn.append(pw_box)

        wifi_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        grp_wn.append(wifi_list_box)
        p_wifi.append(sec_wn)

        sec_rtl, grp_rtl = build_settings_section("OPTIMIZACIÓN RTL8821CE")
        rtl_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_eff = Gtk.Button(label="Eficiencia (ASPM/LPS ON)")
        b_eff.add_css_class("hpos-pill")
        b_stb = Gtk.Button(label="Estabilidad (ASPM/LPS OFF)")
        b_stb.add_css_class("hpos-pill")
        b_eff.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--wifi-safe-mode", "off"]))
        b_stb.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--wifi-safe-mode", "on"]))
        rtl_btns.append(b_eff)
        rtl_btns.append(b_stb)
        grp_rtl.append(build_settings_row("Perfil energético Wi-Fi", "Usa Estabilidad si notas cortes con tu router", rtl_btns, divider=False))
        p_wifi.append(sec_rtl)

        selected_ssid: dict[str, str] = {"ssid": ""}

        def update_wifi_active_ui(details: dict[str, str]) -> None:
            clear_box(wifi_active_btns)
            if details.get("connected") == "true":
                ip = details.get("ip4") or "sin IP"
                wifi_active_lbl.set_text(f"Conectada a {details['ssid']} ({details['signal']}%) • {ip} • {details['security']}")
                b_disc = Gtk.Button(label="Desconectar")
                b_disc.add_css_class("hpos-pill")
                b_forget = Gtk.Button(label="Olvidar")
                b_forget.add_css_class("hpos-pill")
                b_disc.connect("clicked", lambda _b: threading.Thread(target=lambda: (disconnect_wifi(), GLib.idle_add(lambda: (refresh_wifi(False), False)[1])), daemon=True).start())
                b_forget.connect("clicked", lambda _b, s=details["ssid"]: threading.Thread(target=lambda: (forget_wifi(s), GLib.idle_add(lambda: (refresh_wifi(False), False)[1])), daemon=True).start())
                wifi_active_btns.append(b_disc)
                wifi_active_btns.append(b_forget)
            else:
                wifi_active_lbl.set_text("Sin conexión Wi-Fi activa")

        def populate_wifi(networks: list[WifiNetwork]) -> None:
            clear_box(wifi_list_box)
            if not networks:
                lbl_wifi_msg.set_text("No se encontraron redes Wi-Fi.")
                return
            for i, net in enumerate(networks[:14]):
                sec_lbl = "Protegida" if net.security and net.security.lower() not in ("open", "--") else "Abierta"
                sub = f"{net.signal}%  •  {sec_lbl}" + ("  •  Conectada" if net.in_use else "")
                btn = Gtk.Button(label="Desconectar" if net.in_use else "Conectar")
                btn.add_css_class("hpos-pill")
                if net.in_use:
                    btn.connect("clicked", lambda _b: threading.Thread(target=lambda: (disconnect_wifi(), GLib.idle_add(lambda: (refresh_wifi(False), False)[1])), daemon=True).start())
                else:
                    def on_c(_b: Any, n: WifiNetwork = net) -> None:
                        if n.security and n.security.lower() not in ("open", "--"):
                            selected_ssid["ssid"] = n.ssid
                            pw_entry.set_text("")
                            pw_entry.set_placeholder_text(f"Contraseña para {n.ssid}...")
                            pw_box.set_visible(True)
                            pw_entry.grab_focus()
                        else:
                            lbl_wifi_msg.set_text(f"Conectando a {n.ssid}...")
                            threading.Thread(target=lambda: (connect_wifi(n.ssid), GLib.idle_add(lambda: (refresh_wifi(False), False)[1])), daemon=True).start()
                    btn.connect("clicked", on_c)
                wifi_list_box.append(build_settings_row(net.ssid, sub, btn, divider=(i < min(len(networks), 14) - 1)))

        def refresh_wifi(rescan: bool = True) -> None:
            lbl_wifi_msg.set_text("Escaneando redes Wi-Fi..." if rescan else "Actualizando...")
            def _w() -> None:
                nets = scan_wifi_networks(rescan=rescan)
                det = get_wifi_details()
                GLib.idle_add(lambda: (populate_wifi(nets), update_wifi_active_ui(det), lbl_wifi_msg.set_text(f"{len(nets)} red(es) encontrada(s)."), False)[3])
            threading.Thread(target=_w, daemon=True).start()

        def submit_pw(_w: Any) -> None:
            ssid = selected_ssid.get("ssid", "")
            pw = pw_entry.get_text()
            pw_box.set_visible(False)
            if not ssid:
                return
            lbl_wifi_msg.set_text(f"Conectando a {ssid}...")
            def _w() -> None:
                ok, msg = connect_wifi(ssid, password=pw)
                det = get_wifi_details()
                nets = scan_wifi_networks(rescan=False)
                GLib.idle_add(lambda: (populate_wifi(nets), update_wifi_active_ui(det), lbl_wifi_msg.set_text(msg if ok else f"Error: {msg}"), False)[3])
            threading.Thread(target=_w, daemon=True).start()

        pw_ok.connect("clicked", submit_pw)
        pw_entry.connect("activate", submit_pw)
        pw_cancel.connect("clicked", lambda _b: pw_box.set_visible(False))
        b_scan_wifi.connect("clicked", lambda _b: refresh_wifi(True))
        sw_wifi.connect("state-set", lambda _s, act: (threading.Thread(target=lambda: (set_wifi_enabled(bool(act)), GLib.idle_add(lambda: (refresh_wifi(True) if act else (clear_box(wifi_list_box), update_wifi_active_ui({"connected": "false"})), False)[1])), daemon=True).start(), False)[1])
        stack.add_named(sc_wifi, "wifi")

        # ---- 2. BLUETOOTH ----
        sc_bt, p_bt = make_scrolled_page()
        sec_bt, grp_bt = build_settings_section("BLUETOOTH — REALTEK BT 4.2")
        sw_bt = Gtk.Switch()
        sw_bt.set_active(get_bluetooth_enabled())
        bt_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        b_disc_bt = Gtk.Button(label="Buscar nuevos (6s)")
        b_disc_bt.add_css_class("hpos-pill")
        b_disc_bt.add_css_class("suggested-action")
        b_ref_bt = Gtk.Button(label="Actualizar")
        b_ref_bt.add_css_class("hpos-pill")
        bt_btns.append(b_disc_bt)
        bt_btns.append(b_ref_bt)
        bt_btns.append(sw_bt)
        grp_bt.append(build_settings_row("Bluetooth", "Auriculares, teclados y dispositivos", bt_btns, "BT", "#007aff", divider=False))
        p_bt.append(sec_bt)

        sec_btd, grp_btd = build_settings_section("DISPOSITIVOS")
        lbl_bt_msg = Gtk.Label(label="Pulsa 'Actualizar' o 'Buscar nuevos (6s)'.", xalign=0)
        lbl_bt_msg.add_css_class("hpos-subtitle")
        lbl_bt_msg.set_margin_start(12)
        lbl_bt_msg.set_margin_top(8)
        lbl_bt_msg.set_margin_bottom(4)
        grp_btd.append(lbl_bt_msg)
        bt_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        grp_btd.append(bt_list_box)
        p_bt.append(sec_btd)

        def populate_bt(devices: list[BluetoothDevice]) -> None:
            clear_box(bt_list_box)
            if not devices:
                lbl_bt_msg.set_text("Sin dispositivos Bluetooth detectados.")
                return
            for i, dev in enumerate(devices):
                state_txt = "Conectado" if dev.connected else ("Emparejado" if dev.paired else "Disponible")
                acts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                b_act = Gtk.Button(label="Desconectar" if dev.connected else ("Conectar" if dev.paired else "Emparejar"))
                b_act.add_css_class("hpos-pill")
                def on_bt(_b: Any, d: BluetoothDevice = dev) -> None:
                    lbl_bt_msg.set_text(f"{'Desconectando' if d.connected else 'Conectando'} {d.name}...")
                    def _w() -> None:
                        ok, msg = disconnect_bluetooth(d.mac) if d.connected else connect_bluetooth(d.mac, pair_first=not d.paired)
                        devs = list_bluetooth_devices()
                        GLib.idle_add(lambda: (populate_bt(devs), lbl_bt_msg.set_text(msg if ok else f"Error: {msg}"), False)[2])
                    threading.Thread(target=_w, daemon=True).start()
                b_act.connect("clicked", on_bt)
                acts.append(b_act)
                if dev.paired:
                    b_rm = Gtk.Button(label="Olvidar")
                    b_rm.add_css_class("hpos-pill")
                    def on_rm_bt(_b: Any, d: BluetoothDevice = dev) -> None:
                        def _w() -> None:
                            remove_bluetooth(d.mac)
                            devs = list_bluetooth_devices()
                            GLib.idle_add(lambda: (populate_bt(devs), False)[1])
                        threading.Thread(target=_w, daemon=True).start()
                    b_rm.connect("clicked", on_rm_bt)
                    acts.append(b_rm)
                bt_list_box.append(build_settings_row(dev.name, f"{dev.mac}  •  {state_txt}", acts, divider=(i < len(devices) - 1)))

        def refresh_bt(discover: bool = False) -> None:
            lbl_bt_msg.set_text("Buscando dispositivos cercanos (6s)..." if discover else "Listando dispositivos...")
            def _w() -> None:
                devs = scan_bluetooth_discover(6) if discover else list_bluetooth_devices()
                GLib.idle_add(lambda: (populate_bt(devs), lbl_bt_msg.set_text(f"{len(devs)} dispositivo(s)."), False)[2])
            threading.Thread(target=_w, daemon=True).start()

        b_disc_bt.connect("clicked", lambda _b: refresh_bt(True))
        b_ref_bt.connect("clicked", lambda _b: refresh_bt(False))
        sw_bt.connect("state-set", lambda _s, act: (threading.Thread(target=lambda: set_bluetooth_enabled(bool(act)), daemon=True).start(), False)[1])
        stack.add_named(sc_bt, "bluetooth")

        # ---- 3. NETWORK ----
        sc_net, p_net = make_scrolled_page()
        sec_ni, grp_ni = build_settings_section("INTERFACES DE RED")
        b_ref_net = Gtk.Button(label="Actualizar")
        b_ref_net.add_css_class("hpos-pill")
        grp_ni.append(build_settings_row("Hostname", socket.gethostname(), b_ref_net, "Rd", "#32ade6", divider=True))
        net_if_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        grp_ni.append(net_if_box)
        p_net.append(sec_ni)

        def refresh_ifaces() -> None:
            clear_box(net_if_box)
            ifaces = list_network_interfaces()
            if not ifaces:
                net_if_box.append(build_settings_row("Sin interfaces reportadas por nmcli", "", None, divider=False))
                return
            for i, itf in enumerate(ifaces):
                sub = f"{itf.dev_type}  •  {itf.state}" + (f"  •  {itf.connection}" if itf.connection else "")
                ip_lbl = Gtk.Label(label=itf.ip4 or "—")
                ip_lbl.add_css_class("hpos-status-ok" if itf.state == "connected" else "hpos-subtitle")
                net_if_box.append(build_settings_row(itf.device, sub, ip_lbl, divider=(i < len(ifaces) - 1)))

        b_ref_net.connect("clicked", lambda _b: refresh_ifaces())
        refresh_ifaces()
        stack.add_named(sc_net, "network")

        # ---- 4. SOUND ----
        sc_snd, p_snd = make_scrolled_page()
        sec_out, grp_out = build_settings_section("SALIDA DE AUDIO (PIPEWIRE / WIREPLUMBER)")
        out_vol, out_muted = get_audio_volume("@DEFAULT_AUDIO_SINK@")
        lbl_out_v = Gtk.Label(label="Mudo" if out_muted else f"{out_vol}%")
        sc_out_v = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        sc_out_v.set_size_request(160, -1)
        sc_out_v.set_value(out_vol)
        sc_out_v.connect("value-changed", lambda s: (lbl_out_v.set_text(f"{int(s.get_value())}%"), subprocess.Popen(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{int(s.get_value())}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        b_mute_out = Gtk.Button(label="Silenciar")
        b_mute_out.add_css_class("hpos-pill")
        b_mute_out.connect("clicked", lambda _b: (toggle_audio_mute("@DEFAULT_AUDIO_SINK@"), lbl_out_v.set_text("Mudo" if get_audio_volume("@DEFAULT_AUDIO_SINK@")[1] else f"{get_audio_volume('@DEFAULT_AUDIO_SINK@')[0]}%")))
        b_ref_snd = Gtk.Button(label="Actualizar")
        b_ref_snd.add_css_class("hpos-pill")
        out_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        out_ctrl.append(sc_out_v)
        out_ctrl.append(lbl_out_v)
        out_ctrl.append(b_mute_out)
        out_ctrl.append(b_ref_snd)
        grp_out.append(build_settings_row("Volumen principal", "Realtek ALC236 / HDMI / Bluetooth", out_ctrl, "Sn", "#ff375f", divider=True))
        sinks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        grp_out.append(sinks_box)
        p_snd.append(sec_out)

        sec_in, grp_in = build_settings_section("ENTRADA (MICRÓFONO)")
        in_vol, in_muted = get_audio_volume("@DEFAULT_AUDIO_SOURCE@")
        lbl_in_v = Gtk.Label(label="Mudo" if in_muted else f"{in_vol}%")
        sc_in_v = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        sc_in_v.set_size_request(160, -1)
        sc_in_v.set_value(in_vol)
        sc_in_v.connect("value-changed", lambda s: (lbl_in_v.set_text(f"{int(s.get_value())}%"), subprocess.Popen(["wpctl", "set-volume", "@DEFAULT_AUDIO_SOURCE@", f"{int(s.get_value())}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        b_mute_in = Gtk.Button(label="Silenciar")
        b_mute_in.add_css_class("hpos-pill")
        b_mute_in.connect("clicked", lambda _b: (toggle_audio_mute("@DEFAULT_AUDIO_SOURCE@"), lbl_in_v.set_text("Mudo" if get_audio_volume("@DEFAULT_AUDIO_SOURCE@")[1] else f"{get_audio_volume('@DEFAULT_AUDIO_SOURCE@')[0]}%")))
        in_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        in_ctrl.append(sc_in_v)
        in_ctrl.append(lbl_in_v)
        in_ctrl.append(b_mute_in)
        grp_in.append(build_settings_row("Volumen de entrada", "Micrófono activo", in_ctrl, divider=True))
        sources_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        grp_in.append(sources_box)
        p_snd.append(sec_in)

        def refresh_audio() -> None:
            clear_box(sinks_box)
            clear_box(sources_box)
            sinks, sources = list_audio_devices()
            for i, s in enumerate(sinks):
                btn = Gtk.Button(label="Activa" if s.is_default else "Usar")
                btn.add_css_class("hpos-pill")
                if s.is_default:
                    btn.add_css_class("suggested-action")
                btn.connect("clicked", lambda _b, did=s.dev_id: (set_default_audio_device(did), refresh_audio()))
                sinks_box.append(build_settings_row(s.name, f"ID {s.dev_id}", btn, divider=(i < len(sinks) - 1)))
            for i, src in enumerate(sources):
                btn = Gtk.Button(label="Activo" if src.is_default else "Usar")
                btn.add_css_class("hpos-pill")
                if src.is_default:
                    btn.add_css_class("suggested-action")
                btn.connect("clicked", lambda _b, did=src.dev_id: (set_default_audio_device(did), refresh_audio()))
                sources_box.append(build_settings_row(src.name, f"ID {src.dev_id}", btn, divider=(i < len(sources) - 1)))
            if not sinks:
                sinks_box.append(build_settings_row("Sin salidas detectadas", "Verifica PipeWire/WirePlumber", divider=False))
            if not sources:
                sources_box.append(build_settings_row("Sin entradas detectadas", "", divider=False))

        b_ref_snd.connect("clicked", lambda _b: refresh_audio())
        refresh_audio()
        stack.add_named(sc_snd, "sound")

        # ---- 5. DISPLAY ----
        sc_disp, p_disp = make_scrolled_page()
        sec_dp, grp_dp = build_settings_section("PANTALLA — INTEL UHD (1366×768 @ 60 HZ)")
        mon_info = "1366×768 @ 60 Hz (eDP integrada)"
        mons = HyprlandClient().query_json("monitors")
        if isinstance(mons, list) and mons:
            m0 = mons[0]
            mon_info = f"{m0.get('name', 'eDP-1')} • {m0.get('width', 1366)}×{m0.get('height', 768)} @ {round(float(m0.get('refreshRate', 60)))} Hz"
        grp_dp.append(build_settings_row("Pantalla activa", mon_info, None, "Pt", "#5e5ce6", divider=True))

        br_init = 50
        try:
            c = int(subprocess.check_output(["brightnessctl", "get"], text=True, stderr=subprocess.DEVNULL).strip())
            mx = int(subprocess.check_output(["brightnessctl", "max"], text=True, stderr=subprocess.DEVNULL).strip())
            if mx > 0:
                br_init = max(5, min(100, int(round((c / mx) * 100))))
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        lbl_br = Gtk.Label(label=f"{br_init}%")
        sc_br = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 5)
        sc_br.set_size_request(190, -1)
        sc_br.set_value(br_init)
        sc_br.connect("value-changed", lambda s: (lbl_br.set_text(f"{int(s.get_value())}%"), subprocess.Popen(["brightnessctl", "set", f"{int(s.get_value())}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        br_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        br_box.append(sc_br)
        br_box.append(lbl_br)
        grp_dp.append(build_settings_row("Brillo", "Control de retroiluminación eDP", br_box, divider=True))

        ns_temp = int(cfg.get("display", {}).get("night_shift_temp", 4000))
        sw_night = Gtk.Switch()
        sw_night.set_active(is_night_shift_enabled() or bool(cfg.get("display", {}).get("night_shift", False)))
        lbl_nst = Gtk.Label(label=f"{ns_temp}K")
        sc_nst = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 3000, 5500, 100)
        sc_nst.set_size_request(140, -1)
        sc_nst.set_value(ns_temp)
        sc_nst.connect("value-changed", lambda s: (lbl_nst.set_text(f"{int(s.get_value())}K"), update_user_state("display", {"night_shift_temp": int(s.get_value())})))
        sw_night.connect("state-set", lambda _s, act: (threading.Thread(target=lambda: set_night_shift(bool(act), temp_k=int(sc_nst.get_value())), daemon=True).start(), False)[1])
        ns_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ns_box.append(sc_nst)
        ns_box.append(lbl_nst)
        ns_box.append(sw_night)
        grp_dp.append(build_settings_row("Night Shift", "Filtro de luz cálida (gammastep)", ns_box, divider=True))

        b_psr = Gtk.Button(label="Desactivar PSR")
        b_psr.add_css_class("hpos-pill")
        b_psr.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--psr-toggle", "off"]))
        grp_dp.append(build_settings_row("Intel Panel Self Refresh (PSR)", "Desactiva solo si notas parpadeo", b_psr, divider=False))
        p_disp.append(sec_dp)
        stack.add_named(sc_disp, "display")

        # ---- 6. APPEARANCE & WALLPAPER ----
        sc_app, p_app = make_scrolled_page()
        sec_th, grp_th = build_settings_section("TEMA Y COLOR DE ÉNFASIS")
        theme_row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        theme_btns: dict[str, Gtk.Button] = {}
        lbl_app_msg = Gtk.Label(label="", xalign=0)
        lbl_app_msg.add_css_class("hpos-subtitle")

        def on_theme_sel(_b: Any, tk: str) -> None:
            for k, btn in theme_btns.items():
                btn.add_css_class("suggested-action") if k == tk else btn.remove_css_class("suggested-action")
            apply_theme(tk)
            setup_hpos_theme(theme=tk)
            lbl_app_msg.set_text(f"✓ Tema '{tk}' aplicado en vivo.")

        for tk, tl in (("dark", "Modo Oscuro"), ("light", "Modo Claro")):
            b = Gtk.Button(label=tl)
            b.add_css_class("hpos-pill")
            if active_theme == tk:
                b.add_css_class("suggested-action")
            b.connect("clicked", on_theme_sel, tk)
            theme_btns[tk] = b
            theme_row_box.append(b)
        grp_th.append(build_settings_row("Apariencia", "Cambia todo el escritorio GTK3/GTK4 y Dock", theme_row_box, "Ap", "#bf5af2", divider=True))

        sw_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        swatch_btns: dict[str, Gtk.Button] = {}

        def on_accent_sel(_b: Any, ak: str) -> None:
            for k, btn in swatch_btns.items():
                btn.add_css_class("hpos-swatch-active") if k == ak else btn.remove_css_class("hpos-swatch-active")
            cur_t = load_config().get("display", {}).get("theme", "dark")
            apply_theme(cur_t, accent=ak, restart_shell=False)
            setup_hpos_theme(theme=cur_t, accent=ak)
            lbl_app_msg.set_text(f"✓ Color de énfasis: {ak}.")

        for ak, ahex in ACCENT_COLORS.items():
            sb = Gtk.Button()
            sb.add_css_class("hpos-swatch")
            if ak == active_accent:
                sb.add_css_class("hpos-swatch-active")
            sb.set_tooltip_text(ak.capitalize())
            pr = Gtk.CssProvider()
            css_sw = f".sw-{ak} {{ background-color: {ahex}; }}".encode("utf-8")
            try:
                pr.load_from_data(css_sw)
            except TypeError:
                pr.load_from_string(css_sw.decode("utf-8"))
            sb.add_css_class(f"sw-{ak}")
            sb.get_style_context().add_provider(pr, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
            sb.connect("clicked", on_accent_sel, ak)
            swatch_btns[ak] = sb
            sw_box.append(sb)
        grp_th.append(build_settings_row("Color de énfasis", "Estilo macOS para botones, selecciones y toggles", sw_box, divider=False))
        p_app.append(sec_th)

        sec_wp, grp_wp = build_settings_section("FONDOS DE PANTALLA (1366×768)")
        wp_cur = str(cfg.get("display", {}).get("wallpaper", "sequoia"))
        wp_btns: dict[str, Gtk.Button] = {}
        wp_items = list(WALLPAPER_PRESETS.items())
        for i, (wp_key, wp_meta) in enumerate(wp_items):
            b_wp = Gtk.Button(label="Activo" if wp_key == wp_cur else "Aplicar")
            b_wp.add_css_class("hpos-pill")
            if wp_key == wp_cur:
                b_wp.add_css_class("suggested-action")
            wp_btns[wp_key] = b_wp

            def on_wp(_b: Any, wk: str = wp_key, wl: str = wp_meta["label"]) -> None:
                for k, wb in wp_btns.items():
                    if k == wk:
                        wb.set_label("Activo")
                        wb.add_css_class("suggested-action")
                    else:
                        wb.set_label("Aplicar")
                        wb.remove_css_class("suggested-action")
                lbl_app_msg.set_text(f"Generando fondo '{wl}'...")
                threading.Thread(
                    target=lambda: (apply_wallpaper(wk), GLib.idle_add(lambda: (lbl_app_msg.set_text(f"✓ Fondo aplicado: {wl}"), False)[1])),
                    daemon=True,
                ).start()
            b_wp.connect("clicked", on_wp)
            grp_wp.append(build_settings_row(wp_meta["label"], f"Preset {wp_key} (nativo 1366×768)", b_wp, "●", wp_meta["swatch"], divider=(i < len(wp_items) - 1)))
        p_app.append(sec_wp)
        p_app.append(lbl_app_msg)
        stack.add_named(sc_app, "appearance")

        # ---- 7. DESKTOP & DOCK ----
        sc_dock, p_dock = make_scrolled_page()
        sec_dk, grp_dk = build_settings_section("ESCRITORIO Y DOCK")
        dock_cfg = cfg.get("dock", {})
        cur_sz = int(dock_cfg.get("icon_size", 38))
        lbl_dksz = Gtk.Label(label=f"{cur_sz}px")
        sc_dksz = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 32, 46, 2)
        sc_dksz.set_size_request(180, -1)
        sc_dksz.set_value(cur_sz)
        sc_dksz.connect("value-changed", lambda s: lbl_dksz.set_text(f"{int(s.get_value())}px"))
        dksz_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dksz_box.append(sc_dksz)
        dksz_box.append(lbl_dksz)
        grp_dk.append(build_settings_row("Tamaño de iconos", "Ajusta el Dock inferior", dksz_box, "Dk", "#5856d6", divider=True))

        sw_dklbl = Gtk.Switch()
        sw_dklbl.set_active(bool(dock_cfg.get("show_labels", False)))
        grp_dk.append(build_settings_row("Mostrar etiquetas bajo iconos", "Por defecto oculto (estilo macOS limpio)", sw_dklbl, divider=True))

        lbl_dk_msg = Gtk.Label(label="", xalign=0)
        lbl_dk_msg.add_css_class("hpos-subtitle")
        b_apply_dk = Gtk.Button(label="Aplicar y reiniciar Dock")
        b_apply_dk.add_css_class("hpos-pill")
        b_apply_dk.add_css_class("suggested-action")
        def on_apply_dk(_b: Any) -> None:
            update_user_state("dock", {"icon_size": int(sc_dksz.get_value()), "show_labels": bool(sw_dklbl.get_active())})
            subprocess.run(["pkill", "-f", "hpos_dock.py"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            subprocess.Popen(["/usr/local/bin/hpos-dock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            lbl_dk_msg.set_text("✓ Dock actualizado.")
        b_apply_dk.connect("clicked", on_apply_dk)
        grp_dk.append(build_settings_row("Recargar Dock", "Aplica tamaño y etiquetas al instante", b_apply_dk, divider=False))
        p_dock.append(sec_dk)
        p_dock.append(lbl_dk_msg)
        stack.add_named(sc_dock, "dock")

        # ---- 8. BATTERY & POWER ----
        sc_bat, p_bat = make_scrolled_page()
        gov = PowerGovernor()
        st = gov.get_status(cfg)
        sec_bt, grp_bt_p = build_settings_section("BATERÍA Y ENERGÍA — I3-10110U RAPL/EPP")

        bat_prog = Gtk.ProgressBar()
        bat_prog.set_size_request(180, -1)
        bat_info_lbl = Gtk.Label(label="", xalign=0)
        bat_info_lbl.add_css_class("hpos-subtitle")

        def update_bat_ui(cur_st: dict[str, Any]) -> None:
            bat = cur_st["battery"]
            pct_val = bat["capacity_pct"] if bat["capacity_pct"] is not None else 0
            bat_prog.set_fraction(max(0.0, min(1.0, pct_val / 100.0)))
            pwr = _format_power(bat["power_watts"], bool(bat.get("on_ac")), str(bat["status"]))
            est = _format_hours(bat["estimated_hours"], str(bat["status"]))
            health = f"{bat['health_pct']:.1f}%" if bat.get("health_pct") is not None else "~85%"
            bat_info_lbl.set_text(f"{pct_val}% • {bat['status']} • {pwr} • Est.: {est} • Salud: {health}")

        update_bat_ui(st)
        b_ref_bat = Gtk.Button(label="Actualizar")
        b_ref_bat.add_css_class("hpos-pill")
        b_ref_bat.connect("clicked", lambda _b: update_bat_ui(gov.get_status(load_config())))
        bat_r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bat_r.append(bat_prog)
        bat_r.append(b_ref_bat)
        grp_bt_p.append(build_settings_row("Estado de batería", "", bat_r, "Bt", "#30d158", divider=True))
        grp_bt_p.append(build_settings_row("Telemetría", "", bat_info_lbl, divider=True))

        mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mode_btns: dict[str, Gtk.Button] = {}
        lbl_bat_msg = Gtk.Label(label="", xalign=0)
        lbl_bat_msg.add_css_class("hpos-subtitle")

        def on_mode(_b: Any, mk: str) -> None:
            for k, btn in mode_btns.items():
                btn.add_css_class("suggested-action") if k == mk else btn.remove_css_class("suggested-action")
            subprocess.Popen(["hpos-power", "--mode", mk], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            lbl_bat_msg.set_text(f"✓ Perfil '{mk}' aplicado vía hpos-powerd.")
        for mk, ml in (("eco", "Eco 7W"), ("balanced", "Bal 10W"), ("performance", "Perf 15W"), ("auto", "Auto")):
            btn = Gtk.Button(label=ml)
            btn.add_css_class("hpos-pill")
            if st["configured_mode"] == mk:
                btn.add_css_class("suggested-action")
            btn.connect("clicked", on_mode, mk)
            mode_btns[mk] = btn
            mode_row.append(btn)
        grp_bt_p.append(build_settings_row("Perfil energético", "Ajusta PL1/PL2, HWP EPP y blur", mode_row, divider=True))
        grp_bt_p.append(build_settings_row("Safe Sleep", "ACPI S3 Deep Sleep → Hibernación automática tras 2 h", None, divider=False))
        p_bat.append(sec_bt)
        p_bat.append(lbl_bat_msg)
        stack.add_named(sc_bat, "battery")

        # ---- 9. APP NAP & OPTIMIZER ----
        sc_nap, p_nap = make_scrolled_page()
        nap_counts = _read_appnap_counts()
        sec_ns, grp_ns = build_settings_section("ESTADO DE APP NAP (CGROUPS V2)")
        summary_txt = (
            f"Activas: {nap_counts.get('ACTIVE', 0)}  •  "
            f"En siesta: {nap_counts.get('NAPPING', 0)}  •  "
            f"Congeladas: {nap_counts.get('FROZEN', 0)}  •  "
            f"Exentas: {nap_counts.get('EXEMPT', 0)}"
        )
        grp_ns.append(build_settings_row("hpos-appnapd", summary_txt, None, "AN", "#ff9f0a", divider=False))
        p_nap.append(sec_ns)

        sec_al, grp_al = build_settings_section("OPTIMIZADOR DE APLICACIONES")
        apps_found = scan_apps(filter_clutter=True)
        for i, a in enumerate(apps_found[:25]):
            btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            if a.status != "optimized":
                bo = Gtk.Button(label="Optimizar")
                bo.add_css_class("hpos-pill")
                bo.connect("clicked", lambda _b, aid=a.app_id: optimize_app(aid))
                btns.append(bo)
            elif a.profile_id != "hpos-native":
                br = Gtk.Button(label="Revertir")
                br.add_css_class("hpos-pill")
                br.connect("clicked", lambda _b, aid=a.app_id: revert_app(aid))
                btns.append(br)
            else:
                tag = Gtk.Label(label="Nativa hpOS")
                tag.add_css_class("hpos-status-ok")
                btns.append(tag)
            if a.profile_id != "hpos-native":
                bag = Gtk.Button(label="Antigravity")
                bag.add_css_class("hpos-pill")
                bag.connect("clicked", lambda _b, aid=a.app_id: export_antigravity_brief(aid))
                btns.append(bag)
            grp_al.append(build_settings_row(a.name, f"{a.toolkit}  •  {a.status}", btns, divider=(i < min(len(apps_found), 25) - 1)))
        p_nap.append(sec_al)
        stack.add_named(sc_nap, "appnap")

        # ---- 10. TRACKPAD & KEYBOARD ----
        sc_tp, p_tp = make_scrolled_page()
        tp_cfg = dict(cfg.get("trackpad", {}))
        kb_cur = str(cfg.get("keyboard", {}).get("layout", "es,us"))
        sec_tp, grp_tp = build_settings_section("TRACKPAD ELAN0709 (I2C PRECISION)")
        sw_nat = Gtk.Switch()
        sw_nat.set_active(bool(tp_cfg.get("natural_scroll", True)))
        grp_tp.append(build_settings_row("Desplazamiento natural", "Dirección estilo macOS", sw_nat, "Tk", "#8e8e93", divider=True))
        sw_tap = Gtk.Switch()
        sw_tap.set_active(bool(tp_cfg.get("tap_to_click", True)))
        grp_tp.append(build_settings_row("Tocar para hacer clic", "Tap-to-click con 1 dedo", sw_tap, divider=True))
        sw_dwt = Gtk.Switch()
        sw_dwt.set_active(bool(tp_cfg.get("disable_while_typing", True)))
        grp_tp.append(build_settings_row("Desactivar al escribir", "Evita toques accidentales", sw_dwt, divider=True))

        sens_v = float(tp_cfg.get("sensitivity", 0.15))
        lbl_sv = Gtk.Label(label=f"{sens_v:.2f}")
        sc_sens = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -0.5, 0.8, 0.05)
        sc_sens.set_size_request(180, -1)
        sc_sens.set_value(sens_v)
        sc_sens.connect("value-changed", lambda s: lbl_sv.set_text(f"{s.get_value():.2f}"))
        sbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sbox.append(sc_sens)
        sbox.append(lbl_sv)
        grp_tp.append(build_settings_row("Sensibilidad", "Velocidad del puntero", sbox, divider=True))

        scr_v = float(tp_cfg.get("scroll_factor", 0.6))
        lbl_scr = Gtk.Label(label=f"{scr_v:.2f}")
        sc_scr = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.2, 1.5, 0.05)
        sc_scr.set_size_request(180, -1)
        sc_scr.set_value(scr_v)
        sc_scr.connect("value-changed", lambda s: lbl_scr.set_text(f"{s.get_value():.2f}"))
        scrb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        scrb.append(sc_scr)
        scrb.append(lbl_scr)
        grp_tp.append(build_settings_row("Velocidad de scroll", "Desplazamiento con 2 dedos", scrb, divider=False))
        p_tp.append(sec_tp)

        sec_kb, grp_kb = build_settings_section("TECLADO")
        dd_kb = Gtk.DropDown.new_from_strings(KB_LAYOUTS)
        dd_kb.set_selected(KB_LAYOUTS.index(kb_cur) if kb_cur in KB_LAYOUTS else 0)
        grp_kb.append(build_settings_row("Distribución", "Idiomas de teclado en Hyprland", dd_kb, divider=True))
        lbl_tp_msg = Gtk.Label(label="Gestos 1:1: 3 o 4 dedos izq/der = cambiar espacio", xalign=0)
        lbl_tp_msg.add_css_class("hpos-subtitle")
        b_save_tp = Gtk.Button(label="Guardar y recargar Hyprland")
        b_save_tp.add_css_class("hpos-pill")
        b_save_tp.add_css_class("suggested-action")
        b_save_tp.connect(
            "clicked",
            lambda _b: (
                save_trackpad_settings(
                    {
                        **tp_cfg,
                        "natural_scroll": bool(sw_nat.get_active()),
                        "tap_to_click": bool(sw_tap.get_active()),
                        "disable_while_typing": bool(sw_dwt.get_active()),
                        "sensitivity": round(float(sc_sens.get_value()), 2),
                        "scroll_factor": round(float(sc_scr.get_value()), 2),
                    },
                    kb_layout=KB_LAYOUTS[dd_kb.get_selected()],
                ),
                lbl_tp_msg.set_text("✓ Guardado y Hyprland recargado."),
            ),
        )
        grp_kb.append(build_settings_row("Aplicar cambios", "", b_save_tp, divider=False))
        p_tp.append(sec_kb)
        p_tp.append(lbl_tp_msg)
        stack.add_named(sc_tp, "input")

        # ---- 11. STORAGE & DATE/TIME ----
        sc_st, p_st = make_scrolled_page()
        sec_ram, grp_ram = build_settings_section("MEMORIA Y ZRAM")
        mem = read_memory_info()
        zram = read_zram_status()
        ram_bar = Gtk.ProgressBar()
        ram_bar.set_size_request(180, -1)
        ram_bar.set_fraction(max(0.0, min(1.0, mem["used_pct"] / 100.0)))
        grp_ram.append(build_settings_row("RAM en uso", f"{mem['used_mb']:.0f} / {mem['total_mb']:.0f} MB ({mem['used_pct']:.0f}%)", ram_bar, "Al", "#64d2ff", divider=True))
        grp_ram.append(build_settings_row("zram zstd", f"{zram.disksize_mb:.0f} MB • ratio {zram.compression_ratio or 'N/A'}x", None, divider=False))
        p_st.append(sec_ram)

        sec_dk_u, grp_dk_u = build_settings_section("ALMACENAMIENTO")
        disks = list_disk_usage()
        for i, d in enumerate(disks[:8]):
            pb = Gtk.ProgressBar()
            pb.set_size_request(160, -1)
            pb.set_fraction(max(0.0, min(1.0, d.pct / 100.0)))
            grp_dk_u.append(build_settings_row(d.mount, f"{d.device}  •  {d.used} / {d.size} ({d.avail} libre)", pb, divider=(i < min(len(disks), 8) - 1)))
        p_st.append(sec_dk_u)

        sec_tz, grp_tz = build_settings_section("FECHA Y ZONA HORARIA")
        cur_tz = get_timezone()
        dd_tz = Gtk.DropDown.new_from_strings(TIMEZONES)
        dd_tz.set_selected(TIMEZONES.index(cur_tz) if cur_tz in TIMEZONES else 0)
        lbl_tz_msg = Gtk.Label(label=f"Zona actual: {cur_tz}", xalign=0)
        lbl_tz_msg.add_css_class("hpos-subtitle")
        b_tz = Gtk.Button(label="Aplicar")
        b_tz.add_css_class("hpos-pill")
        def on_set_tz(_b: Any) -> None:
            chosen_tz = TIMEZONES[dd_tz.get_selected()]
            lbl_tz_msg.set_text(f"Aplicando zona horaria {chosen_tz}...")
            def _w() -> None:
                _ok, msg = set_timezone(chosen_tz)
                GLib.idle_add(lambda: (lbl_tz_msg.set_text(msg), False)[1])
            threading.Thread(target=_w, daemon=True).start()

        b_tz.connect("clicked", on_set_tz)
        tz_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tz_box.append(dd_tz)
        tz_box.append(b_tz)
        grp_tz.append(build_settings_row("Zona horaria", "", tz_box, divider=False))
        p_st.append(sec_tz)
        p_st.append(lbl_tz_msg)
        stack.add_named(sc_st, "storage")

        # ---- 12. ABOUT THIS HP + VISUAL DOCTOR ----
        sc_ab, p_ab = make_scrolled_page()
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        hero.add_css_class("hpos-hero")
        hero.set_halign(Gtk.Align.FILL)
        logo = load_app_icon("hpos-welcome", size=68)
        logo.set_halign(Gtk.Align.CENTER)
        t_hp = Gtk.Label(label="HP Laptop 15-dw1xxx")
        t_hp.add_css_class("hpos-title")
        s_hp = Gtk.Label(label="hpOS 2.0  •  Arch Linux + Hyprland 0.57+ Wayland")
        s_hp.add_css_class("hpos-subtitle")
        hero.append(logo)
        hero.append(t_hp)
        hero.append(s_hp)
        p_ab.append(hero)

        cpu = read_cpu_status()
        sec_sp, grp_sp = build_settings_section("ESPECIFICACIONES")
        specs = [
            ("Procesador", f"Intel Core i3-10110U ({cpu.freq_mhz or '--'} MHz, {cpu.temp_celsius or '--'} °C)"),
            ("Gráficos", "Intel UHD Graphics (8086:9B41) • VA-API iHD"),
            ("Memoria", f"4 GB DDR4-2667 + zram zstd ({zram.disksize_mb:.0f} MB)"),
            ("Almacenamiento", "KIOXIA 256 GB NVMe (Btrfs zstd:1 + APST)"),
            ("Conectividad", "Realtek RTL8821CE Wi-Fi ac + Bluetooth 4.2"),
        ]
        for i, (k, v) in enumerate(specs):
            vl = Gtk.Label(label=v)
            vl.add_css_class("hpos-subtitle")
            grp_sp.append(build_settings_row(k, "", vl, divider=(i < len(specs) - 1)))
        p_ab.append(sec_sp)

        audit = run_audit()
        sec_doc, grp_doc = build_settings_section(f"DIAGNÓSTICO HPÓS DOCTOR — {audit['score_pct']}%")
        b_doc = Gtk.Button(label="Abrir en Terminal")
        b_doc.add_css_class("hpos-pill")
        b_doc.connect("clicked", lambda _b: subprocess.Popen(["foot", "-e", "sh", "-c", "hpos-doctor; read -p 'Enter para cerrar...' _"]))
        grp_doc.append(build_settings_row("Puntuación de optimización", f"{audit['score_pct']}% de verificaciones en verde", b_doc, "HP", "#30d158", divider=True))
        checks = audit["checks"]
        for i, ck in enumerate(checks):
            st_lbl = Gtk.Label(label={"ok": "OK", "warn": "Aviso", "fail": "Fallo"}.get(ck["status"], "Info"))
            st_lbl.add_css_class({"ok": "hpos-status-ok", "warn": "hpos-status-warn", "fail": "hpos-status-warn"}.get(ck["status"], "hpos-status-info"))
            grp_doc.append(build_settings_row(ck["label"], ck["value"], st_lbl, divider=(i < len(checks) - 1)))
        p_ab.append(sec_doc)
        stack.add_named(sc_ab, "about")

        # Wire sidebar selection
        def on_row(_lb: Any, row: Any) -> None:
            if row is None:
                return
            pid = SETTINGS_PAGES[row.get_index()][0]
            stack.set_visible_child_name(pid)
            if pid == "wifi" and not wifi_list_box.get_first_child():
                refresh_wifi(rescan=False)
            elif pid == "bluetooth" and not bt_list_box.get_first_child():
                refresh_bt(discover=False)
            elif pid == "sound":
                refresh_audio()
            elif pid == "network":
                refresh_ifaces()

        sidebar.connect("row-selected", on_row)
        initial_idx = next((i for i, (k, _, _, _) in enumerate(SETTINGS_PAGES) if k == initial_page), 7)
        sidebar.select_row(sidebar.get_row_at_index(initial_idx))

        body.append(sidebar_pane)
        body.append(stack)
        outer.append(body)
        win.set_child(outer)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


def main(argv: list[str] | None = None) -> int:
    choices = [p[0] for p in SETTINGS_PAGES] + list(PAGE_ALIASES.keys())
    parser = argparse.ArgumentParser(prog="hpos-settings", description="hpOS System Settings v2.0")
    parser.add_argument("--page", default="battery", choices=choices)
    parser.add_argument("--set-theme", choices=["dark", "light"])
    args = parser.parse_args(argv)

    if args.set_theme:
        apply_theme(args.set_theme)
        print(f"hpOS tema actualizado a: {args.set_theme}")
        return 0

    return _launch_gtk(initial_page=args.page)


if __name__ == "__main__":
    raise SystemExit(main())
