#!/usr/bin/env python3
"""hpOS Dynamic Power Governor (hpos-powerd) for Intel i3-10110U (HP 15-dw1xxx).

Includes a strict allowlisted UNIX socket IPC bridge (/run/hpos/powerd.sock) so unprivileged
desktop UI controls can safely request real RAPL PL1/PL2 + HWP EPP + Turbo switches from root.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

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

VALID_MODES = ("auto", "eco", "balanced", "performance")
SHARED_RUNTIME_DIR = Path("/run/hpos")
POWERD_SOCKET_PATH = SHARED_RUNTIME_DIR / "powerd.sock"
SHARED_STATUS_PATH = SHARED_RUNTIME_DIR / "power-status.json"
SYSTEM_MODE_FILE = Path("/etc/hpos/active-mode.json")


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


def _is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def save_system_mode(mode: str, mode_file: Path = SYSTEM_MODE_FILE) -> bool:
    norm = (mode or "").strip().lower()
    if norm not in VALID_MODES:
        return False
    try:
        mode_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = mode_file.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"mode": norm, "updated_at": time.time()}, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        tmp.replace(mode_file)
        return True
    except OSError:
        return False


def load_system_mode(mode_file: Path = SYSTEM_MODE_FILE) -> str | None:
    try:
        data = json.loads(mode_file.read_text(encoding="utf-8"))
        mode = str(data.get("mode", "")).strip().lower()
        return mode if mode in VALID_MODES else None
    except (OSError, json.JSONDecodeError, ValueError):
        return None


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
        if status_file is not None:
            self.status_file = status_file
        elif _is_root() and SHARED_RUNTIME_DIR.is_dir():
            self.status_file = SHARED_STATUS_PATH
        else:
            self.status_file = get_runtime_dir() / "hpos-power-status.json"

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
            cpu_root = self.sysfs_root / "devices" / "system" / "cpu"
            for cpu_dir in sorted(cpu_root.glob("cpu[0-9]*")):
                cpufreq = cpu_dir / "cpufreq"
                _write_sysfs(cpufreq / "scaling_governor", profile.governor, written)
                _write_sysfs(
                    cpufreq / "energy_performance_preference", profile.epp, written
                )

            pstate = cpu_root / "intel_pstate"
            _write_sysfs(
                pstate / "no_turbo", "1" if profile.no_turbo else "0", written
            )
            _write_sysfs(
                pstate / "hwp_dynamic_boost",
                "1" if profile.hwp_dynamic_boost else "0",
                written,
            )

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

    def get_status(
        self,
        config: dict[str, Any] | None = None,
        mode_file: Path = SYSTEM_MODE_FILE,
    ) -> dict[str, Any]:
        cfg = config if config is not None else load_config()
        power_cfg = cfg.get("power", {})
        bat = read_battery_status(self.sysfs_root)
        cpu = read_cpu_status(self.sysfs_root)
        cstates = read_package_cstates(self.sysfs_root)
        zram = read_zram_status(self.sysfs_root)

        configured_mode = str(power_cfg.get("mode", "auto"))
        if config is None and _is_root():
            sys_mode = load_system_mode(mode_file)
            if sys_mode is not None:
                configured_mode = sys_mode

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
            tmp = self.status_file.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
            tmp.replace(self.status_file)
        except OSError:
            pass


def handle_ipc_request(
    raw_line: str,
    governor: PowerGovernor,
    mode_file: Path = SYSTEM_MODE_FILE,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Strict allowlisted IPC handler for hpos-powerd (zero shell execution)."""
    try:
        payload = json.loads(raw_line)
    except (json.JSONDecodeError, TypeError):
        return {"ok": False, "error": "invalid_json"}
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}

    action = payload.get("action")
    if action == "ping":
        return {"ok": True, "status": "alive"}
    if action == "set_mode":
        mode = str(payload.get("mode", "")).strip().lower()
        if mode not in VALID_MODES:
            return {"ok": False, "error": "invalid_mode"}
        if not dry_run:
            save_system_mode(mode, mode_file=mode_file)
        bat = read_battery_status(governor.sysfs_root)
        effective = resolve_effective_mode(mode, bat.on_ac, bat.capacity_pct)
        governor.apply_profile(effective, dry_run=dry_run, apply_hyprland=False)
        return {"ok": True, "configured_mode": mode, "active_mode": effective}
    return {"ok": False, "error": "unknown_action"}


