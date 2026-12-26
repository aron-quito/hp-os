#!/usr/bin/env python3
"""hpOS Dynamic Power Governor (hpos-powerd) for Intel i3-10110U (HP 15-dw1xxx)."""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Ensure core/ is importable whether run from repo or /usr/local/lib/hpos
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.config import get_runtime_dir, load_config, update_user_state
from hpos_common.hardware import (
    read_battery_status,
    read_cpu_status,
    read_package_cstates,
    read_zram_status,
)
from hpos_common.hyprland import HyprlandClient


@dataclass(frozen=True)
class PowerProfile:
    name: str
    label_es: str
    epp: str
    governor: str
    no_turbo: bool
    hwp_dynamic_boost: bool
    pl1_watts: int
    pl2_watts: int
    hypr_blur: bool
    hypr_shadow: bool
    animation_preset: str
    appnap_throttle_sec: int
    appnap_freeze_sec: int  # 0 disables freezing

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PROFILES: dict[str, PowerProfile] = {
    "eco": PowerProfile(
        name="eco",
        label_es="Ahorro Extremo",
        epp="power",
        governor="powersave",
        no_turbo=True,
        hwp_dynamic_boost=False,
        pl1_watts=7,
        pl2_watts=12,
        hypr_blur=False,
        hypr_shadow=False,
        animation_preset="battery",
        appnap_throttle_sec=10,
        appnap_freeze_sec=120,
    ),
    "balanced": PowerProfile(
        name="balanced",
        label_es="Equilibrado",
        epp="balance_power",
        governor="powersave",
        no_turbo=False,
        hwp_dynamic_boost=True,
        pl1_watts=10,
        pl2_watts=18,
        hypr_blur=True,
        hypr_shadow=True,
        animation_preset="fluid",
        appnap_throttle_sec=30,
        appnap_freeze_sec=300,
    ),
    "performance": PowerProfile(
        name="performance",
        label_es="Rendimiento",
        epp="balance_performance",
        governor="powersave",
        no_turbo=False,
        hwp_dynamic_boost=True,
        pl1_watts=15,
        pl2_watts=25,
        hypr_blur=True,
        hypr_shadow=True,
        animation_preset="fluid",
        appnap_throttle_sec=90,
        appnap_freeze_sec=0,
    ),
}


def resolve_effective_mode(
    configured_mode: str,
    on_ac: bool,
    battery_pct: int | None,
    low_battery_threshold: int = 20,
    auto_eco_on_low_battery: bool = True,
) -> str:
    """Resolve the active power profile name from config and live power state."""
    mode = (configured_mode or "auto").strip().lower()
    if (
        not on_ac
        and auto_eco_on_low_battery
        and battery_pct is not None
        and battery_pct <= low_battery_threshold
    ):
        return "eco"
    if mode in PROFILES:
        return mode
    return "performance" if on_ac else "balanced"


def _write_sysfs(path: Path, value: str, written: list[tuple[str, str]]) -> bool:
    if not path.exists():
        return False
    try:
        path.write_text(f"{value}\n", encoding="utf-8", newline="\n")
        written.append((str(path), value))
        return True
    except OSError:
        return False


def build_hyprland_fx_commands(profile: PowerProfile) -> list[tuple[str, str]]:
    """Return Hyprland keyword updates matching the active power profile."""
    if profile.name == "eco":
        return [
            ("decoration:blur:enabled", "false"),
            ("decoration:shadow:enabled", "false"),
            ("animations:enabled", "true"),
        ]
    if profile.name == "balanced":
        return [
            ("decoration:blur:enabled", "true"),
            ("decoration:blur:passes", "1"),
            ("decoration:shadow:enabled", "true"),
            ("animations:enabled", "true"),
        ]
    return [
        ("decoration:blur:enabled", "true"),
        ("decoration:blur:passes", "2"),
        ("decoration:shadow:enabled", "true"),
        ("animations:enabled", "true"),
    ]


