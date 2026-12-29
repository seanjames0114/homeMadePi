"""Small JSON files in the data directory (lists, uptime hosts, the Spotify token)."""
import json
from pathlib import Path

from flask import current_app

from . import telemetry


def _data_dir() -> Path:
    return Path(current_app.config["DATA_DIR"])


def load_json(name: str):
    """Return the saved data, or an empty list if there is none or it can't be read."""
    path = _data_dir() / f"{name}.json"
    try:
        return json.loads(path.read_text()) if path.exists() else []
    except Exception as e:
        telemetry.error("Dashboard", f"Could not read {path.name}: {e}", e)
        return []


def save_json(name: str, data) -> None:
    # Write to a temporary file first, so a crash can't leave a half-written one.
    tmp = _data_dir() / f"{name}.tmp"
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(_data_dir() / f"{name}.json")
