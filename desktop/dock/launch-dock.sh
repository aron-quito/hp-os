#!/usr/bin/env bash
set -euo pipefail

# hpOS — Intelligent Auto-Hide Floating Pill Dock (preserves 742px height on 1366x768)
if command -v nwg-dock-hyprland >/dev/null 2>&1; then
  exec nwg-dock-hyprland \
    -d \
    -i 36 \
    -mb 6 \
    -ml 10 \
    -mr 10 \
    -s "${HOME}/.config/hpos/dock/style.css" \
    -c "hpos-spotlight --toggle"
fi
