#!/usr/bin/env python3
"""hpOS System Settings — macOS-inspired minimalist GTK4 control panel."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import get_runtime_dir, load_config, update_user_state
from hpos_common.hardware import read_battery_status, read_cpu_status, read_zram_status
from hpos_common.hyprland import HyprlandClient
from optimizer.hpos_opt import export_antigravity_brief, optimize_app, revert_app, scan_apps


def render_trackpad_conf(trackpad_cfg: dict[str, Any]) -> str:
    """Generate ~/.config/hypr/hpos_input.lua from trackpad settings (Hyprland 0.57+ Lua)."""
    nat = "true" if trackpad_cfg.get("natural_scroll", True) else "false"
    tap = "true" if trackpad_cfg.get("tap_to_click", True) else "false"
    dwt = "true" if trackpad_cfg.get("disable_while_typing", True) else "false"
    sens = float(trackpad_cfg.get("sensitivity", 0.15))
    scroll = float(trackpad_cfg.get("scroll_factor", 0.6))
    return (
        "-- hpOS v1.2 — ELAN0709 I2C Precision Touchpad & 1:1 Wayland Gestures (Hyprland 0.57+ Lua)\n"
        "pcall(hl.config, {\n"
        "    input = {\n"
        '        kb_layout    = "es,us",\n'
        "        follow_mouse = 1,\n"
        f"        sensitivity  = {sens:.2f},\n"
        "        touchpad = {\n"
        f"            natural_scroll       = {nat},\n"
        f'            ["tap-to-click"]     = {tap},\n'
        "            drag_lock            = false,\n"
        f"            disable_while_typing = {dwt},\n"
        f"            scroll_factor        = {scroll:.2f},\n"
        "        },\n"
        "    },\n"
        "})\n\n"
        'pcall(hl.gesture, { fingers = 3, direction = "horizontal", action = "workspace" })\n'
        'pcall(hl.gesture, { fingers = 4, direction = "horizontal", action = "workspace" })\n'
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
    from gi.repository import Gdk, Gtk

    cfg = load_config()
    theme = cfg.get("display", {}).get("theme", "dark")
    css_file = Path(__file__).resolve().parent / "styles" / f"hpos-{theme}.css"

    app = Gtk.Application(application_id="org.hpos.Settings")

    def on_activate(gtk_app: Gtk.Application) -> None:
        if css_file.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_file))
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        win = Gtk.ApplicationWindow(application=gtk_app, title="Ajustes del Sistema — hpOS")
        win.set_default_size(860, 560)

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

        # Panel 1: Battery & Power
        p_bat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        p_bat.set_margin_top(18); p_bat.set_margin_start(20); p_bat.set_margin_end(20)
        gov = PowerGovernor()
        st = gov.get_status(cfg)
        bat = st["battery"]
        bat_info = Gtk.Label(
            label=(
                f"Carga: {bat['capacity_pct']}%  •  Estado: {bat['status']}  •  "
                f"Consumo: {bat['power_watts']} W  •  Est.: {bat['estimated_hours']} h"
            ),
            xalign=0,
        )
        mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for m_key, m_lbl in [("eco", "Ahorro (7W)"), ("balanced", "Equilibrado (10W)"), ("performance", "Rendimiento (15W)"), ("auto", "Auto")]:
            btn = Gtk.Button(label=m_lbl)
            btn.add_css_class("hpos-pill")
            if st["configured_mode"] == m_key:
                btn.add_css_class("suggested-action")
            btn.connect("clicked", lambda _b, mk=m_key: subprocess.Popen(["hpos-power", "--mode", mk]))
            mode_row.append(btn)
        bat_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bat_body.append(bat_info)
        bat_body.append(mode_row)
        p_bat.append(wrap_card("Batería y Energía", "Intel i3-10110U RAPL/EPP • Safe Sleep S3 → Hibernate 2h", bat_body))
        stack.add_named(p_bat, "battery")

        # Panel 2: App Nap & Optimizer
        p_nap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        p_nap.set_margin_top(18); p_nap.set_margin_start(20); p_nap.set_margin_end(20)
        nap_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        apps_found = scan_apps()
        for a in apps_found[:12]:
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
        p_nap.append(wrap_card("App Nap y Optimizador de Terceros", "Perfiles Wayland/VA-API + cgroups v2 + exportación Antigravity", nap_list))
        stack.add_named(p_nap, "appnap")

        # Panel 3: Trackpad & Gestures
        p_tp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        p_tp.set_margin_top(18); p_tp.set_margin_start(20); p_tp.set_margin_end(20)
        tp_cfg = dict(cfg.get("trackpad", {}))
        tp_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sw_nat = Gtk.CheckButton(label="Desplazamiento natural (estilo macOS)")
        sw_nat.set_active(bool(tp_cfg.get("natural_scroll", True)))
        sw_tap = Gtk.CheckButton(label="Tocar para hacer clic (tap-to-click)")
        sw_tap.set_active(bool(tp_cfg.get("tap_to_click", True)))
        sw_dwt = Gtk.CheckButton(label="Desactivar mientras escribo")
        sw_dwt.set_active(bool(tp_cfg.get("disable_while_typing", True)))
        btn_save_tp = Gtk.Button(label="Guardar y recargar Hyprland")
        btn_save_tp.add_css_class("hpos-pill")
        btn_save_tp.add_css_class("suggested-action")
        btn_save_tp.connect(
            "clicked",
            lambda _b: save_trackpad_settings({
                **tp_cfg,
                "natural_scroll": sw_nat.get_active(),
                "tap_to_click": sw_tap.get_active(),
                "disable_while_typing": sw_dwt.get_active(),
            }),
        )
        tp_body.append(sw_nat); tp_body.append(sw_tap); tp_body.append(sw_dwt)
        tp_body.append(Gtk.Label(label="Gestos 1:1: 3 dedos izq/der = cambiar espacio de trabajo", xalign=0))
        tp_body.append(btn_save_tp)
        p_tp.append(wrap_card("Trackpad ELAN0709 (I2C Precision)", "Gestos multitáctiles nativos en Wayland", tp_body))
        stack.add_named(p_tp, "trackpad")

        # Panel 4: Display & Animations
        p_disp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        p_disp.set_margin_top(18); p_disp.set_margin_start(20); p_disp.set_margin_end(20)
        disp_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        theme_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for t_key, t_lbl in [("dark", "Modo Oscuro"), ("light", "Modo Claro")]:
            b = Gtk.Button(label=t_lbl)
            b.add_css_class("hpos-pill")
            b.connect("clicked", lambda _b, tk=t_key: update_user_state("display", {"theme": tk}))
            theme_row.append(b)
        psr_btn = Gtk.Button(label="Alternar Intel PSR (si hay parpadeo)")
        psr_btn.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--psr-toggle", "off"]))
        disp_body.append(theme_row)
        disp_body.append(psr_btn)
        p_disp.append(wrap_card("Pantalla y Animaciones (1366×768 @ 60 Hz)", "Intel UHD i915 con FBC, PSR, DC5/DC6 y GuC/HuC", disp_body))
        stack.add_named(p_disp, "display")

        # Panel 5: Network & Bluetooth
        p_net = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        p_net.set_margin_top(18); p_net.set_margin_start(20); p_net.set_margin_end(20)
        net_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        net_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_eff = Gtk.Button(label="RTL8821CE Eficiencia (ASPM/LPS ON)")
        b_stb = Gtk.Button(label="RTL8821CE Estabilidad (ASPM/LPS OFF)")
        b_eff.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--wifi-safe-mode", "off"]))
        b_stb.connect("clicked", lambda _b: subprocess.Popen(["pkexec", "hpos-doctor", "--wifi-safe-mode", "on"]))
        net_row.append(b_eff); net_row.append(b_stb)
        net_body.append(net_row)
        p_net.append(wrap_card("Red y Bluetooth", "Realtek RTL8821CE (10EC:C821) + BT 4.2", net_body))
        stack.add_named(p_net, "network")

        # Panel 6: About
        p_about = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        p_about.set_margin_top(18); p_about.set_margin_start(20); p_about.set_margin_end(20)
        zram = read_zram_status()
        cpu = read_cpu_status()
        about_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for line in [
            "HP Laptop 15-dw1xxx  •  hpOS 1.0 (Arch Linux + Hyprland)",
            f"CPU: Intel Core i3-10110U ({cpu.freq_mhz or '--'} MHz, {cpu.temp_celsius or '--'} °C)",
            "GPU: Intel UHD Graphics (8086:9B41) — 1366×768 @ 60 Hz",
            f"RAM: 4 GB DDR4-2667 + zram zstd ({zram.disksize_mb} MB, ratio {zram.compression_ratio or 'N/A'}x)",
            "Almacenamiento: KIOXIA 256 GB NVMe (Btrfs zstd:1 + APST)",
        ]:
            about_body.append(Gtk.Label(label=line, xalign=0))
        b_doc = Gtk.Button(label="Ejecutar hpOS Doctor")
        b_doc.add_css_class("hpos-pill")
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
        update_user_state("display", {"theme": args.set_theme})
        print(f"hpOS tema actualizado a: {args.set_theme}")
        return 0

    return _launch_gtk(initial_page=args.page)


if __name__ == "__main__":
    raise SystemExit(main())
