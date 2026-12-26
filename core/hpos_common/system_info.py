"""Testable OS telemetry service layer: memory, processes, disks, timezone & notifications."""

from __future__ import annotations

import os
import re
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

CommandRunner = Callable[[list[str], float], tuple[int, str, str]]


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    name: str
    state: str
    rss_mb: float
    cmdline: str


@dataclass(frozen=True)
class DiskUsage:
    mount: str
    device: str
    size: str
    used: str
    avail: str
    pct: int


@dataclass(frozen=True)
class NotificationEntry:
    app_name: str
    summary: str
    body: str


def _default_runner(args: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def read_memory_info(proc_root: Path = Path("/proc")) -> dict[str, float]:
    """Parse /proc/meminfo into MiB metrics."""
    path = proc_root / "meminfo"
    values_kb: dict[str, int] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if ":" not in line:
                continue
            key, rest = line.split(":", 1)
            toks = rest.strip().split()
            if toks and toks[0].isdigit():
                values_kb[key.strip()] = int(toks[0])
    except OSError:
        return {
            "total_mb": 0.0,
            "used_mb": 0.0,
            "available_mb": 0.0,
            "swap_total_mb": 0.0,
            "swap_used_mb": 0.0,
            "used_pct": 0.0,
        }

    total_kb = values_kb.get("MemTotal", 0)
    avail_kb = values_kb.get("MemAvailable", values_kb.get("MemFree", 0))
    used_kb = max(0, total_kb - avail_kb)
    swap_total_kb = values_kb.get("SwapTotal", 0)
    swap_free_kb = values_kb.get("SwapFree", 0)
    swap_used_kb = max(0, swap_total_kb - swap_free_kb)
    used_pct = round((used_kb / total_kb) * 100.0, 1) if total_kb > 0 else 0.0

    return {
        "total_mb": round(total_kb / 1024.0, 1),
        "used_mb": round(used_kb / 1024.0, 1),
        "available_mb": round(avail_kb / 1024.0, 1),
        "swap_total_mb": round(swap_total_kb / 1024.0, 1),
        "swap_used_mb": round(swap_used_kb / 1024.0, 1),
        "used_pct": used_pct,
    }


def list_processes(proc_root: Path = Path("/proc"), limit: int = 80) -> list[ProcessInfo]:
    """List processes from /proc sorted by resident memory descending."""
    if not proc_root.is_dir():
        return []
    procs: list[ProcessInfo] = []
    for entry in proc_root.iterdir():
        if not entry.name.isdigit() or not entry.is_dir():
            continue
        pid = int(entry.name)
        status_file = entry / "status"
        try:
            text = status_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name = entry.name
        state = "?"
        rss_kb = 0
        for line in text.splitlines():
            if line.startswith("Name:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("State:"):
                raw_st = line.split(":", 1)[1].strip()
                state = raw_st.split()[0] if raw_st else "?"
            elif line.startswith("VmRSS:"):
                toks = line.split(":", 1)[1].strip().split()
                if toks and toks[0].isdigit():
                    rss_kb = int(toks[0])
        try:
            cmd_raw = (entry / "cmdline").read_bytes()
            cmdline = cmd_raw.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
        except OSError:
            cmdline = ""
        procs.append(
            ProcessInfo(
                pid=pid,
                name=name,
                state=state,
                rss_mb=round(rss_kb / 1024.0, 1),
                cmdline=cmdline or name,
            )
        )
    procs.sort(key=lambda p: (-p.rss_mb, p.name.lower()))
    return procs[:limit]


def kill_process(pid: int, force: bool = False) -> tuple[bool, str]:
    if pid <= 1:
        return False, "No se puede terminar PID <= 1."
    sig = signal.SIGKILL if force else signal.SIGTERM
    try:
        os.kill(pid, sig)
        return True, f"Señal {'SIGKILL' if force else 'SIGTERM'} enviada a PID {pid}."
    except ProcessLookupError:
        return False, f"El proceso {pid} ya no existe."
    except PermissionError:
        return False, f"Permiso denegado para terminar PID {pid}."
    except OSError as exc:
        return False, str(exc)


def list_disk_usage(runner: CommandRunner = _default_runner) -> list[DiskUsage]:
    rc, out, _ = runner(["df", "-hP"], 5.0)
    if rc != 0:
        return []
    disks: list[DiskUsage] = []
    skip_devices = {"tmpfs", "devtmpfs", "efivarfs", "run", "none", "udev"}
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 6:
            continue
        device, size, used, avail, pct_s, mount = parts[:6]
        if mount != "/" and (device.lower() in skip_devices or device.startswith(("tmpfs", "devtmpfs", "efivarfs", "overlay"))):
            continue
        if mount.startswith(("/dev/", "/run/", "/sys/")):
            continue
        pct_num = int(pct_s.rstrip("%")) if pct_s.rstrip("%").isdigit() else 0
        disks.append(DiskUsage(mount=mount, device=device, size=size, used=used, avail=avail, pct=pct_num))
    return disks


def get_timezone(runner: CommandRunner = _default_runner) -> str:
    rc, out, _ = runner(["timedatectl", "show", "-p", "Timezone", "--value"], 4.0)
    if rc == 0 and out.strip():
        return out.strip()
    try:
        target = os.readlink("/etc/localtime")
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return "UTC"


def set_timezone(tz: str, runner: CommandRunner = _default_runner) -> tuple[bool, str]:
    clean_tz = tz.strip()
    if not clean_tz or ".." in clean_tz:
        return False, "Zona horaria inválida."
    rc, out, err = runner(["pkexec", "timedatectl", "set-timezone", clean_tz], 15.0)
    return rc == 0, (out.strip() or err.strip() or (f"Zona horaria: {clean_tz}" if rc == 0 else "No se pudo cambiar."))


def list_notifications_history(runner: CommandRunner = _default_runner) -> list[NotificationEntry]:
    rc, out, _ = runner(["makoctl", "history"], 4.0)
    if rc != 0 or not out.strip():
        return []
    entries: list[NotificationEntry] = []
    cur_summary = ""
    cur_app = "Sistema"
    cur_body: list[str] = []

    def _flush() -> None:
        if cur_summary:
            entries.append(
                NotificationEntry(
                    app_name=cur_app,
                    summary=cur_summary,
                    body=" ".join(cur_body).strip(),
                )
            )

    for raw in out.splitlines():
        m_head = re.match(r"^Notification\s+\d+:\s*(.+)$", raw.strip())
        if m_head:
            _flush()
            cur_summary = m_head.group(1).strip()
            cur_app = "Sistema"
            cur_body = []
        elif raw.strip().startswith("App name:"):
            cur_app = raw.split(":", 1)[1].strip() or "Sistema"
        elif raw.strip().startswith("Body:"):
            cur_body.append(raw.split(":", 1)[1].strip())
        elif raw.strip().startswith(("Urgency:", "Category:", "Desktop entry:", "Actions:")):
            continue
        elif cur_summary and raw.startswith("  ") and raw.strip():
            cur_body.append(raw.strip())
    _flush()
    return entries


def dismiss_all_notifications(runner: CommandRunner = _default_runner) -> bool:
    rc, _, _ = runner(["makoctl", "dismiss", "-a"], 4.0)
    return rc == 0
