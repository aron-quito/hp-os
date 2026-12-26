#!/usr/bin/env python3
"""hpOS Doctor (hpos-doctor) — Hardware & battery optimization audit for HP Laptop 15-dw1xxx."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.hardware import (
    read_battery_status,
    read_cpu_status,
    read_package_cstates,
    read_zram_status,
)
from hpos_common.hyprland import HyprlandClient


@dataclass
class CheckResult:
    key: str
    label: str
    status: str  # ok | warn | fail | info
    value: str
    hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _read_text_with_perm(path: Path) -> tuple[str | None, bool]:
    try:
        return path.read_text(encoding="utf-8").strip(), False
    except PermissionError:
        return None, True
    except OSError:
        return None, False


def _parse_i915_from_cmdline(cmdline: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for tok in cmdline.split():
        for key, short in (
            ("i915.enable_fbc=", "fbc"),
            ("i915.enable_psr=", "psr"),
            ("i915.enable_dc=", "dc"),
            ("i915.enable_guc=", "guc"),
        ):
            if tok.startswith(key):
                found[short] = tok[len(key):].strip()
    return found


def _parse_i915_from_modprobe(path: Path) -> dict[str, str]:
    text = _read_text(path)
    if not text:
        return {}
    found: dict[str, str] = {}
    for line in text.splitlines():
        clean = line.strip()
        if clean.startswith("#") or "i915" not in clean:
            continue
        for tok in clean.split():
            for key, short in (
                ("enable_fbc=", "fbc"),
                ("enable_psr=", "psr"),
                ("enable_dc=", "dc"),
                ("enable_guc=", "guc"),
            ):
                if tok.startswith(key):
                    found[short] = tok[len(key):].strip()
    return found


def _run_cmd(args: list[str], timeout: int = 3) -> str | None:
    if not shutil.which(args[0]):
        return None
    try:
        return subprocess.check_output(
            args, text=True, stderr=subprocess.DEVNULL, timeout=timeout
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def detect_libva_driver(
    environ: dict[str, str] | None = None,
    env_files: list[Path] | None = None,
) -> tuple[str, str]:
    """Detect LIBVA_DRIVER_NAME from current env or system env files (handles sudo stripping)."""
    env = environ if environ is not None else os.environ
    current = (env.get("LIBVA_DRIVER_NAME") or "").strip()
    if current:
        return current, "env"
    files = env_files if env_files is not None else [
        Path("/etc/environment"),
        Path("/etc/environment.d/10-hpos-wayland-vaapi.conf"),
    ]
    for path in files:
        content = _read_text(path)
        if not content:
            continue
        for line in content.splitlines():
            clean = line.strip()
            if clean.startswith("#") or "=" not in clean:
                continue
            key, val = clean.split("=", 1)
            if key.strip() == "LIBVA_DRIVER_NAME":
                parsed = val.strip().strip('"').strip("'")
                if parsed:
                    return parsed, str(path)
    return "", "none"


def run_audit(
    sysfs_root: Path = Path("/sys"),
    proc_root: Path = Path("/proc"),
    env_files: list[Path] | None = None,
    dri_driver_path: Path = Path("/usr/lib/dri/iHD_drv_video.so"),
) -> dict[str, Any]:
    """Run all HP 15-dw1xxx power, GPU, memory, sleep, and compositor checks."""
    checks: list[CheckResult] = []

    bat = read_battery_status(sysfs_root)
    cpu = read_cpu_status(sysfs_root)
    cstates = read_package_cstates(sysfs_root)
    zram = read_zram_status(sysfs_root)

    # 1. Battery telemetry
    if bat.present:
        w = f"{bat.power_watts:.2f} W" if bat.power_watts is not None else "N/A"
        h = f"{bat.estimated_hours:.2f} h" if bat.estimated_hours is not None else "N/A"
        checks.append(
            CheckResult(
                "battery",
                "Batería (PABAS0241231)",
                "ok" if (bat.power_watts is None or bat.power_watts <= 6.0 or bat.on_ac) else "warn",
                f"{bat.capacity_pct}% | {bat.status} | {w} | Est: {h}",
                "Objetivo en reposo hpOS: 2.6–3.4 W",
            )
        )
    else:
        checks.append(CheckResult("battery", "Batería", "info", "No detectada", ""))

    # 2. CPU governor & EPP
    checks.append(
        CheckResult(
            "cpu_epp",
            "CPU intel_pstate / HWP EPP",
            "ok" if cpu.governor == "powersave" and cpu.epp in ("power", "balance_power", "balance_performance") else "warn",
            f"gov={cpu.governor} epp={cpu.epp} PL1={cpu.pl1_watts}W PL2={cpu.pl2_watts}W",
            "Se ajusta dinámicamente con hpos-powerd",
        )
    )

    # 3. Package C-states
    if cstates["pc10_pct"] is not None:
        pc10 = float(cstates["pc10_pct"])
        checks.append(
            CheckResult(
                "cstates",
                "Estados profundos CPU (PC8/PC10)",
                "ok" if pc10 >= 20.0 else "warn",
                f"PC8={cstates['pc8_pct']}% PC10={cstates['pc10_pct']}%",
                "Requiere permisos root/debugfs para detalle exacto",
            )
        )
    else:
        checks.append(
            CheckResult(
                "cstates",
                "Estados profundos CPU (PC8/PC10)",
                "info",
                f"cpuidle={cstates['raw']}",
                "Ejecuta con sudo para leer pmc_core/package_cstate_show",
            )
        )

    # 4. Intel i915 power flags (falls back to /proc/cmdline & modprobe when sysfs is root-only)
    i915_params = sysfs_root / "module" / "i915" / "parameters"
    if i915_params.is_dir():
        fbc, fbc_perm = _read_text_with_perm(i915_params / "enable_fbc")
        psr, psr_perm = _read_text_with_perm(i915_params / "enable_psr")
        dc, dc_perm = _read_text_with_perm(i915_params / "enable_dc")
        guc, guc_perm = _read_text_with_perm(i915_params / "enable_guc")
        source_tag = ""
        if (fbc is None and fbc_perm) or (psr is None and psr_perm) or (dc is None and dc_perm) or (guc is None and guc_perm):
            cmdline_text = _read_text(proc_root / "cmdline") or ""
            fallback = _parse_i915_from_cmdline(cmdline_text)
            if fallback:
                source_tag = " (cmdline)"
            else:
                fallback = _parse_i915_from_modprobe(Path("/etc/modprobe.d/10-hpos-i915.conf"))
                if fallback:
                    source_tag = " (modprobe)"
            fbc = fbc if fbc is not None else fallback.get("fbc")
            psr = psr if psr is not None else fallback.get("psr")
            dc = dc if dc is not None else fallback.get("dc")
            guc = guc if guc is not None else fallback.get("guc")
        ok = fbc == "1" and dc in ("1", "2")
        checks.append(
            CheckResult(
                "i915",
                "Intel UHD i915 (FBC/PSR/DC/GuC)",
                "ok" if ok else "warn",
                f"fbc={fbc} psr={psr} dc={dc} guc={guc}{source_tag}",
                "Configurado en /etc/modprobe.d/10-hpos-i915.conf",
            )
        )
    else:
        checks.append(CheckResult("i915", "Intel UHD i915", "info", "Módulo no visible", ""))

    # 5. VA-API driver (works both as user and under sudo)
    libva, libva_src = detect_libva_driver(env_files=env_files)
    ihd_present = dri_driver_path.exists()
    vaapi_ok = libva == "iHD" and (ihd_present or env_files is not None)
    vaapi_detail = f"LIBVA_DRIVER_NAME={libva or '(no definido)'}"
    if libva_src not in ("env", "none"):
        vaapi_detail += f" ({libva_src})"
    if not ihd_present and env_files is None:
        vaapi_detail += " [falta iHD_drv_video.so]"
    checks.append(
        CheckResult(
            "vaapi",
            "Aceleración de video VA-API",
            "ok" if vaapi_ok else "warn",
            vaapi_detail,
            "Debe ser iHD para Intel Comet Lake-U (H.264/VP9)",
        )
    )

    # 6. zram & MGLRU & swappiness
    swappiness = _read_text(proc_root / "sys" / "vm" / "swappiness")
    mglru = _read_text(sysfs_root / "kernel" / "mm" / "lru_gen" / "enabled")
    checks.append(
        CheckResult(
            "zram",
            "Memoria comprimida (zram zstd)",
            "ok" if zram.present else "warn",
            f"size={zram.disksize_mb}MB ratio={zram.compression_ratio or 'N/A'}x swappiness={swappiness}",
            "zram-generator.conf + 99-hpos-memory-power.conf",
        )
    )
    checks.append(
        CheckResult(
            "mglru",
            "Multi-Gen LRU (MGLRU)",
            "ok" if mglru and mglru != "0" and mglru != "0x0000" else "warn",
            f"enabled={mglru or 'N/A'}",
            "Activado en hpos-boot-tune.service",
        )
    )

    # 7. Audio power save
    snd_ps = _read_text(sysfs_root / "module" / "snd_hda_intel" / "parameters" / "power_save")
    checks.append(
        CheckResult(
            "audio",
            "Audio Realtek ALC236 power_save",
            "ok" if snd_ps == "1" else "warn",
            f"power_save={snd_ps or 'N/A'}",
            "Configurado en /etc/modprobe.d/20-hpos-audio.conf",
        )
    )

    # 8. Realtek RTL8821CE ASPM/LPS
    aspm = _read_text(sysfs_root / "module" / "rtw88_pci" / "parameters" / "disable_aspm")
    lps = _read_text(sysfs_root / "module" / "rtw88_core" / "parameters" / "disable_lps_deep")
    if aspm is not None or lps is not None:
        checks.append(
            CheckResult(
                "rtl8821ce",
                "Wi-Fi Realtek RTL8821CE",
                "ok" if aspm in ("N", "0") else "info",
                f"disable_aspm={aspm} disable_lps_deep={lps}",
                "Usa --wifi-safe-mode si hay desconexiones",
            )
        )

    # 9. ACPI S3 deep sleep
    mem_sleep = _read_text(sysfs_root / "power" / "mem_sleep")
    checks.append(
        CheckResult(
            "sleep",
            "Suspensión profunda ACPI S3",
            "ok" if mem_sleep and "[deep]" in mem_sleep else "warn",
            mem_sleep or "N/A",
            "Configurado vía mem_sleep_default=deep",
        )
    )

    # 10. Hyprland & XWayland windows
    hypr = HyprlandClient()
    if hypr.available:
        clients = hypr.get_clients()
        xw = [c.get("class", "?") for c in clients if c.get("xwayland")]
        checks.append(
            CheckResult(
                "xwayland",
                "Ventanas XWayland activas",
                "ok" if not xw else "warn",
                f"{len(xw)} XWayland / {len(clients)} total" + (f" ({', '.join(xw[:4])})" if xw else ""),
                "Migrar a Wayland nativo con hpos-opt optimize <app>",
            )
        )

    # Score
    scored = [c for c in checks if c.status in ("ok", "warn", "fail")]
    ok_count = sum(1 for c in scored if c.status == "ok")
    score_pct = int(round((ok_count / len(scored)) * 100)) if scored else 0

    return {
        "score_pct": score_pct,
        "checks": [c.to_dict() for c in checks],
        "battery": bat.to_dict(),
        "cpu": cpu.to_dict(),
        "zram": zram.to_dict(),
    }


def _toggle_wifi_safe_mode(enable: bool) -> int:
    target = Path("/etc/modprobe.d/30-hpos-rtl8821ce.conf")
    val = "1" if enable else "0"
    content = (
        "# hpOS — Realtek RTL8821CE profile\n"
        f"options rtw88_pci disable_aspm={val}\n"
        f"options rtw88_core disable_lps_deep={val}\n"
    )
    try:
        target.write_text(content, encoding="utf-8", newline="\n")
        label = "Modo Estabilidad (ASPM/LPS off)" if enable else "Modo Eficiencia (ASPM/LPS on)"
        print(f"✓ RTL8821CE actualizado a: {label}. Reinicia para aplicar completamente.")
        return 0
    except PermissionError:
        print("Error: se requiere sudo para modificar /etc/modprobe.d/", file=sys.stderr)
        return 1


def _toggle_psr(enable: bool) -> int:
    target = Path("/etc/modprobe.d/10-hpos-i915.conf")
    val = "1" if enable else "0"
    content = (
        "# hpOS — Intel UHD Graphics (Comet Lake-U, 8086:9B41)\n"
        f"options i915 enable_fbc=1 enable_psr={val} enable_dc=2 enable_guc=2 fastboot=1\n"
    )
    try:
        target.write_text(content, encoding="utf-8", newline="\n")
        print(f"✓ Intel PSR {'activado' if enable else 'desactivado'}. Reinicia para aplicar.")
        return 0
    except PermissionError:
        print("Error: se requiere sudo para modificar /etc/modprobe.d/", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hpos-doctor",
        description="hpOS Hardware & Battery Audit Tool (HP Laptop 15-dw1xxx)",
    )
    parser.add_argument("--json", action="store_true", help="Output audit report as JSON")
    parser.add_argument(
        "--wifi-safe-mode",
        choices=["on", "off"],
        help="Toggle RTL8821CE stability mode (disables ASPM/LPS if router drops Wi-Fi)",
    )
    parser.add_argument(
        "--psr-toggle",
        choices=["on", "off"],
        help="Toggle Intel Panel Self Refresh (disable if eDP panel flickers)",
    )
    args = parser.parse_args(argv)

    if args.wifi_safe_mode:
        return _toggle_wifi_safe_mode(args.wifi_safe_mode == "on")
    if args.psr_toggle:
        return _toggle_psr(args.psr_toggle == "on")

    report = run_audit()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print(f"=== hpOS Doctor — HP Laptop 15-dw1xxx (Puntuación: {report['score_pct']}%) ===")
    icons = {"ok": "✓", "warn": "!", "fail": "✗", "info": "i"}
    for c in report["checks"]:
        print(f"[{icons.get(c['status'], '?')}] {c['label']}: {c['value']}")
        if c["hint"] and c["status"] in ("warn", "fail"):
            print(f"    → {c['hint']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
