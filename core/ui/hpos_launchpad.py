#!/usr/bin/env python3
"""hpOS Launchpad (org.hpos.Launchpad) — macOS-style searchable visual app grid."""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from optimizer.hpos_opt import DesktopApp, scan_apps
from ui.hpos_ui import build_macos_titlebar, load_app_icon, setup_hpos_theme


def _launch_app(exec_cmd: str) -> None:
    clean = re.sub(r"\s+%[a-zA-Z]", "", exec_cmd).strip()
    if clean:
        subprocess.Popen(
            shlex.split(clean),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk

    apps = scan_apps(filter_clutter=True)
    app = Gtk.Application(application_id="org.hpos.Launchpad")

    def on_activate(gtk_app: Gtk.Application) -> None:
        setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="Aplicaciones — hpOS")
        win.set_default_size(860, 520)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.append(build_macos_titlebar(win, "Aplicaciones", f"{len(apps)} apps disponibles"))

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_vexpand(True)
        root.set_margin_top(18)
        root.set_margin_bottom(16)
        root.set_margin_start(22)
        root.set_margin_end(22)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("Buscar aplicaciones...")
        search.set_size_request(340, -1)
        search.set_halign(Gtk.Align.CENTER)
        root.append(search)

        sc = Gtk.ScrolledWindow()
        sc.set_vexpand(True)
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        flow = Gtk.FlowBox()
        flow.set_homogeneous(True)
        flow.set_min_children_per_line(4)
        flow.set_max_children_per_line(5)
        flow.set_column_spacing(12)
        flow.set_row_spacing(14)
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_valign(Gtk.Align.START)

        items: list[tuple[Any, DesktopApp]] = []

        def populate(query: str) -> None:
            while (ch := flow.get_first_child()) is not None:
                flow.remove(ch)
            items.clear()
            q = query.strip().lower()
            filtered = [a for a in apps if not q or q in a.name.lower() or q in a.app_id.lower() or q in a.comment.lower()]
            for a in filtered:
                btn = Gtk.Button()
                btn.add_css_class("hpos-dock-item")
                btn.set_tooltip_text(a.comment or a.name)
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                col.set_halign(Gtk.Align.CENTER)
                icon_key = a.app_id if a.app_id.startswith("hpos-") or a.app_id in ("thunar", "foot") else (a.icon or a.app_id)
                ico = load_app_icon(icon_key, size=50, app_id=a.app_id)
                lbl = Gtk.Label(label=a.name)
                lbl.set_max_width_chars(15)
                lbl.set_ellipsize(3)
                col.append(ico)
                col.append(lbl)
                btn.set_child(col)
                btn.connect("clicked", lambda _b, cmd=a.exec_cmd: (_launch_app(cmd), gtk_app.quit()))
                child = Gtk.FlowBoxChild()
                child.add_css_class("hpos-launchpad-item")
                child.set_child(btn)
                flow.append(child)
                items.append((child, a))

        search.connect("search-changed", lambda e: populate(e.get_text()))
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", lambda _c, kv, _code, _s: (gtk_app.quit(), True)[1] if kv == Gdk.KEY_Escape else False)
        win.add_controller(key_ctrl)

        populate("")
        sc.set_child(flow)
        root.append(sc)
        outer.append(root)
        win.set_child(outer)
        win.present()
        search.grab_focus()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
