"""Philips Hue lights, controlled directly through the bridge."""
import requests
from flask import current_app


def is_configured() -> bool:
    return bool(current_app.config["HUE_BRIDGE_IP"] and current_app.config["HUE_USERNAME"])


def _lights_url() -> str:
    return f"http://{current_app.config['HUE_BRIDGE_IP']}/api/{current_app.config['HUE_USERNAME']}/lights"


def list_lights() -> dict:
    try:
        response = requests.get(_lights_url(), timeout=3)
        if response.status_code == 200:
            lights = response.json()
            if isinstance(lights, list):  # the bridge reports errors as a list
                return {"available": False, "reason": "auth_error"}
            return {"available": True, "lights": sorted(
                (_describe(light_id, light) for light_id, light in lights.items()),
                key=lambda light: light["name"])}
    except Exception:
        pass  # failed requests are already recorded by telemetry
    return {"available": False, "reason": "unreachable"}


def _describe(light_id: str, light: dict) -> dict:
    state = light["state"]
    return {
        "id": light_id,
        "name": light["name"],
        "on": state["on"],
        "brightness": state.get("bri", 254),
        "reachable": state.get("reachable", True),
        "colormode": state.get("colormode"),
        "type": light.get("type", ""),
    }


def set_light(light_id: str, on=None, brightness=None) -> None:
    state = {}
    if on is not None:
        state["on"] = bool(on)
    if brightness is not None:
        state["bri"] = max(1, min(254, int(brightness)))
    requests.put(f"{_lights_url()}/{light_id}/state", json=state, timeout=3)


def register() -> list:
    """Ask the bridge for a username. Its button must have been pressed just before."""
    return requests.post(f"http://{current_app.config['HUE_BRIDGE_IP']}/api",
                         json={"devicetype": "homemadepi#dashboard"}, timeout=5).json()
