"""Lightweight Hyprland UNIX IPC client (socket1 queries/dispatch + socket2 events)."""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Any, Iterator


def get_hyprland_socket_paths() -> tuple[Path | None, Path | None]:
    """Return (command_socket, event_socket) paths for the active Hyprland instance."""
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig:
        return None, None
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    candidates = []
    if xdg:
        candidates.append(Path(xdg) / "hypr" / sig)
    candidates.append(Path("/tmp/hypr") / sig)
    for base in candidates:
        s1 = base / ".socket.sock"
        s2 = base / ".socket2.sock"
        if s1.exists():
            return s1, (s2 if s2.exists() else None)
    return None, None


class HyprlandClient:
    """Zero-dependency IPC client for Hyprland with safe graceful fallbacks."""

    def __init__(self, cmd_socket: Path | None = None, event_socket: Path | None = None):
        detected_cmd, detected_evt = get_hyprland_socket_paths()
        self.cmd_socket = cmd_socket or detected_cmd
        self.event_socket = event_socket or detected_evt

    @property
    def available(self) -> bool:
        return (
            self.cmd_socket is not None
            and hasattr(socket, "AF_UNIX")
            and self.cmd_socket.exists()
        )

    def send(self, command: str, timeout: float = 1.5) -> str | None:
        """Send a raw command over Hyprland socket1 and return the response string."""
        if not self.available or self.cmd_socket is None:
            return None
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(timeout)
                sock.connect(str(self.cmd_socket))
                sock.sendall(command.encode("utf-8"))
                chunks: list[bytes] = []
                while True:
                    data = sock.recv(65536)
                    if not data:
                        break
                    chunks.append(data)
                return b"".join(chunks).decode("utf-8", errors="replace")
        except OSError:
            return None

    def query_json(self, endpoint: str) -> Any | None:
        """Query a JSON endpoint such as 'clients', 'activewindow', or 'workspaces'."""
        raw = self.send(f"j/{endpoint}")
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def get_clients(self) -> list[dict[str, Any]]:
        data = self.query_json("clients")
        return data if isinstance(data, list) else []

    def get_active_window(self) -> dict[str, Any] | None:
        data = self.query_json("activewindow")
        return data if isinstance(data, dict) else None

    def get_active_workspace_id(self) -> int | None:
        data = self.query_json("activeworkspace")
        if isinstance(data, dict) and isinstance(data.get("id"), int):
            return data["id"]
        return None

    def set_keyword(self, key: str, value: str) -> bool:
        res = self.send(f"keyword {key} {value}")
        return bool(res and "ok" in res.lower())

    def reload(self) -> bool:
        res = self.send("reload")
        return bool(res and "ok" in res.lower())

    def iter_events(self) -> Iterator[tuple[str, str]]:
        """Stream (event_name, event_payload) tuples from Hyprland socket2."""
        if (
            self.event_socket is None
            or not hasattr(socket, "AF_UNIX")
            or not self.event_socket.exists()
        ):
            return
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.connect(str(self.event_socket))
                buf = ""
                while True:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    buf += chunk.decode("utf-8", errors="replace")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        if ">>" in line:
                            name, payload = line.split(">>", 1)
                            yield name.strip(), payload.strip()
        except OSError:
            return
