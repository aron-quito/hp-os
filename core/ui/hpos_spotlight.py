#!/usr/bin/env python3
"""hpOS Spotlight (Super+Space) — instant launcher, safe AST calculator, unit converter & on-demand file search."""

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

from hpos_common.config import get_runtime_dir, load_config
from optimizer.hpos_opt import DesktopApp, scan_apps

# Safe AST operators for Spotlight calculator (NO eval())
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


SYSTEM_ACTIONS: list[tuple[str, str, str, str]] = [
    ("eco", "Modo Ahorro Extremo (Eco)", "Limita CPU a 7W y apaga blur/sombras", "hpos-power --mode eco"),
    ("balanced", "Modo Equilibrado", "Balance ideal para batería (10W PL1)", "hpos-power --mode balanced"),
    ("performance", "Modo Rendimiento", "Máxima fluidez en corriente (15W/25W)", "hpos-power --mode performance"),
    ("settings", "Ajustes de hpOS", "Batería, App Nap, Trackpad y Pantalla", "hpos-settings"),
    ("control", "Centro de Control", "Controles rápidos de sistema", "hpos-control-center"),
    ("doctor", "Ejecutar hpOS Doctor", "Auditar batería, i915, PC10 y zram", "foot -e sh -c 'hpos-doctor; read -p \"Enter para cerrar...\" _'"),
    ("sleep", "Suspender (Safe Sleep)", "Entra en S3 y luego hiberna en 2h", "systemctl suspend-then-hibernate"),
    ("lock", "Bloquear pantalla", "Bloqueo minimalista hyprlock", "hyprlock"),
    ("screenshot", "Captura de pantalla (área)", "Guarda selección en el portapapeles", "sh -c 'grim -g \"$(slurp)\" - | wl-copy'"),
    ("dark mode", "Activar modo oscuro", "Cambia el tema visual de hpOS a oscuro", "python3 /usr/local/lib/hpos/ui/hpos_settings.py --set-theme dark"),
    ("light mode", "Activar modo claro", "Cambia el tema visual de hpOS a claro", "python3 /usr/local/lib/hpos/ui/hpos_settings.py --set-theme light"),
    ("wifi", "Ajustes de Red y Wi-Fi", "Incluye modo estabilidad RTL8821CE", "hpos-settings --page network"),
    ("bluetooth", "Bluetooth", "Gestionar auriculares y dispositivos", "hpos-settings --page network"),
    ("trackpad", "Trackpad y Gestos ELAN0709", "Configura scroll natural y gestos", "hpos-settings --page trackpad"),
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
    # Subsequence match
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
            self._apps = scan_apps()
        return self._apps

    def refresh_apps(self) -> None:
        self._apps = scan_apps()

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
            if "ajustes de hpos" not in seen_titles:
                results.append(
                    SpotlightResult("action", "Ajustes de hpOS", "Batería, App Nap, Trackpad y Pantalla", "SYS", "hpos-settings", 40)
                )
            return results[:limit]

        # Web explicit prefix
        if q.startswith("?"):
            term = q[1:].strip()
            if term:
                url = "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(term)
                return [
                    SpotlightResult("web", f"Buscar en la web: {term}", "Abrir en Firefox (hpOS Tuned)", "WEB", f"firefox {shlex.quote(url)}", 100)
                ]

        # Calculator
        calc_out = safe_calc(q)
        if calc_out is not None:
            results.append(
                SpotlightResult("calc", f"= {calc_out}", f"Copiar resultado de '{q}'", "CALC", calc_out, 120)
            )

        # Unit converter
        unit_out = convert_units(q)
        if unit_out is not None:
            results.append(
                SpotlightResult("unit", unit_out, f"Conversión: {q}", "UNIT", unit_out, 115)
            )

        # Optimize shortcut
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
                    )
                )

        # System actions
        for key, title, subtitle, cmd in SYSTEM_ACTIONS:
            sc = max(_fuzzy_score(q, key), _fuzzy_score(q, title))
            if sc > 0:
                results.append(SpotlightResult("action", title, subtitle, "ACCIÓN", cmd, sc + 10))

        # Applications with optimization status badge
        for app in self.apps:
            sc = max(_fuzzy_score(q, app.name), _fuzzy_score(q, app.app_id))
            if sc > 0:
                results.append(self._app_to_result(app, score=sc))

        # Optional on-demand file search via fd (never runs a daemon)
        if include_files and len(q) >= 3:
            for file_res in self._search_files_on_demand(q, max_items=3):
                results.append(file_res)

        results.sort(key=lambda r: (-r.score, r.title.lower()))
        if not results:
            url = "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(q)
            results.append(
                SpotlightResult("web", f"Buscar '{q}' en la web", "Firefox (hpOS Tuned)", "WEB", f"firefox {shlex.quote(url)}", 10)
            )
        return results[:limit]

    def _app_to_result(self, app: DesktopApp, score: int) -> SpotlightResult:
        badge = "⚡ hpOS" if app.status == "optimized" else ("🔧 Opt" if app.status == "optimizable" else "⚠ Std")
        sub = app.comment or ("; ".join(app.reasons) if app.reasons else app.toolkit)
        exec_clean = re.sub(r"\s+%[a-zA-Z]", "", app.exec_cmd).strip()
        return SpotlightResult("app", app.name, sub, badge, exec_clean, score)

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
                    SpotlightResult("file", p.name, str(p.parent), "ARCHIVO", f"xdg-open {shlex.quote(str(p))}", 35)
                )
        return items


