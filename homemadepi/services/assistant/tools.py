"""The code behind each of Claude's tools (see tool_definitions.py for how they are described)."""
from collections.abc import Callable
from functools import partial

from flask import current_app

from ... import telemetry
from .. import device_control, ha_monitor, home_assistant, weather

MAX_DEVICES = 60
_EXTRA_ATTRIBUTES = ("brightness", "color_temp", "temperature", "current_temperature", "humidity",
                     "current_humidity", "unit_of_measurement", "hvac_mode", "mode", "available_modes")

_call_service = partial(device_control.control, source="AI assistant")


def _get_devices(args: dict) -> dict:
    wanted = args.get("domain")
    devices = []
    for state in home_assistant.get_visible_states():
        entity_id = state["entity_id"]
        domain = home_assistant.domain_of(entity_id)
        if wanted and domain != wanted:
            continue
        attributes = state.get("attributes", {})
        devices.append({
            "entity_id": entity_id,
            "name": attributes.get("friendly_name", entity_id),
            "state": state.get("state"),
            "domain": domain,
            "device": (state["device"] or {}).get("name"),
            "room": (state["device"] or {}).get("area"),
            "extra": {key: attributes[key] for key in _EXTRA_ATTRIBUTES if key in attributes},
        })
    return {"devices": devices[:MAX_DEVICES]}


def _control_device(args: dict) -> dict:
    entity_id, action = args["entity_id"], args["action"]
    _call_service(home_assistant.domain_of(entity_id), action, {"entity_id": entity_id})
    return {"success": True, "entity_id": entity_id, "action": action}


def _set_light(args: dict) -> dict:
    data = {"entity_id": args["entity_id"]}
    for arg, field in (("brightness_pct", "brightness_pct"),
                       ("color_temp_k", "color_temp_kelvin"),
                       ("rgb_color", "rgb_color")):
        if arg in args:
            data[field] = args[arg]
    _call_service("light", "turn_on", data)
    return {"success": True, "entity_id": args["entity_id"]}


def _set_climate(args: dict) -> dict:
    entity_id = args["entity_id"]
    if "hvac_mode" in args:
        _call_service("climate", "set_hvac_mode",
                      {"entity_id": entity_id, "hvac_mode": args["hvac_mode"]})
    if "temperature" in args:
        _call_service("climate", "set_temperature",
                      {"entity_id": entity_id, "temperature": args["temperature"]})
    return {"success": True, "entity_id": entity_id}


def _set_humidifier(args: dict) -> dict:
    entity_id = args["entity_id"]
    if "action" in args:
        _call_service("humidifier", args["action"], {"entity_id": entity_id})
    if "humidity" in args:
        _call_service("humidifier", "set_humidity",
                      {"entity_id": entity_id, "humidity": args["humidity"]})
    if "mode" in args:
        _call_service("humidifier", "set_mode", {"entity_id": entity_id, "mode": args["mode"]})
    return {"success": True, "entity_id": entity_id}


def _run_scene(args: dict) -> dict:
    _call_service("scene", "turn_on", {"entity_id": args["entity_id"]})
    return {"success": True, "entity_id": args["entity_id"]}


def _get_sensor(args: dict) -> dict:
    entity_id = args["entity_id"]
    state = home_assistant.get_state(entity_id)
    if state is None:
        return {"error": f"Entity not found: {entity_id}"}
    attributes = state.get("attributes", {})
    return {
        "entity_id": entity_id,
        "name": attributes.get("friendly_name", entity_id),
        "state": state.get("state"),
        "unit": attributes.get("unit_of_measurement", ""),
    }


def _get_weather(args: dict) -> dict:
    forecast = weather.fetch_forecast(args.get("lat", current_app.config["LATITUDE"]),
                                      args.get("lon", current_app.config["LONGITUDE"]), days=1)
    if forecast is None:
        return {"error": "Could not fetch weather"}
    current = forecast.get("current", {})
    return {
        "temperature_f": current.get("temperature_2m"),
        "feels_like_f": current.get("apparent_temperature"),
        "humidity_pct": current.get("relative_humidity_2m"),
        "wind_speed_mph": current.get("wind_speed_10m"),
        "weather_code": current.get("weather_code"),
    }


def _restart_home_assistant(args: dict) -> dict:
    result = ha_monitor.restart("AI assistant")
    return result if result["started"] else {"error": result["message"]}


Tool = Callable[[dict], dict]

_HOME_ASSISTANT_TOOLS: dict[str, Tool] = {
    "get_devices": _get_devices,
    "control_device": _control_device,
    "set_light": _set_light,
    "set_climate": _set_climate,
    "set_humidifier": _set_humidifier,
    "run_scene": _run_scene,
    "get_sensor": _get_sensor,
}
_OTHER_TOOLS: dict[str, Tool] = {"get_weather": _get_weather, "restart_home_assistant": _restart_home_assistant}


def run_tool(name: str, args: dict) -> dict:
    """Run one tool. Problems come back as {"error": ...} so Claude can explain them."""
    try:
        if name in _HOME_ASSISTANT_TOOLS:
            if not home_assistant.is_configured():
                return {"error": "Home Assistant not configured — connect it on the Settings page"}
            return _HOME_ASSISTANT_TOOLS[name](args)
        if name in _OTHER_TOOLS:
            return _OTHER_TOOLS[name](args)
        return {"error": f"Unknown tool: {name}"}
    except home_assistant.HomeAssistantError as e:
        return {"error": str(e)}  # the failed call is already in the error log
    except Exception as e:
        telemetry.error("AI tools", f"{name} failed: {e}", e)
        return {"error": str(e)}
