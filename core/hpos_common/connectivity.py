"""Testable connectivity & quick-toggle service layer for hpOS (Wi-Fi, Bluetooth, Night Shift, DND)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Any, Callable

from hpos_common.config import update_user_state

CommandRunner = Callable[[list[str], float], tuple[int, str, str]]


@dataclass(frozen=True)
class WifiNetwork:
    ssid: str
    signal: int
    security: str
    in_use: bool


@dataclass(frozen=True)
class BluetoothDevice:
    mac: str
    name: str
    paired: bool
    connected: bool


@dataclass(frozen=True)
class NetworkInterface:
    device: str
    dev_type: str
    state: str
    connection: str
    ip4: str = ""


def _default_runner(args: list[str], timeout: float = 10.0) -> tuple[int, str, str]:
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


def _split_nmcli_terse(line: str) -> list[str]:
    """Split a `nmcli -t` line on unescaped colons."""
    parts: list[str] = []
    buf: list[str] = []
    escaped = False
    for ch in line:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == ":":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def get_wifi_enabled(runner: CommandRunner = _default_runner) -> bool:
    rc, out, _ = runner(["nmcli", "radio", "wifi"], 4.0)
    return rc == 0 and out.strip().lower() == "enabled"


def set_wifi_enabled(enabled: bool, runner: CommandRunner = _default_runner) -> bool:
    state = "on" if enabled else "off"
    rc, _, _ = runner(["nmcli", "radio", "wifi", state], 6.0)
    return rc == 0


def get_active_wifi_ssid(runner: CommandRunner = _default_runner) -> str | None:
    rc, out, _ = runner(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"], 5.0)
    if rc != 0:
        return None
    for line in out.splitlines():
        parts = _split_nmcli_terse(line.strip())
        if len(parts) >= 2 and parts[0].lower() in ("yes", "sí", "si") and parts[1]:
            return parts[1]
    return None


def scan_wifi_networks(
    rescan: bool = False,
    runner: CommandRunner = _default_runner,
) -> list[WifiNetwork]:
    cmd = ["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list"]
    if rescan:
        cmd.extend(["--rescan", "yes"])
    rc, out, _ = runner(cmd, 15.0 if rescan else 8.0)
    if rc != 0:
        return []

    best_by_ssid: dict[str, WifiNetwork] = {}
    for raw_line in out.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = _split_nmcli_terse(line)
        if len(parts) < 4:
            continue
        in_use = parts[0].strip() == "*"
        ssid = parts[1].strip()
        if not ssid:
            continue
        try:
            signal = int(parts[2].strip())
        except ValueError:
            signal = 0
        security = parts[3].strip() or "Open"
        cand = WifiNetwork(ssid=ssid, signal=signal, security=security, in_use=in_use)
        prev = best_by_ssid.get(ssid)
        if prev is None:
            best_by_ssid[ssid] = cand
        elif cand.in_use and not prev.in_use:
            best_by_ssid[ssid] = cand
        elif cand.in_use == prev.in_use and cand.signal > prev.signal:
            best_by_ssid[ssid] = cand

    networks = list(best_by_ssid.values())
    networks.sort(key=lambda n: (not n.in_use, -n.signal, n.ssid.lower()))
    return networks


def connect_wifi(
    ssid: str,
    password: str | None = None,
    runner: CommandRunner = _default_runner,
) -> tuple[bool, str]:
    clean_ssid = ssid.strip()
    if not clean_ssid:
        return False, "SSID vacío."
    cmd = ["nmcli", "dev", "wifi", "connect", clean_ssid]
    if password:
        cmd.extend(["password", password])
    rc, out, err = runner(cmd, 25.0)
    msg = (out.strip() or err.strip() or ("Conectado." if rc == 0 else "No se pudo conectar."))
    return rc == 0, msg


def disconnect_wifi(runner: CommandRunner = _default_runner) -> tuple[bool, str]:
    rc, out, err = runner(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "dev"], 5.0)
    if rc != 0:
        return False, err.strip() or "Error al consultar dispositivos de red."
    wifi_dev: str | None = None
    for line in out.splitlines():
        parts = _split_nmcli_terse(line.strip())
        if len(parts) >= 3 and parts[1] == "wifi" and parts[2] == "connected":
            wifi_dev = parts[0]
            break
    if not wifi_dev:
        return True, "No hay conexión Wi-Fi activa."
    rc2, out2, err2 = runner(["nmcli", "dev", "disconnect", wifi_dev], 8.0)
    return rc2 == 0, (out2.strip() or err2.strip() or ("Desconectado." if rc2 == 0 else "Error al desconectar."))


def forget_wifi(ssid: str, runner: CommandRunner = _default_runner) -> tuple[bool, str]:
    clean_ssid = ssid.strip()
    if not clean_ssid:
        return False, "SSID vacío."
    rc, out, err = runner(["nmcli", "con", "delete", "id", clean_ssid], 8.0)
    return rc == 0, (out.strip() or err.strip() or ("Red olvidada." if rc == 0 else "No se pudo olvidar la red."))


def list_network_interfaces(runner: CommandRunner = _default_runner) -> list[NetworkInterface]:
    rc, out, _ = runner(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev"], 6.0)
    if rc != 0:
        return []
    interfaces: list[NetworkInterface] = []
    for raw in out.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = _split_nmcli_terse(line)
        if len(parts) < 4:
            continue
        dev, dev_type, state, conn = parts[0].strip(), parts[1].strip(), parts[2].strip(), parts[3].strip()
        if dev_type in ("loopback", "wifi-p2p"):
            continue
        ip4 = ""
        if state == "connected":
            rc_ip, out_ip, _ = runner(["nmcli", "-g", "IP4.ADDRESS", "dev", "show", dev], 4.0)
            if rc_ip == 0 and out_ip.strip():
                ip4 = out_ip.splitlines()[0].strip()
        interfaces.append(NetworkInterface(device=dev, dev_type=dev_type, state=state, connection=conn, ip4=ip4))
    return interfaces


def get_wifi_details(runner: CommandRunner = _default_runner) -> dict[str, str]:
    nets = scan_wifi_networks(rescan=False, runner=runner)
    active = next((n for n in nets if n.in_use), None)
    if active is None:
        return {"connected": "false", "ssid": "", "device": "", "ip4": "", "signal": "0", "security": ""}
    ifaces = list_network_interfaces(runner=runner)
    wifi_if = next((i for i in ifaces if i.dev_type == "wifi" and i.state == "connected"), None)
    return {
        "connected": "true",
        "ssid": active.ssid,
        "device": wifi_if.device if wifi_if else "",
        "ip4": wifi_if.ip4 if wifi_if else "",
        "signal": str(active.signal),
        "security": active.security,
    }


def get_bluetooth_enabled(runner: CommandRunner = _default_runner) -> bool:
    rc, out, _ = runner(["bluetoothctl", "show"], 5.0)
    if rc != 0:
        return False
    for line in out.splitlines():
        if "Powered:" in line:
            return line.split(":", 1)[1].strip().lower() == "yes"
    return False


def set_bluetooth_enabled(enabled: bool, runner: CommandRunner = _default_runner) -> bool:
    state = "on" if enabled else "off"
    rc, _, _ = runner(["bluetoothctl", "power", state], 6.0)
    return rc == 0


def _parse_bt_device_lines(output: str) -> dict[str, str]:
    devices: dict[str, str] = {}
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("Device "):
            continue
        rest = line[len("Device "):].strip()
        if " " not in rest:
            continue
        mac, name = rest.split(" ", 1)
        devices[mac.strip()] = name.strip() or mac.strip()
    return devices


def list_bluetooth_devices(runner: CommandRunner = _default_runner) -> list[BluetoothDevice]:
    rc_all, out_all, _ = runner(["bluetoothctl", "devices"], 6.0)
    if rc_all != 0:
        return []
    all_devs = _parse_bt_device_lines(out_all)
    _, out_conn, _ = runner(["bluetoothctl", "devices", "Connected"], 5.0)
    _, out_pair, _ = runner(["bluetoothctl", "devices", "Paired"], 5.0)
    connected_macs = set(_parse_bt_device_lines(out_conn).keys())
    paired_macs = set(_parse_bt_device_lines(out_pair).keys())

    devices = [
        BluetoothDevice(
            mac=mac,
            name=name,
            paired=(mac in paired_macs) or (mac in connected_macs),
            connected=mac in connected_macs,
        )
        for mac, name in all_devs.items()
    ]
    devices.sort(key=lambda d: (not d.connected, not d.paired, d.name.lower()))
    return devices


def connect_bluetooth(
    mac: str,
    pair_first: bool = False,
    runner: CommandRunner = _default_runner,
) -> tuple[bool, str]:
    clean_mac = mac.strip()
    if not clean_mac:
        return False, "Dirección MAC inválida."
    if pair_first:
        runner(["bluetoothctl", "pair", clean_mac], 15.0)
        runner(["bluetoothctl", "trust", clean_mac], 6.0)
    rc, out, err = runner(["bluetoothctl", "connect", clean_mac], 15.0)
    msg = out.strip() or err.strip() or ("Conectado." if rc == 0 else "No se pudo conectar.")
    return rc == 0, msg


def disconnect_bluetooth(
    mac: str,
    runner: CommandRunner = _default_runner,
) -> tuple[bool, str]:
    clean_mac = mac.strip()
    if not clean_mac:
        return False, "Dirección MAC inválida."
    rc, out, err = runner(["bluetoothctl", "disconnect", clean_mac], 10.0)
    msg = out.strip() or err.strip() or ("Desconectado." if rc == 0 else "Error al desconectar.")
    return rc == 0, msg


def scan_bluetooth_discover(
    duration_sec: int = 6,
    runner: CommandRunner = _default_runner,
) -> list[BluetoothDevice]:
    sec = max(2, min(20, int(duration_sec)))
    runner(["bluetoothctl", "--timeout", str(sec), "scan", "on"], float(sec + 5))
    return list_bluetooth_devices(runner=runner)


def remove_bluetooth(
    mac: str,
    runner: CommandRunner = _default_runner,
) -> tuple[bool, str]:
    clean_mac = mac.strip()
    if not clean_mac:
        return False, "Dirección MAC inválida."
    rc, out, err = runner(["bluetoothctl", "remove", clean_mac], 8.0)
    msg = out.strip() or err.strip() or ("Dispositivo olvidado." if rc == 0 else "Error al olvidar.")
    return rc == 0, msg


def is_night_shift_enabled(runner: CommandRunner = _default_runner) -> bool:
    rc, _, _ = runner(["pgrep", "-x", "gammastep"], 3.0)
    return rc == 0


def set_night_shift(
    enabled: bool,
    temp_k: int = 4000,
    runner: CommandRunner | None = None,
    user_state_path: Any = None,
) -> bool:
    if enabled:
        if runner is not None:
            rc, _, _ = runner(["gammastep", "-O", str(temp_k)], 4.0)
            ok = rc == 0
        else:
            try:
                subprocess.Popen(
                    ["gammastep", "-O", str(temp_k)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                ok = True
            except OSError:
                ok = False
    else:
        active_runner = runner or _default_runner
        active_runner(["pkill", "-x", "gammastep"], 3.0)
        ok = True

    if ok:
        try:
            update_user_state("display", {"night_shift": bool(enabled)}, user_path=user_state_path)
        except OSError:
            pass
    return ok


def is_dnd_enabled(runner: CommandRunner = _default_runner) -> bool:
    rc, out, _ = runner(["makoctl", "mode"], 3.0)
    if rc != 0:
        return False
    modes = {line.strip().lower() for line in out.splitlines() if line.strip()}
    return "do-not-disturb" in modes


def set_dnd(enabled: bool, runner: CommandRunner = _default_runner) -> bool:
    flag = "-a" if enabled else "-r"
    rc, _, _ = runner(["makoctl", "mode", flag, "do-not-disturb"], 3.0)
    return rc == 0
