#!/usr/bin/env python3
"""hpOS Graphical Installer — Dual Boot (safe with Windows 11) or Full Disk wizard."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.config import load_config


@dataclass
class PartitionInfo:
    path: str
    disk_path: str
    size: str
    fstype: str
    parttype: str
    mountpoint: str
    is_efi: bool


@dataclass
class DiskInfo:
    path: str
    model: str
    size: str
    partitions: list[PartitionInfo]


def parse_lsblk_json(raw_json: str) -> tuple[list[DiskInfo], list[PartitionInfo]]:
    """Parse `lsblk -J -o NAME,SIZE,FSTYPE,MODEL,TYPE,MOUNTPOINT,PARTTYPENAME` output."""
    data = json.loads(raw_json)
    disks: list[DiskInfo] = []
    efi_parts: list[PartitionInfo] = []

    for dev in data.get("blockdevices", []):
        if dev.get("type") != "disk":
            continue
        name = str(dev.get("name", ""))
        if not name or name.startswith(("loop", "zram", "sr")):
            continue
        disk_path = f"/dev/{name}"
        parts: list[PartitionInfo] = []
        for child in dev.get("children") or []:
            if child.get("type") != "part":
                continue
            pname = str(child.get("name", ""))
            ppath = f"/dev/{pname}"
            fstype = str(child.get("fstype") or "")
            parttype = str(child.get("parttypename") or "")
            mp = str(child.get("mountpoint") or "")
            is_efi = (
                "efi" in parttype.lower()
                or (fstype.lower() == "vfat" and ("/boot" in mp or "system" in parttype.lower()))
            )
            pinfo = PartitionInfo(
                path=ppath,
                disk_path=disk_path,
                size=str(child.get("size") or ""),
                fstype=fstype,
                parttype=parttype,
                mountpoint=mp,
                is_efi=is_efi,
            )
            parts.append(pinfo)
            if is_efi:
                efi_parts.append(pinfo)
        disks.append(
            DiskInfo(
                path=disk_path,
                model=str(dev.get("model") or "Disco").strip(),
                size=str(dev.get("size") or ""),
                partitions=parts,
            )
        )
    return disks, efi_parts


def list_storage_devices() -> tuple[list[DiskInfo], list[PartitionInfo]]:
    try:
        out = subprocess.check_output(
            ["lsblk", "-J", "-o", "NAME,SIZE,FSTYPE,MODEL,TYPE,MOUNTPOINT,PARTTYPENAME"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return parse_lsblk_json(out)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return [], []


COMMON_TIMEZONES = [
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


def build_install_command(
    mode: str,
    disk: str,
    efi_part: str,
    root_part: str,
    username: str,
    password: str,
    hostname: str,
    keymap: str,
    timezone: str = "UTC",
    use_password_stdin: bool = False,
) -> list[str]:
    cmd = [
        "sudo",
        "/usr/local/bin/hpos-install-disk",
        "--non-interactive",
        "--mode",
        mode,
        "--disk",
        disk,
        "--user",
        username,
    ]
    if use_password_stdin:
        cmd.append("--password-stdin")
    else:
        cmd.extend(["--password", password])
    cmd.extend([
        "--hostname",
        hostname,
        "--keymap",
        keymap,
        "--timezone",
        timezone,
    ])
    if mode == "dualboot":
        cmd.extend(["--efi-part", efi_part, "--root-part", root_part])
    return cmd


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk
    from ui.hpos_ui import build_macos_titlebar, setup_hpos_theme

    disks, efi_parts = list_storage_devices()
    all_parts = [p for d in disks for p in d.partitions]

    app = Gtk.Application(application_id="org.hpos.Installer")

    def on_activate(gtk_app: Gtk.Application) -> None:
        setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="Instalar hpOS en disco")
        win.set_default_size(760, 580)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.append(build_macos_titlebar(win, "Instalar hpOS en disco", "Dual Boot seguro o Disco Completo"))

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_vexpand(True)
        root.set_margin_top(14); root.set_margin_bottom(14)
        root.set_margin_start(18); root.set_margin_end(18)

        title = Gtk.Label(label="Instalador Gráfico de hpOS", xalign=0)
        title.add_css_class("hpos-title")
        sub = Gtk.Label(
            label="Soporta Dual Boot seguro junto a Windows 11 o instalación en disco completo (Btrfs zstd:1 + Safe Sleep)",
            xalign=0,
        )
        sub.add_css_class("hpos-subtitle")
        root.append(title)
        root.append(sub)

        # Mode selector
        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        rb_dual = Gtk.CheckButton(label="Dual Boot junto a Windows 11 (Recomendado)")
        rb_full = Gtk.CheckButton(label="Disco completo (borra todo el disco)")
        rb_full.set_group(rb_dual)
        rb_dual.set_active(True)
        mode_box.append(rb_dual)
        mode_box.append(rb_full)
        root.append(mode_box)

        # Disk & partition dropdowns
        form = Gtk.Grid(column_spacing=12, row_spacing=8)
        form.add_css_class("hpos-card")

        disk_labels = [f"{d.path} — {d.model} ({d.size})" for d in disks] or ["(sin discos detectados)"]
        dd_disk = Gtk.DropDown.new_from_strings(disk_labels)
        efi_labels = [f"{p.path} ({p.size}, {p.fstype or 'EFI'})" for p in efi_parts] or ["(sin partición EFI)"]
        dd_efi = Gtk.DropDown.new_from_strings(efi_labels)
        part_labels = [f"{p.path} ({p.size}, {p.fstype or 'sin formato'}, {p.parttype})" for p in all_parts] or ["(sin particiones)"]
        dd_root = Gtk.DropDown.new_from_strings(part_labels)

        ent_user = Gtk.Entry()
        ent_user.set_placeholder_text("tu_usuario")
        ent_pass = Gtk.Entry()
        ent_pass.set_visibility(False)
        ent_pass.set_placeholder_text("Contraseña")
        ent_host = Gtk.Entry()
        ent_host.set_text("hpOS")
        dd_keymap = Gtk.DropDown.new_from_strings(["es", "us"])
        dd_tz = Gtk.DropDown.new_from_strings(COMMON_TIMEZONES)

        rows = [
            ("Disco destino:", dd_disk),
            ("Partición EFI (Dual Boot):", dd_efi),
            ("Partición para hpOS (Dual Boot):", dd_root),
            ("Usuario:", ent_user),
            ("Contraseña:", ent_pass),
            ("Hostname:", ent_host),
            ("Teclado:", dd_keymap),
            ("Zona horaria:", dd_tz),
        ]
        for idx, (lbl, widget) in enumerate(rows):
            form.attach(Gtk.Label(label=lbl, xalign=0), 0, idx, 1, 1)
            widget.set_hexpand(True)
            form.attach(widget, 1, idx, 1, 1)
        root.append(form)

        chk_confirm = Gtk.CheckButton(label="Entiendo qué partición o disco será formateado para instalar hpOS")
        root.append(chk_confirm)

        progress = Gtk.ProgressBar()
        root.append(progress)

        log_view = Gtk.TextView()
        log_view.set_editable(False)
        log_view.set_monospace(True)
        sc = Gtk.ScrolledWindow()
        sc.set_vexpand(True)
        sc.set_child(log_view)
        root.append(sc)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lbl_msg = Gtk.Label(label="", xalign=0)
        lbl_msg.set_hexpand(True)
        btn_install = Gtk.Button(label="Instalar hpOS ahora")
        btn_install.add_css_class("hpos-pill")
        btn_install.add_css_class("suggested-action")
        btn_row.append(lbl_msg)
        btn_row.append(btn_install)
        root.append(btn_row)

        def append_log(text: str) -> None:
            buf = log_view.get_buffer()
            end = buf.get_end_iter()
            buf.insert(end, text)

        def on_install(_b: Gtk.Button) -> None:
            username = ent_user.get_text().strip()
            password = ent_pass.get_text()
            hostname = ent_host.get_text().strip() or "hpOS"
            keymap = "es" if dd_keymap.get_selected() == 0 else "us"
            timezone = COMMON_TIMEZONES[dd_tz.get_selected()]
            if not chk_confirm.get_active():
                lbl_msg.set_text("Marca la casilla de confirmación primero.")
                return
            if not username or not password:
                lbl_msg.set_text("Ingresa usuario y contraseña.")
                return
            if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", username):
                lbl_msg.set_text("Usuario inválido (usa minúsculas, números, '_' o '-').")
                return
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,62}", hostname):
                lbl_msg.set_text("Hostname inválido (solo letras, números y '-').")
                return
            if not disks:
                lbl_msg.set_text("No se detectaron discos.")
                return

            mode = "dualboot" if rb_dual.get_active() else "full"
            disk_path = disks[dd_disk.get_selected()].path
            efi_path = efi_parts[dd_efi.get_selected()].path if efi_parts else ""
            root_path = all_parts[dd_root.get_selected()].path if all_parts else ""

            if mode == "dualboot" and (not efi_path or not root_path):
                lbl_msg.set_text("Dual Boot requiere seleccionar una partición EFI y una partición raíz libre.")
                return

            cmd = build_install_command(
                mode, disk_path, efi_path, root_path, username, password, hostname, keymap, timezone,
                use_password_stdin=True,
            )
            btn_install.set_sensitive(False)
            lbl_msg.set_text("Instalando hpOS...")
            progress.pulse()

            def _worker() -> None:
                try:
                    proc = subprocess.Popen(
                        cmd,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                    )
                    if proc.stdin is not None:
                        proc.stdin.write(password + "\n")
                        proc.stdin.flush()
                        proc.stdin.close()
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        GLib.idle_add(lambda l=line: (append_log(l), progress.pulse(), False)[2])
                    rc = proc.wait()
                    if rc == 0:
                        GLib.idle_add(lambda: (progress.set_fraction(1.0), lbl_msg.set_text("✓ Instalación completada. Reinicia y retira el USB."), False)[2])
                    else:
                        GLib.idle_add(lambda: (btn_install.set_sensitive(True), lbl_msg.set_text(f"Error (código {rc}). Revisa el registro."), False)[2])
                except OSError as exc:
                    GLib.idle_add(lambda e=str(exc): (btn_install.set_sensitive(True), append_log(f"Error: {e}\n"), False)[2])

            threading.Thread(target=_worker, daemon=True).start()

        btn_install.connect("clicked", on_install)
        outer.append(root)
        win.set_child(outer)
        win.present()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
