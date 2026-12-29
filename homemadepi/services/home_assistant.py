"""Client for the Home Assistant REST API."""
from datetime import datetime

import requests
from flask import current_app

from .. import telemetry

# Only needed for things that don't belong to a physical device, such as helpers, scenes and
# Home Assistant's own parts. Everything a physical device reports is always shown.
READING_DOMAINS = {"sensor", "binary_sensor"}
SHOWN_DOMAINS = {"light", "switch", "climate", "sensor", "binary_sensor", "fan", "cover", "scene",
                 "automation", "input_boolean", "media_player", "lock", "humidifier", "number", "select"}


_DEVICES_TEMPLATE = """
{%- set ns = namespace(found={}) -%}
{%- for state in states -%}
  {%- set id = device_id(state.entity_id) -%}
  {%- if id -%}
    {%- set ns.found = dict(ns.found, **{state.entity_id: {
      "id": id,
      "name": device_attr(id, "name_by_user") or device_attr(id, "name") or state.name,
      "area": area_name(state.entity_id),
      "service": device_attr(id, "entry_type") is not none}}) -%}
  {%- endif -%}
{%- endfor -%}
{{ ns.found | to_json }}"""


class HomeAssistantError(Exception):
    """Home Assistant answered, but refused or failed to do what was asked."""


class ServiceFailed(HomeAssistantError):
    """Home Assistant tried, but the device refused or failed."""


def is_configured() -> bool:
    return bool(current_app.config["HA_TOKEN"])


def _request(method: str, path: str, timeout: int = 8, send=requests.request, **kwargs) -> requests.Response:
    config = current_app.config
    return send(method, f"{config['HOME_ASSISTANT_URL']}/api/{path}", headers={
        "Authorization": f"Bearer {config['HA_TOKEN']}",
        "Content-Type": "application/json",
    }, timeout=timeout, **kwargs)


def _checked(response: requests.Response) -> requests.Response:
    if response.status_code == 401:
        raise HomeAssistantError("Home Assistant rejected the token. Paste a new one on the Settings page.")
    if not response.ok:
        raise HomeAssistantError(f"Home Assistant returned an error ({response.status_code})")
    return response


def ping(timeout: int) -> requests.Response:
    """The API's own "am I running" address. Left out of Insights."""
    return _request("GET", "", timeout=timeout, send=telemetry.untracked_request)


# ── Devices ───────────────────────────────────────────────────────────────────
def domain_of(entity_id: str) -> str:
    return entity_id.split(".")[0]


def _get_devices(timeout: int, send) -> dict[str, dict]:
    """The device behind each entity. Empty if Home Assistant won't say, so the page still works."""
    try:
        devices = _checked(_request("POST", "template", json={"template": _DEVICES_TEMPLATE}, timeout=timeout, send=send)).json()
    except (HomeAssistantError, requests.RequestException, ValueError):
        return {}
    return devices if isinstance(devices, dict) else {}


def _is_visible(entity_id: str, device: dict | None) -> bool:
    if device and not device["service"]:
        return True
    domain = domain_of(entity_id)
    # "Service" devices are software, such as Sun and Backup. Their readings are clutter, but
    # their controls can be real: Hue room lights work this way.
    return domain in SHOWN_DOMAINS and not (device and domain in READING_DOMAINS)


def get_visible_states(timeout: int = 8, tracked: bool = True) -> list[dict]:
    """Everything worth showing, each with its "device" (or None). Background checks aren't tracked in Insights."""
    send = requests.request if tracked else telemetry.untracked_request
    states = _checked(_request("GET", "states", timeout=timeout, send=send)).json()
    devices = _get_devices(timeout, send)
    return [{**state, "device": devices.get(state["entity_id"])} for state in states
            if _is_visible(state["entity_id"], devices.get(state["entity_id"]))]


def get_state(entity_id: str) -> dict | None:
    response = _request("GET", f"states/{entity_id}")
    return None if response.status_code == 404 else _checked(response).json()


def call_service(domain: str, service: str, data: dict, timeout: int = 8,
                 source: str = "Dashboard") -> requests.Response:
    """Control a device. Raises an error unless Home Assistant confirms it, and logs it either way."""
    name = f"{domain}.{service} {data.get('entity_id', '')}".strip()
    try:
        response = _request("POST", f"services/{domain}/{service}", json=data, timeout=timeout)
        if response.status_code == 500:
            raise ServiceFailed("Home Assistant returned an error (500)")
        _checked(response)
    except Exception as exc:
        telemetry.record("action", name, service="Home Assistant", ok=0, page=source, message=str(exc))
        raise
    telemetry.record("action", name, service="Home Assistant", page=source)
    return response


def get_logbook(since: datetime, until: datetime | None = None, timeout: int = 8) -> list[dict]:
    """Home Assistant's own record of what changed. Without `until`, it covers a day after `since`."""
    params = {"end_time": f"{until:%Y-%m-%dT%H:%M:%S}Z"} if until else None
    return _checked(_request("GET", f"logbook/{since:%Y-%m-%dT%H:%M:%S}Z", params=params, timeout=timeout)).json()


# ── Automations ───────────────────────────────────────────────────────────────
def list_automations() -> list[dict] | None:
    """All automations, or None if Home Assistant answered with an error."""
    response = _request("GET", "states")
    if not response.ok:
        return None
    return [{
        "id": state["attributes"].get("id"),  # needed to delete it. Missing for ones written by hand in YAML
        "entity_id": state["entity_id"],
        "name": state["attributes"].get("friendly_name", state["entity_id"]),
        "state": state["state"],
        "last_triggered": state["attributes"].get("last_triggered"),
    } for state in response.json() if domain_of(state["entity_id"]) == "automation"]


def toggle_automation(entity_id: str) -> None:
    call_service("automation", "toggle", {"entity_id": entity_id})


def save_automation(automation_id: str, automation: dict) -> None:
    """Raises an error with Home Assistant's own reason if it won't take the automation."""
    response = _request("POST", f"config/automation/config/{automation_id}", json=automation)
    if response.status_code == 400:
        try:
            reason = response.json().get("message")
        except (ValueError, AttributeError):
            reason = None
        raise HomeAssistantError(f"Home Assistant said: {reason or 'the routine is not valid'}")
    _checked(response)


def get_automation(automation_id: str) -> dict:
    return _checked(_request("GET", f"config/automation/config/{automation_id}")).json()


def delete_automation(automation_id: str) -> None:
    _checked(_request("DELETE", f"config/automation/config/{automation_id}"))
