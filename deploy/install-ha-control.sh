#!/usr/bin/env bash
# Lets the dashboard show and restart the Home Assistant container, and restarts it
# automatically if it freezes. Run on the Pi, as the user the dashboard runs as:
#
#   bash deploy/install-ha-control.sh
set -euo pipefail

if [ "$(id -u)" = 0 ]; then
    echo "Run this as your normal user, without sudo. It asks for your password when needed." >&2
    exit 1
fi
cd "$(dirname "$0")"
HELPER=/usr/local/sbin/homemadepi-ha
SUDOERS=/etc/sudoers.d/homemadepi-ha

sudo install -o root -g root -m 755 homemadepi-ha "$HELPER"

# The dashboard's user may run these two exact commands as root, and nothing else.
RULE=$(mktemp)
trap 'rm -f "$RULE"' EXIT
echo "$USER ALL=(root) NOPASSWD: $HELPER status, $HELPER restart" > "$RULE"
sudo visudo -cf "$RULE" > /dev/null
sudo install -o root -g root -m 440 "$RULE" "$SUDOERS"

sudo tee /etc/systemd/system/homemadepi-ha-watch.service > /dev/null <<EOF
[Unit]
Description=Restart Home Assistant if it has frozen
After=docker.service

[Service]
Type=oneshot
ExecStart=$HELPER watch
EOF

sudo tee /etc/systemd/system/homemadepi-ha-watch.timer > /dev/null <<EOF
[Unit]
Description=Check Home Assistant every minute

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now homemadepi-ha-watch.timer

echo "==> Installed. Home Assistant container right now:"
sudo -n "$HELPER" status || echo "    Not found. Start it with the docker command in the README."
echo "==> Watchdog log: journalctl -u homemadepi-ha-watch"
