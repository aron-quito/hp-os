#!/usr/bin/env bash
set -euo pipefail

# hpOS Live RootFS customization (runs inside archiso chroot)
echo "=== Customizing hpOS live environment ==="

# Create default live user 'hpos' (empty password in live ISO, sudo NOPASSWD)
if ! id hpos >/dev/null 2>&1; then
  useradd -m -G wheel,video,audio,input,network -s /bin/bash hpos
  passwd -d hpos
fi
echo "%wheel ALL=(ALL:ALL) NOPASSWD: ALL" > /etc/sudoers.d/10-hpos-live
chmod 440 /etc/sudoers.d/10-hpos-live

# Apply hpOS installer if staged inside /opt/hpos
if [[ -d /opt/hpos ]]; then
  bash /opt/hpos/installer/install-hpos.sh --user hpos --skip-packages
fi

# Auto-login live session straight into Hyprland on tty1
mkdir -p /etc/greetd
cat > /etc/greetd/config.toml <<EOF
[terminal]
vt = 1

[initial_session]
command = "Hyprland"
user = "hpos"

[default_session]
command = "tuigreet --time --remember --cmd Hyprland"
user = "greeter"
EOF

systemctl enable NetworkManager bluetooth tlp thermald greetd hpos-boot-tune.service hpos-powerd.service || true
