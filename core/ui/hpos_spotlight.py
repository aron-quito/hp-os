#!/usr/bin/env python3
"""hpOS Spotlight v2.0 (Super+Space) — solid macOS split-pane launcher with icons & live preview."""

from __future__ import annotations

import argparse
import ast
import operator
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.config import get_runtime_dir
from optimizer.hpos_opt import DesktopApp, scan_apps

_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_UNIT_FACTORS: dict[tuple[str, str], float] = {
    ("km", "mi"): 0.621371,
    ("mi", "km"): 1.60934,
    ("m", "ft"): 3.28084,
    ("ft", "m"): 0.3048,
    ("cm", "in"): 0.393701,
    ("in", "cm"): 2.54,
    ("kg", "lb"): 2.20462,
    ("lb", "kg"): 0.453592,
    ("g", "oz"): 0.035274,
    ("oz", "g"): 28.3495,
    ("l", "gal"): 0.264172,
    ("gal", "l"): 3.78541,
    ("gb", "mb"): 1024.0,
    ("mb", "gb"): 1.0 / 1024.0,
    ("wh", "kwh"): 0.001,
    ("kwh", "wh"): 1000.0,
}


@dataclass
class SpotlightResult:
    kind: str  # calc | unit | action | app | file | web
    title: str
    subtitle: str
    badge: str = ""
    payload: str = ""
    score: int = 0
    icon: str = ""


SYSTEM_ACTIONS: list[tuple[str, str, str, str, str]] = [
    ("eco", "Modo Ahorro Extremo (Eco)", "Limita CPU a 7W y apaga blur/sombras", "hpos-power --mode eco", "hpos-settings"),
    ("balanced", "Modo Equilibrado", "Balance ideal para batería (10W PL1)", "hpos-power --mode balanced", "hpos-settings"),
    ("performance", "Modo Rendimiento", "Máxima fluidez en corriente (15W/25W)", "hpos-power --mode performance", "hpos-settings"),
    ("monitor", "Monitor de Actividad", "Procesos, RAM, batería y hpOS Doctor", "hpos-monitor", "hpos-monitor"),
    ("launchpad", "Aplicaciones (Launchpad)", "Cuadrícula visual de todas las apps", "hpos-launchpad", "hpos-launchpad"),
    ("settings", "Ajustes del Sistema", "Wi-Fi, Bluetooth, Sonido, Apariencia y Energía", "hpos-settings", "hpos-settings"),
    ("control", "Centro de Control", "Controles rápidos de sistema", "hpos-control-center", "hpos-settings"),
    ("doctor", "Ejecutar hpOS Doctor", "Auditar batería, i915, PC10 y zram", "foot -e sh -c 'hpos-doctor; read -p \"Enter para cerrar...\" _'", "hpos-monitor"),
    ("sleep", "Suspender (Safe Sleep)", "Entra en S3 y luego hiberna en 2h", "systemctl suspend-then-hibernate", "hpos-welcome"),
    ("lock", "Bloquear pantalla", "Bloqueo minimalista hyprlock", "hyprlock", "hpos-welcome"),
    ("screenshot", "Captura de pantalla (área)", "Guarda selección en el portapapeles", "sh -c 'grim -g \"$(slurp)\" - | wl-copy'", "hpos-spotlight"),
    ("dark mode", "Activar modo oscuro", "Cambia el tema visual de hpOS a oscuro", "hpos-settings --set-theme dark", "hpos-settings"),
    ("light mode", "Activar modo claro", "Cambia el tema visual de hpOS a claro", "hpos-settings --set-theme light", "hpos-settings"),
    ("wifi", "Ajustes de Wi-Fi", "Escaneo, conexión y modo RTL8821CE", "hpos-settings --page wifi", "hpos-settings"),
    ("bluetooth", "Bluetooth", "Emparejar auriculares y dispositivos", "hpos-settings --page bluetooth", "hpos-settings"),
    ("sound", "Sonido y Audio", "Salidas, micrófono y volumen PipeWire", "hpos-settings --page sound", "hpos-settings"),
    ("appearance", "Apariencia y Fondos", "Tema, color de énfasis y wallpaper", "hpos-settings --page appearance", "hpos-settings"),
    ("trackpad", "Trackpad y Teclado", "Scroll natural, gestos y distribución", "hpos-settings --page input", "hpos-settings"),
]


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return float(_UNARY_OPS[type(node.op)](_eval_node(node.operand)))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Exponent too large")
        return float(_BIN_OPS[type(node.op)](left, right))
    raise ValueError("Unsupported expression")


