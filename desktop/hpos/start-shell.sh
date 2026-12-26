#!/usr/bin/env bash
set -uo pipefail

# hpOS v1.1 Resilient Desktop Shell Bootstrap
LOG_DIR="${HOME}/.cache/hpos"
LOG_FILE="${LOG_DIR}/shell.log"
mkdir -p "${LOG_DIR}" "${HOME}/.config/hpos"

exec >>"${LOG_FILE}" 2>&1
echo "=== hpOS shell start: $(date -Iseconds) ==="

export PATH="/usr/local/bin:/usr/bin:/bin"
export LIBVA_DRIVER_NAME="iHD"
export GTK_THEME="adw-gtk3-dark"
export GTK_ICON_THEME="Papirus-Dark"

# Wait briefly for Wayland socket to settle
sleep 0.3

# 1. Generate & display macOS Sequoia-inspired wallpaper (1366x768)
WALLPAPER="${HOME}/.config/hpos/wallpaper.png"
if [[ ! -f "${WALLPAPER}" ]]; then
  /usr/local/bin/hpos-wallpaper --output "${WALLPAPER}" || true
fi
if command -v swaybg >/dev/null 2>&1 && [[ -f "${WALLPAPER}" ]]; then
  pkill -x swaybg 2>/dev/null || true
  swaybg -i "${WALLPAPER}" -m fill &
  echo "Started swaybg"
fi

# 2. Polkit authentication agent
if [[ -x /usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1 ]]; then
  /usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1 &
fi

# 3. Top macOS menu bar (Waybar) with one retry if it exits unexpectedly
if command -v waybar >/dev/null 2>&1; then
  pkill -x waybar 2>/dev/null || true
  (
    waybar &
    WPID=$!
    sleep 2
    if ! kill -0 "${WPID}" 2>/dev/null; then
      echo "Waybar exited early; retrying once..."
      waybar &
    fi
  ) &
  echo "Started waybar"
fi

# 4. Notifications (mako) & idle daemon (hypridle)
if command -v mako >/dev/null 2>&1; then
  pkill -x mako 2>/dev/null || true
  mako &
fi
if command -v hypridle >/dev/null 2>&1; then
  pkill -x hypridle 2>/dev/null || true
  hypridle &
fi

# 5. Native hpOS GTK4 Glass Pill Dock (always visible at bottom edge)
if [[ -x /usr/local/bin/hpos-dock ]]; then
  pkill -f "hpos_dock.py" 2>/dev/null || true
  /usr/local/bin/hpos-dock &
  echo "Started hpos-dock"
fi

# 6. Core hpOS background daemons (App Nap + instant Spotlight daemon, skip if already active)
if ! pgrep -f "hpos_appnapd.py" >/dev/null 2>&1; then
  /usr/local/bin/hpos-appnapd --daemon &
fi
if ! pgrep -f "hpos_spotlight.py" >/dev/null 2>&1; then
  /usr/local/bin/hpos-spotlight --daemon &
fi
echo "Ensured hpos-appnapd & hpos-spotlight daemon"

# 7. First-boot Welcome & Tutorial window (unless dismissed)
if [[ ! -f "${HOME}/.config/hpos/hide-welcome" ]] && [[ -x /usr/local/bin/hpos-welcome ]]; then
  (
    sleep 1.2
    /usr/local/bin/hpos-welcome
  ) &
  echo "Scheduled hpos-welcome"
fi

echo "=== hpOS shell bootstrap complete ==="
