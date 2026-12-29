"""Connecting Home Assistant from the browser, so nobody has to edit .env by hand."""
import os
import re
from pathlib import Path

import requests
from dotenv import set_key
from flask import Flask

from .. import telemetry
from ..config import load_config

SUGGESTED_URLS = ("http://localhost:8123", "http://homeassistant.local:8123")
_URL = re.compile(r"https?://[\w.\-]+(:\d{1,5})?")
_TOKEN = re.compile(r"[\w.\-]{20,1000}")
_PLAIN = re.compile(r"[A-Za-z0-9_.:/\-]*")  # needs no quotes in .env


class SetupError(Exception):
    """What went wrong, in words for the person setting it up."""


def save_values(app: Flask, values: dict[str, str]) -> None:
    """Write settings to .env and start using them, without a restart."""
    for value in values.values():
        # The .env format can't hold these safely.
        if not value.isprintable() or "\\" in value or "${" in value:
            raise SetupError("That has a character that can't be saved. Avoid \\ and ${.")
    path = Path(app.config["ENV_FILE"])
    if not path.exists():
        path.touch(mode=0o600)  # it holds passwords
    for name, value in values.items():
        set_key(path, name, value, quote_mode="never" if _PLAIN.fullmatch(value) else "always")
        os.environ[name] = value
    fresh = load_config()  # fills in defaults for the blank ones
    for name in values:
        app.config[name] = fresh[name]
    telemetry.settings_changed(app.config)


def find_home_assistant() -> str | None:
    """The first usual address where Home Assistant answers."""
    for url in SUGGESTED_URLS:
        try:
            if telemetry.untracked_request("GET", f"{url}/manifest.json", timeout=2).status_code == 200:
                return url
        except requests.RequestException:
            continue
    return None


def connect(app: Flask, url: str, token: str) -> None:
    """Check the details, then save them. A blank token keeps the saved one."""
    url, token = url.strip().rstrip("/"), token.strip() or app.config["HA_TOKEN"]
    if not _URL.fullmatch(url):
        raise SetupError("That address doesn't look right. Example: http://localhost:8123")
    if not _TOKEN.fullmatch(token):
        raise SetupError("That token doesn't look right. Copy the whole thing from Home Assistant.")
    try:
        response = telemetry.untracked_request("GET", f"{url}/api/", timeout=6,
                                               headers={"Authorization": f"Bearer {token}"})
    except requests.RequestException as exc:
        raise SetupError(f"Nothing answered at {url}. Is Home Assistant running?") from exc
    if response.status_code == 401:
        raise SetupError("Home Assistant is there, but it rejected the token. Create a new one and try again.")
    if response.status_code != 200:
        raise SetupError(f"Home Assistant answered with error {response.status_code}.")
    save_values(app, {"HOME_ASSISTANT_URL": url, "HA_TOKEN": token})
