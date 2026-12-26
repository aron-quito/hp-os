#!/usr/bin/env python3
"""hpOS App Optimizer (hpos-opt) — profile loader, .desktop analyzer, shim synthesizer & Antigravity brief exporter."""

from __future__ import annotations

import argparse
import configparser
import json
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

BUILTIN_PROFILES_DIR = Path(__file__).resolve().parent / "profiles"

NATIVE_HPOS_APP_IDS = {
    "foot",
    "thunar",
    "imv",
    "zathura",
    "org.pwmt.zathura",
    "file-roller",
}

CLUTTER_APP_IDS = {
    "xfce4-about",
    "thunar-bulk-rename",
    "thunar-settings",
    "foot-server",
    "footclient",
    "bssh",
    "bvnc",
    "avahi-discover",
    "qv4l2",
    "qvidcap",
    "lstopo",
    "uuctl",
    "cmake-gui",
}


def get_user_profiles_dir() -> Path:
    return Path.home() / ".config" / "hpos" / "app-profiles"


def get_user_applications_dir() -> Path:
    return Path.home() / ".local" / "share" / "applications"


def get_default_app_dirs() -> list[Path]:
    return [
        Path("/usr/share/applications"),
        Path("/usr/local/share/applications"),
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".local" / "share" / "flatpak" / "exports" / "share" / "applications",
        get_user_applications_dir(),
    ]


@dataclass
class DesktopApp:
    app_id: str
    name: str
    exec_cmd: str
    desktop_path: Path
    icon: str = ""
    categories: str = ""
    comment: str = ""
    no_display: bool = False
    is_user_override: bool = False
    toolkit: str = "native"
    status: str = "unoptimized"  # optimized | optimizable | unoptimized
    reasons: list[str] = field(default_factory=list)
    profile_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["desktop_path"] = str(self.desktop_path)
        return data


