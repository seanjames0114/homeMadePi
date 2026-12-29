"""Sends alerts to phones and browsers that signed up (Web Push). The text is encrypted for each device.

Browsers only allow this over HTTPS, which deploy/install-remote-access.sh sets up on the Pi.
"""
import base64
import json
import threading
import time
import uuid
from urllib.parse import urlparse

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush

from ..storage import load_json, save_json

DEVICES_FILE, KEY_FILE = "push_devices", "push_key"
MAX_DEVICES = 20
KEEP_SECS = 12 * 3600  # how long to hold a message for a phone that is off
# Push services insist on a contact address. This is a placeholder, so nothing about you is sent.
_CLAIMS = {"sub": "mailto:admin@example.com"}
# The only places a browser can ask for alerts to be sent, so nobody can aim them at something else.
_PUSH_HOSTS = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com")

_lock = threading.Lock()


class PushError(Exception):
    """The device can't be signed up, with a message for the person."""


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _keys() -> dict:
    """This dashboard's own key pair, made the first time it is needed."""
    with _lock:
        keys = load_json(KEY_FILE)
        if not keys:
            private = ec.generate_private_key(ec.SECP256R1())
            public = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            keys = {"private": _encode(private.private_numbers().private_value.to_bytes(32, "big")), "public": _encode(public)}
            save_json(KEY_FILE, keys)
        return keys


def public_key() -> str:
    return _keys()["public"]


# ── Devices ───────────────────────────────────────────────────────────────────
def list_devices() -> list[dict]:
    return [{key: device[key] for key in ("id", "name", "added")} for device in load_json(DEVICES_FILE)]


def add_device(subscription: dict, name: str) -> str:
    endpoint, keys = subscription.get("endpoint"), subscription.get("keys")
    if not isinstance(endpoint, str) or not isinstance(keys, dict) or not all(isinstance(keys.get(k), str) for k in ("p256dh", "auth")):
        raise PushError("This browser didn't send what is needed. Try again.")
    address = urlparse(endpoint)
    host = address.hostname or ""
    if address.scheme != "https" or not any(host == known or host.endswith("." + known) for known in _PUSH_HOSTS):
        raise PushError("This browser's alert service isn't supported.")
    device = {"id": uuid.uuid4().hex[:12], "name": name[:40] or "Unnamed device", "added": time.time(),
              "endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}}
    with _lock:
        others = [saved for saved in load_json(DEVICES_FILE) if saved["endpoint"] != endpoint]
        if len(others) >= MAX_DEVICES:
            raise PushError("Too many devices. Remove one first.")
        save_json(DEVICES_FILE, [*others, device])
    return device["id"]


def remove_device(device_id: str) -> None:
    with _lock:
        save_json(DEVICES_FILE, [saved for saved in load_json(DEVICES_FILE) if saved["id"] != device_id])


# ── Sending ───────────────────────────────────────────────────────────────────
def send(title: str, body: str, tag: str = "", urgent: bool = False, only: str | None = None) -> int:
    """Returns how many devices it was handed over for. Devices that unsubscribed are forgotten."""
    devices = [device for device in load_json(DEVICES_FILE) if only in (None, device["id"])]
    message = json.dumps({"title": title, "body": body, "tag": tag})
    delivered = 0
    for device in devices:
        try:
            webpush({"endpoint": device["endpoint"], "keys": device["keys"]}, message, vapid_private_key=_keys()["private"],
                    vapid_claims=dict(_CLAIMS), ttl=KEEP_SECS, timeout=10, headers={"Urgency": "high" if urgent else "normal"})
            delivered += 1
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):
                remove_device(device["id"])
        except (requests.RequestException, ValueError):
            pass  # already logged to Insights; the next check tries again
    return delivered
