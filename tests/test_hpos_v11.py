"""Regression & unit tests for hpOS v1.1 (doctor VA-API, wallpaper PNG, installer lsblk, Hyprland 0.57 syntax)."""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CORE_DIR = ROOT_DIR / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from tools.hpos_doctor import detect_libva_driver
from tools.hpos_wallpaper import render_wallpaper_png
from ui.hpos_installer import build_install_command, parse_lsblk_json
from ui.hpos_settings import render_trackpad_conf


class TestHposV11(unittest.TestCase):
    def test_detect_libva_from_etc_environment_under_sudo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "environment"
            env_file.write_text('PATH=/usr/bin\nLIBVA_DRIVER_NAME=iHD\n', encoding="utf-8", newline="\n")
            driver, source = detect_libva_driver(environ={}, env_files=[env_file])
            self.assertEqual(driver, "iHD")
            self.assertEqual(source, str(env_file))

    def test_wallpaper_png_header_and_size(self) -> None:
        png = render_wallpaper_png(width=64, height=36)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        w, h = struct.unpack(">II", png[16:24])
        self.assertEqual((w, h), (64, 36))

    def test_lsblk_dualboot_parser_and_command(self) -> None:
        sample = json.dumps(
            {
                "blockdevices": [
                    {
                        "name": "nvme0n1",
                        "model": "KXG60ZNV256G",
                        "size": "238.5G",
                        "type": "disk",
                        "children": [
                            {"name": "nvme0n1p1", "size": "260M", "fstype": "vfat", "type": "part", "mountpoint": "", "parttypename": "EFI System"},
                            {"name": "nvme0n1p3", "size": "190G", "fstype": "ntfs", "type": "part", "mountpoint": "", "parttypename": "Microsoft basic data"},
                            {"name": "nvme0n1p4", "size": "48G", "fstype": "", "type": "part", "mountpoint": "", "parttypename": "Linux filesystem"},
                        ],
                    }
                ]
            }
        )
        disks, efis = parse_lsblk_json(sample)
        self.assertEqual(len(disks), 1)
        self.assertEqual(disks[0].path, "/dev/nvme0n1")
        self.assertEqual(len(efis), 1)
        self.assertEqual(efis[0].path, "/dev/nvme0n1p1")

        cmd = build_install_command("dualboot", "/dev/nvme0n1", "/dev/nvme0n1p1", "/dev/nvme0n1p4", "aron", "pw", "hpOS", "es")
        self.assertIn("--mode", cmd)
        self.assertIn("dualboot", cmd)
        self.assertIn("/dev/nvme0n1p4", cmd)

    def test_hyprland_057_modern_syntax(self) -> None:
        for conf in (ROOT_DIR / "desktop" / "hypr").glob("*.conf"):
            text = conf.read_text(encoding="utf-8")
            self.assertNotIn("windowrulev2", text, f"Legacy windowrulev2 found in {conf}")
            self.assertNotIn("workspace_swipe", text, f"Legacy workspace_swipe found in {conf}")

        rendered = render_trackpad_conf({"natural_scroll": True, "tap_to_click": True, "sensitivity": 0.15, "scroll_factor": 0.6})
        self.assertIn("gesture = 3, horizontal, workspace", rendered)
        self.assertNotIn("workspace_swipe", rendered)


if __name__ == "__main__":
    unittest.main()
