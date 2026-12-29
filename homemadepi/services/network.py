"""Devices on the local network, and checks that chosen hosts are up."""
import re
import subprocess

from .. import telemetry

_ONLINE_STATES = ("REACHABLE", "DELAY", "PROBE")
_HOST_PATTERN = re.compile(r"[A-Za-z0-9.:\-]+")


def is_valid_host(host: str) -> bool:
    """Only plain addresses and names, because the host is passed to ping."""
    return not host.startswith("-") and bool(_HOST_PATTERN.fullmatch(host))


def _hostname(ip: str) -> str:
    try:
        result = subprocess.run(["getent", "hosts", ip], capture_output=True, text=True, timeout=1)
        columns = result.stdout.split() if result.returncode == 0 else []
        return columns[1] if len(columns) > 1 else ""
    except Exception:
        return ""


def list_devices() -> list[dict]:
    """Devices this machine has recently talked to (its neighbour table)."""
    devices = []
    try:
        result = subprocess.run(["ip", "neigh", "show"], capture_output=True, text=True, timeout=5)
        for line in result.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[3] == "lladdr":
                ip, mac, state = parts[0], parts[4], parts[-1]
                devices.append({"ip": ip, "mac": mac, "hostname": _hostname(ip),
                                "online": state in _ONLINE_STATES, "state": state})
    except Exception as e:
        telemetry.error("Network", f"Could not list network devices: {e}", e)
    try:
        devices.sort(key=lambda device: [int(part) for part in device["ip"].split(".")])
    except ValueError:
        pass  # IPv6 addresses can't be sorted this way
    return devices


def check_host(entry: dict) -> dict:
    """Ping one saved host and report whether it answered, and how fast."""
    host = entry["host"]
    name = entry.get("name", host)
    online, rtt = False, None
    try:
        result = subprocess.run(["ping", "-c", "1", "-W", "1", host], capture_output=True, text=True, timeout=3)
        if result.returncode == 0:
            match = re.search(r"time=([\d.]+)", result.stdout)
            online, rtt = True, float(match.group(1)) if match else None
    except Exception as e:
        telemetry.error("Network", f"Uptime check for {name} failed: {e}", e)
    return {"id": entry.get("id"), "name": name, "host": host, "online": online, "rtt": rtt}
