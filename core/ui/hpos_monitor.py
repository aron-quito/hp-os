#!/usr/bin/env python3
"""hpOS Activity Monitor (org.hpos.Monitor) — processes, memory, battery & visual hpOS Doctor."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from daemons.hpos_powerd import PowerGovernor
from hpos_common.config import get_runtime_dir, load_config
from hpos_common.hardware import read_cpu_status, read_zram_status
from hpos_common.system_info import kill_process, list_processes, read_memory_info
from tools.hpos_doctor import run_audit
from ui.hpos_ui import (
    build_macos_titlebar,
    build_settings_row,
    build_settings_section,
    setup_hpos_theme,
)


def _read_appnap_counts() -> dict[str, int]:
    p = get_runtime_dir() / "hpos-appnap-status.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data.get("counts", {})
    except (OSError, json.JSONDecodeError):
        return {}


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk

    app = Gtk.Application(application_id="org.hpos.Monitor")

    def on_activate(gtk_app: Gtk.Application) -> None:
        setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="Monitor de Actividad — hpOS")
        win.set_default_size(860, 540)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.append(build_macos_titlebar(win, "Monitor de Actividad", "Procesos, Memoria, Batería y hpOS Doctor"))

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_vexpand(True)
        root.set_margin_top(14)
        root.set_margin_bottom(14)
        root.set_margin_start(18)
        root.set_margin_end(18)

        # Top 4 live metric cards
        metrics = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        metrics.set_homogeneous(True)

        def make_metric(title: str) -> tuple[Gtk.Box, Gtk.Label, Gtk.Label]:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            card.add_css_class("hpos-metric-card")
            t = Gtk.Label(label=title, xalign=0)
            t.add_css_class("hpos-subtitle")
            v = Gtk.Label(label="--", xalign=0)
            v.add_css_class("hpos-title")
            s = Gtk.Label(label="", xalign=0)
            s.add_css_class("hpos-subtitle")
            card.append(t)
            card.append(v)
            card.append(s)
            return card, v, s

        c_cpu, v_cpu, s_cpu = make_metric("CPU i3-10110U")
        c_ram, v_ram, s_ram = make_metric("RAM + zram")
        c_bat, v_bat, s_bat = make_metric("Batería")
        c_nap, v_nap, s_nap = make_metric("App Nap")
        for c in (c_cpu, c_ram, c_bat, c_nap):
            metrics.append(c)
        root.append(metrics)

        # Segmented navigation
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        nav.set_halign(Gtk.Align.CENTER)
        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_vexpand(True)
        nav_btns: dict[str, Gtk.Button] = {}

        def select_tab(tid: str) -> None:
            stack.set_visible_child_name(tid)
            for k, btn in nav_btns.items():
                btn.add_css_class("active") if k == tid else btn.remove_css_class("active")

        for tid, tlabel in (("procs", "Procesos"), ("mem", "Memoria y Batería"), ("doctor", "Diagnóstico")):
            b = Gtk.Button(label=tlabel)
            b.add_css_class("hpos-nav-pill")
            b.connect("clicked", lambda _b, k=tid: select_tab(k))
            nav_btns[tid] = b
            nav.append(b)
        root.append(nav)

        # Tab 1: Processes
        t_procs = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search = Gtk.SearchEntry()
        search.set_placeholder_text("Filtrar procesos por nombre o PID...")
        search.set_hexpand(True)
        lbl_msg = Gtk.Label(label="", xalign=0)
        lbl_msg.add_css_class("hpos-subtitle")
        b_refresh = Gtk.Button(label="Actualizar")
        b_refresh.add_css_class("hpos-pill")
        top_bar.append(search)
        top_bar.append(b_refresh)
        t_procs.append(top_bar)

        sc_proc = Gtk.ScrolledWindow()
        sc_proc.set_vexpand(True)
        sc_proc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        proc_group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        proc_group.add_css_class("hpos-group")
        sc_proc.set_child(proc_group)
        t_procs.append(sc_proc)
        t_procs.append(lbl_msg)
        stack.add_named(t_procs, "procs")

        def clear_box(box: Any) -> None:
            while (ch := box.get_first_child()) is not None:
                box.remove(ch)

        def refresh_metrics() -> None:
            cpu = read_cpu_status()
            mem = read_memory_info()
            zram = read_zram_status()
            st = PowerGovernor().get_status(load_config())
            bat = st["battery"]
            nap = _read_appnap_counts()

            v_cpu.set_text(f"{cpu.freq_mhz:.0f} MHz" if cpu.freq_mhz else "--")
            s_cpu.set_text(f"{cpu.temp_celsius:.1f} °C • {cpu.epp or '--'}" if cpu.temp_celsius else (cpu.epp or "--"))
            v_ram.set_text(f"{mem['used_pct']:.0f}%")
            s_ram.set_text(f"{mem['used_mb']:.0f}/{mem['total_mb']:.0f} MB • zram {zram.compression_ratio or '--'}x")
            pct_s = f"{bat['capacity_pct']}%" if bat.get("capacity_pct") is not None else "--%"
            pwr_s = f"{bat['power_watts']:.1f} W" if bat.get("power_watts") else ("AC" if bat.get("on_ac") else "-- W")
            v_bat.set_text(pct_s)
            s_bat.set_text(f"{bat['status']} • {pwr_s}")
            v_nap.set_text(f"{nap.get('ACTIVE', 0)} act")
            s_nap.set_text(f"{nap.get('NAPPING', 0)} siesta • {nap.get('FROZEN', 0)} cong")

        def refresh_procs() -> None:
            clear_box(proc_group)
            q = search.get_text().strip().lower()
            procs = list_processes(limit=100)
            if q:
                procs = [p for p in procs if q in p.name.lower() or q in str(p.pid) or q in p.cmdline.lower()]
            shown = procs[:40]
            for i, p in enumerate(shown):
                right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                rm = Gtk.Label(label=f"{p.rss_mb:.1f} MB")
                rm.add_css_class("hpos-status-info")
                b_kill = Gtk.Button(label="Forzar salida")
                b_kill.add_css_class("hpos-pill")
                b_kill.set_sensitive(p.pid > 1)
                def on_kill(_b: Any, pid: int = p.pid, pname: str = p.name) -> None:
                    ok, msg = kill_process(pid, force=False)
                    lbl_msg.set_text(f"{pname}: {msg}")
                    if ok:
                        refresh_procs()
                b_kill.connect("clicked", on_kill)
                right.append(rm)
                right.append(b_kill)
                proc_group.append(
                    build_settings_row(
                        p.name,
                        f"PID {p.pid}  •  estado {p.state}",
                        right,
                        divider=(i < len(shown) - 1),
                    )
                )

        b_refresh.connect("clicked", lambda _b: (refresh_metrics(), refresh_procs()))
        search.connect("search-changed", lambda _e: refresh_procs())

        # Tab 2: Memory & Battery details
        sc_mem = Gtk.ScrolledWindow()
        sc_mem.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        t_mem = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        mem_info = read_memory_info()
        zram_info = read_zram_status()
        sec_m, grp_m = build_settings_section("MEMORIA COMPRIMIDA (ZRAM + MGLRU)")
        pb_ram = Gtk.ProgressBar()
        pb_ram.set_size_request(180, -1)
        pb_ram.set_fraction(max(0.0, min(1.0, mem_info["used_pct"] / 100.0)))
        grp_m.append(build_settings_row("RAM física", f"{mem_info['used_mb']:.0f} MB usados de {mem_info['total_mb']:.0f} MB", pb_ram, divider=True))
        grp_m.append(build_settings_row("Disponible", f"{mem_info['available_mb']:.0f} MB", None, divider=True))
        grp_m.append(build_settings_row("zram zstd", f"{zram_info.disksize_mb:.0f} MB • usados {zram_info.mem_used_mb:.1f} MB • ratio {zram_info.compression_ratio or 'N/A'}x", None, divider=False))
        t_mem.append(sec_m)

        sec_pow, grp_pow = build_settings_section("PERFIL DE ENERGÍA Y CPU")
        st_now = PowerGovernor().get_status(load_config())
        cpu_now = st_now["cpu"]
        grp_pow.append(build_settings_row("Modo activo", st_now["profile"]["label_es"], None, divider=True))
        grp_pow.append(build_settings_row("Gobernador / EPP", f"{cpu_now['governor'] or '--'} / {cpu_now['epp'] or '--'}", None, divider=True))
        grp_pow.append(build_settings_row("Límites RAPL", f"PL1={cpu_now['pl1_watts'] or '--'}W • PL2={cpu_now['pl2_watts'] or '--'}W", None, divider=False))
        t_mem.append(sec_pow)
        sc_mem.set_child(t_mem)
        stack.add_named(sc_mem, "mem")

        # Tab 3: Visual hpOS Doctor
        sc_doc = Gtk.ScrolledWindow()
        sc_doc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        t_doc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        audit = run_audit()
        sec_d, grp_d = build_settings_section(f"HPÓS DOCTOR — PUNTUACIÓN {audit['score_pct']}%")
        b_term = Gtk.Button(label="Abrir en Terminal")
        b_term.add_css_class("hpos-pill")
        b_term.connect("clicked", lambda _b: subprocess.Popen(["foot", "-e", "sh", "-c", "hpos-doctor; read -p 'Enter para cerrar...' _"]))
        grp_d.append(build_settings_row("Auditoría de hardware HP 15-dw1xxx", f"{audit['score_pct']}% optimizado", b_term, divider=True))
        for i, ck in enumerate(audit["checks"]):
            st_lbl = Gtk.Label(label={"ok": "OK", "warn": "Aviso", "fail": "Fallo"}.get(ck["status"], "Info"))
            st_lbl.add_css_class({"ok": "hpos-status-ok", "warn": "hpos-status-warn", "fail": "hpos-status-warn"}.get(ck["status"], "hpos-status-info"))
            grp_d.append(build_settings_row(ck["label"], ck["value"], st_lbl, divider=(i < len(audit["checks"]) - 1)))
        t_doc.append(sec_d)
        sc_doc.set_child(t_doc)
        stack.add_named(sc_doc, "doctor")

        root.append(stack)
        outer.append(root)
        win.set_child(outer)

        refresh_metrics()
        refresh_procs()
        select_tab("procs")

        def _tick() -> bool:
            refresh_metrics()
            if stack.get_visible_child_name() == "procs" and not search.get_text().strip():
                refresh_procs()
            return True

        GLib.timeout_add_seconds(3, _tick)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
