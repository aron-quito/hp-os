"""Unit & regression tests for hpOS v2.0 (macOS overhaul, audio, system_info, icons, UI kit)."""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parent.parent
CORE_DIR = ROOT_DIR / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from daemons.hpos_appnapd import AppNapController, is_native_hpos_or_system_class
from hpos_common.audio import (
    get_media_status,
    media_control,
    parse_wpctl_status,
    set_default_audio_device,
)
from hpos_common.connectivity import (
    forget_wifi,
    get_wifi_details,
    list_network_interfaces,
    remove_bluetooth,
    scan_bluetooth_discover,
)
from hpos_common.system_info import (
    dismiss_all_notifications,
    kill_process,
    list_disk_usage,
    list_notifications_history,
    list_processes,
    read_memory_info,
)
from hpos_common.theme import ACCENT_COLORS, apply_theme, render_accent_css
from optimizer.hpos_opt import scan_apps
from tools.hpos_doctor import _parse_i915_from_cmdline, run_audit
from tools.hpos_wallpaper import WALLPAPER_PRESETS, render_wallpaper_png
from ui.hpos_ui import resolve_hpos_icon_path


class TestHposV20(unittest.TestCase):
    def test_native_hpos_apps_exempt_and_no_spam_notices(self) -> None:
        self.assertTrue(is_native_hpos_or_system_class("org.hpos.Welcome"))
        self.assertTrue(is_native_hpos_or_system_class("org.hpos.Spotlight"))
        self.assertTrue(is_native_hpos_or_system_class("org.hpos.Settings"))
        self.assertTrue(is_native_hpos_or_system_class("hpos-monitor"))
        self.assertTrue(is_native_hpos_or_system_class("Thunar"))
        self.assertFalse(is_native_hpos_or_system_class("slack"))

        notices: list[tuple[str, str]] = []
        ctrl = AppNapController(
            throttle_sec=10,
            freeze_sec=30,
            known_profiles={"firefox"},
            apply_fn=lambda _a, _s: None,
            notify_fn=lambda t, b: notices.append((t, b)),
        )
        ctrl.sync_clients([
            {"address": "0x1", "pid": 100, "class": "org.hpos.Welcome", "workspace": {"id": 1}},
            {"address": "0x2", "pid": 101, "class": "org.hpos.Spotlight", "workspace": {"id": 1}},
            {"address": "0x3", "pid": 102, "class": "org.hpos.Settings", "workspace": {"id": 1}},
            {"address": "0x4", "pid": 103, "class": "thunar", "workspace": {"id": 2}},
        ], now=0.0)
        self.assertEqual(notices, [])
        counts = ctrl.evaluate(now=120.0)
        self.assertEqual(counts["EXEMPT"], 4)
        self.assertEqual(counts["NAPPING"], 0)
        self.assertEqual(counts["FROZEN"], 0)

    def test_optimizer_native_apps_and_clutter_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for fname, name, exec_cmd in (
                ("hpos-settings.desktop", "Ajustes", "/usr/local/bin/hpos-settings"),
                ("foot.desktop", "Foot", "/usr/bin/foot"),
                ("xfce4-about.desktop", "About Xfce", "xfce4-about"),
                ("thunar-bulk-rename.desktop", "Bulk Rename", "thunar --bulk-rename"),
                ("firefox.desktop", "Firefox", "firefox %u"),
            ):
                (d / fname).write_text(
                    f"[Desktop Entry]\nType=Application\nName={name}\nExec={exec_cmd}\n",
                    encoding="utf-8",
                    newline="\n",
                )
            raw = scan_apps(app_dirs=[d], profiles={}, filter_clutter=False)
            self.assertEqual(len(raw), 5)

            clean = scan_apps(app_dirs=[d], profiles={}, filter_clutter=True)
            ids = {a.app_id for a in clean}
            self.assertEqual(ids, {"hpos-settings", "foot", "firefox"})
            by_id = {a.app_id: a for a in clean}
            self.assertEqual(by_id["hpos-settings"].status, "optimized")
            self.assertEqual(by_id["foot"].status, "optimized")

    def test_doctor_i915_cmdline_fallback_on_permission_error(self) -> None:
        parsed = _parse_i915_from_cmdline("quiet i915.enable_fbc=1 i915.enable_psr=1 i915.enable_dc=2 i915.enable_guc=2")
        self.assertEqual(parsed, {"fbc": "1", "psr": "1", "dc": "2", "guc": "2"})

        with tempfile.TemporaryDirectory() as tmp:
            sysfs = Path(tmp) / "sys"
            proc = Path(tmp) / "proc"
            (sysfs / "module" / "i915" / "parameters").mkdir(parents=True)
            proc.mkdir(parents=True)
            (proc / "cmdline").write_text(
                "quiet i915.enable_fbc=1 i915.enable_psr=1 i915.enable_dc=2 i915.enable_guc=2\n",
                encoding="utf-8",
            )
            orig_read = Path.read_text

            def fake_read_text(self_p: Path, *args, **kwargs):
                if "i915/parameters" in str(self_p):
                    raise PermissionError("Permission denied")
                return orig_read(self_p, *args, **kwargs)

            with mock.patch.object(Path, "read_text", fake_read_text):
                report = run_audit(sysfs_root=sysfs, proc_root=proc, env_files=[])
            i915 = next(c for c in report["checks"] if c["key"] == "i915")
            self.assertEqual(i915["status"], "ok")
            self.assertIn("fbc=1", i915["value"])
            self.assertIn("(cmdline)", i915["value"])

    def test_audio_and_media_helpers(self) -> None:
        wpctl_sample = """PipeWire 'pipewire-0'
Audio
 ├─ Sinks:
 │  *   48. Built-in Audio Analog Stereo        [vol: 0.40]
 │      52. AirPods Pro                         [vol: 0.80]
 ├─ Sources:
 │  *   49. Built-in Audio Analog Stereo        [vol: 1.00]
Video
 ├─ Devices:
"""
        sinks, sources = parse_wpctl_status(wpctl_sample)
        self.assertEqual(len(sinks), 2)
        self.assertTrue(sinks[0].is_default)
        self.assertEqual(sinks[0].dev_id, "48")
        self.assertEqual(sinks[1].name, "AirPods Pro")
        self.assertEqual(len(sources), 1)
        self.assertTrue(sources[0].is_default)

        calls: list[list[str]] = []

        def fake_runner(args: list[str], _timeout: float) -> tuple[int, str, str]:
            calls.append(args)
            if args[0] == "playerctl" and args[1] == "metadata":
                return 0, "Playing\tBlinding Lights\tThe Weeknd\tfirefox\n", ""
            return 0, "", ""

        self.assertTrue(set_default_audio_device("52", runner=fake_runner))
        self.assertFalse(set_default_audio_device("bad", runner=fake_runner))
        m = get_media_status(runner=fake_runner)
        self.assertEqual((m.status, m.title, m.artist, m.player), ("Playing", "Blinding Lights", "The Weeknd", "firefox"))
        self.assertTrue(media_control("play-pause", runner=fake_runner))
        self.assertFalse(media_control("rm-rf", runner=fake_runner))

    def test_connectivity_v20_extensions(self) -> None:
        calls: list[list[str]] = []

        def fake_runner(args: list[str], _timeout: float) -> tuple[int, str, str]:
            calls.append(args)
            if args[:4] == ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION"]:
                return 0, "wlan0:wifi:connected:CasaFiber\nlo:loopback:connected-externally:lo\nenp2s0:ethernet:unavailable:\n", ""
            if args[:3] == ["nmcli", "-g", "IP4.ADDRESS"]:
                return 0, "192.168.1.42/24\n", ""
            if args[:4] == ["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY"]:
                return 0, "*:CasaFiber:84:WPA2\n", ""
            if args == ["bluetoothctl", "devices"]:
                return 0, "Device AA:BB:CC:DD:EE:FF Redmi Buds 3 Lite\n", ""
            if args[:2] == ["bluetoothctl", "devices"]:
                return 0, "", ""
            return 0, "OK", ""

        ifaces = list_network_interfaces(runner=fake_runner)
        self.assertEqual(len(ifaces), 2)
        self.assertEqual(ifaces[0].ip4, "192.168.1.42/24")

        det = get_wifi_details(runner=fake_runner)
        self.assertEqual(det["connected"], "true")
        self.assertEqual(det["ssid"], "CasaFiber")
        self.assertEqual(det["ip4"], "192.168.1.42/24")

        ok_f, _ = forget_wifi("CasaFiber", runner=fake_runner)
        self.assertTrue(ok_f)
        self.assertIn(["nmcli", "con", "delete", "id", "CasaFiber"], calls)

        devs = scan_bluetooth_discover(5, runner=fake_runner)
        self.assertEqual(len(devs), 1)
        self.assertTrue(any(c[:3] == ["bluetoothctl", "--timeout", "5"] for c in calls))
        ok_r, _ = remove_bluetooth("AA:BB:CC:DD:EE:FF", runner=fake_runner)
        self.assertTrue(ok_r)

    def test_system_info_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp) / "proc"
            proc.mkdir()
            (proc / "meminfo").write_text(
                "MemTotal:        4000000 kB\n"
                "MemAvailable:    2500000 kB\n"
                "SwapTotal:       4000000 kB\n"
                "SwapFree:        3500000 kB\n",
                encoding="utf-8",
            )
            p1 = proc / "1234"
            p1.mkdir()
            (p1 / "status").write_text("Name:\tfirefox\nState:\tS (sleeping)\nVmRSS:\t204800 kB\n", encoding="utf-8")
            (p1 / "cmdline").write_bytes(b"/usr/bin/firefox\x00--wayland\x00")

            mem = read_memory_info(proc_root=proc)
            self.assertAlmostEqual(mem["used_pct"], 37.5, places=1)
            self.assertGreater(mem["swap_used_mb"], 400.0)

            procs = list_processes(proc_root=proc)
            self.assertEqual(len(procs), 1)
            self.assertEqual(procs[0].name, "firefox")
            self.assertAlmostEqual(procs[0].rss_mb, 200.0, places=1)

        ok_pid, _ = kill_process(1)
        self.assertFalse(ok_pid)

        def fake_runner(args: list[str], _timeout: float) -> tuple[int, str, str]:
            if args == ["df", "-hP"]:
                return 0, "Filesystem Size Used Avail Use% Mounted on\n/dev/nvme0n1p2 50G 10G 40G 20% /\ntmpfs 2G 0 2G 0% /dev/shm\n", ""
            if args == ["makoctl", "history"]:
                return 0, "Notification 1: Hola mundo\n  App name: hpOS\n  Body: Bienvenido a v2.0\n  Urgency: low\n", ""
            return 0, "", ""

        disks = list_disk_usage(runner=fake_runner)
        self.assertEqual(len(disks), 1)
        self.assertEqual(disks[0].mount, "/")
        self.assertEqual(disks[0].pct, 20)

        notes = list_notifications_history(runner=fake_runner)
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].summary, "Hola mundo")
        self.assertIn("v2.0", notes[0].body)
        self.assertTrue(dismiss_all_notifications(runner=fake_runner))

    def test_wallpaper_presets_and_accent_theme(self) -> None:
        self.assertEqual(len(WALLPAPER_PRESETS), 6)
        for preset in WALLPAPER_PRESETS:
            png = render_wallpaper_png(width=32, height=18, preset=preset)
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(struct.unpack(">II", png[16:24]), (32, 18))

        self.assertIn("#bf5af2", render_accent_css("purple"))
        self.assertEqual(len(ACCENT_COLORS), 6)

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            st = home / ".config" / "hpos" / "state.json"
            apply_theme("dark", accent="purple", home=home, user_state_path=st, restart_shell=False)
            data = json.loads(st.read_text(encoding="utf-8"))
            self.assertEqual(data["display"]["accent"], "purple")

    def test_svg_icons_valid_and_v20_regressions(self) -> None:
        for key in ("finder", "launchpad", "terminal", "spotlight", "settings", "monitor", "installer", "welcome"):
            p = resolve_hpos_icon_path(key)
            self.assertIsNotNone(p, f"Missing icon for {key}")
            assert p is not None
            txt = p.read_text(encoding="utf-8")
            self.assertTrue(txt.strip().startswith("<svg"))
            ET.fromstring(txt)  # Must be valid XML

        # Hyprland opaque window setting (prevents bleed-through)
        hypr_lua = (ROOT_DIR / "desktop" / "hypr" / "hyprland.lua").read_text(encoding="utf-8")
        self.assertIn("inactive_opacity = 1.0", hypr_lua)

        # Solid opaque hex backgrounds in both themes
        dark_css = (ROOT_DIR / "core" / "ui" / "styles" / "hpos-dark.css").read_text(encoding="utf-8")
        light_css = (ROOT_DIR / "core" / "ui" / "styles" / "hpos-light.css").read_text(encoding="utf-8")
        self.assertIn("background-color: #1c1d22;", dark_css)
        self.assertIn("background-color: #f4f5f8;", light_css)

        # Installer registers new wrappers & icons
        install_sh = (ROOT_DIR / "installer" / "install-hpos.sh").read_text(encoding="utf-8")
        for w in ("hpos-monitor", "hpos-launchpad", "hpos-notifications"):
            self.assertIn(w, install_sh)
        self.assertIn("core/ui/icons", install_sh)


if __name__ == "__main__":
    unittest.main()
