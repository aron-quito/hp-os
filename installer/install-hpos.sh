#!/usr/bin/env bash
set -euo pipefail

# hpOS v3.0 (Sequoia GNOME Edition) Installer — HP Laptop 15-dw1xxx

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TARGET_USER="${SUDO_USER:-}"
SKIP_PACKAGES=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --user)
      TARGET_USER="${2:-}"
      shift 2
      ;;
    --skip-packages)
      SKIP_PACKAGES=1
      shift
      ;;
    *)
      echo "Uso: sudo $0 [--user <usuario>] [--skip-packages]" >&2
      exit 1
      ;;
  esac
done

if [[ "${EUID}" -ne 0 ]]; then
  echo "Error: ejecuta este instalador con sudo/root." >&2
  exit 1
fi

echo "=== Instalando hpOS v3.0 (Sequoia GNOME Edition) para HP Laptop 15-dw1xxx ==="

# 1. Install official Arch packages
if [[ "${SKIP_PACKAGES}" -eq 0 ]]; then
  echo "[1/7] Instalando paquetes oficiales desde pacman..."
  mapfile -t PKGS < <(grep -Ev '^\s*(#|$)' "${SCRIPT_DIR}/packages.txt")
  pacman -Sy --needed --noconfirm "${PKGS[@]}"
else
  echo "[1/7] Omitiendo instalación de paquetes (--skip-packages)."
fi

# 2. Deploy kernel, modprobe, sysctl, udev, systemd, power, pipewire, network, environment, pacman hook
echo "[2/7] Desplegando optimizaciones de kernel, energía y memoria..."
install -Dm644 "${REPO_ROOT}/system/kernel/modprobe.d/"*.conf -t /etc/modprobe.d/
install -Dm644 "${REPO_ROOT}/system/sysctl.d/99-hpos-memory-power.conf" /etc/sysctl.d/99-hpos-memory-power.conf
install -Dm644 "${REPO_ROOT}/system/udev/99-hpos-power.rules" /etc/udev/rules.d/99-hpos-power.rules
install -Dm644 "${REPO_ROOT}/system/systemd/zram-generator.conf" /etc/systemd/zram-generator.conf
install -Dm644 "${REPO_ROOT}/system/systemd/sleep.conf.d/10-hpos-safesleep.conf" /etc/systemd/sleep.conf.d/10-hpos-safesleep.conf
install -Dm644 "${REPO_ROOT}/system/systemd/logind.conf.d/10-hpos-lid.conf" /etc/systemd/logind.conf.d/10-hpos-lid.conf
install -Dm644 "${REPO_ROOT}/system/systemd/journald.conf.d/10-hpos-volatile.conf" /etc/systemd/journald.conf.d/10-hpos-volatile.conf
install -Dm644 "${REPO_ROOT}/system/systemd/system/hpos-boot-tune.service" /etc/systemd/system/hpos-boot-tune.service
install -Dm644 "${REPO_ROOT}/system/systemd/system/hpos-powerd.service" /etc/systemd/system/hpos-powerd.service
install -Dm644 "${REPO_ROOT}/system/power/tlp-hp-15-dw1xxx.conf" /etc/tlp.d/99-hpos.conf
install -Dm644 "${REPO_ROOT}/system/power/thermald-hp-15-dw1xxx.xml" /etc/thermald/thermal-conf.xml
install -Dm644 "${REPO_ROOT}/system/pipewire/50-hpos-lowpower.conf" /etc/wireplumber/wireplumber.conf.d/50-hpos-lowpower.conf
install -Dm644 "${REPO_ROOT}/system/network/20-hpos-wifi-powersave.conf" /etc/NetworkManager/conf.d/20-hpos-wifi-powersave.conf
install -Dm644 "${REPO_ROOT}/system/environment.d/10-hpos-wayland-vaapi.conf" /etc/environment.d/10-hpos-wayland-vaapi.conf
install -Dm644 "${REPO_ROOT}/system/pacman/hpos-app-hook.hook" /etc/pacman.d/hooks/hpos-app-hook.hook
install -Dm644 "${REPO_ROOT}/desktop/firefox/policies.json" /usr/lib/firefox/distribution/policies.json

# Global Wayland + Intel VA-API (iHD) + Spanish locale environment
touch /etc/environment
set_env_var() {
  local key="$1"
  local val="$2"
  if grep -q "^${key}=" /etc/environment; then
    sed -i "s|^${key}=.*|${key}=${val}|" /etc/environment
  else
    echo "${key}=${val}" >> /etc/environment
  fi
}
set_env_var LANG "es_ES.UTF-8"
set_env_var LIBVA_DRIVER_NAME "iHD"
set_env_var VDPAU_DRIVER "va_gl"
set_env_var MOZ_ENABLE_WAYLAND "1"
set_env_var MOZ_USE_XINPUT2 "1"
set_env_var ELECTRON_OZONE_PLATFORM_HINT "auto"
set_env_var QT_QPA_PLATFORM "wayland;xcb"
set_env_var GDK_BACKEND "wayland,x11,*"

cat > /etc/profile.d/hpos-env.sh <<'EOF'
export PATH="/usr/local/bin:${PATH}"
export LIBVA_DRIVER_NAME="iHD"
export VDPAU_DRIVER="va_gl"
export MOZ_ENABLE_WAYLAND="1"
export MOZ_USE_XINPUT2="1"
export ELECTRON_OZONE_PLATFORM_HINT="auto"
export QT_QPA_PLATFORM="wayland;xcb"
export GDK_BACKEND="wayland,x11,*"
EOF
chmod 644 /etc/profile.d/hpos-env.sh

