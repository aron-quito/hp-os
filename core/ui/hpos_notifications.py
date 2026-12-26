#!/usr/bin/env python3
"""hpOS Notification Center (org.hpos.Notifications) — macOS calendar, DND, widget & history."""

from __future__ import annotations

import datetime
import sys
import threading
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import load_config
from hpos_common.connectivity import is_dnd_enabled, set_dnd
from hpos_common.system_info import (
    dismiss_all_notifications,
    list_notifications_history,
    read_memory_info,
)
from ui.hpos_ui import (
    attach_popover_autoclose,
    build_settings_row,
    build_settings_section,
    claim_popover,
    release_popover,
    setup_hpos_theme,
)


def main() -> int:
    if not claim_popover("notifications"):
        return 0
    try:
        return _run_notifications()
    finally:
        release_popover("notifications")


def _run_notifications() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk

    try:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LayerShell
        has_layer_shell = True
    except (ValueError, ImportError):
        has_layer_shell = False

    app = Gtk.Application(application_id="org.hpos.Notifications")

    def on_activate(gtk_app: Gtk.Application) -> None:
        setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="Notificaciones — hpOS")
        win.set_default_size(330, 480)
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
                LayerShell.set_namespace(win, "hpos-notifications")
            except Exception:
                pass

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        col.set_margin_top(12)
        col.set_margin_bottom(12)
        col.set_margin_start(12)
        col.set_margin_end(12)

        # Date header + DND toggle
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        today_str = datetime.date.today().strftime("%A, %d %b")
        lbl_date = Gtk.Label(label=today_str, xalign=0)
        lbl_date.add_css_class("hpos-title")
        lbl_date.set_hexpand(True)
        sw_dnd = Gtk.Switch()
        sw_dnd.set_active(is_dnd_enabled())
        sw_dnd.set_tooltip_text("No Molestar")
        sw_dnd.connect("state-set", lambda _s, act: (threading.Thread(target=lambda: set_dnd(bool(act)), daemon=True).start(), False)[1])
        hdr.append(lbl_date)
        hdr.append(sw_dnd)
        col.append(hdr)

        # Calendar widget
        cal = Gtk.Calendar()
        col.append(cal)

        # Compact system widget card
        st = PowerGovernor().get_status(load_config())
        bat = st["battery"]
        mem = read_memory_info()
        sec_sys, grp_sys = build_settings_section("SISTEMA")
        pct_b = f"{bat['capacity_pct']}%" if bat.get("capacity_pct") is not None else "--%"
        pb_bat = Gtk.ProgressBar()
        pb_bat.set_size_request(110, -1)
        pb_bat.set_fraction(max(0.0, min(1.0, (bat.get("capacity_pct") or 0) / 100.0)))
        grp_sys.append(build_settings_row(f"Batería {pct_b}", bat["status"], pb_bat, divider=True))
        pb_mem = Gtk.ProgressBar()
        pb_mem.set_size_request(110, -1)
        pb_mem.set_fraction(max(0.0, min(1.0, mem["used_pct"] / 100.0)))
        grp_sys.append(build_settings_row(f"RAM {mem['used_pct']:.0f}%", f"{mem['used_mb']:.0f} MB", pb_mem, divider=False))
        col.append(sec_sys)

        # Notification History
        nh_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_nh = Gtk.Label(label="NOTIFICACIONES", xalign=0)
        lbl_nh.add_css_class("hpos-section-title")
        lbl_nh.set_hexpand(True)
        b_clear = Gtk.Button(label="Limpiar")
        b_clear.add_css_class("hpos-pill")
        nh_hdr.append(lbl_nh)
        nh_hdr.append(b_clear)
        col.append(nh_hdr)

        sc = Gtk.ScrolledWindow()
        sc.set_vexpand(True)
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        n_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sc.set_child(n_box)
        col.append(sc)

        def populate_notes() -> None:
            while (ch := n_box.get_first_child()) is not None:
                n_box.remove(ch)
            notes = list_notifications_history()
            if not notes:
                empty = Gtk.Label(label="Sin notificaciones recientes.", xalign=0)
                empty.add_css_class("hpos-subtitle")
                n_box.append(empty)
                return
            for entry in notes[:10]:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                card.add_css_class("hpos-card")
                t = Gtk.Label(label=f"{entry.app_name}  •  {entry.summary}", xalign=0)
                t.set_ellipsize(3)
                card.append(t)
                if entry.body:
                    b = Gtk.Label(label=entry.body, xalign=0, wrap=True)
                    b.add_css_class("hpos-subtitle")
                    card.append(b)
                n_box.append(card)

        b_clear.connect("clicked", lambda _b: (dismiss_all_notifications(), populate_notes()))
        populate_notes()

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
