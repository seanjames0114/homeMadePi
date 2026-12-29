#!/usr/bin/env bash
# Gives the dashboard a free https:// address that works anywhere. Phones need no app. Run on the Pi:
#
#   bash deploy/install-remote-access.sh
#
# It uses Tailscale Funnel. No router settings change. The address is public, so the dashboard only lets in
# phones you approve at home, and they still need the password. Safe to run again.
# To undo it: sudo tailscale funnel reset
set -euo pipefail

PORT=5001   # the dashboard's outside entrance. Never use 5000 here: that is the one for your home network.
say()  { printf '\n==> %s\n' "$*"; }
fail() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" != 0 ] || fail "Run this as your normal user, without sudo. It asks for your password when needed."
command -v apt-get > /dev/null || fail "Run this on the Raspberry Pi."

say "Checking the dashboard"
STARTED=
for _ in $(seq 30); do
    STARTED=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/approve" || true)
    [ "$STARTED" != 200 ] || break
    sleep 1
done
[ "$STARTED" = 200 ] || fail "The dashboard isn't running. Start it with: sudo systemctl restart homemadepi"

if ! command -v tailscale > /dev/null; then
    say "Installing Tailscale"
    curl -fsSL https://tailscale.com/install.sh | sudo sh
fi

if ! tailscale status > /dev/null 2>&1; then
    say "Open the link below and sign in, or create a free account"
    sudo tailscale up
fi

say "Creating your address. If a link appears, open it and approve."
sudo tailscale funnel --bg "$PORT" || fail "Not finished. If you just approved a link, run this again: bash deploy/install-remote-access.sh"

NAME=$(tailscale status --json | python3 -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')
cat <<EOF

==> Done. Your address:  https://$NAME

    It can take up to 10 minutes to start working. Like every https:// address, its name is listed
    publicly, but only phones you approve can use it.

    To add a phone, open the dashboard at home, go to Phone & Alerts, and choose "Approve a phone".
EOF
