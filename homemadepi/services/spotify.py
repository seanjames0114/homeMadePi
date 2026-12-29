"""Spotify sign-in and playback.

Tokens are stored on the Pi (data/spotify_token.json) rather than in each browser's
cookie, so the admin connects the house account once and guests can control it
without logging in to Spotify themselves.
"""
import base64
import secrets
import time
import urllib.parse

import requests
from flask import current_app

from ..storage import load_json, save_json
from . import remote_access

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
PLAYER_URL = "https://api.spotify.com/v1/me/player"
SCOPE = ("user-read-playback-state user-modify-playback-state "
         "user-read-currently-playing playlist-read-private")
REPEAT_MODES = ("off", "track", "context")

_TOKEN_FILE = "spotify_token"
_EXPIRY_MARGIN_SECS = 60
_SIGN_IN_SECS = 600
_waiting: dict[str, tuple[float, str]] = {}  # sign-ins under way: state -> (when it runs out, where to go after)


# ── Sign-in ───────────────────────────────────────────────────────────────────
def redirect_uri() -> str:
    """Where Spotify sends people back to. Spotify wants https, so use the outside address if there is one."""
    configured = current_app.config["SPOTIFY_REDIRECT_URI"]
    if urllib.parse.urlparse(configured).hostname in ("localhost", "127.0.0.1"):
        address = remote_access.address()
        if address:
            return f"{address}/api/spotify/callback"
    return configured


def is_waiting(state: str | None) -> bool:
    return time.time() < _waiting.get(state, (0, ""))[0]


def end_sign_in(state: str | None) -> str | None:
    """The dashboard address the sign-in started from. Each state works once."""
    waiting = is_waiting(state)
    _, home = _waiting.pop(state, (0, ""))
    return home if waiting else None


def start_sign_in(home: str) -> str:
    """The Spotify page to send someone to. They come back to `home` afterwards."""
    for old in [state for state in _waiting if not is_waiting(state)]:
        del _waiting[old]
    state = secrets.token_urlsafe(24)
    _waiting[state] = (time.time() + _SIGN_IN_SECS, home)
    return AUTHORIZE_URL + "?" + urllib.parse.urlencode({
        "client_id": current_app.config["SPOTIFY_CLIENT_ID"],
        "response_type": "code",
        "redirect_uri": redirect_uri(),
        "scope": SCOPE,
        "state": state,
    })


def _request_token(data: dict) -> dict | None:
    config = current_app.config
    credentials = f"{config['SPOTIFY_CLIENT_ID']}:{config['SPOTIFY_CLIENT_SECRET']}"
    response = requests.post(TOKEN_URL, headers={
        "Authorization": f"Basic {base64.b64encode(credentials.encode()).decode()}",
        "Content-Type": "application/x-www-form-urlencoded",
    }, data=data, timeout=10)
    return response.json() if response.status_code == 200 else None


def connect(code: str) -> None:
    """Swap the code from Spotify's sign-in page for tokens, and save them."""
    reply = _request_token({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri(),
    })
    if reply:
        save_json(_TOKEN_FILE, {
            "access_token": reply["access_token"],
            "refresh_token": reply.get("refresh_token"),
            "expires": time.time() + reply["expires_in"],
        })


def access_token() -> str | None:
    """A valid access token, refreshed if needed. None if Spotify isn't connected."""
    saved = load_json(_TOKEN_FILE)
    if not isinstance(saved, dict) or not saved.get("access_token"):
        return None
    if time.time() > saved.get("expires", 0) - _EXPIRY_MARGIN_SECS:
        refresh_token = saved.get("refresh_token")
        if not refresh_token:
            return None
        reply = _request_token({"grant_type": "refresh_token", "refresh_token": refresh_token})
        if not reply:
            return None
        saved["access_token"] = reply["access_token"]
        saved["expires"] = time.time() + reply["expires_in"]
        if reply.get("refresh_token"):
            saved["refresh_token"] = reply["refresh_token"]
        save_json(_TOKEN_FILE, saved)
    return saved["access_token"]


# ── Playback ──────────────────────────────────────────────────────────────────
def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def current_playback(token: str) -> dict:
    response = requests.get(PLAYER_URL, headers=_headers(token), timeout=5)
    if response.status_code == 204:
        return {"playing": False}
    if response.status_code != 200:
        return {"error": True}

    state = response.json()
    item = state.get("item") or {}
    album = item.get("album", {})
    images = album.get("images", [])
    device = state.get("device") or {}
    return {
        "playing": state.get("is_playing", False),
        "track": item.get("name", ""),
        "artist": ", ".join(artist["name"] for artist in item.get("artists", [])),
        "album": album.get("name", ""),
        "album_art": images[0]["url"] if images else "",
        "duration_ms": item.get("duration_ms", 0),
        "progress_ms": state.get("progress_ms", 0),
        "volume": device.get("volume_percent", 50),
        "shuffle": state.get("shuffle_state", False),
        "repeat": state.get("repeat_state", "off"),
        "device": device.get("name", ""),
    }


def control(token: str, action: str, value=None) -> None:
    """Run a playback action. Raises ValueError if the action or its value isn't valid."""
    if action in ("play", "pause"):
        method, path = "PUT", action
    elif action in ("next", "previous"):
        method, path = "POST", action
    elif action == "volume":
        percent = max(0, min(100, int(50 if value is None else value)))
        method, path = "PUT", f"volume?volume_percent={percent}"
    elif action == "shuffle":
        method, path = "PUT", f"shuffle?state={str(bool(value)).lower()}"
    elif action == "repeat":
        mode = "off" if value is None else value
        if mode not in REPEAT_MODES:
            raise ValueError("Invalid state")
        method, path = "PUT", f"repeat?state={mode}"
    else:
        raise ValueError("Unknown action")
    requests.request(method, f"{PLAYER_URL}/{path}", headers=_headers(token), timeout=5)
