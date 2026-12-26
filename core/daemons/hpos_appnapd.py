#!/usr/bin/env python3
"""hpOS App Nap Daemon (hpos-appnapd) — macOS-style background throttling via cgroups v2."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hpos_common.config import get_runtime_dir, load_config, mark_app_notified
from hpos_common.hyprland import HyprlandClient

DEFAULT_EXEMPT_CLASSES = {
    "foot",
    "kitty",
    "alacritty",
    "wezterm",
    "waybar",
    "nwg-dock-hyprland",
    "thunar",
    "imv",
    "zathura",
    "org.pwmt.zathura",
    "file-roller",
    "xdg-desktop-portal-gtk",
    "polkit-gnome-authentication-agent-1",
    "hpos-spotlight",
    "hpos-settings",
    "hpos-control-center",
    "hpos-quicklook",
    "hpos-welcome",
    "hpos-installer",
    "hpos-dock",
    "hpos-menu",
    "hpos-monitor",
    "hpos-launchpad",
    "hpos-notifications",
    "org.hpos.welcome",
    "org.hpos.spotlight",
    "org.hpos.settings",
    "org.hpos.controlcenter",
    "org.hpos.dock",
    "org.hpos.menu",
    "org.hpos.installer",
    "org.hpos.quicklook",
    "org.hpos.monitor",
    "org.hpos.launchpad",
    "org.hpos.notifications",
    "org.hyprland.polkit",
}


def is_native_hpos_or_system_class(app_class: str, exempt_classes: set[str] | None = None) -> bool:
    """Return True for native hpOS / system windows that must never nap or emit 'sin optimizar'."""
    cls = app_class.strip().lower()
    if not cls:
        return False
    if cls.startswith("org.hpos.") or cls.startswith("hpos-"):
        return True
    pool = exempt_classes if exempt_classes is not None else DEFAULT_EXEMPT_CLASSES
    return cls in pool


@dataclass
class TrackedApp:
    address: str
    pid: int
    app_class: str
    title: str = ""
    workspace_id: int = 1
    xwayland: bool = False
    state: str = "ACTIVE"  # ACTIVE | NAPPING | FROZEN | EXEMPT
    last_active_ts: float = field(default_factory=time.monotonic)
    cgroup_path: Path | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["cgroup_path"] = str(self.cgroup_path) if self.cgroup_path else None
        return data


def detect_cgroup_for_pid(pid: int, proc_root: Path = Path("/proc")) -> Path | None:
    """Resolve the cgroup v2 directory owning a PID (if available)."""
    cg_file = proc_root / str(pid) / "cgroup"
    try:
        content = cg_file.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in content.splitlines():
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[0] == "0":
            rel = parts[2].strip().lstrip("/")
            if rel:
                return Path("/sys/fs/cgroup") / rel
    return None


def _write_cgroup(cgroup_dir: Path | None, filename: str, value: str) -> bool:
    if cgroup_dir is None:
        return False
    target = cgroup_dir / filename
    try:
        target.write_text(f"{value}\n", encoding="utf-8", newline="\n")
        return True
    except OSError:
        return False


def _is_generic_shared_scope(cgroup_dir: Path | None) -> bool:
    """Avoid freezing the entire compositor/session scope by mistake."""
    if cgroup_dir is None:
        return True
    name = cgroup_dir.name.lower()
    if name in ("", "/", "init.scope", "user.slice", "app.slice", "session.slice"):
        return True
    if "hyprland" in name or "wayland" in name or "dbus" in name:
        return True
    return False


def default_apply_policy(app: TrackedApp, new_state: str) -> None:
    """Apply cgroup v2 + nice level transitions safely."""
    safe_cg = app.cgroup_path if not _is_generic_shared_scope(app.cgroup_path) else None
    if new_state == "ACTIVE" or new_state == "EXEMPT":
        if safe_cg:
            _write_cgroup(safe_cg, "cgroup.freeze", "0")
            _write_cgroup(safe_cg, "cpu.weight", "100")
            _write_cgroup(safe_cg, "cpu.max", "max 100000")
        if hasattr(os, "setpriority"):
            try:
                os.setpriority(os.PRIO_PROCESS, app.pid, 0)
            except OSError:
                pass
    elif new_state == "NAPPING":
        if safe_cg:
            _write_cgroup(safe_cg, "cgroup.freeze", "0")
            _write_cgroup(safe_cg, "cpu.weight", "20")
            _write_cgroup(safe_cg, "cpu.max", "25000 100000")
        if hasattr(os, "setpriority"):
            try:
                os.setpriority(os.PRIO_PROCESS, app.pid, 10)
            except OSError:
                pass
    elif new_state == "FROZEN":
        if safe_cg:
            _write_cgroup(safe_cg, "cpu.weight", "10")
            _write_cgroup(safe_cg, "cgroup.freeze", "1")
        else:
            # Graceful fallback when app wasn't launched in a dedicated scope
            if hasattr(os, "setpriority"):
                try:
                    os.setpriority(os.PRIO_PROCESS, app.pid, 19)
                except OSError:
                    pass


def get_active_audio_pids() -> set[int]:
    """Query PipeWire via pw-dump to exempt apps actively playing or recording audio."""
    if not shutil.which("pw-dump"):
        return set()
    try:
        out = subprocess.check_output(
            ["pw-dump"], text=True, stderr=subprocess.DEVNULL, timeout=2
        )
        nodes = json.loads(out)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return set()
    pids: set[int] = set()
    if not isinstance(nodes, list):
        return pids
    for node in nodes:
        if not isinstance(node, dict):
            continue
        info = node.get("info") or {}
        if info.get("state") != "running":
            continue
        props = info.get("props") or {}
        media_class = str(props.get("media.class", ""))
        if "Stream/" not in media_class:
            continue
        pid = props.get("application.process.id")
        if isinstance(pid, int):
            pids.add(pid)
    return pids


def default_notify(title: str, body: str) -> None:
    if shutil.which("notify-send"):
        try:
            subprocess.Popen(
                ["notify-send", "-a", "hpOS", "-u", "low", title, body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass


def load_known_profile_names() -> set[str]:
    """Collect built-in and user-synthesized hpOS app profile IDs."""
    names: set[str] = set()
    roots = [
        _ROOT / "optimizer" / "profiles",
        Path("/usr/local/lib/hpos/optimizer/profiles"),
        Path.home() / ".config" / "hpos" / "app-profiles",
    ]
    for root in roots:
        if root.is_dir():
            for p in root.glob("*.json"):
                names.add(p.stem.lower())
    return names


class AppNapController:
    """Pure, deterministic state machine implementing macOS-like App Nap."""

    def __init__(
        self,
        throttle_sec: int = 30,
        freeze_sec: int = 300,
        exempt_classes: set[str] | None = None,
        known_profiles: set[str] | None = None,
        apply_fn: Callable[[TrackedApp, str], None] = default_apply_policy,
        notify_fn: Callable[[str, str], None] = default_notify,
        notified_store: set[str] | None = None,
        mark_notified_fn: Callable[[str], bool] | None = None,
    ):
        self.throttle_sec = throttle_sec
        self.freeze_sec = freeze_sec
        self.exempt_classes = {
            c.lower() for c in (exempt_classes or DEFAULT_EXEMPT_CLASSES)
        }
        self.known_profiles = {p.lower() for p in (known_profiles or set())}
        self.apply_fn = apply_fn
        self.notify_fn = notify_fn
        self.notified_store = notified_store if notified_store is not None else set()
        self.mark_notified_fn = mark_notified_fn
        self.apps: dict[str, TrackedApp] = {}
        self.active_address: str | None = None
        self.active_workspace_id: int = 1
        self.audio_pids: set[int] = set()

    def set_thresholds(self, throttle_sec: int, freeze_sec: int) -> None:
        self.throttle_sec = max(5, throttle_sec)
        self.freeze_sec = max(0, freeze_sec)

    def sync_clients(self, clients: list[dict[str, Any]], now: float | None = None) -> None:
        """Synchronize tracked windows with Hyprland clients JSON."""
        ts = time.monotonic() if now is None else now
        seen: set[str] = set()
        for c in clients:
            addr = str(c.get("address", "")).strip()
            pid = int(c.get("pid", 0) or 0)
            app_class = str(c.get("class", "") or c.get("initialClass", "")).strip()
            if not addr or pid <= 0:
                continue
            seen.add(addr)
            ws = c.get("workspace") or {}
            ws_id = int(ws.get("id", 1)) if isinstance(ws, dict) else 1
            xwayland = bool(c.get("xwayland", False))
            title = str(c.get("title", ""))
            if addr not in self.apps:
                app = TrackedApp(
                    address=addr,
                    pid=pid,
                    app_class=app_class,
                    title=title,
                    workspace_id=ws_id,
                    xwayland=xwayland,
                    last_active_ts=ts,
                    cgroup_path=detect_cgroup_for_pid(pid),
                )
                self.apps[addr] = app
                self._check_unoptimized_notice(app)
            else:
                existing = self.apps[addr]
                existing.pid = pid
                existing.app_class = app_class or existing.app_class
                existing.title = title
                existing.workspace_id = ws_id
                existing.xwayland = xwayland

        for stale in list(self.apps.keys()):
            if stale not in seen:
                self.apps.pop(stale, None)

    def on_focus_change(self, address: str | None, now: float | None = None) -> None:
        """Wake newly focused window immediately (<5ms)."""
        ts = time.monotonic() if now is None else now
        self.active_address = address
        if address and address in self.apps:
            app = self.apps[address]
            app.last_active_ts = ts
            self._transition(app, "ACTIVE", "focused")

    def on_workspace_change(self, workspace_id: int, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self.active_workspace_id = workspace_id
        for app in self.apps.values():
            if app.workspace_id == workspace_id and app.state in ("NAPPING", "FROZEN"):
                app.last_active_ts = ts
                self._transition(app, "ACTIVE", "workspace visible")

    def is_exempt(self, app: TrackedApp) -> tuple[bool, str]:
        if is_native_hpos_or_system_class(app.app_class, self.exempt_classes):
            return True, "system/terminal exempt"
        if app.pid in self.audio_pids:
            return True, "audio active"
        return False, ""

    def evaluate(self, now: float | None = None) -> dict[str, int]:
        """Advance App Nap state transitions for all tracked windows."""
        ts = time.monotonic() if now is None else now
        counts = {"ACTIVE": 0, "NAPPING": 0, "FROZEN": 0, "EXEMPT": 0}
        for app in self.apps.values():
            exempt, reason = self.is_exempt(app)
            if exempt:
                self._transition(app, "EXEMPT", reason)
                counts["EXEMPT"] += 1
                continue

            if app.address == self.active_address or app.workspace_id == self.active_workspace_id:
                app.last_active_ts = ts
                self._transition(app, "ACTIVE", "visible")
                counts["ACTIVE"] += 1
                continue

            idle_sec = max(0.0, ts - app.last_active_ts)
            if self.freeze_sec > 0 and idle_sec >= self.freeze_sec:
                self._transition(app, "FROZEN", f"idle {int(idle_sec)}s")
                counts["FROZEN"] += 1
            elif idle_sec >= self.throttle_sec:
                self._transition(app, "NAPPING", f"idle {int(idle_sec)}s")
                counts["NAPPING"] += 1
            else:
                self._transition(app, "ACTIVE", "grace period")
                counts["ACTIVE"] += 1
        return counts

    def _transition(self, app: TrackedApp, new_state: str, reason: str) -> None:
        if app.state == new_state and app.reason == reason:
            return
        changed = app.state != new_state
        app.state = new_state
        app.reason = reason
        if changed:
            self.apply_fn(app, new_state)

    def _check_unoptimized_notice(self, app: TrackedApp) -> None:
        cls = app.app_class.lower()
        if not cls or is_native_hpos_or_system_class(cls, self.exempt_classes):
            return
        is_known = cls in self.known_profiles or any(
            p in cls for p in self.known_profiles if len(p) >= 4
        )
        needs_notice = app.xwayland or not is_known
        if not needs_notice:
            return
        if cls in self.notified_store:
            return
        self.notified_store.add(cls)
        if self.mark_notified_fn is not None:
            self.mark_notified_fn(cls)
        reason = "corre bajo XWayland" if app.xwayland else "no tiene perfil hpOS"
        self.notify_fn(
            f"{app.app_class} sin optimizar",
            f"Esta app {reason}. Ejecuta 'hpos-opt optimize {cls}' o abre Ajustes → App Nap.",
        )

    def snapshot(self) -> dict[str, Any]:
        counts = {"ACTIVE": 0, "NAPPING": 0, "FROZEN": 0, "EXEMPT": 0}
        for app in self.apps.values():
            counts[app.state] = counts.get(app.state, 0) + 1
        return {
            "throttle_sec": self.throttle_sec,
            "freeze_sec": self.freeze_sec,
            "counts": counts,
            "apps": [app.to_dict() for app in sorted(self.apps.values(), key=lambda a: a.app_class.lower())],
            "updated_at": time.time(),
        }


def _load_power_thresholds() -> tuple[int, int]:
    candidates = [
        Path("/run/hpos/power-status.json"),
        get_runtime_dir() / "hpos-power-status.json",
    ]
    for status_path in candidates:
        try:
            data = json.loads(status_path.read_text(encoding="utf-8"))
            return int(data.get("appnap_throttle_sec", 30)), int(data.get("appnap_freeze_sec", 300))
        except (OSError, json.JSONDecodeError, ValueError):
            continue
    return 30, 300


def _write_snapshot(controller: AppNapController, path: Path) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(controller.snapshot(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    except OSError:
        pass


def _run_daemon(poll_sec: int = 5) -> int:
    cfg = load_config()
    appnap_cfg = cfg.get("appnap", {})
    if not appnap_cfg.get("enabled", True):
        print("hpos-appnapd disabled in configuration.")
        return 0

    throttle_sec, freeze_sec = _load_power_thresholds()
    exempt = set(DEFAULT_EXEMPT_CLASSES) | {
        str(c).lower() for c in appnap_cfg.get("exempt_classes", [])
    }
    controller = AppNapController(
        throttle_sec=throttle_sec,
        freeze_sec=freeze_sec,
        exempt_classes=exempt,
        known_profiles=load_known_profile_names(),
        notified_store=set(str(x).lower() for x in cfg.get("notified_apps", [])),
        mark_notified_fn=mark_app_notified if appnap_cfg.get("notify_unoptimized", True) else None,
        notify_fn=default_notify if appnap_cfg.get("notify_unoptimized", True) else (lambda _t, _b: None),
    )
    hypr = HyprlandClient()
    snapshot_path = get_runtime_dir() / "hpos-appnap-status.json"

    stop = False

    def _stop(_sig: int, _frame: Any) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    while not stop:
        th, fr = _load_power_thresholds()
        controller.set_thresholds(th, fr)
        if hypr.available:
            controller.active_workspace_id = hypr.get_active_workspace_id() or 1
            active_win = hypr.get_active_window()
            if active_win and active_win.get("address"):
                controller.on_focus_change(str(active_win["address"]))
            controller.sync_clients(hypr.get_clients())
        controller.audio_pids = get_active_audio_pids()
        controller.evaluate()
        _write_snapshot(controller, snapshot_path)
        for _ in range(poll_sec):
            if stop:
                break
            time.sleep(1)

    # Restore all apps to ACTIVE on clean shutdown
    for app in controller.apps.values():
        if app.state in ("NAPPING", "FROZEN"):
            default_apply_policy(app, "ACTIVE")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hpos-appnapd",
        description="hpOS App Nap Daemon (macOS-style background cgroup v2 throttling)",
    )
    parser.add_argument("--daemon", action="store_true", help="Run App Nap monitor loop")
    parser.add_argument("--status", action="store_true", help="Show live App Nap snapshot")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args(argv)

    if args.daemon:
        return _run_daemon()

    snapshot_path = get_runtime_dir() / "hpos-appnap-status.json"
    if snapshot_path.is_file():
        data = json.loads(snapshot_path.read_text(encoding="utf-8"))
    else:
        data = {"counts": {"ACTIVE": 0, "NAPPING": 0, "FROZEN": 0, "EXEMPT": 0}, "apps": []}

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        c = data.get("counts", {})
        print(
            f"App Nap: ACTIVE={c.get('ACTIVE', 0)} NAPPING={c.get('NAPPING', 0)} "
            f"FROZEN={c.get('FROZEN', 0)} EXEMPT={c.get('EXEMPT', 0)}"
        )
        for app in data.get("apps", []):
            print(f"  - {app.get('app_class')} (pid {app.get('pid')}): {app.get('state')} [{app.get('reason')}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
