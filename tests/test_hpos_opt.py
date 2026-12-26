"""Unit tests for hpos_opt and curated JSON profiles."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from optimizer.hpos_opt import (
    detect_toolkit,
    export_antigravity_brief,
    load_profiles,
    optimize_app,
    revert_app,
    scan_apps,
)


class TestHposOpt(unittest.TestCase):
    def test_builtin_profiles_loaded(self) -> None:
        profiles = load_profiles()
        expected = {
            "firefox", "chromium", "brave", "code", "mpv",
            "vlc", "spotify", "discord", "libreoffice", "obsidian",
        }
        self.assertTrue(expected.issubset(profiles.keys()))
        for pid in expected:
            self.assertIn("env", profiles[pid])
            self.assertIn("appnap", profiles[pid])

    def test_detect_toolkit(self) -> None:
        self.assertEqual(detect_toolkit("/usr/bin/electron app.asar", "myapp"), "electron")
        self.assertEqual(detect_toolkit("chromium %U", "chromium"), "chromium")
        self.assertEqual(detect_toolkit("flatpak run com.example.App", "example"), "flatpak")
        self.assertEqual(detect_toolkit("/usr/bin/vlc %U", "vlc"), "qt")
        self.assertEqual(detect_toolkit("/usr/bin/firefox %u", "firefox"), "gecko")

    def test_optimize_revert_and_antigravity_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sys_apps = base / "sys_apps"
            usr_apps = base / "usr_apps"
            usr_profs = base / "usr_profs"
            briefs = base / "briefs"
            sys_apps.mkdir()

            desktop = sys_apps / "mychat.desktop"
            desktop.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=MyChat\n"
                "Exec=/usr/bin/electron /opt/mychat %U\n"
                "Categories=Network;Chat;\n",
                encoding="utf-8",
                newline="\n",
            )

            apps = scan_apps(app_dirs=[sys_apps], profiles={})
            self.assertEqual(len(apps), 1)
            self.assertEqual(apps[0].toolkit, "electron")
            self.assertEqual(apps[0].status, "optimizable")

            res = optimize_app(
                "mychat",
                app_dirs=[sys_apps],
                user_profiles_dir=usr_profs,
                user_apps_dir=usr_apps,
            )
            self.assertIn("ozone-platform=wayland", res["exec"])
            self.assertIn("systemd-run --user --scope", res["exec"])
            self.assertTrue(res["exec"].endswith("%U"))
            self.assertTrue(Path(res["desktop_override"]).is_file())
            self.assertTrue(Path(res["profile_path"]).is_file())

            paths = export_antigravity_brief("mychat", app_dirs=[sys_apps], output_dir=briefs)
            self.assertTrue(paths["markdown"].is_file())
            self.assertTrue(paths["json"].is_file())
            self.assertIn("HP Laptop 15-dw1xxx", paths["markdown"].read_text(encoding="utf-8"))

            rev = revert_app("mychat", user_profiles_dir=usr_profs, user_apps_dir=usr_apps)
            self.assertEqual(len(rev["removed"]), 2)


if __name__ == "__main__":
    unittest.main()
