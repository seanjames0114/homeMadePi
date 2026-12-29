"""Phones and computers allowed to use the dashboard away from home.

The outside address is public, so a password alone isn't enough there. Someone at home makes a short code, and
the phone that enters it (or scans its QR code) gets a long secret cookie. Everyone else is turned away.
"""
import hashlib
import hmac
import secrets
import threading
import time
import uuid

from ..storage import load_json, save_json

DEVICES_FILE = "approved_devices"
COOKIE = "homemadepi_device"
COOKIE_SECS = 400 * 24 * 3600  # the longest browsers allow
CODE_SECS = 600
CODE_USES = 3  # on an iPhone, Safari and the Home Screen app each need approving
MAX_WRONG = 20  # wrong guesses, by anyone, before the code stops working
_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # none that look alike

_lock = threading.Lock()
_code: dict = {}  # the one working code. Kept in memory, so a restart cancels it


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ── Codes ─────────────────────────────────────────────────────────────────────
def new_code() -> str:
    """Replaces any earlier code."""
    code = "".join(secrets.choice(_LETTERS) for _ in range(8))
    with _lock:
        _code.clear()
        _code.update(code=code, expires=time.time() + CODE_SECS, uses=CODE_USES, wrong=0)
    return f"{code[:4]}-{code[4:]}"


def approve(given: str, name: str) -> str | None:
    """The secret for the device's cookie, or None if the code is wrong or has run out."""
    given = "".join(char for char in given.upper() if char in _LETTERS)
    with _lock:
        if not _code or time.time() > _code["expires"]:
            return None
        if not hmac.compare_digest(given, _code["code"]):
            _code["wrong"] += 1
            if _code["wrong"] >= MAX_WRONG:
                _code.clear()
            return None
        _code["uses"] -= 1
        if not _code["uses"]:
            _code.clear()
        token = secrets.token_urlsafe(32)
        save_json(DEVICES_FILE, [*load_json(DEVICES_FILE), {
            "id": uuid.uuid4().hex[:12], "name": name, "added": time.time(), "token_hash": _hash(token)}])
    return token


# ── Devices ───────────────────────────────────────────────────────────────────
def is_approved(token: str | None) -> bool:
    if not token:
        return False
    hashed = _hash(token)
    return any(hmac.compare_digest(device["token_hash"], hashed) for device in load_json(DEVICES_FILE)
               if time.time() - device["added"] < COOKIE_SECS)


def list_devices() -> list[dict]:
    return [{key: device[key] for key in ("id", "name", "added")} for device in load_json(DEVICES_FILE)]


def remove(device_id: str) -> None:
    with _lock:
        save_json(DEVICES_FILE, [device for device in load_json(DEVICES_FILE) if device["id"] != device_id])


def describe(user_agent: str) -> str:
    for sign, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android phone"), ("Windows", "Windows PC"),
                       ("Macintosh", "Mac or iPad"), ("Linux", "Linux computer")):
        if sign in user_agent:
            return name
    return "Unknown device"
