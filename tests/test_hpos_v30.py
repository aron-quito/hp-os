"""Unit & regression tests for hpOS v3.0 (Sequoia GNOME Edition)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CORE_DIR = ROOT_DIR / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from ui.hpos_studio import format_hours_text, format_power_text


class TestHposV30(unittest.TestCase):
    def test_gnome_dconf_macos_defaults(self) -> None:
        dconf_file = ROOT_DIR / "desktop" / "gnome" / "00-hpos-macos"
        self.assertTrue(dconf_file.is_file())
        text = dconf_file.read_text(encoding="utf-8")
        self.assertIn("button-layout='close,minimize,maximize:'", text)
        self.assertIn("dynamic-workspaces=true", text)
        self.assertIn("natural-scroll=true", text)
        self.assertIn("tap-to-click=true", text)
        self.assertIn("crawling-interval=-2", text)
        self.assertIn("hpos-studio.desktop", text)
        self.assertIn("org.gnome.Nautilus.desktop", text)

        profile = (ROOT_DIR / "desktop" / "gnome" / "dconf-profile-user").read_text(encoding="utf-8")
        self.assertIn("system-db:hpos", profile)

    def test_macos_traffic_lights_css(self) -> None:
        for rel in ("desktop/gnome/gtk4-macos.css", "desktop/gnome/gtk3-macos.css"):
            css = (ROOT_DIR / rel).read_text(encoding="utf-8")
            self.assertIn("#ff5f57", css)
            self.assertIn("#febc2e", css)
            self.assertIn("#28c840", css)

    def test_gdm_autologin_and_live_cow_size(self) -> None:
        gdm_live = (ROOT_DIR / "desktop" / "gnome" / "gdm-custom-live.conf").read_text(encoding="utf-8")
        self.assertIn("WaylandEnable=true", gdm_live)
        self.assertIn("AutomaticLogin=hpos", gdm_live)

        live_entry = (ROOT_DIR / "iso" / "efiboot" / "loader" / "entries" / "01-hpos-live.conf").read_text(encoding="utf-8")
        self.assertIn("cow_spacesize=1G", live_entry)

        init_svc = (ROOT_DIR / "iso" / "airootfs" / "etc" / "systemd" / "system" / "hpos-live-init.service").read_text(encoding="utf-8")
        self.assertIn("Before=gdm.service", init_svc)

    def test_backlight_permissions_and_ld_preload_stripped(self) -> None:
        udev = (ROOT_DIR / "system" / "udev" / "99-hpos-power.rules").read_text(encoding="utf-8")
        self.assertIn('SUBSYSTEM=="backlight"', udev)
        self.assertIn("chgrp video", udev)

        boot_tune = (ROOT_DIR / "system" / "systemd" / "system" / "hpos-boot-tune.service").read_text(encoding="utf-8")
        self.assertIn("/sys/class/backlight/*/brightness", boot_tune)

        for ui_file in ("hpos_dock.py", "hpos_spotlight.py", "hpos_menu.py"):
            src = (ROOT_DIR / "core" / "ui" / ui_file).read_text(encoding="utf-8")
            self.assertIn('pop("LD_PRELOAD"', src, f"{ui_file} must strip LD_PRELOAD before spawning children")

    def test_v30_packages_and_no_legacy_bloat(self) -> None:
        for pkg_file in ("iso/packages.x86_64", "installer/packages.txt"):
            lines = {
                line.strip()
                for line in (ROOT_DIR / pkg_file).read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            }
            for required in (
                "gdm", "gnome-shell", "nautilus", "sushi", "gnome-control-center",
                "loupe", "papers", "celluloid", "gnome-console", "gnome-text-editor",
                "gnome-calculator", "gnome-clocks", "gnome-calendar", "gnome-system-monitor",
                "gnome-disk-utility", "flatpak", "xdg-desktop-portal-gnome",
            ):
                self.assertIn(required, lines, f"Missing {required} in {pkg_file}")
            for obsolete in ("gtk4-layer-shell", "greetd", "thunar"):
                self.assertNotIn(obsolete, lines, f"Unexpected legacy package {obsolete} in {pkg_file}")

    def test_hpos_studio_headless_helpers_and_installer_wiring(self) -> None:
        self.assertEqual(format_power_text(3.45, False, "Discharging"), "3.5 W")
        self.assertEqual(format_power_text(None, True, "Full"), "En corriente")
        self.assertEqual(format_hours_text(None, "Full"), "Completa")
        self.assertEqual(format_hours_text(4.5, "Discharging"), "4h 30m")

        install_sh = (ROOT_DIR / "installer" / "install-hpos.sh").read_text(encoding="utf-8")
        self.assertIn("write_wrapper hpos-studio", install_sh)
        self.assertIn("00-hpos-macos", install_sh)
        self.assertIn("dconf update", install_sh)
        self.assertIn("localsearch-3.service", install_sh)
        self.assertIn("gdm", install_sh)

        build_sh = (ROOT_DIR / "iso" / "build-iso.sh").read_text(encoding="utf-8")
        self.assertIn("display-manager.service", build_sh)
        self.assertIn("gdm.service", build_sh)


if __name__ == "__main__":
    unittest.main()