class PowerGovernor:
    """Applies Intel i3-10110U power profiles via sysfs and coordinates Hyprland FX."""

    def __init__(
        self,
        sysfs_root: Path = Path("/sys"),
        hyprland: HyprlandClient | None = None,
        status_file: Path | None = None,
    ):
        self.sysfs_root = sysfs_root
        self.hyprland = hyprland or HyprlandClient()
        self.status_file = status_file or (get_runtime_dir() / "hpos-power-status.json")

    def apply_profile(
        self,
        profile_name: str,
        dry_run: bool = False,
        apply_hyprland: bool = True,
    ) -> dict[str, Any]:
        """Write governor, EPP, turbo, and RAPL PL1/PL2 limits for the chosen profile."""
        if profile_name not in PROFILES:
            raise ValueError(f"Unknown power profile: {profile_name}")
        profile = PROFILES[profile_name]
        written: list[tuple[str, str]] = []

        if not dry_run:
            # Per-CPU cpufreq governor & HWP EPP
            cpu_root = self.sysfs_root / "devices" / "system" / "cpu"
            for cpu_dir in sorted(cpu_root.glob("cpu[0-9]*")):
                cpufreq = cpu_dir / "cpufreq"
                _write_sysfs(cpufreq / "scaling_governor", profile.governor, written)
                _write_sysfs(
                    cpufreq / "energy_performance_preference", profile.epp, written
                )

            # Intel P-state turbo & dynamic boost
            pstate = cpu_root / "intel_pstate"
            _write_sysfs(
                pstate / "no_turbo", "1" if profile.no_turbo else "0", written
            )
            _write_sysfs(
                pstate / "hwp_dynamic_boost",
                "1" if profile.hwp_dynamic_boost else "0",
                written,
            )

            # Intel RAPL package power limits (micro-watts)
            rapl = self.sysfs_root / "class" / "powercap" / "intel-rapl:0"
            _write_sysfs(
                rapl / "constraint_0_power_limit_uw",
                str(profile.pl1_watts * 1_000_000),
                written,
            )
            _write_sysfs(
                rapl / "constraint_1_power_limit_uw",
                str(profile.pl2_watts * 1_000_000),
                written,
            )

        hypr_cmds = build_hyprland_fx_commands(profile)
        if not dry_run and apply_hyprland and self.hyprland.available:
            for key, value in hypr_cmds:
                self.hyprland.set_keyword(key, value)

        result = {
            "profile": profile.to_dict(),
            "sysfs_written": written,
            "hyprland_commands": hypr_cmds,
            "dry_run": dry_run,
        }
        if not dry_run:
            self._write_status_snapshot(profile)
        return result

    def get_status(self, config: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = config or load_config()
        power_cfg = cfg.get("power", {})
        bat = read_battery_status(self.sysfs_root)
        cpu = read_cpu_status(self.sysfs_root)
        cstates = read_package_cstates(self.sysfs_root)
        zram = read_zram_status(self.sysfs_root)

        configured_mode = str(power_cfg.get("mode", "auto"))
        effective_mode = resolve_effective_mode(
            configured_mode=configured_mode,
            on_ac=bat.on_ac,
            battery_pct=bat.capacity_pct,
            low_battery_threshold=int(power_cfg.get("low_battery_threshold", 20)),
            auto_eco_on_low_battery=bool(power_cfg.get("auto_eco_on_low_battery", True)),
        )
        profile = PROFILES[effective_mode]
        return {
            "configured_mode": configured_mode,
            "active_mode": effective_mode,
            "profile": profile.to_dict(),
            "battery": bat.to_dict(),
            "cpu": cpu.to_dict(),
            "cstates": cstates,
            "zram": zram.to_dict(),
            "waybar": format_waybar_payload(bat.to_dict(), effective_mode),
        }

    def _write_status_snapshot(self, profile: PowerProfile) -> None:
        try:
            self.status_file.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "active_mode": profile.name,
                "label_es": profile.label_es,
                "appnap_throttle_sec": profile.appnap_throttle_sec,
                "appnap_freeze_sec": profile.appnap_freeze_sec,
                "updated_at": time.time(),
            }
            self.status_file.write_text(
                json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
        except OSError:
            pass


def format_waybar_payload(battery: dict[str, Any], mode: str) -> dict[str, Any]:
    """Build a crisp Waybar JSON status module with battery % + live wattage."""
    pct = battery.get("capacity_pct")
    watts = battery.get("power_watts")
    hours = battery.get("estimated_hours")
    status = str(battery.get("status", "Unknown"))
    on_ac = bool(battery.get("on_ac", False))

    mode_badge = {"eco": "ECO", "balanced": "BAL", "performance": "PER"}.get(mode, "BAL")
    icon = "󰂄" if on_ac or status.lower() == "charging" else (
        "󰁺" if (pct is not None and pct <= 15) else
        "󰁼" if (pct is not None and pct <= 35) else
        "󰁿" if (pct is not None and pct <= 65) else
        "󰂁" if (pct is not None and pct <= 85) else "󰁹"
    )
    pct_str = f"{pct}%" if pct is not None else "--%"
    watt_str = f" {watts:.1f}W" if watts is not None and watts > 0 else ""
    text = f"{icon} {pct_str}{watt_str}"

    tooltip_lines = [
        f"hpOS Energía — {PROFILES.get(mode, PROFILES['balanced']).label_es} ({mode_badge})",
        f"Estado: {status} ({'AC' if on_ac else 'Batería'})",
    ]
    if watts is not None:
        tooltip_lines.append(f"Consumo actual: {watts:.2f} W")
    if hours is not None:
        h = int(hours)
        m = int(round((hours - h) * 60))
        label = "Carga restante" if status.lower() == "charging" else "Autonomía est."
        tooltip_lines.append(f"{label}: {h}h {m:02d}m")
    if battery.get("health_pct") is not None:
        tooltip_lines.append(f"Salud batería: {battery['health_pct']:.1f}%")

    css_class = mode
    if not on_ac and pct is not None and pct <= 20:
        css_class = "critical"
    elif status.lower() == "charging":
        css_class = "charging"

    return {
        "text": text,
        "tooltip": "\n".join(tooltip_lines),
        "class": css_class,
        "alt": mode,
    }


def _run_daemon(governor: PowerGovernor, interval_sec: int = 15) -> int:
    stop = False
    reload_now = False

    def _handle_term(_signum: int, _frame: Any) -> None:
        nonlocal stop
        stop = True

    def _handle_reload(_signum: int, _frame: Any) -> None:
        nonlocal reload_now
        reload_now = True

    signal.signal(signal.SIGTERM, _handle_term)
    signal.signal(signal.SIGINT, _handle_term)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, _handle_reload)

    last_mode: str | None = None
    while not stop:
        status = governor.get_status()
        target_mode = status["active_mode"]
        if target_mode != last_mode or reload_now:
            governor.apply_profile(target_mode, apply_hyprland=True)
            last_mode = target_mode
            reload_now = False
        # Low-wakeup sleep broken into short checks only for responsive shutdown
        slept = 0
        while slept < interval_sec and not stop and not reload_now:
            time.sleep(1)
            slept += 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hpos-power",
        description="hpOS Dynamic Power Governor for HP Laptop 15-dw1xxx (i3-10110U)",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "eco", "balanced", "performance"],
        help="Set and persist power profile mode",
    )
    parser.add_argument(
        "--apply-once",
        action="store_true",
        help="Resolve and apply the active power profile once and exit",
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Run event-friendly background governor loop",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print current power status",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output JSON (useful for Waybar and Control Center)",
    )
    parser.add_argument(
        "--waybar",
        action="store_true",
        help="Print Waybar custom module JSON",
    )
    args = parser.parse_args(argv)

    governor = PowerGovernor()

    if args.mode:
        cfg = update_user_state("power", {"mode": args.mode})
        status = governor.get_status(cfg)
        governor.apply_profile(status["active_mode"])
        if args.json:
            print(json.dumps(status, indent=2, ensure_ascii=False))
        else:
            print(
                f"hpOS Power: modo configurado='{args.mode}', activo='{status['active_mode']}' "
                f"({status['profile']['label_es']})"
            )
        return 0

    if args.daemon:
        return _run_daemon(governor)

    if args.apply_once:
        status = governor.get_status()
        governor.apply_profile(status["active_mode"])
        if args.json:
            print(json.dumps(status, indent=2, ensure_ascii=False))
        return 0

    status = governor.get_status()
    if args.waybar:
        print(json.dumps(status["waybar"], ensure_ascii=False))
    elif args.json:
        print(json.dumps(status, indent=2, ensure_ascii=False))
    else:
        bat = status["battery"]
        cpu = status["cpu"]
        print(
            f"Modo: {status['profile']['label_es']} ({status['active_mode']}, config={status['configured_mode']})"
        )
        print(
            f"Batería: {bat['capacity_pct']}% | {bat['status']} | "
            f"{bat['power_watts']} W | Est.: {bat['estimated_hours']} h"
        )
        print(
            f"CPU: gov={cpu['governor']} epp={cpu['epp']} "
            f"PL1={cpu['pl1_watts']}W PL2={cpu['pl2_watts']}W temp={cpu['temp_celsius']}C"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
