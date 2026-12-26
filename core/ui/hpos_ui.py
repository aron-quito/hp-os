"""Shared macOS-grade GTK4 UI kit for hpOS v2.0 (CSS, icons, titlebars, grouped settings rows)."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path
from typing import Any, Callable

from hpos_common.config import get_runtime_dir, load_config
from hpos_common.theme import render_accent_css

ICONS_DIR = Path(__file__).resolve().parent / "icons"
STYLES_DIR = Path(__file__).resolve().parent / "styles"

HPOS_ICON_MAP: dict[str, str] = {
    "finder": "hpos-finder.svg",
    "thunar": "hpos-finder.svg",
    "system-file-manager": "hpos-finder.svg",
    "launchpad": "hpos-launchpad.svg",
    "hpos-launchpad": "hpos-launchpad.svg",
    "org.hpos.launchpad": "hpos-launchpad.svg",
    "terminal": "hpos-terminal.svg",
    "foot": "hpos-terminal.svg",
    "utilities-terminal": "hpos-terminal.svg",
    "spotlight": "hpos-spotlight.svg",
    "hpos-spotlight": "hpos-spotlight.svg",
    "org.hpos.spotlight": "hpos-spotlight.svg",
    "system-search": "hpos-spotlight.svg",
    "settings": "hpos-settings.svg",
    "hpos-settings": "hpos-settings.svg",
    "org.hpos.settings": "hpos-settings.svg",
    "preferences-system": "hpos-settings.svg",
    "monitor": "hpos-monitor.svg",
    "hpos-monitor": "hpos-monitor.svg",
    "org.hpos.monitor": "hpos-monitor.svg",
    "installer": "hpos-installer.svg",
    "hpos-installer": "hpos-installer.svg",
    "org.hpos.installer": "hpos-installer.svg",
    "system-software-install": "hpos-installer.svg",
    "welcome": "hpos-welcome.svg",
    "hpos-welcome": "hpos-welcome.svg",
    "org.hpos.welcome": "hpos-welcome.svg",
    "help-about": "hpos-welcome.svg",
}


def resolve_hpos_icon_path(icon_key: str) -> Path | None:
    """Resolve a logical icon key or app_id to a bundled macOS squircle SVG path."""
    key = (icon_key or "").strip().lower()
    if not key:
        return None
    filename = HPOS_ICON_MAP.get(key)
    if filename:
        path = ICONS_DIR / filename
        if path.is_file():
            return path
    # Try direct match <key>.svg
    if not key.endswith(".svg"):
        direct = ICONS_DIR / f"{key}.svg"
        if direct.is_file():
            return direct
    return None


def setup_hpos_theme(theme: str | None = None, accent: str | None = None) -> tuple[str, str]:
    """Configure GTK4 theme, icon theme, base CSS, and live accent overrides."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk

    cfg = load_config()
    disp_cfg = cfg.get("display", {})
    active_theme = (theme or disp_cfg.get("theme") or "dark").strip().lower()
    if active_theme not in ("dark", "light"):
        active_theme = "dark"
    active_accent = (accent or disp_cfg.get("accent") or "blue").strip().lower()

    gtk_settings = Gtk.Settings.get_default()
    if gtk_settings is not None:
        gtk_settings.set_property("gtk-application-prefer-dark-theme", active_theme == "dark")
        gtk_settings.set_property(
            "gtk-icon-theme-name",
            "Papirus-Dark" if active_theme == "dark" else "Papirus-Light",
        )
        gtk_settings.set_property("gtk-font-name", "Inter 10")

    display = Gdk.Display.get_default()
    if display is not None:
        css_file = STYLES_DIR / f"hpos-{active_theme}.css"
        if css_file.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_file))
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
            )
        accent_provider = Gtk.CssProvider()
        accent_css = render_accent_css(active_accent).encode("utf-8")
        try:
            accent_provider.load_from_data(accent_css)
        except TypeError:
            accent_provider.load_from_string(accent_css.decode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            display, accent_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
        )
    return active_theme, active_accent


