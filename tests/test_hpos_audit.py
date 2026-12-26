"""Security, architecture & UX audit regression tests for hpOS v2.0.1."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CORE_DIR = ROOT_DIR / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from daemons.hpos_powerd import (
    PowerGovernor,
    handle_ipc_request,
    load_system_mode,
    save_system_mode,
)
from optimizer.hpos_opt import _build_optimized_exec
from tools.hpos_reload import plan_sync_actions
from ui.hpos_installer import build_install_command
from ui.hpos_ui import claim_popover, release_popover


class TestHposAudit(unittest.TestCase):
    def test_powerd_allowlisted_ipc_and_mode_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mode_file = Path(tmp) / "active-mode.json"
            status_file = Path(tmp) / "power-status.json"
            gov = PowerGovernor(sysfs_root=Path(tmp) / "sys", status_file=status_file)

            self.assertEqual(handle_ipc_request('{"action":"ping"}', gov, mode_file, dry_run=True), {"ok": True, "status": "alive"})
            resp_ok = handle_ipc_request('{"action":"set_mode","mode":"eco"}', gov, mode_file, dry_run=True)
            self.assertTrue(resp_ok["ok"])
            self.assertEqual(resp_ok["active_mode"], "eco")

            # Reject invalid mode, unknown action, malformed JSON, non-dict payloads
            self.assertFalse(handle_ipc_request('{"action":"set_mode","mode":"turbo_hack"}', gov, mode_file, dry_run=True)["ok"])
            self.assertFalse(handle_ipc_request('{"action":"exec","cmd":"id"}', gov, mode_file, dry_run=True)["ok"])
            self.assertFalse(handle_ipc_request("not json", gov, mode_file, dry_run=True)["ok"])
            self.assertFalse(handle_ipc_request('["list"]', gov, mode_file, dry_run=True)["ok"])

            self.assertTrue(save_system_mode("balanced", mode_file=mode_file))
            self.assertEqual(load_system_mode(mode_file=mode_file), "balanced")
            self.assertFalse(save_system_mode("invalid", mode_file=mode_file))

    def test_popover_toggle_and_mutual_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rt = Path(tmp)
            killed: list[int] = []
            alive_pids = {111, 222}

            def alive_fn(pid: int) -> bool:
                return pid in alive_pids

            def kill_fn(pid: int) -> bool:
                killed.append(pid)
                alive_pids.discard(pid)
                return True

            # Open control-center (pid 111)
            self.assertTrue(claim_popover("control-center", runtime_dir=rt, alive_fn=alive_fn, kill_fn=kill_fn, my_pid=111))
            # Re-clicking control-center toggles it closed
            self.assertFalse(claim_popover("control-center", runtime_dir=rt, alive_fn=alive_fn, kill_fn=kill_fn, my_pid=333))
            self.assertEqual(killed, [111])

            # Open menu (pid 222), then open notifications (pid 444) -> menu gets closed
            alive_pids.add(222)
            self.assertTrue(claim_popover("menu", runtime_dir=rt, alive_fn=alive_fn, kill_fn=kill_fn, my_pid=222))
            self.assertTrue(claim_popover("notifications", runtime_dir=rt, alive_fn=alive_fn, kill_fn=kill_fn, my_pid=444))
            self.assertIn(222, killed)

            # Release cleans up own pid file
            release_popover("notifications", runtime_dir=rt, my_pid=444)
            self.assertFalse((rt / "hpos-popovers" / "notifications.pid").exists())

    def test_installer_password_stdin_and_script_hardening(self) -> None:
        cmd = build_install_command(
            "dualboot", "/dev/nvme0n1", "/dev/nvme0n1p1", "/dev/nvme0n1p4",
            "aron", "super_secret_pw!", "hpOS", "es", "America/Guayaquil",
            use_password_stdin=True,
        )
        self.assertIn("--password-stdin", cmd)
        self.assertNotIn("super_secret_pw!", cmd)
        self.assertNotIn("--password", cmd)

        script = (ROOT_DIR / "iso" / "airootfs" / "usr" / "local" / "bin" / "hpos-install-disk").read_text(encoding="utf-8")
        self.assertIn("<<'CHROOT_EOF'", script)
        self.assertIn("--password-stdin", script)
        self.assertIn("filesystems resume", script)
        self.assertIn("mkinitcpio -P", script)
        self.assertIn("systemd-timesyncd.service", script)
        self.assertIn("fstrim.timer", script)
        self.assertIn("^[a-z_][a-z0-9_-]{0,31}$", script)

    def test_optimizer_unit_sanitization_and_socket_perms(self) -> None:
        exec_line = _build_optimized_exec("my-app %U", {"id": "bad app;rm -rf /", "env": {}, "flags": []})
        self.assertNotIn(";", exec_line)
        self.assertIn("--unit=hpos-app-", exec_line)

        spotlight_src = (ROOT_DIR / "core" / "ui" / "hpos_spotlight.py").read_text(encoding="utf-8")
        self.assertIn("os.chmod(sock_path, 0o600)", spotlight_src)

        spot_svc = (ROOT_DIR / "system" / "systemd" / "user" / "hpos-spotlight.service").read_text(encoding="utf-8")
        self.assertIn("ExecStart=/usr/local/bin/hpos-spotlight --daemon", spot_svc)

        power_svc = (ROOT_DIR / "system" / "systemd" / "system" / "hpos-powerd.service").read_text(encoding="utf-8")
        self.assertIn("RuntimeDirectory=hpos", power_svc)

    def test_hpos_reload_plan_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            user_actions = plan_sync_actions(ROOT_DIR, home, is_root=False)
            dsts = [str(d) for _s, d in user_actions]
            self.assertTrue(any("hyprland.lua" in d for d in dsts))
            self.assertTrue(any("waybar/config.jsonc" in d for d in dsts))
            self.assertFalse(any(d.startswith("/usr/local/lib/hpos") for d in dsts))

            root_actions = plan_sync_actions(ROOT_DIR, home, is_root=True)
            rdsts = [str(d) for _s, d in root_actions]
            self.assertIn("/usr/local/lib/hpos", rdsts)
            self.assertTrue(any("/usr/share/icons/hicolor/scalable/apps/hpos-finder.svg" == d for d in rdsts))


if __name__ == "__main__":
    unittest.main()