def _execute_result(item: SpotlightResult) -> None:
    if item.kind in ("calc", "unit"):
        if shutil.which("wl-copy"):
            subprocess.Popen(["wl-copy", item.payload], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    if item.payload:
        subprocess.Popen(
            shlex.split(item.payload),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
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

    try:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LayerShell
        has_layer_shell = True
    except (ValueError, ImportError):
        has_layer_shell = False

    engine = SpotlightEngine()
    cfg = load_config()
    theme = cfg.get("display", {}).get("theme", "dark")
    css_file = Path(__file__).resolve().parent / "styles" / f"hpos-{theme}.css"

    app = Gtk.Application(application_id="org.hpos.Spotlight")
    win_ref: dict[str, Any] = {}

    def on_activate(gtk_app: Gtk.Application) -> None:
        if "win" in win_ref:
            win = win_ref["win"]
            win.set_visible(not win.is_visible())
            if win.is_visible():
                engine.refresh_apps()
                win_ref["entry"].set_text("")
                win_ref["entry"].grab_focus()
            return

        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None:
            gtk_settings.set_property("gtk-application-prefer-dark-theme", theme == "dark")

        if css_file.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_file))
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
            )

        win = Gtk.ApplicationWindow(application=gtk_app, title="hpOS Spotlight")
        win.set_default_size(620, 390)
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

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(12)
        box.set_margin_end(12)

        entry = Gtk.Entry()
        entry.set_placeholder_text("Spotlight — apps, = cálculo, unidades, acciones...")
        entry.add_css_class("hpos-spotlight-entry")
        box.append(entry)

        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        box.append(sep)

        listbox = Gtk.ListBox()
        listbox.add_css_class("hpos-spotlight-list")
        scrolled = Gtk.ScrolledWindow()
        scrolled.add_css_class("hpos-spotlight-scroll")
        scrolled.set_vexpand(True)
        scrolled.set_child(listbox)
        box.append(scrolled)
        win.set_child(box)

        current_results: list[SpotlightResult] = []

        def populate(query: str) -> None:
            nonlocal current_results
            while (row := listbox.get_row_at_index(0)) is not None:
                listbox.remove(row)
            current_results = engine.search(query, include_files=len(query.strip()) >= 3)
            for item in current_results:
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                text_box.set_hexpand(True)
                lbl_t = Gtk.Label(label=item.title, xalign=0)
                lbl_s = Gtk.Label(label=item.subtitle, xalign=0)
                lbl_s.add_css_class("hpos-subtitle")
                text_box.append(lbl_t)
                text_box.append(lbl_s)
                row_box.append(text_box)
                if item.badge:
                    badge = Gtk.Label(label=item.badge)
                    badge.add_css_class("hpos-badge-ok" if "hpOS" in item.badge else "hpos-subtitle")
                    row_box.append(badge)
                listbox.append(row_box)
            if current_results:
                listbox.select_row(listbox.get_row_at_index(0))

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
    parser = argparse.ArgumentParser(prog="hpos-spotlight", description="hpOS Spotlight Launcher")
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