def load_app_icon(icon_name: str, size: int = 36, app_id: str = "") -> Any:
    """Load vibrant bundled macOS squircle SVG, or full-color theme icon (avoiding white symbolics)."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk

    for candidate in (app_id, icon_name):
        svg_path = resolve_hpos_icon_path(candidate)
        if svg_path is not None:
            img = Gtk.Image.new_from_file(str(svg_path))
            img.set_pixel_size(size)
            return img

    display = Gdk.Display.get_default()
    if display is not None and icon_name:
        try:
            theme = Gtk.IconTheme.get_for_display(display)
            if theme.has_icon(icon_name):
                paintable = theme.lookup_icon(
                    icon_name,
                    None,
                    size,
                    1,
                    Gtk.TextDirection.NONE,
                    Gtk.IconLookupFlags.FORCE_REGULAR,
                )
                img = Gtk.Image.new_from_paintable(paintable)
                img.set_pixel_size(size)
                return img
        except Exception:
            pass

    img = Gtk.Image.new_from_icon_name(icon_name or "application-x-executable")
    img.set_pixel_size(size)
    return img


def build_macos_titlebar(win: Any, title: str, subtitle: str = "", allow_maximize: bool = True) -> Any:
    """Create a draggable macOS-style headerbar with red/yellow/green traffic lights."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    win.set_decorated(False)
    handle = Gtk.WindowHandle()
    bar = Gtk.CenterBox()
    bar.add_css_class("hpos-titlebar")

    lights = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
    lights.set_valign(Gtk.Align.CENTER)
    lights.set_margin_start(12)

    b_close = Gtk.Button()
    b_close.add_css_class("hpos-tl-btn")
    b_close.add_css_class("hpos-tl-close")
    b_close.set_tooltip_text("Cerrar")
    b_close.set_size_request(12, 12)
    b_close.connect("clicked", lambda _b: win.close())

    b_min = Gtk.Button()
    b_min.add_css_class("hpos-tl-btn")
    b_min.add_css_class("hpos-tl-min")
    b_min.set_tooltip_text("Minimizar (Super+Shift+H para recuperar)")
    b_min.set_size_request(12, 12)
    b_min.connect(
        "clicked",
        lambda _b: subprocess.Popen(
            ["hyprctl", "dispatch", "movetoworkspacesilent", "special:minimized"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ),
    )

    b_max = Gtk.Button()
    b_max.add_css_class("hpos-tl-btn")
    b_max.add_css_class("hpos-tl-max")
    b_max.set_tooltip_text("Maximizar / Restaurar")
    b_max.set_size_request(12, 12)
    b_max.set_sensitive(allow_maximize)

    def on_max(_b: Any) -> None:
        if win.is_maximized():
            win.unmaximize()
        else:
            win.maximize()

    b_max.connect("clicked", on_max)

    lights.append(b_close)
    lights.append(b_min)
    lights.append(b_max)
    bar.set_start_widget(lights)

    title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    title_box.set_valign(Gtk.Align.CENTER)
    lbl_t = Gtk.Label(label=title)
    lbl_t.add_css_class("hpos-titlebar-title")
    title_box.append(lbl_t)
    if subtitle:
        lbl_s = Gtk.Label(label=subtitle)
        lbl_s.add_css_class("hpos-titlebar-subtitle")
        title_box.append(lbl_s)
    bar.set_center_widget(title_box)

    spacer = Gtk.Box()
    spacer.set_size_request(62, -1)
    bar.set_end_widget(spacer)

    handle.set_child(bar)
    return handle


def build_settings_section(title: str) -> tuple[Any, Any]:
    """Build a macOS Sequoia inset grouped section: returns (outer_box, group_card)."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    outer.set_margin_bottom(8)
    if title:
        lbl = Gtk.Label(label=title, xalign=0)
        lbl.add_css_class("hpos-section-title")
        lbl.set_margin_start(4)
        outer.append(lbl)
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    card.add_css_class("hpos-group")
    outer.append(card)
    return outer, card


def build_settings_row(
    title: str,
    subtitle: str = "",
    right_widget: Any = None,
    icon_text: str | None = None,
    badge_bg: str = "#0a84ff",
    divider: bool = True,
) -> Any:
    """Build a clean macOS inset settings row with optional colored badge and right widget."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    row.add_css_class("hpos-row")
    if divider:
        row.add_css_class("hpos-row-divider")

    if icon_text:
        badge = Gtk.Label(label=icon_text)
        badge.set_halign(Gtk.Align.CENTER)
        badge.set_valign(Gtk.Align.CENTER)
        badge.set_size_request(26, 26)
        badge.add_css_class("hpos-icon-badge")
        prov = Gtk.CssProvider()
        css = f".hpos-badge-inline {{ background-color: {badge_bg}; color: #ffffff; }}".encode("utf-8")
        try:
            prov.load_from_data(css)
        except TypeError:
            prov.load_from_string(css.decode("utf-8"))
        badge.add_css_class("hpos-badge-inline")
        badge.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
        row.append(badge)

    text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    text_col.set_valign(Gtk.Align.CENTER)
    text_col.set_hexpand(True)
    lbl_t = Gtk.Label(label=title, xalign=0)
    lbl_t.set_ellipsize(3)
    text_col.append(lbl_t)
    if subtitle:
        lbl_s = Gtk.Label(label=subtitle, xalign=0)
        lbl_s.add_css_class("hpos-subtitle")
        lbl_s.set_ellipsize(3)
        text_col.append(lbl_s)
    row.append(text_col)

    if right_widget is not None:
        right_widget.set_valign(Gtk.Align.CENTER)
        row.append(right_widget)
    return row


def get_popover_dir(runtime_dir: Path | None = None) -> Path:
    """Return a private 0700 directory for coordinating macOS popover PID files."""
    base = runtime_dir if runtime_dir is not None else get_runtime_dir()
    pdir = base / "hpos-popovers"
    pdir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pdir, 0o700)
    except OSError:
        pass
    return pdir


