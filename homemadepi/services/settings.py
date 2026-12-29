"""The Settings page: details people paste in the browser. They are checked, saved to .env and used at once,
so nobody has to open that file. Secrets can be replaced or removed, but are never sent back to the browser."""
import re

import requests
from flask import Flask, current_app

from .. import telemetry
from . import pihole, spotify, weather
from .setup import SetupError, save_values

MIN_PASSWORD = 8

# The settings each part of the page saves together
GROUPS = {
    "weather": ("HOME_PLACE", "LATITUDE", "LONGITUDE"),
    "assistant": ("ANTHROPIC_API_KEY",),
    "calendar": ("ICAL_URL",),
    "spotify": ("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET"),
    "pihole": ("PIHOLE_HOST", "PIHOLE_API_TOKEN"),
    "hue": ("HUE_BRIDGE_IP", "HUE_USERNAME"),
    "kasa": ("KASA_USERNAME", "KASA_PASSWORD", "KASA_HOSTS"),
    "guests": ("GUEST_PASSWORD",),
}
_NOT_SECRET = {"HOME_PLACE", "LATITUDE", "LONGITUDE", "PIHOLE_HOST", "HUE_BRIDGE_IP", "KASA_USERNAME", "KASA_HOSTS", "SPOTIFY_CLIENT_ID"}
_IP = re.compile(r"\d{1,3}(\.\d{1,3}){3}")


def overview() -> dict:
    config = current_app.config
    groups = {}
    for group, names in GROUPS.items():
        values = {name: config[name] for name in names}
        ready = bool(values["PIHOLE_API_TOKEN"]) if group == "pihole" else any(values.values()) if group == "kasa" else all(values.values())
        groups[group] = {"ready": ready, "fields": {
            name: {"saved": bool(value), "value": _as_text(value) if name in _NOT_SECRET else ""} for name, value in values.items()}}
    groups["home"] = {"ready": bool(config["HA_TOKEN"]), "fields": {
        "url": {"saved": True, "value": config["HOME_ASSISTANT_URL"]}, "token": {"saved": bool(config["HA_TOKEN"]), "value": ""}}}
    return {"groups": groups, "spotify_redirect": spotify.redirect_uri()}


def _as_text(value) -> str:
    return ", ".join(value) if isinstance(value, list) else value


def save(app: Flask, group: str, given: dict) -> None:
    """A secret left blank keeps its saved value."""
    if group not in GROUPS:
        raise SetupError("There is no such setting.")
    values = {}
    for name in GROUPS[group]:
        text = str(given.get(name) or "").strip()
        values[name] = text if text or name in _NOT_SECRET else _as_text(app.config[name])
    save_values(app, _CHECKS[group](values))
    pihole.sign_out()


def clear(app: Flask, group: str) -> None:
    if group not in GROUPS:
        raise SetupError("There is no such setting.")
    save_values(app, dict.fromkeys(GROUPS[group], ""))
    pihole.sign_out()


# ── Checks. Each returns the values to save, or says what is wrong ────────────
def _fetch(what: str, method: str, url: str, **kwargs) -> requests.Response:
    try:
        return telemetry.untracked_request(method, url, timeout=10, **kwargs)
    except (requests.RequestException, ValueError) as exc:
        raise SetupError(f"{what} could not be reached. Check the address and your internet connection.") from exc


def _check_weather(values: dict) -> dict:
    town, *rest = [part.strip() for part in values["HOME_PLACE"].split(",") if part.strip()] or [""]
    if not town:
        raise SetupError("Type your town or city.")
    reply = _fetch("The weather service", "GET", weather.PLACES_URL, params={"name": town, "count": 20, "language": "en"})
    found = reply.json().get("results") or [] if reply.status_code == 200 else []
    for place in found:
        names = [place["name"], *(place[key] for key in ("admin1", "country") if place.get(key))]
        if all(part.lower() in " ".join(names[1:]).lower() or part.upper() == place.get("country_code") for part in rest):
            return {"HOME_PLACE": ", ".join(names), "LATITUDE": str(place["latitude"]), "LONGITUDE": str(place["longitude"])}
    raise SetupError("That place wasn't found. Try the nearest larger town, with the state or country after a comma.")


def _check_assistant(values: dict) -> dict:
    key = values["ANTHROPIC_API_KEY"]
    if not re.fullmatch(r"sk-ant-[\w\-]{10,300}", key):
        raise SetupError("That doesn't look like an Anthropic key. It starts with sk-ant-.")
    # Listing the models checks the key without using any tokens.
    reply = _fetch("Anthropic", "GET", "https://api.anthropic.com/v1/models?limit=1", headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
    if reply.status_code in (401, 403):
        raise SetupError("Anthropic rejected that key. Copy it again, or create a new one.")
    return values


def _check_calendar(values: dict) -> dict:
    url = re.sub(r"^webcal://", "https://", values["ICAL_URL"], flags=re.I)
    if not re.fullmatch(r"https?://[^\s'\"]+", url):
        raise SetupError("Paste the calendar's whole link. It starts with https:// or webcal://.")
    reply = _fetch("That calendar", "GET", url)
    if reply.status_code != 200 or "BEGIN:VCALENDAR" not in reply.text[:2000]:
        raise SetupError("That link isn't a calendar feed. In Google Calendar, use the secret address in iCal format.")
    return {"ICAL_URL": url}


def _check_spotify(values: dict) -> dict:
    client = (values["SPOTIFY_CLIENT_ID"], values["SPOTIFY_CLIENT_SECRET"])
    if not all(client):
        raise SetupError("Fill in both the Client ID and the Client secret.")
    reply = _fetch("Spotify", "POST", spotify.TOKEN_URL, data={"grant_type": "client_credentials"}, auth=client)
    if reply.status_code != 200:
        raise SetupError("Spotify rejected those details. Copy both again from your Spotify app.")
    return values


def _check_pihole(values: dict) -> dict:
    host = values["PIHOLE_HOST"].rstrip("/").removesuffix("/admin") or "http://pi.hole"
    host = host if "://" in host else f"http://{host}"
    if not re.fullmatch(r"https?://[\w.\-]+(:\d{1,5})?", host):
        raise SetupError("That address doesn't look right. Example: http://pi.hole")
    if not values["PIHOLE_API_TOKEN"]:
        raise SetupError("Paste Pi-hole's app password.")
    return {**values, "PIHOLE_HOST": host}


def _check_hue(values: dict) -> dict:
    if not _IP.fullmatch(values["HUE_BRIDGE_IP"]):
        raise SetupError("That doesn't look like an IP address. Example: 192.168.1.20")
    return values


def _check_kasa(values: dict) -> dict:
    hosts = [host for host in re.split(r"[\s,]+", values["KASA_HOSTS"]) if host]
    if not all(_IP.fullmatch(host) for host in hosts):
        raise SetupError("Plug addresses should look like 192.168.1.30, separated by commas.")
    return {**values, "KASA_HOSTS": ",".join(hosts)}


def _check_guests(values: dict) -> dict:
    check_password(values["GUEST_PASSWORD"])
    if values["GUEST_PASSWORD"] == current_app.config["ADMIN_PASSWORD"]:
        raise SetupError("Choose a different password from your own, or guests would get full control.")
    return values


def check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise SetupError(f"Use at least {MIN_PASSWORD} characters.")


_CHECKS = {"weather": _check_weather, "assistant": _check_assistant, "calendar": _check_calendar, "spotify": _check_spotify, "pihole": _check_pihole,
           "hue": _check_hue, "kasa": _check_kasa, "guests": _check_guests}
