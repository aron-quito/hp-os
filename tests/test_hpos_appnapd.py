"""Unit tests for hpos_appnapd."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from daemons.hpos_appnapd import AppNapController, TrackedApp


class TestHposAppNapd(unittest.TestCase):
    def test_focus_nap_freeze_wake_transitions(self) -> None:
        transitions: list[tuple[str, str]] = []
        notices: list[tuple[str, str]] = []

        ctrl = AppNapController(
            throttle_sec=30,
            freeze_sec=120,
            known_profiles={"firefox"},
            apply_fn=lambda app, st: transitions.append((app.app_class, st)),
            notify_fn=lambda t, b: notices.append((t, b)),
        )
        clients = [
            {"address": "0x1", "pid": 1001, "class": "firefox", "workspace": {"id": 1}, "xwayland": False},
            {"address": "0x2", "pid": 1002, "class": "slack", "workspace": {"id": 2}, "xwayland": True},
            {"address": "0x3", "pid": 1003, "class": "foot", "workspace": {"id": 2}, "xwayland": False},
        ]
        ctrl.sync_clients(clients, now=0.0)
        # Only slack should emit a one-time unoptimized/XWayland notice
        self.assertEqual(len(notices), 1)
        self.assertIn("slack", notices[0][0].lower())

        ctrl.active_workspace_id = 1
        ctrl.on_focus_change("0x1", now=0.0)

        # At t=10s: slack is still in grace period, foot is exempt
        counts = ctrl.evaluate(now=10.0)
        self.assertEqual(counts["ACTIVE"], 2)
        self.assertEqual(counts["EXEMPT"], 1)

        # At t=40s: slack enters NAPPING
        counts = ctrl.evaluate(now=40.0)
        self.assertEqual(counts["NAPPING"], 1)
        self.assertEqual(ctrl.apps["0x2"].state, "NAPPING")

        # At t=130s: slack enters FROZEN
        counts = ctrl.evaluate(now=130.0)
        self.assertEqual(counts["FROZEN"], 1)
        self.assertEqual(ctrl.apps["0x2"].state, "FROZEN")

        # Focusing slack wakes it instantaneously
        ctrl.on_focus_change("0x2", now=131.0)
        self.assertEqual(ctrl.apps["0x2"].state, "ACTIVE")
        self.assertIn(("slack", "NAPPING"), transitions)
        self.assertIn(("slack", "FROZEN"), transitions)
        self.assertIn(("slack", "ACTIVE"), transitions)

    def test_audio_playback_exemption(self) -> None:
        ctrl = AppNapController(
            throttle_sec=10,
            freeze_sec=30,
            known_profiles={"spotify"},
            apply_fn=lambda _a, _s: None,
            notify_fn=lambda _t, _b: None,
        )
        ctrl.sync_clients(
            [{"address": "0x9", "pid": 4242, "class": "spotify", "workspace": {"id": 3}, "xwayland": False}],
            now=0.0,
        )
        ctrl.active_workspace_id = 1
        ctrl.audio_pids = {4242}
        counts = ctrl.evaluate(now=200.0)
        self.assertEqual(counts["EXEMPT"], 1)
        self.assertEqual(ctrl.apps["0x9"].reason, "audio active")


if __name__ == "__main__":
    unittest.main()
