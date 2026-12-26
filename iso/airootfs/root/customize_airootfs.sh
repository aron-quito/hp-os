#!/usr/bin/env bash
set -euo pipefail

# hpOS Live RootFS customization (runs on first boot inside live environment)
echo "=== Customizing hpOS live environment ==="

# Create default live user 'hpos' (passwordless in live ISO, sudo NOPASSWD)
if ! id hpos >/dev/null 2>&1; then
  useradd -m -G wheel,video,audio,input -s /bin/bash hpos
  passwd -d hpos
fi
mkdir -p /etc/sudoers.d
echo "%wheel ALL=(ALL:ALL) NOPASSWD: ALL" > /etc/sudoers.d/10-hpos-live
chmod 440 /etc/sudoers.d/10-hpos-live

# Apply hpOS installer if staged inside /opt/hpos
if [[ -d /opt/hpos ]]; then
  bash /opt/hpos/installer/install-hpos.sh --user hpos --skip-packages
fi

# Auto-login live session straight into hpos-session (Hyprland + env + shell) on tty1
mkdir -p /etc/greetd
cat > /etc/greetd/config.toml <<EOF
[terminal]
vt = 1

[initial_session]
command = "/usr/local/bin/hpos-session"
user = "hpos"

[default_session]
command = "tuigreet --time --remember --cmd /usr/local/bin/hpos-session"
user = "greeter"
EOF

# Start hpOS power daemons if systemd is running
if command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
  systemctl daemon-reload || true
  systemctl start hpos-boot-tune.service hpos-powerd.service || true
fi
