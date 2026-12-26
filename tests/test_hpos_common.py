"""Unit tests for hpos_common.hardware and hpos_common.config."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from hpos_common.config import load_config, mark_app_notified, update_user_state
from hpos_common.hardware import (
    read_battery_status,
    read_cpu_status,
    read_package_cstates,
    read_zram_status,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


class TestHposCommon(unittest.TestCase):
    def test_battery_energy_power_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = Path(tmp)
            _write(sysfs / "class/power_supply/AC/type", "Mains")
            _write(sysfs / "class/power_supply/AC/online", "0")
            bat = sysfs / "class/power_supply/BAT0"
            _write(bat / "type", "Battery")
            _write(bat / "status", "Discharging")
            _write(bat / "capacity", "80")
            _write(bat / "power_now", "3500000")  # 3.5 W
            _write(bat / "energy_now", "28000000")  # 28 Wh
            _write(bat / "energy_full", "35000000")  # 35 Wh
            _write(bat / "energy_full_design", "41040000")  # 41.04 Wh

            st = read_battery_status(sysfs)
            self.assertTrue(st.present)
            self.assertFalse(st.on_ac)
            self.assertEqual(st.capacity_pct, 80)
            self.assertAlmostEqual(st.power_watts or 0, 3.5, places=2)
            self.assertAlmostEqual(st.estimated_hours or 0, 8.0, places=2)
            self.assertAlmostEqual(st.health_pct or 0, 85.3, places=1)

    def test_battery_current_voltage_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = Path(tmp)
            bat = sysfs / "class/power_supply/BAT0"
            _write(bat / "type", "Battery")
            _write(bat / "status", "Discharging")
            _write(bat / "capacity", "50")
            _write(bat / "voltage_now", "11400000")  # 11.4 V
            _write(bat / "current_now", "300000")  # 0.3 A -> 3.42 W
            _write(bat / "charge_now", "1500000")
            _write(bat / "charge_full", "3000000")
            _write(bat / "charge_full_design", "3600000")

            st = read_battery_status(sysfs)
            self.assertAlmostEqual(st.power_watts or 0, 3.42, places=2)
            self.assertAlmostEqual(st.estimated_hours or 0, 5.0, places=1)

    def test_cpu_cstates_and_zram(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = Path(tmp)
            cpu0 = sysfs / "devices/system/cpu/cpu0/cpufreq"
            _write(cpu0 / "scaling_governor", "powersave")
            _write(cpu0 / "energy_performance_preference", "balance_power")
            _write(cpu0 / "scaling_cur_freq", "1200000")
            _write(sysfs / "devices/system/cpu/intel_pstate/no_turbo", "0")
            rapl = sysfs / "class/powercap/intel-rapl:0"
            _write(rapl / "constraint_0_power_limit_uw", "10000000")
            _write(rapl / "constraint_1_power_limit_uw", "18000000")
            _write(sysfs / "class/thermal/thermal_zone0/type", "x86_pkg_temp")
            _write(sysfs / "class/thermal/thermal_zone0/temp", "45000")

            cpu = read_cpu_status(sysfs)
            self.assertEqual(cpu.governor, "powersave")
            self.assertEqual(cpu.epp, "balance_power")
            self.assertEqual(cpu.pl1_watts, 10.0)
            self.assertEqual(cpu.pl2_watts, 18.0)
            self.assertEqual(cpu.temp_celsius, 45.0)
            self.assertEqual(cpu.freq_mhz, 1200.0)

            _write(
                sysfs / "kernel/debug/pmc_core/package_cstate_show",
                "Package C2 : 20\nPackage C8 : 30\nPackage C10 : 50",
            )
            cs = read_package_cstates(sysfs)
            self.assertEqual(cs["pc8_pct"], 30.0)
            self.assertEqual(cs["pc10_pct"], 50.0)

            _write(sysfs / "block/zram0/disksize", str(4096 * 1024 * 1024))
            _write(sysfs / "block/zram0/mm_stat", "314572800 104857600 110100480 0 0 0 0 0")
            zr = read_zram_status(sysfs)
            self.assertTrue(zr.present)
            self.assertAlmostEqual(zr.compression_ratio or 0, 3.0, places=2)

    def test_config_persistence_and_notified_apps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            user_path = Path(tmp) / "state.json"
            cfg = update_user_state("power", {"mode": "eco"}, user_path=user_path)
            self.assertEqual(cfg["power"]["mode"], "eco")
            self.assertEqual(cfg["display"]["theme"], "dark")

            self.assertTrue(mark_app_notified("Zoom", user_path=user_path))
            self.assertFalse(mark_app_notified("zoom", user_path=user_path))
            reloaded = load_config(user_path=user_path)
            self.assertIn("zoom", reloaded["notified_apps"])


if __name__ == "__main__":
    unittest.main()
