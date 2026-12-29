"""Whether the dashboard can be reached away from home. deploy/install-remote-access.sh sets it up on the Pi.

It uses Tailscale Funnel: a free https:// address that any phone can open without an app. The connection is
unlocked on this Pi, not on the way. The address is public, so approved_devices.py decides who gets in.
"""
import json
import shutil
import subprocess

from flask import current_app


def _ask(*arguments: str) -> dict:
    result = subprocess.run(["tailscale", *arguments, "--json"], capture_output=True, text=True, timeout=8)
    return json.loads(result.stdout) if result.returncode == 0 and result.stdout.strip() else {}


def status() -> dict:
    """"state" is not_installed, signed_out, not_shared or ready. Ready includes the address."""
    if not shutil.which("tailscale"):
        return {"state": "not_installed"}
    try:
        network, shared = _ask("status"), _ask("serve", "status")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {"state": "signed_out"}
    name = (network.get("Self") or {}).get("DNSName", "").rstrip(".")
    if network.get("BackendState") != "Running" or not name:
        return {"state": "signed_out"}
    site = f"{name}:443"
    target = (((shared.get("Web") or {}).get(site) or {}).get("Handlers") or {}).get("/", {}).get("Proxy", "")
    # It must lead to the outside entrance. Any other port would skip the check for approved devices.
    if not (shared.get("AllowFunnel") or {}).get(site) or not target.endswith(f":{current_app.config['OUTSIDE_PORT']}"):
        return {"state": "not_shared"}
    return {"state": "ready", "url": f"https://{name}"}


def address() -> str | None:
    return status().get("url")
