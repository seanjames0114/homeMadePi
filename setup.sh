#!/usr/bin/env bash
# Sets up everything on a Raspberry Pi: Docker, Home Assistant, this dashboard, starting on
# boot, and automatic restarts. Safe to run again; it keeps your settings and devices.
#
#   bash setup.sh
set -euo pipefail

say()  { printf '\n==> %s\n' "$*"; }
fail() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" != 0 ] || fail "Run this as your normal user, without sudo. It asks for your password when needed."
command -v apt-get > /dev/null || fail "This needs Raspberry Pi OS, Debian or Ubuntu."
case "$(dpkg --print-architecture)" in
    arm64|amd64) ;;
    *) fail "Home Assistant needs the 64-bit version of Raspberry Pi OS." ;;
esac
cd "$(dirname "$0")"
APP_DIR=$(pwd)
CONTAINER=homeassistant

say "Installing the basics"
sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv curl

if ! command -v docker > /dev/null; then
    say "Installing Docker"
    curl -fsSL https://get.docker.com | sudo sh
fi

if sudo docker inspect --type container "$CONTAINER" > /dev/null 2>&1; then
    say "Home Assistant is already installed"
else
    say "Installing Home Assistant (a large download, so this can take a while)"
    sudo docker run -d --name "$CONTAINER" --restart=unless-stopped --privileged --network=host \
        -e TZ="$(timedatectl show -p Timezone --value)" \
        -v "$HOME/ha-config:/config" -v /run/dbus:/run/dbus:ro \
        ghcr.io/home-assistant/home-assistant:stable > /dev/null
fi

say "Installing the dashboard"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q -r requirements.txt

if [ ! -f .env ]; then
    say "Choose a password for the dashboard"
    while true; do
        read -rsp "    Password (at least 8 characters): " PASSWORD; echo
        read -rsp "    Type it again: " AGAIN; echo
        [ "$PASSWORD" = "$AGAIN" ] || { echo "    Those didn't match."; continue; }
        [ "${#PASSWORD}" -ge 8 ] || { echo "    That's too short."; continue; }
        case "$PASSWORD" in *\\*|*'${'*) echo "    Please avoid \\ and \${."; continue ;; esac
        break
    done
    # Everything else is set up in the browser, on the Settings page.
    # Python writes the password, so any character in it is saved correctly.
    install -m 600 /dev/null .env
    PASSWORD="$PASSWORD" venv/bin/python - <<'EOF'
import os
from dotenv import set_key
set_key(".env", "ADMIN_PASSWORD", os.environ["PASSWORD"])
set_key(".env", "HOME_ASSISTANT_URL", "http://localhost:8123")
EOF
fi

say "Starting the dashboard, now and on every boot"
sudo tee /etc/systemd/system/homemadepi.service > /dev/null <<EOF
[Unit]
Description=HomeMade Pi Dashboard
After=network-online.target docker.service
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/venv/bin/python app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable -q homemadepi
sudo systemctl restart homemadepi

say "Turning on status checks and automatic restarts"
bash deploy/install-ha-control.sh

REPLY=n
[ ! -t 0 ] || read -rp $'\n==> Get a free, secure address for using it away from home, and for phone alerts?\n    You sign in to Tailscale once, here. Phones need no app. [Y/n] ' REPLY
case "$REPLY" in ""|[Yy]*) bash deploy/install-remote-access.sh || echo "    That didn't finish. Try again later: bash deploy/install-remote-access.sh" ;; esac

IP=$(hostname -I | awk '{print $1}')
cat <<EOF

==> Done. Two steps left, in a browser on the same Wi-Fi:

    1. Home Assistant    http://$IP:8123    Create your account and add your devices.
                         It can take a few minutes to start the first time.
    2. Your dashboard    http://$IP:5000    Sign in and open Settings to connect everything.

    Address for away from home, any time:  bash deploy/install-remote-access.sh
EOF
