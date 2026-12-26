"""Pure sysfs telemetry readers for HP Laptop 15-dw1xxx (testable via injectable sysfs_root)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Measured hardware constants for HP 15-dw1xxx (PABAS0241231)
NOMINAL_DESIGN_WH = 41.04
MEASURED_FULL_WH = 35.032


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _read_int(path: Path) -> int | None:
    raw = _read_text(path)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


@dataclass
class BatteryStatus:
    present: bool
    status: str  # Charging | Discharging | Full | Not charging | Unknown
    on_ac: bool
    capacity_pct: int | None
    power_watts: float | None
    energy_now_wh: float | None
    energy_full_wh: float | None
    energy_design_wh: float | None
    health_pct: float | None
    estimated_hours: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ZramStatus:
    present: bool
    disksize_mb: float
    orig_data_mb: float
    compr_data_mb: float
    mem_used_mb: float
    compression_ratio: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CpuStatus:
    governor: str | None
    epp: str | None
    no_turbo: bool | None
    pl1_watts: float | None
    pl2_watts: float | None
    temp_celsius: float | None
    freq_mhz: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def is_ac_online(sysfs_root: Path = Path("/sys")) -> bool:
    """Check if any AC/Mains power supply reports online == 1."""
    ps_dir = sysfs_root / "class" / "power_supply"
    if not ps_dir.is_dir():
        return False
    for entry in sorted(ps_dir.iterdir()):
        if not entry.is_dir():
            continue
        ps_type = (_read_text(entry / "type") or "").lower()
        name = entry.name.upper()
        if ps_type == "mains" or name.startswith(("AC", "ADP")):
            if _read_int(entry / "online") == 1:
                return True
    return False


def _find_battery_dir(sysfs_root: Path) -> Path | None:
    ps_dir = sysfs_root / "class" / "power_supply"
    if not ps_dir.is_dir():
        return None
    candidates = sorted(ps_dir.iterdir())
    for entry in candidates:
        if not entry.is_dir():
            continue
        ps_type = (_read_text(entry / "type") or "").lower()
        if ps_type == "battery" or entry.name.upper().startswith("BAT"):
            return entry
    return None


def read_battery_status(sysfs_root: Path = Path("/sys")) -> BatteryStatus:
    """Read battery telemetry, handling both energy_*/power_* and charge_*/current_* layouts."""
    on_ac = is_ac_online(sysfs_root)
    bat_dir = _find_battery_dir(sysfs_root)
    if bat_dir is None:
        return BatteryStatus(
            present=False,
            status="Unknown",
            on_ac=on_ac,
            capacity_pct=None,
            power_watts=None,
            energy_now_wh=None,
            energy_full_wh=None,
            energy_design_wh=None,
            health_pct=None,
            estimated_hours=None,
        )

    status = _read_text(bat_dir / "status") or "Unknown"
    capacity_pct = _read_int(bat_dir / "capacity")

    voltage_uv = _read_int(bat_dir / "voltage_now") or 0
    voltage_v = voltage_uv / 1_000_000.0 if voltage_uv > 0 else None

    # Live power draw in watts
    power_uw = _read_int(bat_dir / "power_now")
    power_watts: float | None = None
    if power_uw is not None and power_uw >= 0:
        power_watts = round(power_uw / 1_000_000.0, 2)
    else:
        current_ua = _read_int(bat_dir / "current_now")
        if current_ua is not None and voltage_v is not None:
            power_watts = round((abs(current_ua) / 1_000_000.0) * voltage_v, 2)

    # Energy values in Wh
    energy_now_uwh = _read_int(bat_dir / "energy_now")
    energy_full_uwh = _read_int(bat_dir / "energy_full")
    energy_design_uwh = _read_int(bat_dir / "energy_full_design")

    if energy_now_uwh is not None:
        energy_now_wh: float | None = round(energy_now_uwh / 1_000_000.0, 2)
        energy_full_wh: float | None = (
            round(energy_full_uwh / 1_000_000.0, 2) if energy_full_uwh else None
        )
        energy_design_wh: float | None = (
            round(energy_design_uwh / 1_000_000.0, 2) if energy_design_uwh else None
        )
    else:
        charge_now_uah = _read_int(bat_dir / "charge_now")
        charge_full_uah = _read_int(bat_dir / "charge_full")
        charge_design_uah = _read_int(bat_dir / "charge_full_design")
        # Fallback nominal 3S Li-Ion voltage (11.4 V) when voltage_now is missing
        v_nom = voltage_v if voltage_v and voltage_v > 0 else 11.4
        energy_now_wh = (
            round((charge_now_uah / 1_000_000.0) * v_nom, 2)
            if charge_now_uah is not None
            else None
        )
        energy_full_wh = (
            round((charge_full_uah / 1_000_000.0) * v_nom, 2)
            if charge_full_uah is not None
            else None
        )
        energy_design_wh = (
            round((charge_design_uah / 1_000_000.0) * v_nom, 2)
            if charge_design_uah is not None
            else None
        )

    health_pct: float | None = None
    if energy_full_wh and energy_design_wh and energy_design_wh > 0:
        health_pct = round(min(100.0, (energy_full_wh / energy_design_wh) * 100.0), 1)
    elif energy_full_wh:
        health_pct = round(min(100.0, (energy_full_wh / NOMINAL_DESIGN_WH) * 100.0), 1)

    estimated_hours: float | None = None
    if power_watts is not None and power_watts > 0.2 and energy_now_wh is not None:
        if status.lower() == "discharging":
            estimated_hours = round(energy_now_wh / power_watts, 2)
        elif status.lower() == "charging" and energy_full_wh is not None:
            remaining = max(0.0, energy_full_wh - energy_now_wh)
            estimated_hours = round(remaining / power_watts, 2)

    return BatteryStatus(
        present=True,
        status=status,
        on_ac=on_ac,
        capacity_pct=capacity_pct,
        power_watts=power_watts,
        energy_now_wh=energy_now_wh,
        energy_full_wh=energy_full_wh,
        energy_design_wh=energy_design_wh,
        health_pct=health_pct,
        estimated_hours=estimated_hours,
    )


def read_cpu_status(sysfs_root: Path = Path("/sys")) -> CpuStatus:
    """Read Intel P-state governor, HWP EPP, turbo flag, RAPL PL1/PL2, freq, and package temp."""
    cpu0 = sysfs_root / "devices" / "system" / "cpu" / "cpu0" / "cpufreq"
    governor = _read_text(cpu0 / "scaling_governor")
    epp = _read_text(cpu0 / "energy_performance_preference")
    freq_khz = _read_int(cpu0 / "scaling_cur_freq")
    freq_mhz = round(freq_khz / 1000.0, 0) if freq_khz is not None else None

    no_turbo_raw = _read_int(
        sysfs_root / "devices" / "system" / "cpu" / "intel_pstate" / "no_turbo"
    )
    no_turbo = bool(no_turbo_raw) if no_turbo_raw is not None else None

    rapl_pkg = sysfs_root / "class" / "powercap" / "intel-rapl:0"
    pl1_uw = _read_int(rapl_pkg / "constraint_0_power_limit_uw")
    pl2_uw = _read_int(rapl_pkg / "constraint_1_power_limit_uw")
    pl1_watts = round(pl1_uw / 1_000_000.0, 1) if pl1_uw is not None else None
    pl2_watts = round(pl2_uw / 1_000_000.0, 1) if pl2_uw is not None else None

    temp_celsius: float | None = None
    thermal_dir = sysfs_root / "class" / "thermal"
    if thermal_dir.is_dir():
        for zone in sorted(thermal_dir.glob("thermal_zone*")):
            ztype = (_read_text(zone / "type") or "").lower()
            if "x86_pkg_temp" in ztype or "acpitz" in ztype:
                temp_mdeg = _read_int(zone / "temp")
                if temp_mdeg is not None and temp_mdeg > 0:
                    temp_celsius = round(temp_mdeg / 1000.0, 1)
                    if "x86_pkg_temp" in ztype:
                        break

    return CpuStatus(
        governor=governor,
        epp=epp,
        no_turbo=no_turbo,
        pl1_watts=pl1_watts,
        pl2_watts=pl2_watts,
        temp_celsius=temp_celsius,
        freq_mhz=freq_mhz,
    )


def read_package_cstates(sysfs_root: Path = Path("/sys")) -> dict[str, int | float | None]:
    """Read Intel Comet Lake-U package C-state residency counters (PC2..PC10) if exposed."""
    result: dict[str, int | float | None] = {
        "pc8_pct": None,
        "pc10_pct": None,
        "raw": None,
    }
    residency_root = sysfs_root / "kernel" / "debug" / "pmc_core" / "package_cstate_show"
    content = _read_text(residency_root)
    if not content:
        # Try cpuidle fallback summary
        idle_dir = sysfs_root / "devices" / "system" / "cpu" / "cpu0" / "cpuidle"
        if idle_dir.is_dir():
            states: dict[str, int] = {}
            for state in sorted(idle_dir.glob("state*")):
                name = _read_text(state / "name")
                usage = _read_int(state / "usage")
                if name and usage is not None:
                    states[name] = usage
            result["raw"] = sum(states.values()) if states else None
        return result

    total_hits = 0
    pc8 = 0
    pc10 = 0
    for line in content.splitlines():
        parts = line.split(":")
        if len(parts) != 2:
            continue
        label = parts[0].strip().lower()
        digits = "".join(ch for ch in parts[1].strip() if ch.isdigit())
        if not digits:
            continue
        val = int(digits)
        total_hits += val
        if "pc8" in label or "c8" in label:
            pc8 += val
        elif "pc10" in label or "c10" in label:
            pc10 += val

    if total_hits > 0:
        result["pc8_pct"] = round((pc8 / total_hits) * 100.0, 1)
        result["pc10_pct"] = round((pc10 / total_hits) * 100.0, 1)
        result["raw"] = total_hits
    return result


def read_zram_status(sysfs_root: Path = Path("/sys")) -> ZramStatus:
    """Read zram0 compression metrics from /sys/block/zram0."""
    zram_dir = sysfs_root / "block" / "zram0"
    if not zram_dir.is_dir():
        return ZramStatus(
            present=False,
            disksize_mb=0.0,
            orig_data_mb=0.0,
            compr_data_mb=0.0,
            mem_used_mb=0.0,
            compression_ratio=None,
        )

    disksize = _read_int(zram_dir / "disksize") or 0
    mm_stat = _read_text(zram_dir / "mm_stat") or ""
    parts = mm_stat.split()
    orig_bytes = int(parts[0]) if len(parts) >= 1 and parts[0].isdigit() else 0
    compr_bytes = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    mem_used = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0

    ratio: float | None = None
    if orig_bytes > 0 and compr_bytes > 0:
        ratio = round(orig_bytes / compr_bytes, 2)

    mib = 1024 * 1024
    return ZramStatus(
        present=True,
        disksize_mb=round(disksize / mib, 1),
        orig_data_mb=round(orig_bytes / mib, 1),
        compr_data_mb=round(compr_bytes / mib, 1),
        mem_used_mb=round(mem_used / mib, 1),
        compression_ratio=ratio,
    )
