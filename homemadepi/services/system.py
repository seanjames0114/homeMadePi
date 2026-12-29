"""Health of the machine the dashboard runs on."""
import subprocess

import psutil

THERMAL_FILE = "/sys/class/thermal/thermal_zone0/temp"


def _cpu_temperature() -> float | None:
    try:
        with open(THERMAL_FILE) as f:
            return int(f.read().strip()) / 1000.0
    except OSError:
        pass
    try:
        result = subprocess.run(["vcgencmd", "measure_temp"], capture_output=True, text=True, timeout=2)
        if result.returncode == 0:
            return float(result.stdout.replace("temp=", "").replace("'C\n", ""))
    except Exception:
        pass
    return None


def get_stats() -> dict:
    cpu = psutil.cpu_percent(interval=0.5)
    freq = psutil.cpu_freq()
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    network = psutil.net_io_counters()
    return {
        "cpu": {"percent": cpu, "freq": freq.current if freq else None},
        "memory": {"percent": memory.percent, "used": memory.used, "total": memory.total},
        "disk": {"percent": disk.percent, "used": disk.used, "total": disk.total},
        "temperature": _cpu_temperature(),
        "network": {"bytes_sent": network.bytes_sent, "bytes_recv": network.bytes_recv},
    }