def send_powerd_mode(
    mode: str,
    socket_path: Path = POWERD_SOCKET_PATH,
    timeout: float = 1.5,
) -> tuple[bool, str]:
    """Send an allowlisted mode switch request to the root hpos-powerd UNIX socket."""
    norm = (mode or "").strip().lower()
    if norm not in VALID_MODES:
        return False, f"Modo inválido: {mode}"
    if not socket_path.exists() or not hasattr(socket, "AF_UNIX"):
        return False, "hpos-powerd socket no disponible"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(str(socket_path))
            req = json.dumps({"action": "set_mode", "mode": norm}) + "\n"
            sock.sendall(req.encode("utf-8"))
            resp_raw = sock.recv(4096).decode("utf-8", errors="replace").strip()
            resp = json.loads(resp_raw) if resp_raw else {}
            if resp.get("ok"):
                return True, str(resp.get("active_mode", norm))
            return False, str(resp.get("error", "rejected"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, str(exc)


def format_waybar_payload(battery: dict[str, Any], mode: str) -> dict[str, Any]:
    """Build a crisp Waybar JSON status module with battery % + live wattage."""
    pct = battery.get("capacity_pct")
    watts = battery.get("power_watts")
    hours = battery.get("estimated_hours")
    status = str(battery.get("status", "Unknown"))
    on_ac = bool(battery.get("on_ac", False))

    mode_badge = {"eco": "ECO", "balanced": "BAL", "performance": "PER"}.get(mode, "BAL")
    icon = "⚡" if on_ac or status.lower() == "charging" else (
        "!" if (pct is not None and pct <= 15) else "BAT"
    )
    pct_str = f"{pct}%" if pct is not None else "--%"
    watt_str = f" · {watts:.1f}W" if watts is not None and watts > 0 else ""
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

    def _serve_ipc() -> None:
        nonlocal reload_now
        if not hasattr(socket, "AF_UNIX"):
            return
        try:
            SHARED_RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
            if POWERD_SOCKET_PATH.exists():
                POWERD_SOCKET_PATH.unlink()
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as srv:
                srv.bind(str(POWERD_SOCKET_PATH))
                os.chmod(POWERD_SOCKET_PATH, 0o666)
                srv.settimeout(1.0)
                srv.listen(4)
                while not stop:
                    try:
                        conn, _ = srv.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    with conn:
                        try:
                            data = conn.recv(512).decode("utf-8", errors="replace").strip()
                            resp = handle_ipc_request(data, governor)
                            conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
                            if resp.get("ok") and "active_mode" in resp:
                                reload_now = True
                        except OSError:
                            pass
        except OSError:
            pass

    if _is_root():
        threading.Thread(target=_serve_ipc, daemon=True).start()

    last_mode: str | None = None
    while not stop:
        status = governor.get_status()
        target_mode = status["active_mode"]
        if target_mode != last_mode or reload_now:
            governor.apply_profile(target_mode, apply_hyprland=not _is_root())
            last_mode = target_mode
            reload_now = False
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
        choices=list(VALID_MODES),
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
        if _is_root():
            save_system_mode(args.mode)
            governor.apply_profile(status["active_mode"])
        else:
            # Apply compositor FX in user session and forward real RAPL/EPP switch to root daemon
            governor.apply_profile(status["active_mode"], apply_hyprland=True)
            if "gnome" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower() and shutil.which("gsettings"):
                anim_val = "false" if status["active_mode"] == "eco" else "true"
                subprocess.run(
                    ["gsettings", "set", "org.gnome.desktop.interface", "enable-animations", anim_val],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            send_powerd_mode(args.mode)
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
        governor.apply_profile(status["active_mode"], apply_hyprland=not _is_root())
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
