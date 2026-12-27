#!/usr/bin/env python3
"""hpOS Studio (org.hpos.Studio) — Minimalist Libadwaita companion for HP Laptop 15-dw1xxx."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import load_config
from hpos_common.hardware import read_zram_status
from optimizer.hpos_opt import export_antigravity_brief, optimize_app, revert_app, scan_apps
from tools.hpos_doctor import run_audit
from tools.hpos_wallpaper import WALLPAPER_PRESETS, apply_wallpaper


def format_power_text(watts: float | None, on_ac: bool, status: str) -> str:
    if watts is not None and watts > 0:
        return f"{watts:.1f} W"
    if on_ac and str(status).lower() == "full":
        return "En corriente"
    return "—"


def format_hours_text(hours: float | None, status: str) -> str:
    if hours is None:
        return "Completa" if str(status).lower() == "full" else "—"
    h = int(hours)
    m = int(round((hours - h) * 60))
    return f"{h}h {m:02d}m"


def _spawn_clean(cmd: list[str]) -> None:
    env = os.environ.copy()
    env.pop("LD_PRELOAD", None)
    subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=env,
    )


def _launch_ui() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk

    try:
        gi.require_version("Adw", "1")
        from gi.repository import Adw
        has_adw = True
    except (ValueError, ImportError):
        has_adw = False

    if not has_adw:
        from ui.hpos_settings import main as legacy_main
        return legacy_main(["--page", "battery"])

    app = Adw.Application(application_id="org.hpos.Studio")

    def on_activate(gtk_app: Any) -> None:
        win = Adw.ApplicationWindow(application=gtk_app, title="hpOS Studio")
        win.set_default_size(680, 520)

        toolbar_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher()
        switcher.set_stack(stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)
        toolbar_view.add_top_bar(header)

        toast_overlay = Adw.ToastOverlay()
        toolbar_view.set_content(toast_overlay)
        toast_overlay.set_child(stack)

        def notify(msg: str) -> None:
            toast_overlay.add_toast(Adw.Toast.new(msg))

        gov = PowerGovernor()

        # ---- TAB 1: ENERGÍA ----
        page_pwr = Adw.PreferencesPage()
        grp_bat = Adw.PreferencesGroup(title="Batería", description="HP Laptop 15-dw1xxx • PABAS0241231")

        row_bat = Adw.ActionRow(title="Carga actual")
        pb_bat = Gtk.ProgressBar()
        pb_bat.set_valign(Gtk.Align.CENTER)
        pb_bat.set_size_request(140, -1)
        row_bat.add_suffix(pb_bat)
        grp_bat.add(row_bat)

        row_pwr = Adw.ActionRow(title="Consumo / Autonomía")
        b_ref_bat = Gtk.Button(icon_name="view-refresh-symbolic")
        b_ref_bat.set_valign(Gtk.Align.CENTER)
        b_ref_bat.add_css_class("flat")
        row_pwr.add_suffix(b_ref_bat)
        grp_bat.add(row_pwr)

        def refresh_bat() -> None:
            st = gov.get_status(load_config())
            bat = st["battery"]
            pct = bat.get("capacity_pct") or 0
            pb_bat.set_fraction(max(0.0, min(1.0, pct / 100.0)))
            health = f" • Salud {bat['health_pct']:.0f}%" if bat.get("health_pct") else ""
            row_bat.set_subtitle(f"{pct}% • {bat['status']}{health}")
            pwr_s = format_power_text(bat.get("power_watts"), bool(bat.get("on_ac")), str(bat["status"]))
            est_s = format_hours_text(bat.get("estimated_hours"), str(bat["status"]))
            row_pwr.set_subtitle(f"Consumo: {pwr_s} • Est.: {est_s}")

        b_ref_bat.connect("clicked", lambda _b: refresh_bat())
        refresh_bat()
        page_pwr.add(grp_bat)

        grp_prof = Adw.PreferencesGroup(title="Perfil energético", description="Ajusta límites Intel RAPL, HWP EPP y animaciones")
        st_init = gov.get_status(load_config())
        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mode_box.set_valign(Gtk.Align.CENTER)
        mode_box.add_css_class("linked")
        mode_btns: dict[str, Gtk.Button] = {}

        def on_mode(_b: Any, mk: str, ml: str) -> None:
            for k, btn in mode_btns.items():
                btn.add_css_class("suggested-action") if k == mk else btn.remove_css_class("suggested-action")
            _spawn_clean(["/usr/local/bin/hpos-power", "--mode", mk])
            notify(f"Perfil cambiado a {ml}")

        for mk, ml in (("eco", "Eco 7W"), ("balanced", "Bal 10W"), ("performance", "Perf 15W"), ("auto", "Auto")):
            btn = Gtk.Button(label=ml)
            if st_init["configured_mode"] == mk:
                btn.add_css_class("suggested-action")
            btn.connect("clicked", on_mode, mk, ml)
            mode_btns[mk] = btn
            mode_box.append(btn)

        row_mode = Adw.ActionRow(title="Modo activo")
        row_mode.add_suffix(mode_box)
        grp_prof.add(row_mode)

        zram = read_zram_status()
        grp_prof.add(Adw.ActionRow(title="Safe Sleep", subtitle="ACPI S3 Deep Sleep → Hibernación automática tras 2 h"))
        grp_prof.add(Adw.ActionRow(title="Memoria comprimida", subtitle=f"zram zstd ({zram.disksize_mb:.0f} MB) • MGLRU activo"))
        page_pwr.add(grp_prof)

        stack.add_titled_with_icon(page_pwr, "power", "Energía", "battery-level-80-symbolic")

        # ---- TAB 2: HARDWARE & DOCTOR ----
        page_hw = Adw.PreferencesPage()
        grp_doc = Adw.PreferencesGroup(title="Diagnóstico hpOS Doctor")
        doc_rows: list[Any] = []

        def populate_doctor() -> None:
            for r in doc_rows:
                grp_doc.remove(r)
            doc_rows.clear()
            audit = run_audit()
            grp_doc.set_description(f"Puntuación actual: {audit['score_pct']}% optimizado")
            for ck in audit["checks"]:
                row = Adw.ActionRow(title=ck["label"], subtitle=ck["value"])
                badge = Gtk.Label(label={"ok": "OK", "warn": "Aviso", "fail": "Fallo"}.get(ck["status"], "Info"))
                badge.set_valign(Gtk.Align.CENTER)
                badge.add_css_class("success" if ck["status"] == "ok" else ("warning" if ck["status"] == "warn" else "dim-label"))
                row.add_suffix(badge)
                grp_doc.add(row)
                doc_rows.append(row)

        populate_doctor()
        page_hw.add(grp_doc)

        grp_tun = Adw.PreferencesGroup(title="Ajustes rápidos de hardware")
        row_wifi = Adw.ActionRow(title="Wi-Fi Realtek RTL8821CE", subtitle="Usa Estabilidad si notas cortes con tu router")
        wbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        wbox.set_valign(Gtk.Align.CENTER)
        b_we = Gtk.Button(label="Eficiencia")
        b_ws = Gtk.Button(label="Estabilidad")
        b_we.connect("clicked", lambda _b: (_spawn_clean(["pkexec", "hpos-doctor", "--wifi-safe-mode", "off"]), notify("RTL8821CE → Eficiencia")))
        b_ws.connect("clicked", lambda _b: (_spawn_clean(["pkexec", "hpos-doctor", "--wifi-safe-mode", "on"]), notify("RTL8821CE → Estabilidad")))
        wbox.append(b_we)
        wbox.append(b_ws)
        row_wifi.add_suffix(wbox)
        grp_tun.add(row_wifi)

        row_psr = Adw.ActionRow(title="Intel PSR (Panel Self Refresh)", subtitle="Desactiva solo si notas parpadeo en pantalla")
        b_psr = Gtk.Button(label="Desactivar PSR")
        b_psr.set_valign(Gtk.Align.CENTER)
        b_psr.connect("clicked", lambda _b: (_spawn_clean(["pkexec", "hpos-doctor", "--psr-toggle", "off"]), notify("Intel PSR desactivado")))
        row_psr.add_suffix(b_psr)
        grp_tun.add(row_psr)
        page_hw.add(grp_tun)

        stack.add_titled_with_icon(page_hw, "hardware", "Hardware", "computer-symbolic")

        # ---- TAB 3: SISTEMA & FONDOS ----
        page_sys = Adw.PreferencesPage()

        grp_inst = Adw.PreferencesGroup(title="Instalación")
        row_inst = Adw.ActionRow(
            title="Instalar hpOS en disco",
            subtitle="Dual Boot seguro junto a Windows 11 o disco completo (Btrfs)",
        )
        b_inst = Gtk.Button(label="Abrir instalador")
        b_inst.add_css_class("suggested-action")
        b_inst.set_valign(Gtk.Align.CENTER)
        b_inst.connect("clicked", lambda _b: _spawn_clean(["/usr/local/bin/hpos-installer"]))
        row_inst.add_suffix(b_inst)
        grp_inst.add(row_inst)
        page_sys.add(grp_inst)

        grp_wp = Adw.PreferencesGroup(title="Fondos de pantalla hpOS", description="Presets nativos 1366×768 estilo macOS")
        for wk, wm in WALLPAPER_PRESETS.items():
            rw = Adw.ActionRow(title=wm["label"], subtitle=f"Preset {wk}")
            b_wp = Gtk.Button(label="Aplicar")
            b_wp.set_valign(Gtk.Align.CENTER)
            def on_wp(_b: Any, k: str = wk, lbl: str = wm["label"]) -> None:
                notify(f"Aplicando fondo {lbl}...")
                threading.Thread(
                    target=lambda: (apply_wallpaper(k), GLib.idle_add(lambda: (notify(f"Fondo aplicado: {lbl}"), False)[1])),
                    daemon=True,
                ).start()
            b_wp.connect("clicked", on_wp)
            rw.add_suffix(b_wp)
            grp_wp.add(rw)
        page_sys.add(grp_wp)

        grp_opt = Adw.PreferencesGroup(title="Optimizador de apps de terceros", description="Wayland nativo + VA-API Intel iHD + App Nap")
        for a in scan_apps(filter_clutter=True)[:12]:
            if a.profile_id == "hpos-native":
                continue
            ro = Adw.ActionRow(title=a.name, subtitle=f"{a.toolkit} • {a.status}")
            abox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            abox.set_valign(Gtk.Align.CENTER)
            if a.status != "optimized":
                bo = Gtk.Button(label="Optimizar")
                bo.connect("clicked", lambda _b, aid=a.app_id, nm=a.name: (optimize_app(aid), notify(f"Optimizado: {nm}")))
                abox.append(bo)
            else:
                br = Gtk.Button(label="Revertir")
                br.connect("clicked", lambda _b, aid=a.app_id, nm=a.name: (revert_app(aid), notify(f"Revertido: {nm}")))
                abox.append(br)
            bag = Gtk.Button(label="Antigravity")
            bag.connect("clicked", lambda _b, aid=a.app_id, nm=a.name: (export_antigravity_brief(aid), notify(f"Brief exportado: {nm}")))
            abox.append(bag)
            ro.add_suffix(abox)
            grp_opt.add(ro)
        page_sys.add(grp_opt)

        stack.add_titled_with_icon(page_sys, "system", "Sistema", "applications-system-symbolic")

        win.set_content(toolbar_view)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


def main() -> int:
    return _launch_ui()


if __name__ == "__main__":
    raise SystemExit(main())
