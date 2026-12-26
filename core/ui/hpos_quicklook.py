#!/usr/bin/env python3
"""hpOS Quick Look v2.0 — macOS Spacebar instant file previewer with temp-dir cleanup."""

from __future__ import annotations

import mimetypes
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"}
TEXT_EXTS = {
    ".txt", ".md", ".py", ".sh", ".json", ".jsonc", ".yml", ".yaml",
    ".conf", ".ini", ".css", ".html", ".xml", ".js", ".ts", ".log", ".csv", ".lua",
}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print("Uso: hpos-quicklook <archivo>", file=sys.stderr)
        return 1
    target = Path(args[0]).expanduser().resolve()
    if not target.exists():
        print(f"Error: archivo no encontrado: {target}", file=sys.stderr)
        return 1

    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk
    from ui.hpos_ui import build_macos_titlebar, setup_hpos_theme

    tmp_dirs: list[Path] = []
    app = Gtk.Application(application_id="org.hpos.QuickLook")

    def on_activate(gtk_app: Gtk.Application) -> None:
        setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title=f"Vista Rápida — {target.name}")
        win.set_default_size(780, 520)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        size_kb = target.stat().st_size / 1024.0
        outer.append(build_macos_titlebar(win, target.name, f"Vista Rápida • {size_kb:.1f} KB", allow_maximize=True))

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_vexpand(True)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(14)
        box.set_margin_end(14)

        suffix = target.suffix.lower()
        mime, _ = mimetypes.guess_type(str(target))

        if suffix in IMAGE_EXTS:
            pic = Gtk.Picture.new_for_filename(str(target))
            pic.set_can_shrink(True)
            pic.set_vexpand(True)
            box.append(pic)
        elif suffix == ".pdf" and shutil.which("pdftoppm"):
            tmp_dir = Path(tempfile.mkdtemp(prefix="hpos-ql-"))
            tmp_dirs.append(tmp_dir)
            out_prefix = tmp_dir / "page"
            try:
                subprocess.check_call(
                    ["pdftoppm", "-png", "-f", "1", "-l", "1", "-r", "120", str(target), str(out_prefix)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                first_png = next(tmp_dir.glob("page*.png"), None)
                if first_png:
                    pic = Gtk.Picture.new_for_filename(str(first_png))
                    pic.set_can_shrink(True)
                    pic.set_vexpand(True)
                    box.append(pic)
                else:
                    box.append(Gtk.Label(label="No se pudo renderizar la primera página del PDF.", xalign=0))
            except subprocess.SubprocessError:
                box.append(Gtk.Label(label="Error al renderizar PDF.", xalign=0))
        elif suffix in TEXT_EXTS or (mime and mime.startswith("text/")):
            content = target.read_text(encoding="utf-8", errors="replace")[:32768]
            tv = Gtk.TextView()
            tv.set_editable(False)
            tv.set_monospace(True)
            tv.get_buffer().set_text(content)
            sc = Gtk.ScrolledWindow()
            sc.set_vexpand(True)
            sc.set_child(tv)
            box.append(sc)
        else:
            info = f"Tipo: {mime or 'Desconocido'}\nRuta: {target}"
            if shutil.which("ffprobe"):
                try:
                    probe = subprocess.check_output(
                        ["ffprobe", "-v", "error", "-show_entries", "format=duration,bit_rate,format_long_name", "-of", "default=noprint_wrappers=1", str(target)],
                        text=True,
                        stderr=subprocess.DEVNULL,
                        timeout=3,
                    ).strip()
                    if probe:
                        info += f"\n\n{probe}"
                except (OSError, subprocess.SubprocessError):
                    pass
            box.append(Gtk.Label(label=info, xalign=0))

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect(
            "key-pressed",
            lambda _c, keyval, _code, _s: (gtk_app.quit(), True)[1]
            if keyval in (Gdk.KEY_Escape, Gdk.KEY_space)
            else False,
        )
        win.add_controller(key_ctrl)
        outer.append(box)
        win.set_child(outer)
        win.present()

    app.connect("activate", on_activate)
    try:
        return app.run([])
    finally:
        for td in tmp_dirs:
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
