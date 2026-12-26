"""Unit tests for hpos_spotlight pure search engine, safe AST calculator & unit converter."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from optimizer.hpos_opt import DesktopApp
from ui.hpos_spotlight import SpotlightEngine, convert_units, safe_calc


class TestHposSpotlight(unittest.TestCase):
    def test_safe_calc_and_security(self) -> None:
        self.assertEqual(safe_calc("35 / 3.5"), "10")
        self.assertEqual(safe_calc("= (2 + 3) * 4"), "20")
        self.assertEqual(safe_calc("2 ^ 8"), "256")
        # Unsafe expressions MUST be rejected
        self.assertIsNone(safe_calc("__import__('os').system('echo pwn')"))
        self.assertIsNone(safe_calc("open('/etc/passwd').read()"))
        self.assertIsNone(safe_calc("10 / 0"))
        self.assertIsNone(safe_calc("2 ^ 999999"))

    def test_unit_conversions(self) -> None:
        self.assertEqual(convert_units("100 km to mi"), "62.14 mi")
        self.assertEqual(convert_units("0 c a f"), "32.00 °F")
        self.assertEqual(convert_units("4 gb to mb"), "4096 mb")
        self.assertIsNone(convert_units("hello world"))

    def test_spotlight_search_badges_and_actions(self) -> None:
        sample_apps = [
            DesktopApp("firefox", "Firefox", "firefox %u", Path("/usr/share/applications/firefox.desktop"), status="optimized"),
            DesktopApp("mystery", "Mystery App", "mystery", Path("/usr/share/applications/mystery.desktop"), status="unoptimized"),
        ]
        engine = SpotlightEngine(apps=sample_apps)
        res_ff = engine.search("fire")
        self.assertEqual(res_ff[0].title, "Firefox")
        self.assertIn("hpOS", res_ff[0].badge)

        res_eco = engine.search("eco")
        self.assertEqual(res_eco[0].kind, "action")
        self.assertIn("hpos-power --mode eco", res_eco[0].payload)

        res_calc = engine.search("= 15 + 27")
        self.assertEqual(res_calc[0].kind, "calc")
        self.assertEqual(res_calc[0].payload, "42")

        res_web = engine.search("? linux battery life")
        self.assertEqual(res_web[0].kind, "web")
        self.assertIn("duckduckgo.com", res_web[0].payload)


if __name__ == "__main__":
    unittest.main()
