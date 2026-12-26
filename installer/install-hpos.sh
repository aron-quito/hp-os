#!/usr/bin/env bash
set -euo pipefail

# hpOS Installer — Transforms a minimal Arch Linux installation on HP Laptop 15-dw1xxx into hpOS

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

echo "=== Instalando hpOS v2.0 para HP Laptop 15-dw1xxx ==="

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
install -Dm644 "${REPO_ROOT}/system/systemd/user/"*.service -t /etc/systemd/user/
install -Dm644 "${REPO_ROOT}/system/power/tlp-hp-15-dw1xxx.conf" /etc/tlp.d/99-hpos.conf
install -Dm644 "${REPO_ROOT}/system/power/thermald-hp-15-dw1xxx.xml" /etc/thermald/thermal-conf.xml
install -Dm644 "${REPO_ROOT}/system/pipewire/50-hpos-lowpower.conf" /etc/wireplumber/wireplumber.conf.d/50-hpos-lowpower.conf
install -Dm644 "${REPO_ROOT}/system/network/20-hpos-wifi-powersave.conf" /etc/NetworkManager/conf.d/20-hpos-wifi-powersave.conf
install -Dm644 "${REPO_ROOT}/system/environment.d/10-hpos-wayland-vaapi.conf" /etc/environment.d/10-hpos-wayland-vaapi.conf
install -Dm644 "${REPO_ROOT}/system/pacman/hpos-app-hook.hook" /etc/pacman.d/hooks/hpos-app-hook.hook
install -Dm644 "${REPO_ROOT}/desktop/firefox/policies.json" /usr/lib/firefox/distribution/policies.json

# Ensure global Wayland + Intel VA-API (iHD) vars are present in PAM /etc/environment & shell profile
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
set_env_var LIBVA_DRIVER_NAME "iHD"
set_env_var VDPAU_DRIVER "va_gl"
set_env_var MOZ_ENABLE_WAYLAND "1"
set_env_var MOZ_USE_XINPUT2 "1"
set_env_var ELECTRON_OZONE_PLATFORM_HINT "auto"
set_env_var QT_QPA_PLATFORM "wayland;xcb"
set_env_var GDK_BACKEND "wayland,x11,*"
set_env_var GTK_THEME "adw-gtk3-dark"

cat > /etc/profile.d/hpos-env.sh <<'EOF'
export PATH="/usr/local/bin:${PATH}"
export LIBVA_DRIVER_NAME="iHD"
export VDPAU_DRIVER="va_gl"
export MOZ_ENABLE_WAYLAND="1"
export MOZ_USE_XINPUT2="1"
export ELECTRON_OZONE_PLATFORM_HINT="auto"
export QT_QPA_PLATFORM="wayland;xcb"
export GDK_BACKEND="wayland,x11,*"
export GTK_THEME="adw-gtk3-dark"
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
  local preload="${3:-0}"
  if [[ "${preload}" -eq 1 ]]; then
    cat > "/usr/local/bin/${name}" <<EOF
#!/usr/bin/env bash
if [[ -f /usr/lib/libgtk4-layer-shell.so ]]; then
  export LD_PRELOAD="/usr/lib/libgtk4-layer-shell.so\${LD_PRELOAD:+:\$LD_PRELOAD}"
fi
exec python3 "/usr/local/lib/hpos/${target}" "\$@"
EOF
  else
    cat > "/usr/local/bin/${name}" <<EOF
#!/usr/bin/env bash
exec python3 "/usr/local/lib/hpos/${target}" "\$@"
EOF
  fi
  chmod 755 "/usr/local/bin/${name}"
}

