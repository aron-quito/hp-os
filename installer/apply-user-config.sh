#!/usr/bin/env bash
set -euo pipefail

# hpOS User Desktop Configuration Installer (idempotent)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${1:-$(cd "${SCRIPT_DIR}/.." && pwd)}"

mkdir -p \
  "${HOME}/.config/hypr" \
  "${HOME}/.config/waybar" \
  "${HOME}/.config/hpos/dock" \
  "${HOME}/.config/mako" \
  "${HOME}/.config/Thunar" \
  "${HOME}/.config/gtk-3.0" \
  "${HOME}/.config/gtk-4.0" \
  "${HOME}/.config/foot" \
  "${HOME}/.cache/hpos" \
  "${HOME}/Pictures"

# Hyprland configs (v0.57+ native Lua + hyprlock/hypridle)
rm -f "${HOME}/.config/hypr/hyprland.conf"
install -m644 "${REPO_ROOT}/desktop/hypr/"*.lua "${HOME}/.config/hypr/"
install -m644 "${REPO_ROOT}/desktop/hypr/hyprlock.conf" "${HOME}/.config/hypr/hyprlock.conf"
install -m644 "${REPO_ROOT}/desktop/hypr/hypridle.conf" "${HOME}/.config/hypr/hypridle.conf"

# Waybar
install -m644 "${REPO_ROOT}/desktop/waybar/config.jsonc" "${HOME}/.config/waybar/config.jsonc"
install -m644 "${REPO_ROOT}/desktop/waybar/style.css" "${HOME}/.config/waybar/style.css"

# Shell bootstrap & legacy dock script
install -m755 "${REPO_ROOT}/desktop/hpos/start-shell.sh" "${HOME}/.config/hpos/start-shell.sh"
install -m755 "${REPO_ROOT}/desktop/dock/launch-dock.sh" "${HOME}/.config/hpos/dock/launch-dock.sh"
install -m644 "${REPO_ROOT}/desktop/dock/style.css" "${HOME}/.config/hpos/dock/style.css"

# Generate sleek macOS Sequoia-inspired wallpaper (1366x768)
if [[ -x /usr/local/bin/hpos-wallpaper ]]; then
  /usr/local/bin/hpos-wallpaper --output "${HOME}/.config/hpos/wallpaper.png" || true
elif [[ -f "${REPO_ROOT}/core/tools/hpos_wallpaper.py" ]]; then
  python3 "${REPO_ROOT}/core/tools/hpos_wallpaper.py" --output "${HOME}/.config/hpos/wallpaper.png" || true
fi

# Mako & Foot
install -m644 "${REPO_ROOT}/desktop/mako/config" "${HOME}/.config/mako/config"
install -m644 "${REPO_ROOT}/desktop/foot/foot.ini" "${HOME}/.config/foot/foot.ini"

# Unified GTK3/GTK4 dark theme + Papirus icons
install -m644 "${REPO_ROOT}/desktop/gtk/settings.ini" "${HOME}/.config/gtk-3.0/settings.ini"
install -m644 "${REPO_ROOT}/desktop/gtk/settings.ini" "${HOME}/.config/gtk-4.0/settings.ini"

# Thunar (Finder-like custom actions + minimal CSS)
install -m644 "${REPO_ROOT}/desktop/thunar/uca.xml" "${HOME}/.config/Thunar/uca.xml"
install -m644 "${REPO_ROOT}/desktop/thunar/thunar-hpos.css" "${HOME}/.config/gtk-3.0/gtk.css"

# Bookmarks similar to macOS Finder sidebar
mkdir -p "${HOME}/Desktop" "${HOME}/Documents" "${HOME}/Downloads" "${HOME}/Music" "${HOME}/Videos"
cat > "${HOME}/.config/gtk-3.0/bookmarks" <<EOF
file://${HOME}/Desktop Escritorio
file://${HOME}/Documents Documentos
file://${HOME}/Downloads Descargas
file://${HOME}/Pictures Imágenes
file://${HOME}/Music Música
file://${HOME}/Videos Videos
EOF

# Apply tuned Firefox profile if a profile directory exists
FF_DIR="${HOME}/.mozilla/firefox"
if [[ -d "${FF_DIR}" ]]; then
  for prof in "${FF_DIR}"/*.default*; do
    if [[ -d "${prof}" ]]; then
      install -m644 "${REPO_ROOT}/desktop/firefox/user.js" "${prof}/user.js"
      mkdir -p "${prof}/chrome"
      install -m644 "${REPO_ROOT}/desktop/firefox/userChrome.css" "${prof}/chrome/userChrome.css"
    fi
  done
fi

# Apply gsettings dark preference when dbus is reachable
if command -v gsettings >/dev/null 2>&1; then
  gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark' 2>/dev/null || true
  gsettings set org.gnome.desktop.interface icon-theme 'Papirus-Dark' 2>/dev/null || true
  gsettings set org.gnome.desktop.interface gtk-theme 'adw-gtk3-dark' 2>/dev/null || true
fi

# Enable user systemd services if systemd --user is reachable
if command -v systemctl >/dev/null 2>&1; then
  systemctl --user enable hpos-appnapd.service hpos-spotlight.service 2>/dev/null || true
fi

echo "✓ Configuración de escritorio hpOS v1.1 aplicada en ${HOME}."
