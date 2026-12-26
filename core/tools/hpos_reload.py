#!/usr/bin/env python3
"""hpOS Live Dev Hot-Reload Tool (hpos-reload) — iterate on UI/CSS/Hyprland inside hpOS in <2s."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def detect_repo_dir(explicit: str | None = None) -> Path | None:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    candidates.extend([Path.cwd(), Path.home() / "hp-os", Path("/opt/hpos")])
    for c in candidates:
        if (c / "core" / "ui").is_dir() and (c / "desktop" / "hypr").is_dir():
            return c.resolve()
    return None


def plan_sync_actions(repo_dir: Path, home: Path, is_root: bool = False) -> list[tuple[Path, Path]]:
    """Compute (source, destination) file/dir pairs to sync for live hot-reload."""
    actions: list[tuple[Path, Path]] = []
    # User desktop configs
    hypr_src = repo_dir / "desktop" / "hypr"
    if hypr_src.is_dir():
        for f in sorted(hypr_src.glob("*.lua")):
            actions.append((f, home / ".config" / "hypr" / f.name))
        for f in ("hyprlock.conf", "hypridle.conf"):
            if (hypr_src / f).is_file():
                actions.append((hypr_src / f, home / ".config" / "hypr" / f))

    waybar_src = repo_dir / "desktop" / "waybar"
    for f in ("config.jsonc", "style.css"):
        if (waybar_src / f).is_file():
            actions.append((waybar_src / f, home / ".config" / "waybar" / f))

    for src_rel, dst_rel in (
        ("desktop/foot/foot.ini", ".config/foot/foot.ini"),
        ("desktop/mako/config", ".config/mako/config"),
        ("desktop/hpos/start-shell.sh", ".config/hpos/start-shell.sh"),
        ("desktop/thunar/thunar-hpos.css", ".config/gtk-3.0/gtk.css"),
    ):
        src = repo_dir / src_rel
        if src.is_file():
            actions.append((src, home / dst_rel))

    if is_root:
        core_src = repo_dir / "core"
        if core_src.is_dir():
            actions.append((core_src, Path("/usr/local/lib/hpos")))
        icons_src = repo_dir / "core" / "ui" / "icons"
        if icons_src.is_dir():
            for svg in sorted(icons_src.glob("*.svg")):
                actions.append((svg, Path("/usr/share/icons/hicolor/scalable/apps") / svg.name))

    return actions


def sync_and_reload(repo_dir: Path, dry_run: bool = False, skip_restart: bool = False) -> int:
    is_root = hasattr(os, "geteuid") and os.geteuid() == 0
    actions = plan_sync_actions(repo_dir, Path.home(), is_root=is_root)
    print(f"hpOS Reload: {len(actions)} elemento(s) desde {repo_dir} (root={is_root})")

    for src, dst in actions:
        if dry_run:
            print(f"  [dry-run] {src} -> {dst}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
        print(f"  ✓ {dst}")

    if dry_run or skip_restart:
        return 0

    if not is_root:
        print("Nota: ejecuta con sudo para actualizar /usr/local/lib/hpos e iconos SVG.")

    if shutil.which("hyprctl"):
        subprocess.run(["hyprctl", "reload"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    for proc_name, cmd in (
        ("waybar", ["waybar"]),
        ("mako", ["mako"]),
    ):
        if shutil.which(proc_name):
            subprocess.run(["pkill", "-x", proc_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    for pattern, cmd in (
        ("hpos_dock.py", ["/usr/local/bin/hpos-dock"]),
        ("hpos_spotlight.py", ["/usr/local/bin/hpos-spotlight", "--daemon"]),
    ):
        subprocess.run(["pkill", "-f", pattern], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if Path(cmd[0]).is_file():
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    print("✓ Shell recargado en vivo.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hpos-reload", description="Sync hpOS repo changes & hot-reload shell")
    parser.add_argument("--repo", help="Path to hp-os git checkout")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-restart", action="store_true")
    args = parser.parse_args(argv)

    repo = detect_repo_dir(args.repo)
    if repo is None:
        print("Error: no se encontró el repo hp-os. Usa --repo /ruta/a/hp-os", file=sys.stderr)
        return 1
    return sync_and_reload(repo, dry_run=args.dry_run, skip_restart=args.no_restart)


if __name__ == "__main__":
    raise SystemExit(main())
