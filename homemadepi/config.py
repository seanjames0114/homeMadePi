"""Settings, read from environment variables (see .env.example)."""
import os
import secrets
from datetime import timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# It was in .env.example, so everyone knows it. Anyone could use it to fake a sign-in.
EXAMPLE_SECRET_KEY = "change-me-to-a-random-secret"


def _env(name: str, default: str = "") -> str:
    """Read a variable, treating a blank one as not set."""
    return os.environ.get(name) or default


def _secret_key() -> str:
    """Signs the login cookies. Blank if there isn't one in .env, and then the app makes its own."""
    key = _env("SECRET_KEY")
    return "" if key == EXAMPLE_SECRET_KEY else key


def own_secret_key(data_dir: Path, new: bool = False) -> str:
    """The key the app made for itself. A new one signs everyone out."""
    path = Path(data_dir) / "secret_key.json"
    if not new and path.exists():
        return path.read_text().strip()
    key = secrets.token_hex(32)
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:  # only this user may read it
        file.write(key)
    return key


def load_config() -> dict:
    data_dir = PROJECT_ROOT / "data"
    return {
        # Flask
        "SECRET_KEY": _secret_key(),
        "PERMANENT_SESSION_LIFETIME": timedelta(days=30),
        "SESSION_COOKIE_SAMESITE": "Lax",  # other websites can't act as you
        "DATA_DIR": data_dir,
        "ENV_FILE": PROJECT_ROOT / ".env",

        "PORT": 5000,
        "OUTSIDE_PORT": 5001,  # see server.py

        # Sign-in
        "ADMIN_PASSWORD": _env("ADMIN_PASSWORD"),
        "GUEST_PASSWORD": _env("GUEST_PASSWORD"),
        "DASHBOARD_USER": _env("DASHBOARD_USER", "there"),

        # Where home is, for the weather. New York until someone chooses
        "HOME_PLACE": _env("HOME_PLACE"),
        "LATITUDE": _env("LATITUDE", "40.7128"),
        "LONGITUDE": _env("LONGITUDE", "-74.0060"),

        # Home Assistant
        "HOME_ASSISTANT_URL": _env("HOME_ASSISTANT_URL", "http://homeassistant.local:8123"),
        "HA_TOKEN": _env("HA_TOKEN"),

        # AI assistant
        "ANTHROPIC_API_KEY": _env("ANTHROPIC_API_KEY"),

        # Spotify
        "SPOTIFY_CLIENT_ID": _env("SPOTIFY_CLIENT_ID"),
        "SPOTIFY_CLIENT_SECRET": _env("SPOTIFY_CLIENT_SECRET"),
        "SPOTIFY_REDIRECT_URI": _env("SPOTIFY_REDIRECT_URI", "http://localhost:5000/api/spotify/callback"),

        # Pi-hole
        "PIHOLE_HOST": _env("PIHOLE_HOST", "http://pi.hole"),
        "PIHOLE_API_TOKEN": _env("PIHOLE_API_TOKEN"),

        # Philips Hue
        "HUE_BRIDGE_IP": _env("HUE_BRIDGE_IP"),
        "HUE_USERNAME": _env("HUE_USERNAME"),

        # Kasa plugs
        "KASA_HOSTS": [host.strip() for host in _env("KASA_HOSTS").split(",") if host.strip()],
        "KASA_USERNAME": _env("KASA_USERNAME"),
        "KASA_PASSWORD": _env("KASA_PASSWORD"),

        # Calendar
        "ICAL_URL": _env("ICAL_URL"),

        # Insights
        "INSIGHTS_DB": _env("INSIGHTS_DB"),  # blank means DATA_DIR/insights.db
        "INSIGHTS_RETENTION_DAYS": int(_env("INSIGHTS_RETENTION_DAYS", "30")),
    }
