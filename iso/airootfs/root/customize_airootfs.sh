#!/usr/bin/env bash
set -euo pipefail

# hpOS v3.0 Live RootFS customization (runs on first boot before GDM)
echo "=== Customizing hpOS v3.0 live environment ==="

# Ensure Spanish UTF-8 locale is generated so Nautilus & apps launch in Spanish
if [[ -f /etc/locale.gen ]]; then
  sed -i 's/^#es_ES.UTF-8 UTF-8/es_ES.UTF-8 UTF-8/' /etc/locale.gen
  sed -i 's/^#en_US.UTF-8 UTF-8/en_US.UTF-8 UTF-8/' /etc/locale.gen
  locale-gen || true
fi
echo "LANG=es_ES.UTF-8" > /etc/locale.conf

# Create default live user 'hpos' (passwordless in live ISO, sudo NOPASSWD)
if ! id hpos >/dev/null 2>&1; then
  useradd -m -G wheel,video,audio,input,network -s /bin/bash hpos
  passwd -d hpos
fi
mkdir -p /etc/sudoers.d
echo "%wheel ALL=(ALL:ALL) NOPASSWD: ALL" > /etc/sudoers.d/10-hpos-live
chmod 440 /etc/sudoers.d/10-hpos-live

# Apply hpOS installer if staged inside /opt/hpos
if [[ -d /opt/hpos ]]; then
  bash /opt/hpos/installer/install-hpos.sh --user hpos --skip-packages
  install -Dm644 /opt/hpos/desktop/gnome/gdm-custom-live.conf /etc/gdm/custom.conf
fi

# Configure GDM AccountsService to launch GNOME Wayland session cleanly
mkdir -p /var/lib/AccountsService/users
cat > /var/lib/AccountsService/users/hpos <<EOF
[User]
Session=gnome
XSession=gnome
SystemAccount=false
EOF

# Start hpOS power daemons if systemd is running
if command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
  systemctl daemon-reload || true
  systemctl start hpos-boot-tune.service hpos-powerd.service || true
fi