write_wrapper hpos-power          daemons/hpos_powerd.py      0
write_wrapper hpos-appnapd        daemons/hpos_appnapd.py     0
write_wrapper hpos-opt            optimizer/hpos_opt.py       0
write_wrapper hpos-doctor         tools/hpos_doctor.py        0
write_wrapper hpos-wallpaper      tools/hpos_wallpaper.py     0
write_wrapper hpos-osd            tools/hpos_osd.py           0
write_wrapper hpos-reload         tools/hpos_reload.py        0
write_wrapper hpos-spotlight      ui/hpos_spotlight.py        1
write_wrapper hpos-control-center ui/hpos_control_center.py   1
write_wrapper hpos-dock           ui/hpos_dock.py             1
write_wrapper hpos-menu           ui/hpos_menu.py             1
write_wrapper hpos-settings       ui/hpos_settings.py         0
write_wrapper hpos-monitor        ui/hpos_monitor.py          0
write_wrapper hpos-launchpad      ui/hpos_launchpad.py        0
write_wrapper hpos-notifications  ui/hpos_notifications.py    1
write_wrapper hpos-quicklook      ui/hpos_quicklook.py        0
write_wrapper hpos-welcome        ui/hpos_welcome.py          0
write_wrapper hpos-installer      ui/hpos_installer.py        0

# Session launcher ensuring PATH, VA-API, and Wayland environment before exec Hyprland
cat > /usr/local/bin/hpos-session <<'EOF'
#!/usr/bin/env bash
if [[ -f /etc/profile.d/hpos-env.sh ]]; then
  # shellcheck disable=SC1091
  source /etc/profile.d/hpos-env.sh
fi
export PATH="/usr/local/bin:/usr/bin:/bin"
export XDG_CURRENT_DESKTOP="Hyprland"
export XDG_SESSION_DESKTOP="Hyprland"
export XDG_SESSION_TYPE="wayland"
export LIBVA_DRIVER_NAME="iHD"
export GTK_THEME="adw-gtk3-dark"
if command -v start-hyprland >/dev/null 2>&1; then
  exec start-hyprland "$@"
fi
exec Hyprland "$@"
EOF
chmod 755 /usr/local/bin/hpos-session

# Install bundled macOS squircle SVG icons
if [[ -d "${REPO_ROOT}/core/ui/icons" ]]; then
  install -Dm644 "${REPO_ROOT}/core/ui/icons/"*.svg -t /usr/share/icons/hicolor/scalable/apps/
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f /usr/share/icons/hicolor 2>/dev/null || true
    gtk-update-icon-cache -f /usr/share/icons/Papirus-Dark 2>/dev/null || true
  fi
fi

# Install hpOS .desktop launchers
if [[ -d "${REPO_ROOT}/desktop/applications" ]]; then
  install -Dm644 "${REPO_ROOT}/desktop/applications/"*.desktop -t /usr/share/applications/
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications 2>/dev/null || true
  fi
fi

# 4. Store default /etc/hpos cmdline reference
mkdir -p /etc/hpos
install -Dm644 "${REPO_ROOT}/system/kernel/cmdline-hp-15-dw1xxx.conf" /etc/hpos/cmdline-hp-15-dw1xxx.conf

# 5. Configure greetd to launch hpos-session seamlessly
echo "[4/7] Configurando greetd (hpos-session)..."
mkdir -p /etc/greetd
cat > /etc/greetd/config.toml <<EOF
[terminal]
vt = 1

[default_session]
command = "tuigreet --time --remember --cmd /usr/local/bin/hpos-session"
user = "greeter"
EOF

# 6. Enable optimized system services
echo "[5/7] Habilitando servicios de sistema..."
systemctl enable NetworkManager bluetooth tlp thermald greetd hpos-boot-tune.service hpos-powerd.service || true
systemctl mask power-profiles-daemon.service systemd-rfkill.service systemd-rfkill.socket 2>/dev/null || true

# 7. Apply user desktop configs & Firefox tuning
echo "[6/7] Desplegando configuración de escritorio (macOS minimalista)..."
if [[ -n "${TARGET_USER}" ]] && id "${TARGET_USER}" >/dev/null 2>&1; then
  su - "${TARGET_USER}" -c "bash '${SCRIPT_DIR}/apply-user-config.sh' '${REPO_ROOT}'"
else
  echo "Aviso: no se especificó --user; ejecuta installer/apply-user-config.sh como tu usuario normal."
fi

echo "[7/7] Ejecutando auditoría inicial..."
/usr/local/bin/hpos-doctor || true
echo ""
echo "✓ hpOS v2.0 instalado correctamente. Recuerda añadir los parámetros de:"
echo "  /etc/hpos/cmdline-hp-15-dw1xxx.conf"
echo "  en tu gestor de arranque UEFI (systemd-boot/GRUB) y reiniciar."
