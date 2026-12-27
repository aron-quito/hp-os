#!/usr/bin/env bash
set -euo pipefail

# hpOS v3.0 User Desktop Configuration Installer (GNOME Sequoia macOS Edition)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${1:-$(cd "${SCRIPT_DIR}/.." && pwd)}"

mkdir -p \
  "${HOME}/.config/hpos" \
  "${HOME}/.config/gtk-3.0" \
  "${HOME}/.config/gtk-4.0" \
  "${HOME}/.cache/hpos" \
  "${HOME}/Imágenes"

# Unified GTK3/GTK4 dark theme + Papirus icons + macOS traffic-light window controls
install -m644 "${REPO_ROOT}/desktop/gtk/settings.ini" "${HOME}/.config/gtk-3.0/settings.ini"
install -m644 "${REPO_ROOT}/desktop/gtk/settings.ini" "${HOME}/.config/gtk-4.0/settings.ini"
install -m644 "${REPO_ROOT}/desktop/gnome/gtk3-macos.css" "${HOME}/.config/gtk-3.0/gtk.css"
install -m644 "${REPO_ROOT}/desktop/gnome/gtk4-macos.css" "${HOME}/.config/gtk-4.0/gtk.css"

# Clean default file associations (Loupe, Papers, Celluloid, Text Editor, Firefox, Nautilus)
install -m644 "${REPO_ROOT}/desktop/gnome/mimeapps.list" "${HOME}/.config/mimeapps.list"

# Clean Spanish user directories (prevents duplicate Desktop/Escritorio folders)
if command -v xdg-user-dirs-update >/dev/null 2>&1; then
  LANG=es_ES.UTF-8 xdg-user-dirs-update --force 2>/dev/null || true
fi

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

# Reinforce GNOME macOS defaults via gsettings when dbus session is reachable
if command -v gsettings >/dev/null 2>&1; then
  gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark' 2>/dev/null || true
  gsettings set org.gnome.desktop.interface accent-color 'blue' 2>/dev/null || true
  gsettings set org.gnome.desktop.interface icon-theme 'Papirus-Dark' 2>/dev/null || true
  gsettings set org.gnome.desktop.interface gtk-theme 'adw-gtk3-dark' 2>/dev/null || true
  gsettings set org.gnome.desktop.wm.preferences button-layout 'close,minimize,maximize:' 2>/dev/null || true
  gsettings set org.gnome.mutter dynamic-workspaces true 2>/dev/null || true
  gsettings set org.gnome.desktop.peripherals.touchpad natural-scroll true 2>/dev/null || true
  gsettings set org.gnome.desktop.peripherals.touchpad tap-to-click true 2>/dev/null || true
fi

echo "✓ Configuración de escritorio hpOS v3.0 (Sequoia GNOME Edition) aplicada en ${HOME}."