def load_profiles(
    builtin_dir: Path | None = None,
    user_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Load curated built-in profiles and overlay user-synthesized profiles."""
    profiles: dict[str, dict[str, Any]] = {}
    for directory in (builtin_dir or BUILTIN_PROFILES_DIR, user_dir or get_user_profiles_dir()):
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(data, dict) and data.get("id"):
                profiles[str(data["id"]).lower()] = data
    return profiles


def parse_desktop_file(path: Path, is_user_override: bool = False) -> DesktopApp | None:
    """Parse a .desktop file cleanly without interpolating %U/%F tokens."""
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # preserve case
    try:
        parser.read(path, encoding="utf-8")
    except (OSError, configparser.Error):
        return None
    if not parser.has_section("Desktop Entry"):
        return None
    entry = parser["Desktop Entry"]
    if entry.get("Type", "Application") != "Application":
        return None
    name = entry.get("Name", "").strip()
    exec_cmd = entry.get("Exec", "").strip()
    if not name or not exec_cmd:
        return None
    no_display = entry.get("NoDisplay", "false").strip().lower() == "true"
    app_id = path.stem.lower()
    return DesktopApp(
        app_id=app_id,
        name=name,
        exec_cmd=exec_cmd,
        desktop_path=path,
        icon=entry.get("Icon", "").strip(),
        categories=entry.get("Categories", "").strip(),
        comment=entry.get("Comment", "").strip(),
        no_display=no_display,
        is_user_override=is_user_override,
    )


def detect_toolkit(exec_cmd: str, app_id: str = "", categories: str = "") -> str:
    """Heuristically identify app toolkit from Exec line and metadata."""
    haystack = f"{exec_cmd} {app_id}".lower()
    if "flatpak run" in haystack:
        return "flatpak"
    if any(
        tok in haystack
        for tok in ("electron", "code", "discord", "obsidian", "slack", "spotify", "teams")
    ):
        return "electron"
    if any(tok in haystack for tok in ("chromium", "chrome", "brave", "vivaldi", "edge")):
        return "chromium"
    if any(tok in haystack for tok in ("firefox", "librewolf", "thunderbird", "zen-browser")):
        return "gecko"
    if any(tok in haystack for tok in ("qt", "vlc", "dolphin", "okular", "kate", "krita", "qbittorrent")):
        return "qt"
    if any(tok in haystack for tok in ("java", "jetbrains", "idea", "pycharm", "minecraft")):
        return "java"
    if any(tok in haystack for tok in ("python", "python3")):
        return "python"
    if "gtk" in categories.lower() or any(
        tok in haystack for tok in ("thunar", "gimp", "inkscape", "evince", "libreoffice")
    ):
        return "gtk"
    return "native"


def _match_profile(app: DesktopApp, profiles: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if app.app_id in profiles:
        return profiles[app.app_id]
    desktop_name = app.desktop_path.name.lower()
    for profile in profiles.values():
        desktop_ids = [str(d).lower() for d in profile.get("desktop_ids", [])]
        if desktop_name in desktop_ids:
            return profile
        if str(profile.get("id", "")).lower() in app.app_id:
            return profile
    return None


def analyze_app(
    app: DesktopApp,
    profiles: dict[str, dict[str, Any]],
) -> DesktopApp:
    """Classify a DesktopApp as optimized, optimizable, or unoptimized with reasons."""
    app.toolkit = detect_toolkit(app.exec_cmd, app.app_id, app.categories)
    if app.app_id.startswith("hpos-") or app.app_id in NATIVE_HPOS_APP_IDS:
        app.profile_id = "hpos-native"
        app.status = "optimized"
        app.reasons = ["App nativa optimizada hpOS"]
        return app
    profile = _match_profile(app, profiles)
    reasons: list[str] = []

    if profile:
        app.profile_id = str(profile["id"])
        app.status = "optimized"
        if app.is_user_override or "systemd-run" in app.exec_cmd or "ozone-platform=wayland" in app.exec_cmd:
            app.reasons = ["Perfil hpOS activo"]
        else:
            app.reasons = [f"Perfil curado disponible: {profile['id']}"]
        return app

    # No curated/user profile yet — assess optimizability
    exec_lower = app.exec_cmd.lower()
    if app.toolkit in ("electron", "chromium"):
        if "ozone-platform=wayland" not in exec_lower:
            reasons.append("Electron/Chromium sin flag Ozone Wayland ni VA-API")
        reasons.append("Sin slice App Nap dedicado")
        app.status = "optimizable"
    elif app.toolkit == "qt":
        if "qt_qpa_platform=wayland" not in exec_lower:
            reasons.append("App Qt sin backend Wayland explícito")
        reasons.append("Sin slice App Nap dedicado")
        app.status = "optimizable"
    elif app.toolkit == "gecko":
        if "moz_enable_wayland=1" not in exec_lower:
            reasons.append("App Gecko sin MOZ_ENABLE_WAYLAND=1")
        app.status = "optimizable"
    elif app.toolkit == "gtk":
        reasons.append("Compatible con Wayland global; falta perfil App Nap dedicado")
        app.status = "optimizable"
    elif app.toolkit == "flatpak":
        reasons.append("Flatpak aislado: revisar permisos Wayland/DRI y perfil hpOS")
        app.status = "unoptimized"
    elif app.toolkit == "java":
        reasons.append("App Java/JVM: suele correr en XWayland y consumir más RAM")
        app.status = "unoptimized"
    else:
        reasons.append("Sin perfil hpOS verificado (usa optimización global del SO)")
        app.status = "unoptimized"

    app.reasons = reasons
    return app


def scan_apps(
    app_dirs: list[Path] | None = None,
    profiles: dict[str, dict[str, Any]] | None = None,
    include_hidden: bool = False,
    filter_clutter: bool = False,
) -> list[DesktopApp]:
    """Scan desktop entries (user overrides shadow system entries)."""
    dirs = app_dirs or get_default_app_dirs()
    prof = profiles if profiles is not None else load_profiles()
    user_dir = get_user_applications_dir().resolve()
    by_id: dict[str, DesktopApp] = {}

    for directory in dirs:
        if not directory.is_dir():
            continue
        is_user = False
        try:
            is_user = directory.resolve() == user_dir
        except OSError:
            pass
        for path in sorted(directory.glob("*.desktop")):
            parsed = parse_desktop_file(path, is_user_override=is_user)
            if parsed is None:
                continue
            if parsed.no_display and not include_hidden:
                continue
            if filter_clutter and parsed.app_id in CLUTTER_APP_IDS:
                continue
            by_id[parsed.app_id] = analyze_app(parsed, prof)

    return sorted(by_id.values(), key=lambda a: a.name.lower())


def synthesize_profile(app: DesktopApp) -> dict[str, Any]:
    """Build a safe hpOS JSON optimization profile tailored to the detected toolkit."""
    env: dict[str, str] = {"LIBVA_DRIVER_NAME": "iHD"}
    flags: list[str] = []
    allow_freeze = True

    if app.toolkit == "electron":
        env["ELECTRON_OZONE_PLATFORM_HINT"] = "wayland"
        flags = [
            "--ozone-platform=wayland",
            "--enable-features=UseOzonePlatform,WaylandWindowDecorations",
            "--enable-gpu-rasterization",
        ]
        allow_freeze = "code" not in app.app_id and "ide" not in app.app_id
    elif app.toolkit == "chromium":
        env["ELECTRON_OZONE_PLATFORM_HINT"] = "wayland"
        flags = [
            "--ozone-platform=wayland",
            "--enable-features=UseOzonePlatform,VaapiVideoDecodeLinuxGL,VaapiIgnoreDriverChecks",
            "--ignore-gpu-blocklist",
        ]
    elif app.toolkit == "gecko":
        env["MOZ_ENABLE_WAYLAND"] = "1"
        env["MOZ_USE_XINPUT2"] = "1"
    elif app.toolkit == "qt":
        env["QT_QPA_PLATFORM"] = "wayland;xcb"
        env["QT_WAYLAND_DISABLE_WINDOWDECORATION"] = "1"
    elif app.toolkit == "gtk":
        env["GDK_BACKEND"] = "wayland,x11,*"
    elif app.toolkit == "java":
        env["_JAVA_AWT_WM_NONREPARENTING"] = "1"
        allow_freeze = False

    return {
        "id": app.app_id,
        "name": app.name,
        "toolkit": app.toolkit,
        "wm_classes": [app.app_id],
        "desktop_ids": [app.desktop_path.name],
        "wayland_native": app.toolkit != "java",
        "env": env,
        "flags": flags,
        "appnap": {
            "enabled": True,
            "allow_freeze": allow_freeze,
        },
        "synthesized": True,
        "notes": f"Perfil generado automáticamente por hpos-opt para toolkit '{app.toolkit}'.",
    }


def _build_optimized_exec(exec_cmd: str, profile: dict[str, Any]) -> str:
    """Wrap Exec line with env vars, toolkit flags, and systemd-run user scope for clean App Nap."""
    env_vars = profile.get("env", {})
    flags = [str(f) for f in profile.get("flags", [])]

    tokens = exec_cmd.split()
    # Keep field codes (%U, %F, %u, %f) at the very end
    field_codes = [t for t in tokens if t.startswith("%")]
    base_tokens = [t for t in tokens if not t.startswith("%")]

    existing = set(base_tokens)
    extra_flags = [f for f in flags if f not in existing]
    env_prefix = [f"{k}={shlex.quote(str(v))}" for k, v in env_vars.items()]
    safe_id = re.sub(r"[^a-zA-Z0-9._-]", "-", str(profile["id"])).strip("-") or "app"
    unit_prefix = f"hpos-app-{safe_id}"

    parts = [
        "env",
        *env_prefix,
        "systemd-run",
        "--user",
        "--scope",
        f"--unit={unit_prefix}",
        "--collect",
        "--quiet",
        "--",
        *base_tokens,
        *extra_flags,
        *field_codes,
    ]
    return " ".join(parts)


def optimize_app(
    app_query: str,
    app_dirs: list[Path] | None = None,
    user_profiles_dir: Path | None = None,
    user_apps_dir: Path | None = None,
) -> dict[str, Any]:
    """Optimize an installed desktop app by writing a user profile + .desktop override."""
    profiles = load_profiles(user_dir=user_profiles_dir)
    apps = scan_apps(app_dirs=app_dirs, profiles=profiles, include_hidden=True)
    target = _find_app(apps, app_query)
    if target is None:
        raise FileNotFoundError(f"App not found: {app_query}")

    profile = _match_profile(target, profiles) or synthesize_profile(target)
    prof_dir = user_profiles_dir or get_user_profiles_dir()
    prof_dir.mkdir(parents=True, exist_ok=True)
    profile_path = prof_dir / f"{target.app_id}.json"
    profile_path.write_text(
        json.dumps(profile, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    apps_dir = user_apps_dir or get_user_applications_dir()
    apps_dir.mkdir(parents=True, exist_ok=True)
    override_path = apps_dir / target.desktop_path.name

    raw_text = target.desktop_path.read_text(encoding="utf-8")
    new_exec = _build_optimized_exec(target.exec_cmd, profile)
    out_lines: list[str] = []
    replaced = False
    for line in raw_text.splitlines():
        if line.startswith("Exec=") and not replaced:
            out_lines.append(f"Exec={new_exec}")
            replaced = True
        else:
            out_lines.append(line)
    if not replaced:
        out_lines.append(f"Exec={new_exec}")
    out_lines.append("X-hpOS-Optimized=true")
    override_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")

    return {
        "app_id": target.app_id,
        "name": target.name,
        "toolkit": target.toolkit,
        "profile_path": str(profile_path),
        "desktop_override": str(override_path),
        "exec": new_exec,
    }


def revert_app(
    app_query: str,
    user_profiles_dir: Path | None = None,
    user_apps_dir: Path | None = None,
) -> dict[str, Any]:
    """Remove synthesized user profile and .desktop override for an app."""
    norm = app_query.strip().lower().removesuffix(".desktop")
    removed: list[str] = []
    prof_path = (user_profiles_dir or get_user_profiles_dir()) / f"{norm}.json"
    desktop_path = (user_apps_dir or get_user_applications_dir()) / f"{norm}.desktop"
    for p in (prof_path, desktop_path):
        if p.is_file():
            p.unlink()
            removed.append(str(p))
    return {"app_id": norm, "removed": removed}


def export_antigravity_brief(
    app_query: str,
    app_dirs: list[Path] | None = None,
    output_dir: Path | None = None,
) -> dict[str, Path]:
    """Generate a Markdown + JSON technical brief for deep optimization with Antigravity."""
    profiles = load_profiles()
    apps = scan_apps(app_dirs=app_dirs, profiles=profiles, include_hidden=True)
    target = _find_app(apps, app_query)
    if target is None:
        raise FileNotFoundError(f"App not found: {app_query}")

    out_dir = output_dir or (Path.home() / ".cache" / "hpos")
    out_dir.mkdir(parents=True, exist_ok=True)
    brief_json = out_dir / f"antigravity-brief-{target.app_id}.json"
    brief_md = out_dir / f"antigravity-brief-{target.app_id}.md"

    payload = {
        "app": target.to_dict(),
        "suggested_profile": synthesize_profile(target),
        "hardware_target": {
            "model": "HP Laptop 15-dw1xxx",
            "cpu": "Intel Core i3-10110U (2c/4t Comet Lake-U, 15W TDP)",
            "gpu": "Intel UHD Graphics (8086:9B41, no AV1 HW decode)",
            "ram": "4 GB DDR4-2667 + 4 GB zram zstd",
            "display": "1366x768 @ 60 Hz",
            "compositor": "Hyprland (Wayland)",
        },
        "profile_destination": f"~/.config/hpos/app-profiles/{target.app_id}.json",
    }
    brief_json.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    md_content = f"""# hpOS — Solicitud de Optimización para Antigravity: {target.name}

Usa este documento para diseñar un perfil de optimización profundo y honesto para **{target.name}** (`{target.app_id}`) en **hpOS**.

## Datos detectados
- **ID:** `{target.app_id}`
- **Toolkit detectado:** `{target.toolkit}`
- **Estado actual:** `{target.status}`
- **Motivos:** {", ".join(target.reasons) or "N/A"}
- **Archivo `.desktop`:** `{target.desktop_path}`
- **Exec original:** `{target.exec_cmd}`

## Hardware objetivo (HP Laptop 15-dw1xxx)
- **CPU:** Intel Core i3-10110U (2c/4t, Comet Lake-U, 15W TDP)
- **GPU:** Intel UHD Graphics (`8086:9B41`) — soporta VA-API H.264/VP9, **NO** soporta AV1 por hardware
- **RAM:** 4 GB DDR4-2667 + `zram` `zstd` + `MGLRU`
- **Pantalla:** 1366×768 @ 60 Hz (Hyprland Wayland)

## Esquema JSON requerido
Guarda el resultado en `~/.config/hpos/app-profiles/{target.app_id}.json`:

```json
{json.dumps(payload["suggested_profile"], indent=2, ensure_ascii=False)}
```

## Prompt sugerido para Antigravity
> Analiza la aplicación `{target.name}` (`{target.app_id}`, toolkit `{target.toolkit}`) y genera el mejor perfil JSON de hpOS para maximizar autonomía de batería y fluidez en una HP 15-dw1xxx (i3-10110U, Intel UHD sin AV1 HW, 4 GB RAM, Hyprland Wayland). Indica también flags internos, extensiones o ajustes de usuario recomendados y si debe permitirse `cgroup.freeze` en App Nap.
"""
    brief_md.write_text(md_content, encoding="utf-8", newline="\n")
    return {"json": brief_json, "markdown": brief_md}


def _find_app(apps: list[DesktopApp], query: str) -> DesktopApp | None:
    q = query.strip().lower().removesuffix(".desktop")
    for app in apps:
        if app.app_id == q:
            return app
    for app in apps:
        if q in app.app_id or q in app.name.lower():
            return app
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hpos-opt",
        description="hpOS Third-Party App Optimizer & Antigravity Brief Generator",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan installed apps and classify optimization status")
    p_scan.add_argument("--json", action="store_true")

    p_new = sub.add_parser("scan-new", help="Notify about newly installed unoptimized apps")
    p_new.add_argument("--notify", action="store_true")

    p_an = sub.add_parser("analyze", help="Analyze a single desktop application")
    p_an.add_argument("app")
    p_an.add_argument("--json", action="store_true")

    p_opt = sub.add_parser("optimize", help="Generate hpOS profile and optimized .desktop override")
    p_opt.add_argument("app")
    p_opt.add_argument("--json", action="store_true")

    p_rev = sub.add_parser("revert", help="Remove user hpOS optimization override for an app")
    p_rev.add_argument("app")

    p_exp = sub.add_parser("export-antigravity", help="Export optimization brief for Antigravity")
    p_exp.add_argument("app")

    args = parser.parse_args(argv)

    if args.command == "scan":
        apps = scan_apps()
        if args.json:
            print(json.dumps([a.to_dict() for a in apps], indent=2, ensure_ascii=False))
        else:
            for a in apps:
                badge = {"optimized": "⚡", "optimizable": "🔧", "unoptimized": "⚠️"}.get(a.status, "?")
                print(f"{badge} {a.name} ({a.app_id}) [{a.toolkit}] -> {a.status}: {'; '.join(a.reasons)}")
        return 0

    if args.command == "scan-new":
        apps = [a for a in scan_apps() if a.status != "optimized"]
        if args.notify and apps and shutil.which("notify-send"):
            names = ", ".join(a.name for a in apps[:3])
            suffix = f" (+{len(apps) - 3})" if len(apps) > 3 else ""
            try:
                subprocess.Popen(
                    [
                        "notify-send",
                        "-a",
                        "hpOS",
                        "-u",
                        "low",
                        "Apps sin optimizar detectadas",
                        f"{names}{suffix}. Ejecuta 'hpos-opt scan' o abre Ajustes → App Nap.",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                pass
        print(f"Apps pendientes de optimización: {len(apps)}")
        return 0

    if args.command == "analyze":
        apps = scan_apps(include_hidden=True)
        target = _find_app(apps, args.app)
        if target is None:
            print(f"Error: app no encontrada: {args.app}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(target.to_dict(), indent=2, ensure_ascii=False))
        else:
            print(f"{target.name} ({target.app_id})")
            print(f"  Toolkit: {target.toolkit}")
            print(f"  Estado:  {target.status}")
            print(f"  Exec:    {target.exec_cmd}")
            print(f"  Notas:   {'; '.join(target.reasons)}")
        return 0

    if args.command == "optimize":
        try:
            res = optimize_app(args.app)
        except FileNotFoundError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(f"✓ Optimizado {res['name']} ({res['toolkit']})")
            print(f"  Perfil:   {res['profile_path']}")
            print(f"  Launcher: {res['desktop_override']}")
        return 0

    if args.command == "revert":
        res = revert_app(args.app)
        print(f"Revertido {res['app_id']}: {len(res['removed'])} archivo(s) eliminado(s)")
        return 0

    if args.command == "export-antigravity":
        try:
            paths = export_antigravity_brief(args.app)
        except FileNotFoundError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"✓ Brief generado para Antigravity:")
        print(f"  Markdown: {paths['markdown']}")
        print(f"  JSON:     {paths['json']}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
