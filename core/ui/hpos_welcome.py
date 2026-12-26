#!/usr/bin/env python3
"""hpOS Welcome & Interactive Tutorial — shown on first boot."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import load_config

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
    from gi.repository import Gdk, Gtk

    cfg = load_config()
    theme = cfg.get("display", {}).get("theme", "dark")
    css_file = Path(__file__).resolve().parent / "styles" / f"hpos-{theme}.css"
    st = PowerGovernor().get_status(cfg)
    bat = st["battery"]

    app = Gtk.Application(application_id="org.hpos.Welcome")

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

        win = Gtk.ApplicationWindow(application=gtk_app, title="Bienvenido a hpOS")
        win.set_default_size(820, 520)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(16)
        root.set_margin_bottom(14)
        root.set_margin_start(18)
        root.set_margin_end(18)

        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        hero.add_css_class("hpos-hero")
        title = Gtk.Label(label="◆ Bienvenido a hpOS", xalign=0)
        title.add_css_class("hpos-title")
        sub = Gtk.Label(
            label="HP Laptop 15-dw1xxx  ·  Arch Linux minimalista + experiencia y batería estilo macOS",
            xalign=0,
        )
        sub.add_css_class("hpos-subtitle")
        hero.append(title)
        hero.append(sub)
        root.append(hero)

        notebook = Gtk.Notebook()
        notebook.set_vexpand(True)

        # Tab 1: Inicio
        tab_home = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        tab_home.set_margin_top(14); tab_home.set_margin_start(14); tab_home.set_margin_end(14)

        hw_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        hw_card.add_css_class("hpos-card")
        hw_card.append(Gtk.Label(label="Hardware detectado", xalign=0))
        bat_pct = f"{bat['capacity_pct']}%" if bat.get("capacity_pct") is not None else "--%"
        bat_pwr = f"{bat['power_watts']:.1f} W" if bat.get("power_watts") else ("En corriente" if bat.get("on_ac") else "-- W")
        hw_card.append(
            Gtk.Label(
                label=f"Batería: {bat_pct}  ·  {bat['status']}  ·  {bat_pwr}  ·  Modo: {st['profile']['label_es']}",
                xalign=0,
            )
        )
        hw_card.append(Gtk.Label(label="CPU: Intel Core i3-10110U  ·  GPU: Intel UHD VA-API (iHD)  ·  RAM: 4 GB + zram zstd", xalign=0))
        hw_card.append(Gtk.Label(label="Trackpad: ELAN0709 I2C Precision (gestos 1:1 en Wayland)", xalign=0))
        tab_home.append(hw_card)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        b_install = Gtk.Button(label="Instalar hpOS en disco")
        b_install.add_css_class("hpos-pill")
        b_install.add_css_class("suggested-action")
        b_install.connect("clicked", lambda _b: _launch(["/usr/local/bin/hpos-installer"]))

        b_spot = Gtk.Button(label="Probar Spotlight (Super+Space)")
        b_spot.add_css_class("hpos-pill")
        b_spot.connect("clicked", lambda _b: _launch(["/usr/local/bin/hpos-spotlight", "--toggle"]))

        b_doc = Gtk.Button(label="Ejecutar hpOS Doctor")
        b_doc.add_css_class("hpos-pill")
        b_doc.connect("clicked", lambda _b: _launch(["/usr/bin/foot", "-e", "sh", "-c", "sudo hpos-doctor; read -p 'Enter para cerrar...' _"]))

        actions.append(b_install)
        actions.append(b_spot)
        actions.append(b_doc)
        tab_home.append(actions)
        notebook.append_page(tab_home, Gtk.Label(label="Inicio"))

        # Tab 2: Gestos y Atajos
        tab_keys = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        tab_keys.set_margin_top(14); tab_keys.set_margin_start(14); tab_keys.set_margin_end(14)
        shortcuts = [
            ("Super + Space  (o botón Buscar)", "Abre Spotlight (apps, = calculadora, unidades y acciones)"),
            ("Super + E", "Abre Finder (Thunar con Vista Rápida)"),
            ("Super + B", "Abre Firefox afinado (Wayland + VA-API, AV1 desactivado)"),
            ("Super + Enter", "Abre Terminal ultraligera (foot)"),
            ("Super + ,", "Abre Ajustes de hpOS"),
            ("Super + Q", "Cierra la ventana activa"),
            ("Super + T  /  Super + F", "Alterna flotante / pantalla completa"),
            ("Super + Shift + 3 / 4", "Captura pantalla completa / selección"),
            ("Super + L", "Bloquea la pantalla"),
            ("3 dedos izq / der", "Cambiar espacio de trabajo (ELAN0709 1:1)"),
            ("2 dedos deslizar / tap", "Scroll natural y clic estilo macOS"),
        ]
        card_k = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        card_k.add_css_class("hpos-card")
        for key, desc in shortcuts:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            lk = Gtk.Label(label=key, xalign=0)
            lk.set_size_request(240, -1)
            ld = Gtk.Label(label=desc, xalign=0)
            ld.add_css_class("hpos-subtitle")
            row.append(lk)
            row.append(ld)
            card_k.append(row)
        tab_keys.append(card_k)
        notebook.append_page(tab_keys, Gtk.Label(label="Gestos y Atajos"))

        # Tab 3: Energía y App Nap
        tab_pwr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        tab_pwr.set_margin_top(14); tab_pwr.set_margin_start(14); tab_pwr.set_margin_end(14)
        p_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        p_card.add_css_class("hpos-card")
        p_card.append(Gtk.Label(label="Elige tu perfil energético instantáneo:", xalign=0))
        p_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for mk, ml in [("eco", "Ahorro Extremo (7W)"), ("balanced", "Equilibrado (10W)"), ("performance", "Rendimiento (15W)")]:
            btn = Gtk.Button(label=ml)
            btn.add_css_class("hpos-pill")
            if st["active_mode"] == mk:
                btn.add_css_class("suggested-action")
            btn.connect("clicked", lambda _b, m=mk: _launch(["/usr/local/bin/hpos-power", "--mode", m]))
            p_row.append(btn)
        p_card.append(p_row)
        p_card.append(
            Gtk.Label(
                label=(
                    "App Nap automático: las ventanas en segundo plano (sin audio ni terminales)\n"
                    "se ralentizan o congelan vía cgroups v2 para alargar tu batería.\n"
                    "Puedes optimizar apps de terceros desde Ajustes → App Nap o exportarlas a Antigravity."
                ),
                xalign=0,
            )
        )
        tab_pwr.append(p_card)
        notebook.append_page(tab_pwr, Gtk.Label(label="Energía y App Nap"))

        root.append(notebook)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        chk = Gtk.CheckButton(label="No volver a mostrar al iniciar")
        chk.set_active(HIDE_FLAG.exists())

        def on_toggle(c: Gtk.CheckButton) -> None:
            HIDE_FLAG.parent.mkdir(parents=True, exist_ok=True)
            if c.get_active():
                HIDE_FLAG.write_text("1\n", encoding="utf-8", newline="\n")
            elif HIDE_FLAG.exists():
                HIDE_FLAG.unlink()

        chk.connect("toggled", on_toggle)
        chk.set_hexpand(True)
        btn_close = Gtk.Button(label="Empezar a usar hpOS")
        btn_close.add_css_class("hpos-pill")
        btn_close.connect("clicked", lambda _b: gtk_app.quit())
        footer.append(chk)
        footer.append(btn_close)
        root.append(footer)

        win.set_child(root)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
