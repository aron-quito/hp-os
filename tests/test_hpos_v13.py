"""Unit & regression tests for hpOS v1.3 (connectivity, theme engine, OSD, dock, settings, installer)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CORE_DIR = ROOT_DIR / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from hpos_common.connectivity import (
    connect_bluetooth,
    connect_wifi,
    disconnect_bluetooth,
    disconnect_wifi,
    get_active_wifi_ssid,
    get_bluetooth_enabled,
    get_wifi_enabled,
    is_dnd_enabled,
    is_night_shift_enabled,
    list_bluetooth_devices,
    scan_wifi_networks,
    set_bluetooth_enabled,
    set_dnd,
    set_night_shift,
    set_wifi_enabled,
)
from hpos_common.theme import apply_theme
from tools.hpos_osd import compute_brightness_pct, handle_brightness, handle_volume, parse_wpctl_volume
from ui.hpos_dock import match_running_classes
from ui.hpos_installer import build_install_command
from ui.hpos_settings import _format_hours, _format_power, render_trackpad_conf


class TestHposV13(unittest.TestCase):
    def test_wifi_parsing_dedup_and_connect(self) -> None:
        calls: list[list[str]] = []

        def fake_runner(args: list[str], _timeout: float) -> tuple[int, str, str]:
            calls.append(args)
            if args[:3] == ["nmcli", "radio", "wifi"] and len(args) == 3:
                return 0, "enabled\n", ""
            if args[:3] == ["nmcli", "radio", "wifi"] and len(args) == 4:
                return 0, "", ""
            if args[:4] == ["nmcli", "-t", "-f", "ACTIVE,SSID"]:
                return 0, "no:Vecino\\:5G\nyes:CasaFiber\n", ""
            if args[:4] == ["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY"]:
                return (
                    0,
                    "\n".join([
                        " :CafeNet:45:WPA2",
                        " :CafeNet:72:WPA2",
                        "*:CasaFiber:65:WPA2",
                        " : :90:WPA2",
                        " :Abierta\\:Lab:55:",
                    ]),
                    "",
                )
            if args[:4] == ["nmcli", "dev", "wifi", "connect"]:
                return 0, "Device 'wlan0' successfully activated", ""
            if args[:4] == ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE"]:
                return 0, "wlan0:wifi:connected\nenp2s0:ethernet:unavailable\n", ""
            if args[:3] == ["nmcli", "dev", "disconnect"]:
                return 0, "Device 'wlan0' disconnected", ""
            return 1, "", "unexpected"

        self.assertTrue(get_wifi_enabled(runner=fake_runner))
        self.assertTrue(set_wifi_enabled(False, runner=fake_runner))
        self.assertEqual(get_active_wifi_ssid(runner=fake_runner), "CasaFiber")

        nets = scan_wifi_networks(rescan=True, runner=fake_runner)
        self.assertEqual([n.ssid for n in nets], ["CasaFiber", "CafeNet", "Abierta:Lab"])
        self.assertTrue(nets[0].in_use)
        self.assertEqual(nets[1].signal, 72)
        self.assertEqual(nets[2].security, "Open")

        ok, msg = connect_wifi("CasaFiber", password="secret", runner=fake_runner)
        self.assertTrue(ok)
        self.assertIn("activated", msg)
        self.assertIn(["nmcli", "dev", "wifi", "connect", "CasaFiber", "password", "secret"], calls)

        ok_no_pw, _ = connect_wifi("Abierta:Lab", runner=fake_runner)
        self.assertTrue(ok_no_pw)
        self.assertIn(["nmcli", "dev", "wifi", "connect", "Abierta:Lab"], calls)

        ok_disc, _ = disconnect_wifi(runner=fake_runner)
        self.assertTrue(ok_disc)
        self.assertIn(["nmcli", "dev", "disconnect", "wlan0"], calls)

    def test_bluetooth_listing_and_actions(self) -> None:
        calls: list[list[str]] = []

        def fake_runner(args: list[str], _timeout: float) -> tuple[int, str, str]:
            calls.append(args)
            if args == ["bluetoothctl", "show"]:
                return 0, "Controller AA:BB\n\tPowered: yes\n", ""
            if args[:2] == ["bluetoothctl", "power"]:
                return 0, "Changing power succeeded", ""
            if args == ["bluetoothctl", "devices"]:
                return (
                    0,
                    "Device 11:22:33:44:55:66 AirPods Pro #4\n"
                    "Device AA:BB:CC:DD:EE:FF Redmi Buds 3 Lite\n"
                    "Device 99:88:77:66:55:44 TWS V5.1\n",
                    "",
                )
            if args == ["bluetoothctl", "devices", "Connected"]:
                return 0, "Device AA:BB:CC:DD:EE:FF Redmi Buds 3 Lite\n", ""
            if args == ["bluetoothctl", "devices", "Paired"]:
                return 0, "Device 11:22:33:44:55:66 AirPods Pro #4\n", ""
            if args[0] == "bluetoothctl" and args[1] in ("pair", "trust", "connect", "disconnect"):
                return 0, "OK", ""
            return 1, "", "unexpected"

        self.assertTrue(get_bluetooth_enabled(runner=fake_runner))
        self.assertTrue(set_bluetooth_enabled(False, runner=fake_runner))

        devs = list_bluetooth_devices(runner=fake_runner)
        self.assertEqual(len(devs), 3)
        self.assertEqual(devs[0].name, "Redmi Buds 3 Lite")
        self.assertTrue(devs[0].connected)
        self.assertTrue(devs[1].paired)
        self.assertFalse(devs[2].paired)

        ok, _ = connect_bluetooth("99:88:77:66:55:44", pair_first=True, runner=fake_runner)
        self.assertTrue(ok)
        self.assertIn(["bluetoothctl", "pair", "99:88:77:66:55:44"], calls)
        self.assertIn(["bluetoothctl", "trust", "99:88:77:66:55:44"], calls)
        self.assertIn(["bluetoothctl", "connect", "99:88:77:66:55:44"], calls)

        ok_disc, _ = disconnect_bluetooth("AA:BB:CC:DD:EE:FF", runner=fake_runner)
        self.assertTrue(ok_disc)
        self.assertIn(["bluetoothctl", "disconnect", "AA:BB:CC:DD:EE:FF"], calls)

    def test_night_shift_and_dnd_toggles(self) -> None:
        calls: list[list[str]] = []

        def fake_runner(args: list[str], _timeout: float) -> tuple[int, str, str]:
            calls.append(args)
            if args == ["pgrep", "-x", "gammastep"]:
                return 0, "1234\n", ""
            if args == ["makoctl", "mode"]:
                return 0, "default\ndo-not-disturb\n", ""
            return 0, "", ""

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state.json"
            self.assertTrue(is_night_shift_enabled(runner=fake_runner))
            self.assertTrue(set_night_shift(True, temp_k=4000, runner=fake_runner, user_state_path=state_path))
            self.assertIn(["gammastep", "-O", "4000"], calls)
            self.assertTrue(json.loads(state_path.read_text(encoding="utf-8"))["display"]["night_shift"])

            self.assertTrue(set_night_shift(False, runner=fake_runner, user_state_path=state_path))
            self.assertIn(["pkill", "-x", "gammastep"], calls)
            self.assertFalse(json.loads(state_path.read_text(encoding="utf-8"))["display"]["night_shift"])

        self.assertTrue(is_dnd_enabled(runner=fake_runner))
        self.assertTrue(set_dnd(True, runner=fake_runner))
        self.assertTrue(set_dnd(False, runner=fake_runner))
        self.assertIn(["makoctl", "mode", "-a", "do-not-disturb"], calls)
        self.assertIn(["makoctl", "mode", "-r", "do-not-disturb"], calls)

    def test_apply_theme_updates_gtk_and_state(self) -> None:
        gsettings_calls: list[list[str]] = []

        def fake_runner(args: list[str], _timeout: float) -> tuple[int, str, str]:
            gsettings_calls.append(args)
            return 0, "", ""

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            state_path = home / ".config" / "hpos" / "state.json"

            apply_theme("light", home=home, user_state_path=state_path, runner=fake_runner, restart_shell=True)
            gtk3 = (home / ".config" / "gtk-3.0" / "settings.ini").read_text(encoding="utf-8")
            gtk4 = (home / ".config" / "gtk-4.0" / "settings.ini").read_text(encoding="utf-8")
            self.assertIn("gtk-theme-name=adw-gtk3\n", gtk3)
            self.assertIn("gtk-application-prefer-dark-theme=0", gtk4)
            self.assertIn("Papirus-Light", gtk3)
            self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["display"]["theme"], "light")
            self.assertIn(["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", "prefer-light"], gsettings_calls)

            apply_theme("dark", home=home, user_state_path=state_path, runner=fake_runner, restart_shell=False)
            gtk3_dark = (home / ".config" / "gtk-3.0" / "settings.ini").read_text(encoding="utf-8")
            self.assertIn("gtk-theme-name=adw-gtk3-dark\n", gtk3_dark)
            self.assertIn("gtk-application-prefer-dark-theme=1", gtk3_dark)
            self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["display"]["theme"], "dark")

    def test_osd_helpers(self) -> None:
        self.assertEqual(parse_wpctl_volume("Volume: 0.45"), (45, False))
        self.assertEqual(parse_wpctl_volume("Volume: 0.60 [MUTED]"), (60, True))
        self.assertEqual(parse_wpctl_volume("Volume: 1.25"), (100, False))
        self.assertEqual(compute_brightness_pct(500, 1000), 50)
        self.assertEqual(compute_brightness_pct(10, 0), 0)

        calls: list[list[str]] = []

        def fake_runner(args: list[str], _timeout: float) -> tuple[int, str, str]:
            calls.append(args)
            if args[:2] == ["wpctl", "get-volume"]:
                return 0, "Volume: 0.55\n", ""
            if args == ["brightnessctl", "get"]:
                return 0, "300\n", ""
            if args == ["brightnessctl", "max"]:
                return 0, "1000\n", ""
            return 0, "", ""

        pct, muted = handle_volume("up", runner=fake_runner)
        self.assertEqual((pct, muted), (55, False))
        self.assertTrue(any(c[0] == "notify-send" and "int:value:55" in c for c in calls))

        br = handle_brightness("down", runner=fake_runner)
        self.assertEqual(br, 30)
        self.assertTrue(any(c[0] == "notify-send" and "int:value:30" in c for c in calls))

    def test_dock_match_running_classes(self) -> None:
        clients = [
            {"class": "firefox", "address": "0x1"},
            {"class": "org.hpos.Settings", "address": "0x2"},
            {"initialClass": "Thunar", "address": "0x3"},
        ]
        matched = match_running_classes(clients, ["thunar", "firefox", "foot", "org.hpos.settings", "org.hpos.welcome"])
        self.assertEqual(matched, {"thunar", "firefox", "org.hpos.settings"})

    def test_settings_format_and_trackpad_conf(self) -> None:
        self.assertNotIn("None", _format_power(None, True, "Full"))
        self.assertNotIn("None", _format_power(None, False, "Unknown"))
        self.assertNotIn("None", _format_hours(None, "Full"))
        self.assertNotIn("None", _format_hours(None, "Discharging"))
        self.assertEqual(_format_power(4.25, False, "Discharging"), "4.2 W")
        self.assertEqual(_format_hours(2.5, "Discharging"), "2h 30m")

        lua = render_trackpad_conf({"natural_scroll": True, "tap_to_click": True, "sensitivity": 0.25, "scroll_factor": 0.7})
        self.assertIn("tap_to_click", lua)
        self.assertNotIn("tap-to-click", lua)
        self.assertIn("0.25", lua)
        self.assertIn("0.70", lua)

    def test_installer_timezone_and_v13_regressions(self) -> None:
        cmd = build_install_command(
            "dualboot", "/dev/nvme0n1", "/dev/nvme0n1p1", "/dev/nvme0n1p4",
            "aron", "pw", "hpOS", "es", "America/Guayaquil",
        )
        self.assertIn("--timezone", cmd)
        self.assertIn("America/Guayaquil", cmd)

        # Obsolete Hyprland .conf files must be gone
        for obsolete in ("hyprland.conf", "hpos-input.conf", "hpos-animations.conf", "hpos-rules.conf"):
            self.assertFalse((ROOT_DIR / "desktop" / "hypr" / obsolete).exists(), f"Should be deleted: {obsolete}")

        # Foot uses modern [colors-dark]
        foot_ini = (ROOT_DIR / "desktop" / "foot" / "foot.ini").read_text(encoding="utf-8")
        self.assertIn("[colors-dark]", foot_ini)
        self.assertNotIn("\n[colors]\n", foot_ini)

        # Packages include v3.0 GNOME Sequoia Edition equivalents
        iso_pkgs = (ROOT_DIR / "iso" / "packages.x86_64").read_text(encoding="utf-8")
        for pkg in ("powertop", "openssh", "loupe", "papers", "nautilus", "sushi"):
            self.assertIn(pkg, iso_pkgs)


if __name__ == "__main__":
    unittest.main()
