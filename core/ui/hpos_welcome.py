#!/usr/bin/env python3
"""hpOS Welcome v2.0 — macOS-style onboarding & quick setup window."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import load_config
from hpos_common.theme import apply_theme
from ui.hpos_ui import (
    build_macos_titlebar,
    build_settings_row,
    build_settings_section,
    load_app_icon,
    setup_hpos_theme,
)

HIDE_FLAG = Path.home() / ".config" / "hpos" / "hide-welcome"


def _launch(args: list[str]) -> None:
    subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    cfg = load_config()
    st = PowerGovernor().get_status(cfg)
    bat = st["battery"]

    app = Gtk.Application(application_id="org.hpos.Welcome")

    def on_activate(gtk_app: Gtk.Application) -> None:
        active_theme, _ = setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="Bienvenido a hpOS")
        win.set_default_size(780, 500)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.append(build_macos_titlebar(win, "Bienvenido a hpOS", "v2.0 • HP Laptop 15-dw1xxx"))

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_vexpand(True)
        root.set_margin_top(14)
        root.set_margin_bottom(14)
        root.set_margin_start(18)
        root.set_margin_end(18)

        # Hero Banner
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        hero.add_css_class("hpos-hero")
        hero.append(load_app_icon("hpos-welcome", size=54))
        h_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        h_text.set_valign(Gtk.Align.CENTER)
        title = Gtk.Label(label="hpOS 2.0", xalign=0)
        title.add_css_class("hpos-title")
        sub = Gtk.Label(label="Arch Linux minimalista • experiencia macOS • batería afinada para tu HP", xalign=0)
        sub.add_css_class("hpos-subtitle")
        h_text.append(title)
        h_text.append(sub)
        hero.append(h_text)
        root.append(hero)

        # Segmented Pill Navigation
        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        nav_row.set_halign(Gtk.Align.CENTER)
        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_vexpand(True)

        tabs = [
            ("summary", "Resumen"),
            ("keys", "Atajos y Gestos"),
            ("power", "Batería y App Nap"),
            ("custom", "Personalizar"),
        ]
        nav_btns: dict[str, Gtk.Button] = {}

        def select_tab(tid: str) -> None:
            stack.set_visible_child_name(tid)
            for k, btn in nav_btns.items():
                btn.add_css_class("active") if k == tid else btn.remove_css_class("active")

        for tid, tlabel in tabs:
            b = Gtk.Button(label=tlabel)
            b.add_css_class("hpos-nav-pill")
            b.connect("clicked", lambda _b, k=tid: select_tab(k))
            nav_btns[tid] = b
            nav_row.append(b)
        root.append(nav_row)

        # Tab 1: Resumen
        t_sum = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        bat_pct = f"{bat['capacity_pct']}%" if bat.get("capacity_pct") is not None else "--%"
        bat_pwr = f"{bat['power_watts']:.1f} W" if bat.get("power_watts") else ("En corriente" if bat.get("on_ac") else "-- W")
        sec_hw, grp_hw = build_settings_section("HARDWARE DETECTADO")
        grp_hw.append(build_settings_row("Batería", f"{bat_pct}  •  {bat['status']}  •  {bat_pwr}", None, "Bt", "#30d158", divider=True))
        grp_hw.append(build_settings_row("CPU / GPU", "Intel Core i3-10110U  •  Intel UHD VA-API (iHD)", None, "HP", "#0a84ff", divider=True))
        grp_hw.append(build_settings_row("Memoria / Trackpad", "4 GB + zram zstd  •  ELAN0709 Precision I2C", None, "Tk", "#bf5af2", divider=False))
        t_sum.append(sec_hw)

        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for lbl, cmd, primary in (
            ("Instalar en disco", ["/usr/local/bin/hpos-installer"], True),
            ("Abrir Ajustes", ["/usr/local/bin/hpos-settings"], False),
            ("Monitor de Actividad", ["/usr/local/bin/hpos-monitor"], False),
            ("Spotlight", ["/usr/local/bin/hpos-spotlight", "--toggle"], False),
        ):
            b = Gtk.Button(label=lbl)
            b.add_css_class("hpos-pill")
            if primary:
                b.add_css_class("suggested-action")
            b.connect("clicked", lambda _b, c=cmd: _launch(c))
            act_row.append(b)
        t_sum.append(act_row)
        stack.add_named(t_sum, "summary")

        # Tab 2: Atajos y Gestos
        sc_keys = Gtk.ScrolledWindow()
        sc_keys.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        t_keys = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sec_k, grp_k = build_settings_section("ATAJOS ESTILO MACOS")
        shortcuts = [
            ("Super + Space", "Spotlight (apps, calculadora, unidades y vista previa)"),
            ("Super + A", "Aplicaciones (Launchpad)"),
            ("Super + Esc", "Monitor de Actividad y hpOS Doctor"),
            ("Super + E / B / Enter", "Finder / Firefox VA-API / Terminal foot"),
            ("Super + W / Q", "Cerrar ventana activa"),
            ("Super + Tab / H", "Cambiar de ventana / Minimizar"),
            ("Super + ,", "Ajustes del Sistema"),
            ("3 o 4 dedos izq/der", "Cambiar espacio de trabajo (ELAN0709 1:1)"),
        ]
        for i, (k, d) in enumerate(shortcuts):
            lk = Gtk.Label(label=k)
            lk.add_css_class("hpos-status-info")
            grp_k.append(build_settings_row(d, "", lk, divider=(i < len(shortcuts) - 1)))
        t_keys.append(sec_k)
        sc_keys.set_child(t_keys)
        stack.add_named(sc_keys, "keys")

        # Tab 3: Batería y App Nap
        t_pwr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        sec_p, grp_p = build_settings_section("PERFIL ENERGÉTICO INSTANTÁNEO")
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        w_mode_btns: dict[str, Gtk.Button] = {}

        def on_w_mode(_b: Any, mk: str) -> None:
            for k, b in w_mode_btns.items():
                b.add_css_class("suggested-action") if k == mk else b.remove_css_class("suggested-action")
            _launch(["/usr/local/bin/hpos-power", "--mode", mk])

        for mk, ml in (("eco", "Eco 7W"), ("balanced", "Equilibrado 10W"), ("performance", "Rendimiento 15W")):
            btn = Gtk.Button(label=ml)
            btn.add_css_class("hpos-pill")
            if st["active_mode"] == mk:
                btn.add_css_class("suggested-action")
            btn.connect("clicked", on_w_mode, mk)
            w_mode_btns[mk] = btn
            p_row.append(btn)
        grp_p.append(build_settings_row("Modo activo", "Controla RAPL PL1/PL2, EPP y efectos", p_row, divider=True))
        grp_p.append(build_settings_row("App Nap (cgroups v2)", "Ralentiza y congela apps de fondo sin audio ni terminales", None, divider=False))
        t_pwr.append(sec_p)
        stack.add_named(t_pwr, "power")

        # Tab 4: Personalizar
        t_cus = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        sec_c, grp_c = build_settings_section("PERSONALIZACIÓN RÁPIDA")
        th_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        w_theme_btns: dict[str, Gtk.Button] = {}

        def on_w_theme(_b: Any, tk: str) -> None:
            for k, b in w_theme_btns.items():
                b.add_css_class("suggested-action") if k == tk else b.remove_css_class("suggested-action")
            apply_theme(tk)
            setup_hpos_theme(theme=tk)

        for tk, tl in (("dark", "Oscuro"), ("light", "Claro")):
            tb = Gtk.Button(label=tl)
            tb.add_css_class("hpos-pill")
            if active_theme == tk:
                tb.add_css_class("suggested-action")
            tb.connect("clicked", on_w_theme, tk)
            w_theme_btns[tk] = tb
            th_row.append(tb)
        grp_c.append(build_settings_row("Tema del sistema", "Cambia todo el escritorio al instante", th_row, divider=True))
        b_wp = Gtk.Button(label="Abrir Apariencia y Fondos")
        b_wp.add_css_class("hpos-pill")
        b_wp.connect("clicked", lambda _b: _launch(["/usr/local/bin/hpos-settings", "--page", "appearance"]))
        grp_c.append(build_settings_row("Fondos y color de énfasis", "6 presets nativos 1366×768 y 6 acentos", b_wp, divider=False))
        t_cus.append(sec_c)
        stack.add_named(t_cus, "custom")

        root.append(stack)
        select_tab("summary")

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        chk = Gtk.CheckButton(label="No volver a mostrar al iniciar")
        chk.set_active(HIDE_FLAG.exists())

        def on_toggle(c: Any) -> None:
            HIDE_FLAG.parent.mkdir(parents=True, exist_ok=True)
            if c.get_active():
                HIDE_FLAG.write_text("1\n", encoding="utf-8", newline="\n")
            elif HIDE_FLAG.exists():
                HIDE_FLAG.unlink()

        chk.connect("toggled", on_toggle)
        chk.set_hexpand(True)
        btn_close = Gtk.Button(label="Empezar a usar hpOS")
        btn_close.add_css_class("hpos-pill")
        btn_close.add_css_class("suggested-action")
        btn_close.connect("clicked", lambda _b: gtk_app.quit())
        footer.append(chk)
        footer.append(btn_close)
        root.append(footer)

        outer.append(root)
        win.set_child(outer)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