def _default_pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _default_pid_kill(pid: int) -> bool:
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


def claim_popover(
    name: str,
    runtime_dir: Path | None = None,
    alive_fn: Callable[[int], bool] = _default_pid_alive,
    kill_fn: Callable[[int], bool] = _default_pid_kill,
    my_pid: int | None = None,
) -> bool:
    """Coordinate toggle-on-reclick & mutual exclusion for Waybar popovers.

    Returns False if the same popover was already open (it gets closed -> caller should exit).
    Returns True if caller claimed ownership (any sibling popover was closed).
    """
    pdir = get_popover_dir(runtime_dir)
    self_pid = my_pid if my_pid is not None else os.getpid()
    own_file = pdir / f"{name}.pid"

    # Toggle closed if this popover is already running
    if own_file.is_file():
        try:
            old_pid = int(own_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            old_pid = -1
        if old_pid > 0 and old_pid != self_pid and alive_fn(old_pid):
            kill_fn(old_pid)
            try:
                own_file.unlink()
            except OSError:
                pass
            return False

    # Close any sibling popover (mutual exclusion: menu vs control-center vs notifications)
    for pf in pdir.glob("*.pid"):
        if pf == own_file:
            continue
        try:
            sib_pid = int(pf.read_text(encoding="utf-8").strip())
            if sib_pid > 0 and sib_pid != self_pid and alive_fn(sib_pid):
                kill_fn(sib_pid)
        except (OSError, ValueError):
            pass
        try:
            pf.unlink()
        except OSError:
            pass

    own_file.write_text(f"{self_pid}\n", encoding="utf-8", newline="\n")
    return True


def release_popover(
    name: str,
    runtime_dir: Path | None = None,
    my_pid: int | None = None,
) -> None:
    """Remove popover PID file if owned by the current process."""
    self_pid = my_pid if my_pid is not None else os.getpid()
    pdir = (runtime_dir if runtime_dir is not None else get_runtime_dir()) / "hpos-popovers"
    own_file = pdir / f"{name}.pid"
    if not own_file.is_file():
        return
    try:
        recorded = int(own_file.read_text(encoding="utf-8").strip())
        if recorded == self_pid:
            own_file.unlink()
    except (OSError, ValueError):
        pass


def attach_popover_autoclose(win: Any, gtk_app: Any, grace_ms: int = 350) -> None:
    """Auto-dismiss a popover when clicking outside onto another window (macOS feel)."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib

    def _arm() -> bool:
        def _on_active(w: Any, _param: Any) -> None:
            if not w.is_active():
                gtk_app.quit()

        win.connect("notify::is-active", _on_active)
        return False

    GLib.timeout_add(grace_ms, _arm)
