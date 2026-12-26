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

echo "=== Instalando hpOS para HP Laptop 15-dw1xxx ==="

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

write_wrapper hpos-power          daemons/hpos_powerd.py
write_wrapper hpos-appnapd        daemons/hpos_appnapd.py
write_wrapper hpos-opt            optimizer/hpos_opt.py
write_wrapper hpos-doctor         tools/hpos_doctor.py
write_wrapper hpos-spotlight      ui/hpos_spotlight.py
write_wrapper hpos-settings       ui/hpos_settings.py
write_wrapper hpos-control-center ui/hpos_control_center.py
write_wrapper hpos-quicklook      ui/hpos_quicklook.py

# 4. Store default /etc/hpos/config.json & kernel cmdline reference
mkdir -p /etc/hpos
install -Dm644 "${REPO_ROOT}/system/kernel/cmdline-hp-15-dw1xxx.conf" /etc/hpos/cmdline-hp-15-dw1xxx.conf

# 5. Configure greetd to launch Hyprland seamlessly
echo "[4/7] Configurando greetd (Hyprland)..."
mkdir -p /etc/greetd
cat > /etc/greetd/config.toml <<EOF
[terminal]
vt = 1

[default_session]
command = "tuigreet --time --remember --cmd Hyprland"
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
echo "✓ hpOS instalado correctamente. Recuerda añadir los parámetros de:"
echo "  /etc/hpos/cmdline-hp-15-dw1xxx.conf"
echo "  en tu gestor de arranque UEFI (systemd-boot/GRUB) y reiniciar."
