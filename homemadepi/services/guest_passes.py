"""Guest passes: a link that lets someone control chosen rooms until a set time, without a password."""
import hashlib
import hmac
import secrets
import socket
import threading
import time
import uuid

from ..storage import load_json, save_json
from . import home_assistant

PASSES_FILE = "guest_passes"
MAX_HOURS = 30 * 24

# A guest may only use these services, with these settings. Anything else, such as aiming
# at a whole area, could reach devices outside their rooms.
_SERVICES = {
    "light": {"turn_on", "turn_off"}, "switch": {"turn_on", "turn_off"}, "fan": {"turn_on", "turn_off"},
    "media_player": {"turn_on", "turn_off"}, "humidifier": {"turn_on", "turn_off", "set_humidity", "set_mode"},
    "climate": {"set_temperature"}, "number": {"set_value"}, "select": {"select_option"},
    "lock": {"lock", "unlock"}, "cover": {"open_cover", "close_cover"},
}
_DATA_KEYS = {"entity_id", "brightness_pct", "humidity", "mode", "temperature", "value", "option"}
_DOOR_DOMAINS = {"lock", "cover"}
_READABLE_DOMAINS = {"sensor", "binary_sensor"}

_lock = threading.Lock()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _active() -> list[dict]:
    return [saved for saved in load_json(PASSES_FILE) if saved["expires"] > time.time()]


def list_passes() -> list[dict]:
    return [{key: value for key, value in saved.items() if key != "token_hash"} for saved in _active()]


def create(name: str, rooms: list[str], hours: float, doors: bool) -> tuple[dict, str]:
    """Returns the pass and its secret token, which is not stored and can't be shown again."""
    token = secrets.token_urlsafe(24)
    created = {"id": uuid.uuid4().hex[:12], "name": name, "rooms": rooms, "doors": doors,
               "expires": time.time() + hours * 3600, "token_hash": _hash(token)}
    with _lock:
        save_json(PASSES_FILE, [*_active(), created])
    return created, token


def revoke(pass_id: str) -> None:
    with _lock:
        save_json(PASSES_FILE, [saved for saved in _active() if saved["id"] != pass_id])


def find_by_token(token: str) -> dict | None:
    hashed = _hash(token)
    return next((saved for saved in _active() if hmac.compare_digest(saved["token_hash"], hashed)), None)


def get(pass_id: str | None) -> dict | None:
    """The pass, or None once it has expired or been revoked."""
    return next((saved for saved in _active() if saved["id"] == pass_id), None)


# ── What a guest may do ───────────────────────────────────────────────────────
def can_see(guest_pass: dict, state: dict) -> bool:
    domain = home_assistant.domain_of(state["entity_id"])
    if domain not in _SERVICES and domain not in _READABLE_DOMAINS:
        return False
    if domain in _DOOR_DOMAINS and not guest_pass["doors"]:
        return False
    return bool(state["device"]) and state["device"]["area"] in guest_pass["rooms"]


def can_control(guest_pass: dict, domain: str, service: str, data: dict) -> bool:
    entity_id = data.get("entity_id")
    if not isinstance(entity_id, str) or home_assistant.domain_of(entity_id) != domain:
        return False
    if service not in _SERVICES.get(domain, ()) or not set(data) <= _DATA_KEYS:
        return False
    return any(state["entity_id"] == entity_id and can_see(guest_pass, state)
               for state in home_assistant.get_visible_states())


def reachable_host(host: str) -> str:
    """The address a phone can use. "localhost" only works on this computer."""
    name, _, port = host.partition(":")
    if name not in ("localhost", "127.0.0.1"):
        return host
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))  # sends nothing; it only picks the network card
            name = probe.getsockname()[0]
        except OSError:
            pass
    return f"{name}:{port}" if port else name
