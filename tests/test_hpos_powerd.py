"""Unit tests for hpos_powerd."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from daemons.hpos_powerd import (
    PROFILES,
    PowerGovernor,
    build_hyprland_fx_commands,
    format_waybar_payload,
    resolve_effective_mode,
)


def _touch(path: Path, text: str = "0") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


class TestHposPowerd(unittest.TestCase):
    def test_resolve_effective_mode(self) -> None:
        self.assertEqual(resolve_effective_mode("auto", on_ac=True, battery_pct=80), "performance")
        self.assertEqual(resolve_effective_mode("auto", on_ac=False, battery_pct=60), "balanced")
        self.assertEqual(resolve_effective_mode("auto", on_ac=False, battery_pct=15), "eco")
        self.assertEqual(resolve_effective_mode("performance", on_ac=False, battery_pct=18), "eco")
        self.assertEqual(resolve_effective_mode("balanced", on_ac=True, battery_pct=10), "balanced")

    def test_apply_profile_writes_mocked_sysfs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = Path(tmp) / "sys"
            for i in range(4):
                _touch(sysfs / f"devices/system/cpu/cpu{i}/cpufreq/scaling_governor", "performance")
                _touch(sysfs / f"devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference", "default")
            _touch(sysfs / "devices/system/cpu/intel_pstate/no_turbo", "0")
            _touch(sysfs / "devices/system/cpu/intel_pstate/hwp_dynamic_boost", "0")
            _touch(sysfs / "class/powercap/intel-rapl:0/constraint_0_power_limit_uw", "15000000")
            _touch(sysfs / "class/powercap/intel-rapl:0/constraint_1_power_limit_uw", "25000000")

            gov = PowerGovernor(sysfs_root=sysfs, status_file=Path(tmp) / "status.json")
            res = gov.apply_profile("eco", apply_hyprland=False)
            self.assertEqual(res["profile"]["pl1_watts"], 7)
            self.assertEqual(
                (sysfs / "devices/system/cpu/cpu0/cpufreq/energy_performance_preference").read_text().strip(),
                "power",
            )
            self.assertEqual(
                (sysfs / "devices/system/cpu/intel_pstate/no_turbo").read_text().strip(),
                "1",
            )
            self.assertEqual(
                (sysfs / "class/powercap/intel-rapl:0/constraint_0_power_limit_uw").read_text().strip(),
                "7000000",
            )

    def test_hyprland_fx_and_waybar(self) -> None:
        eco_cmds = dict(build_hyprland_fx_commands(PROFILES["eco"]))
        self.assertEqual(eco_cmds["decoration:blur:enabled"], "false")
        self.assertEqual(eco_cmds["decoration:shadow:enabled"], "false")

        payload = format_waybar_payload(
            {"capacity_pct": 72, "power_watts": 3.4, "estimated_hours": 7.4, "status": "Discharging", "on_ac": False, "health_pct": 85.4},
            "balanced",
        )
        self.assertIn("72%", payload["text"])
        self.assertIn("3.4W", payload["text"])
        self.assertEqual(payload["class"], "balanced")


if __name__ == "__main__":
    unittest.main()