def safe_calc(expr: str) -> str | None:
    """Safely evaluate arithmetic expressions using Python AST (never eval())."""
    cleaned = expr.strip()
    if cleaned.startswith("="):
        cleaned = cleaned[1:].strip()
    if not cleaned or not re.fullmatch(r"[0-9+\-*/().% \t^]+", cleaned):
        return None
    if not any(ch in cleaned for ch in "+-*/%^"):
        return None
    cleaned = cleaned.replace("^", "**")
    try:
        tree = ast.parse(cleaned, mode="eval")
        val = _eval_node(tree)
        if abs(val - round(val)) < 1e-9:
            return str(int(round(val)))
        return f"{val:.6g}"
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError):
        return None


def convert_units(query: str) -> str | None:
    """Convert common units like '100 km to mi' or '25 c a f'."""
    match = re.fullmatch(
        r"\s*(-?\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s+(?:to|in|a|en)\s+([a-zA-Z]+)\s*",
        query,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    value = float(match.group(1))
    src = match.group(2).lower()
    dst = match.group(3).lower()

    if src == "c" and dst == "f":
        return f"{value * 9.0 / 5.0 + 32.0:.2f} °F"
    if src == "f" and dst == "c":
        return f"{(value - 32.0) * 5.0 / 9.0:.2f} °C"
    if src == "c" and dst == "k":
        return f"{value + 273.15:.2f} K"
    if src == "k" and dst == "c":
        return f"{value - 273.15:.2f} °C"

    factor = _UNIT_FACTORS.get((src, dst))
    if factor is None:
        return None
    return f"{value * factor:.4g} {dst}"


def _fuzzy_score(query: str, text: str) -> int:
    q = query.lower()
    t = text.lower()
    if t == q:
        return 100
    if t.startswith(q):
        return 85
    if q in t:
        return 65
    idx = 0
    for ch in t:
        if idx < len(q) and ch == q[idx]:
            idx += 1
    if idx == len(q):
        return 40
    return 0


class SpotlightEngine:
    """Pure search engine for hpOS Spotlight (zero background indexing daemon)."""

    def __init__(self, apps: list[DesktopApp] | None = None):
        self._apps = apps

    @property
    def apps(self) -> list[DesktopApp]:
        if self._apps is None:
            self._apps = scan_apps(filter_clutter=True)
        return self._apps

    def refresh_apps(self) -> None:
        self._apps = scan_apps(filter_clutter=True)

    def search(self, query: str, limit: int = 9, include_files: bool = False) -> list[SpotlightResult]:
        q = query.strip()
        results: list[SpotlightResult] = []

        if not q:
            seen_titles: set[str] = set()
            for app in self.apps[:7]:
                if app.name.lower() in seen_titles:
                    continue
                seen_titles.add(app.name.lower())
                results.append(self._app_to_result(app, score=50))
            if "monitor de actividad" not in seen_titles:
                results.append(
                    SpotlightResult("action", "Monitor de Actividad", "Procesos, RAM, batería y hpOS Doctor", "SYS", "hpos-monitor", 42, "hpos-monitor")
                )
            if "ajustes del sistema" not in seen_titles and "ajustes de hpos" not in seen_titles:
                results.append(
                    SpotlightResult("action", "Ajustes del Sistema", "Wi-Fi, Bluetooth, Sonido, Apariencia y Energía", "SYS", "hpos-settings", 40, "hpos-settings")
                )
            return results[:limit]

        if q.startswith("?"):
            term = q[1:].strip()
            if term:
                url = "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(term)
                return [
                    SpotlightResult("web", f"Buscar en la web: {term}", "Abrir en Firefox (hpOS Tuned)", "WEB", f"firefox {shlex.quote(url)}", 100, "firefox")
                ]

        calc_out = safe_calc(q)
        if calc_out is not None:
            results.append(
                SpotlightResult("calc", f"= {calc_out}", f"Copiar resultado de '{q}'", "CALC", calc_out, 120, "hpos-spotlight")
            )

        unit_out = convert_units(q)
        if unit_out is not None:
            results.append(
                SpotlightResult("unit", unit_out, f"Conversión: {q}", "UNIT", unit_out, 115, "hpos-spotlight")
            )

        if q.lower().startswith("optimize "):
            target = q[9:].strip()
            if target:
                results.append(
                    SpotlightResult(
                        "action",
                        f"Optimizar '{target}' con hpOS",
                        "Genera perfil Wayland/VA-API + slice App Nap",
                        "OPT",
                        f"hpos-opt optimize {shlex.quote(target)}",
                        110,
                        "hpos-settings",
                    )
                )

        for key, title, subtitle, cmd, icon in SYSTEM_ACTIONS:
            sc = max(_fuzzy_score(q, key), _fuzzy_score(q, title))
            if sc > 0:
                results.append(SpotlightResult("action", title, subtitle, "ACCIÓN", cmd, sc + 10, icon))

        for app in self.apps:
            sc = max(_fuzzy_score(q, app.name), _fuzzy_score(q, app.app_id))
            if sc > 0:
                results.append(self._app_to_result(app, score=sc))

        if include_files and len(q) >= 3:
            for file_res in self._search_files_on_demand(q, max_items=3):
                results.append(file_res)

        results.sort(key=lambda r: (-r.score, r.title.lower()))
        if not results:
            url = "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(q)
            results.append(
                SpotlightResult("web", f"Buscar '{q}' en la web", "Firefox (hpOS Tuned)", "WEB", f"firefox {shlex.quote(url)}", 10, "firefox")
            )
        return results[:limit]

    def _app_to_result(self, app: DesktopApp, score: int) -> SpotlightResult:
        if app.status == "optimized":
            badge = "hpOS"
        elif app.status == "optimizable":
            badge = "Opt"
        else:
            badge = ""
        sub = app.comment or ("; ".join(app.reasons) if app.reasons else app.toolkit)
        exec_clean = re.sub(r"\s+%[a-zA-Z]", "", app.exec_cmd).strip()
        icon_key = app.app_id if app.app_id.startswith("hpos-") or app.app_id in ("thunar", "foot") else (app.icon or app.app_id)
        return SpotlightResult("app", app.name, sub, badge, exec_clean, score, icon_key)

    def _search_files_on_demand(self, query: str, max_items: int = 3) -> list[SpotlightResult]:
        if not shutil.which("fd"):
            return []
        try:
            out = subprocess.check_output(
                ["fd", "--max-results", str(max_items), "--hidden", "--exclude", ".git", query, str(Path.home())],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
            )
        except (OSError, subprocess.SubprocessError):
            return []
        items: list[SpotlightResult] = []
        for line in out.splitlines():
            p = Path(line.strip())
            if p.exists():
                items.append(
                    SpotlightResult("file", p.name, str(p.parent), "ARCHIVO", f"xdg-open {shlex.quote(str(p))}", 35, "text-x-generic")
                )
        return items


def _execute_result(item: SpotlightResult) -> None:
    env = os.environ.copy()
    env.pop("LD_PRELOAD", None)
    if item.kind in ("calc", "unit"):
        if shutil.which("wl-copy"):
            subprocess.Popen(["wl-copy", item.payload], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        return
    if item.payload:
        subprocess.Popen(
            shlex.split(item.payload),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )


def _socket_path() -> Path:
    return get_runtime_dir() / "hpos-spotlight.sock"


def _send_toggle() -> bool:
    sock_path = _socket_path()
    if not sock_path.exists() or not hasattr(socket, "AF_UNIX"):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            sock.connect(str(sock_path))
            sock.sendall(b"toggle\n")
        return True
    except OSError:
        return False


def _launch_gtk(daemon_mode: bool = False) -> int:
    import threading
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk
    from ui.hpos_ui import load_app_icon, setup_hpos_theme

    try:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LayerShell
        has_layer_shell = True
    except (ValueError, ImportError):
        has_layer_shell = False

    engine = SpotlightEngine()
    app = Gtk.Application(application_id="org.hpos.Spotlight")
    win_ref: dict[str, Any] = {}

    def on_activate(gtk_app: Gtk.Application) -> None:
        if "win" in win_ref:
            win = win_ref["win"]
            win.set_visible(not win.is_visible())
            if win.is_visible():
                setup_hpos_theme()
                engine.refresh_apps()
                win_ref["entry"].set_text("")
                win_ref["entry"].grab_focus()
            return

        setup_hpos_theme()

        win = Gtk.ApplicationWindow(application=gtk_app, title="hpOS Spotlight")
        win.set_default_size(680, 410)
        win.set_decorated(False)
        win.set_resizable(False)
        win.add_css_class("hpos-surface")
        if has_layer_shell:
            try:
                LayerShell.init_for_window(win)
                LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
                LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
                LayerShell.set_namespace(win, "hpos-spotlight")
            except Exception:
                pass

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Top Search Bar
        search_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search_bar.set_margin_top(10)
        search_bar.set_margin_bottom(8)
        search_bar.set_margin_start(14)
        search_bar.set_margin_end(14)
        search_icon = load_app_icon("hpos-spotlight", size=24)
        entry = Gtk.Entry()
        entry.set_placeholder_text("Spotlight — apps, = cálculo, unidades, acciones...")
        entry.add_css_class("hpos-spotlight-entry")
        entry.set_hexpand(True)
        esc_hint = Gtk.Label(label="Esc")
        esc_hint.add_css_class("hpos-subtitle")
        search_bar.append(search_icon)
        search_bar.append(entry)
        search_bar.append(esc_hint)
        root.append(search_bar)
        root.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Split Content: Results Left + Live Preview Right
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        split.set_vexpand(True)

        listbox = Gtk.ListBox()
        listbox.add_css_class("hpos-spotlight-list")
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_size_request(400, -1)
        scrolled.set_vexpand(True)
        scrolled.set_margin_top(6)
        scrolled.set_margin_bottom(8)
        scrolled.set_margin_start(8)
        scrolled.set_margin_end(6)
        scrolled.set_child(listbox)

        preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        preview.add_css_class("hpos-spotlight-preview")
        preview.set_size_request(260, -1)
        preview.set_hexpand(True)
        preview.set_valign(Gtk.Align.FILL)
        preview.set_halign(Gtk.Align.FILL)

        split.append(scrolled)
        split.append(preview)
        root.append(split)
        win.set_child(root)

        current_results: list[SpotlightResult] = []

        def update_preview(item: SpotlightResult | None) -> None:
            while (ch := preview.get_first_child()) is not None:
                preview.remove(ch)
            if item is None:
                return
            spacer_top = Gtk.Box()
            spacer_top.set_vexpand(True)
            preview.append(spacer_top)

            if item.kind in ("calc", "unit"):
                big = Gtk.Label(label=item.title, wrap=True)
                big.add_css_class("hpos-giant-value")
                preview.append(big)
                sub = Gtk.Label(label=item.subtitle, wrap=True)
                sub.add_css_class("hpos-subtitle")
                preview.append(sub)
            else:
                ico = load_app_icon(item.icon or "application-x-executable", size=64)
                ico.set_halign(Gtk.Align.CENTER)
                preview.append(ico)
                lbl_t = Gtk.Label(label=item.title, wrap=True)
                lbl_t.add_css_class("hpos-title")
                preview.append(lbl_t)
                lbl_s = Gtk.Label(label=item.subtitle, wrap=True)
                lbl_s.add_css_class("hpos-subtitle")
                preview.append(lbl_s)

            if item.badge:
                b_lbl = Gtk.Label(label=item.badge)
                b_lbl.add_css_class("hpos-status-ok" if item.badge == "hpOS" else "hpos-status-info")
                preview.append(b_lbl)

            spacer_bot = Gtk.Box()
            spacer_bot.set_vexpand(True)
            preview.append(spacer_bot)

            hint = Gtk.Label(label="Enter para copiar" if item.kind in ("calc", "unit") else "Enter para abrir")
            hint.add_css_class("hpos-subtitle")
            preview.append(hint)

        def populate(query: str) -> None:
            nonlocal current_results
            while (row := listbox.get_row_at_index(0)) is not None:
                listbox.remove(row)
            current_results = engine.search(query, include_files=len(query.strip()) >= 3)
            for item in current_results:
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                ico = load_app_icon(item.icon or "application-x-executable", size=24)
                row_box.append(ico)
                text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                text_box.set_hexpand(True)
                lbl_t = Gtk.Label(label=item.title, xalign=0)
                lbl_t.set_ellipsize(3)
                lbl_s = Gtk.Label(label=item.subtitle, xalign=0)
                lbl_s.add_css_class("hpos-subtitle")
                lbl_s.set_ellipsize(3)
                text_box.append(lbl_t)
                text_box.append(lbl_s)
                row_box.append(text_box)
                if item.badge:
                    badge = Gtk.Label(label=item.badge)
                    badge.add_css_class("hpos-status-ok" if item.badge == "hpOS" else "hpos-subtitle")
                    row_box.append(badge)
                listbox.append(row_box)
            if current_results:
                listbox.select_row(listbox.get_row_at_index(0))
                update_preview(current_results[0])
            else:
                update_preview(None)

        def on_row_sel(_lb: Any, row: Any) -> None:
            if row is not None and 0 <= row.get_index() < len(current_results):
                update_preview(current_results[row.get_index()])

        def run_selected() -> None:
            row = listbox.get_selected_row()
            if row is not None and 0 <= row.get_index() < len(current_results):
                _execute_result(current_results[row.get_index()])
            if daemon_mode:
                win.set_visible(False)
            else:
                gtk_app.quit()

        entry.connect("changed", lambda e: populate(e.get_text()))
        entry.connect("activate", lambda _e: run_selected())
        listbox.connect("row-selected", on_row_sel)
        listbox.connect("row-activated", lambda _lb, _r: run_selected())

        key_ctrl = Gtk.EventControllerKey()

        def on_key(_ctrl: Any, keyval: int, _code: int, _state: Any) -> bool:
            if keyval == Gdk.KEY_Escape:
                if daemon_mode:
                    win.set_visible(False)
                else:
                    gtk_app.quit()
                return True
            if keyval in (Gdk.KEY_Down, Gdk.KEY_Up):
                sel = listbox.get_selected_row()
                idx = sel.get_index() if sel else -1
                nxt = idx + (1 if keyval == Gdk.KEY_Down else -1)
                row = listbox.get_row_at_index(max(0, nxt))
                if row is not None:
                    listbox.select_row(row)
                return True
            return False

        key_ctrl.connect("key-pressed", on_key)
        win.add_controller(key_ctrl)

        populate("")
        win_ref["win"] = win
        win_ref["entry"] = entry
        win.set_visible(not daemon_mode)
        if not daemon_mode:
            entry.grab_focus()

        if daemon_mode and hasattr(socket, "AF_UNIX"):
            sock_path = _socket_path()
            sock_path.parent.mkdir(parents=True, exist_ok=True)
            if sock_path.exists():
                sock_path.unlink()

            def _serve() -> None:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as srv:
                    srv.bind(str(sock_path))
                    os.chmod(sock_path, 0o600)
                    srv.listen(4)
                    while True:
                        conn, _ = srv.accept()
                        with conn:
                            _ = conn.recv(64)
                            GLib.idle_add(lambda: (on_activate(gtk_app), False)[1])

            threading.Thread(target=_serve, daemon=True).start()

    app.connect("activate", on_activate)
    return app.run([])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hpos-spotlight", description="hpOS Spotlight Launcher v2.0")
    parser.add_argument("--daemon", action="store_true", help="Run resident Spotlight daemon")
    parser.add_argument("--toggle", action="store_true", help="Toggle running Spotlight window")
    parser.add_argument("--query", help="Run a headless CLI search and print results")
    args = parser.parse_args(argv)

    if args.query is not None:
        engine = SpotlightEngine()
        for r in engine.search(args.query):
            print(f"[{r.badge or r.kind}] {r.title} — {r.subtitle}")
        return 0

    if args.toggle and _send_toggle():
        return 0

    return _launch_gtk(daemon_mode=args.daemon)


if __name__ == "__main__":
    raise SystemExit(main())
