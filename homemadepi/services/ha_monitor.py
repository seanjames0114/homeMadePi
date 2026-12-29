"""Watches Home Assistant and its Docker container, and restarts the container on request.

On the Pi, Docker is reached through a small root-owned script that can only report on and
restart this one container (see deploy/install-ha-control.sh). On a PC, where that script
isn't installed, the docker command is used directly.

Restarting a frozen Home Assistant automatically is not done here: a systemd timer does it,
so it still works when the dashboard is down.
"""
import json
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests
from flask import Flask, current_app

from .. import telemetry
from . import home_assistant

CONTAINER = "homeassistant"
HELPER = Path("/usr/local/sbin/homemadepi-ha")
SERVICE = "Home Assistant"
AUTO_RESTART_EVENT = "Restarted automatically"

CHECK_SECS = 60
STOP_SECS = 120  # time Home Assistant gets to save its data before Docker kills it
_INSPECT_FORMAT = '{"state":"{{.State.Status}}","started_at":"{{.State.StartedAt}}"}'

_restart_lock = threading.Lock()  # held while a restart is running


# ── Status ────────────────────────────────────────────────────────────────────
def check_health() -> dict:
    """Ask Home Assistant whether it is up and accepts the token."""
    if not home_assistant.is_configured():
        return {"state": "not_configured", "message": "Connect Home Assistant on the Settings page."}
    start = time.perf_counter()
    try:
        # Not tracked: a check every minute would bury the real calls in Insights.
        response = home_assistant.ping(timeout=5)
    except requests.RequestException as exc:
        reason = "did not answer in time" if isinstance(exc, requests.Timeout) else "could not be reached"
        return {"state": "down", "message": f"Home Assistant {reason}."}
    if response.status_code == 401:
        return {"state": "token_rejected",
                "message": "Home Assistant is running but rejected the token. Paste a new one on the Settings page; restarting won't help."}
    if response.status_code != 200:
        return {"state": "down", "message": f"Home Assistant answered with error {response.status_code}."}
    return {"state": "up", "message": "Answering and accepting the token.",
            "ms": round((time.perf_counter() - start) * 1000)}


def container_status() -> dict:
    """The container's state: running, exited, missing... or "unavailable" if Docker can't be asked."""
    command = _control_command("status")
    if command is None:
        return {"state": "unavailable", "can_restart": False,
                "message": "Docker control is not set up on this device."}
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10)
        status = json.loads(result.stdout) if result.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {"state": "unavailable", "can_restart": False, "message": f"Could not ask Docker: {exc}"}
    if not status:
        missing = "no such" in result.stderr.lower()
        return {"state": "missing" if missing else "unavailable", "can_restart": False,
                "message": f'There is no container named "{CONTAINER}".' if missing
                else "Docker is not running, or this user may not use it."}
    return {**status, "can_restart": True}


def full_status() -> dict:
    return {"health": check_health(), "container": container_status(), "restarting": _restart_lock.locked()}


def _control_command(action: str) -> list[str] | None:
    if HELPER.exists():
        return ["sudo", "-n", str(HELPER), action]
    # Without the script, only touch Docker if Home Assistant is meant to be on this machine.
    host = urlparse(current_app.config["HOME_ASSISTANT_URL"]).hostname
    docker = shutil.which("docker")
    if not docker or host not in ("localhost", "127.0.0.1"):
        return None
    if action == "restart":
        return [docker, "restart", "-t", str(STOP_SECS), CONTAINER]
    return [docker, "inspect", "--type", "container", "--format", _INSPECT_FORMAT, CONTAINER]


# ── Restart ───────────────────────────────────────────────────────────────────
def restart(source: str) -> dict:
    """Start restarting the container and return at once, because it can take a few minutes."""
    status = container_status()
    if not status["can_restart"]:
        return {"started": False, "message": status["message"]}
    if not _restart_lock.acquire(blocking=False):
        return {"started": False, "message": "Home Assistant is already restarting."}
    try:
        telemetry.record("status", "Restart requested", service=SERVICE, page=source)
        threading.Thread(target=_run_restart, args=(_control_command("restart"), source), daemon=True).start()
    except Exception:
        _restart_lock.release()
        raise
    return {"started": True, "message": "Restarting Home Assistant. It usually takes a minute or two."}


def _run_restart(command: list[str], source: str) -> None:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=STOP_SECS + 60)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"exit code {result.returncode}")
        telemetry.record("status", "Container restarted", service=SERVICE, page=source)
    except Exception as exc:
        telemetry.record("status", "Restart failed", service=SERVICE, ok=0, page=source, message=str(exc))
        telemetry.error(SERVICE, f"Restart failed: {exc}", exc, name="Restart container")
    finally:
        _restart_lock.release()


# ── Background checks ─────────────────────────────────────────────────────────
class Monitor:
    """Logs changes only, so an outage is two lines in Insights instead of hundreds."""

    def __init__(self) -> None:
        self._last: dict[str, str] = {}

    def check(self) -> None:
        health, container = check_health(), container_status()
        if health["state"] != "not_configured":
            self._log_change("health", health["state"], health["message"], {
                "up": "Connected", "down": "Not responding", "token_rejected": "Token rejected"}[health["state"]],
                ok=health["state"] == "up")
        if container["state"] != "unavailable":
            self._log_change("container", container["state"], container.get("message"),
                             f"Container {container['state']}", ok=container["state"] == "running")
        self._log_auto_restart(container.get("last_auto_restart"))

    def _log_change(self, what: str, state: str, message: str | None, name: str, ok: bool) -> None:
        if self._last.get(what) == state:
            return
        self._last[what] = state
        telemetry.record("status", name, service=SERVICE, ok=int(ok), page="Monitor", message=message)
        if not ok:
            telemetry.error(SERVICE, message or name, name="Status check")

    @staticmethod
    def _log_auto_restart(ts: float | None) -> None:
        """The systemd timer can't write to Insights itself, so copy its latest restart over."""
        if ts and ts > telemetry.last_event_time(SERVICE, AUTO_RESTART_EVENT):
            telemetry.record("status", AUTO_RESTART_EVENT, service=SERVICE, page="Watchdog", ts=ts,
                             message=f"It had stopped answering at {datetime.fromtimestamp(ts):%H:%M}.")


def start(app: Flask) -> None:
    """Check in the background for as long as the dashboard runs."""
    monitor = Monitor()

    def loop() -> None:
        while True:
            try:
                with app.app_context():
                    monitor.check()
            except Exception as exc:
                telemetry.error("Dashboard", f"Status check crashed: {exc}", exc)
            time.sleep(CHECK_SECS)

    threading.Thread(target=loop, name="ha-monitor", daemon=True).start()