# 3. Install core hpOS Python modules & CLI wrappers
echo "[3/7] Instalando núcleo de hpOS (/usr/local/lib/hpos y /usr/local/bin/hpos-*)..."
rm -rf /usr/local/lib/hpos
mkdir -p /usr/local/lib/hpos
cp -r "${REPO_ROOT}/core/"* /usr/local/lib/hpos/

write_wrapper() {
  local name="$1"
  local target="$2"
  cat > "/usr/local/bin/${name}" <<EOF
#!/usr/bin/env bash
exec python3 "/usr/local/lib/hpos/${target}" "\$@"
EOF
  chmod 755 "/usr/local/bin/${name}"
}

write_wrapper hpos-studio         ui/hpos_studio.py
write_wrapper hpos-power          daemons/hpos_powerd.py
write_wrapper hpos-appnapd        daemons/hpos_appnapd.py
write_wrapper hpos-opt            optimizer/hpos_opt.py
write_wrapper hpos-doctor         tools/hpos_doctor.py
write_wrapper hpos-wallpaper      tools/hpos_wallpaper.py
write_wrapper hpos-osd            tools/hpos_osd.py
write_wrapper hpos-reload         tools/hpos_reload.py
write_wrapper hpos-installer      ui/hpos_installer.py
write_wrapper hpos-settings       ui/hpos_settings.py
write_wrapper hpos-quicklook      ui/hpos_quicklook.py
write_wrapper hpos-welcome        ui/hpos_welcome.py
write_wrapper hpos-monitor        ui/hpos_monitor.py
write_wrapper hpos-launchpad      ui/hpos_launchpad.py
write_wrapper hpos-spotlight      ui/hpos_spotlight.py
write_wrapper hpos-control-center ui/hpos_control_center.py
write_wrapper hpos-dock           ui/hpos_dock.py
write_wrapper hpos-menu           ui/hpos_menu.py
write_wrapper hpos-notifications  ui/hpos_notifications.py

# Install bundled macOS squircle SVG icons
if [[ -d "${REPO_ROOT}/core/ui/icons" ]]; then
  install -Dm644 "${REPO_ROOT}/core/ui/icons/"*.svg -t /usr/share/icons/hicolor/scalable/apps/
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f /usr/share/icons/hicolor 2>/dev/null || true
    gtk-update-icon-cache -f /usr/share/icons/Papirus-Dark 2>/dev/null || true
  fi
fi

# Generate default macOS Sequoia wallpaper system-wide
mkdir -p /usr/share/backgrounds/hpos
/usr/local/bin/hpos-wallpaper --preset sequoia --output /usr/share/backgrounds/hpos/sequoia.png || true

# Install hpOS .desktop launchers
if [[ -d "${REPO_ROOT}/desktop/applications" ]]; then
  install -Dm644 "${REPO_ROOT}/desktop/applications/"*.desktop -t /usr/share/applications/
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications 2>/dev/null || true
  fi
fi

# 4. Deploy system-wide GNOME macOS Sequoia dconf database & disable heavy file indexers
echo "[4/7] Configurando GNOME 51 estilo macOS (dconf + GDM + cero indexadores pesados)..."
install -Dm644 "${REPO_ROOT}/desktop/gnome/dconf-profile-user" /etc/dconf/profile/user
install -Dm644 "${REPO_ROOT}/desktop/gnome/00-hpos-macos" /etc/dconf/db/hpos.d/00-hpos-macos
if command -v dconf >/dev/null 2>&1; then
  dconf update || true
fi

# Mask tracker/localsearch background indexers to save ~150 MB RAM & battery
mkdir -p /etc/systemd/user
for idx_unit in localsearch-3.service tinysparql-3.service tracker-miner-fs-3.service tracker-extract-3.service; do
  ln -sf /dev/null "/etc/systemd/user/${idx_unit}"
done

# Configure GDM Wayland login manager
install -Dm644 "${REPO_ROOT}/desktop/gnome/gdm-custom-installed.conf" /etc/gdm/custom.conf

# Store default /etc/hpos cmdline reference
mkdir -p /etc/hpos
install -Dm644 "${REPO_ROOT}/system/kernel/cmdline-hp-15-dw1xxx.conf" /etc/hpos/cmdline-hp-15-dw1xxx.conf

# Add Flathub remote best-effort when online
if command -v flatpak >/dev/null 2>&1; then
  flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo 2>/dev/null || true
fi

# 5. Enable optimized system services
echo "[5/7] Habilitando servicios de sistema..."
systemctl enable NetworkManager bluetooth tlp thermald gdm hpos-boot-tune.service hpos-powerd.service || true
systemctl mask power-profiles-daemon.service systemd-rfkill.service systemd-rfkill.socket 2>/dev/null || true

# 6. Apply user desktop configs (macOS traffic lights, MIME defaults, Spanish folders, Firefox tuning)
echo "[6/7] Desplegando configuración de usuario..."
if [[ -n "${TARGET_USER}" ]] && id "${TARGET_USER}" >/dev/null 2>&1; then
  su - "${TARGET_USER}" -c "bash '${SCRIPT_DIR}/apply-user-config.sh' '${REPO_ROOT}'"
else
  echo "Aviso: no se especificó --user; ejecuta installer/apply-user-config.sh como tu usuario normal."
fi

echo "[7/7] Ejecutando auditoría inicial..."
/usr/local/bin/hpos-doctor || true
echo ""
echo "✓ hpOS v3.0 (Sequoia GNOME Edition) instalado correctamente."
echo "  Parámetros de kernel recomendados en /etc/hpos/cmdline-hp-15-dw1xxx.conf"
