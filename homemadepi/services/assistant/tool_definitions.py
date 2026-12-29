"""What Claude is told about each tool. The code that runs them is in tools.py."""

TOOL_DEFINITIONS = [
    {
        "name": "get_devices",
        "description": "List all smart home devices and their current states from Home Assistant. Use this to discover what devices are available before controlling them.",
        "input_schema": {
            "type": "object",
            "properties": {
                "domain": {
                    "type": "string",
                    "description": "Optional: filter by domain — light, switch, climate, humidifier, sensor, fan, cover, scene, automation, media_player, lock"
                }
            }
        }
    },
    {
        "name": "control_device",
        "description": "Turn a device on, off, or toggle it. Locks only accept lock and unlock; covers (blinds, garage doors) only accept open_cover and close_cover. Unlock or open something only when the person clearly asks for it.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "description": "HA entity ID, e.g. light.living_room"},
                "action":    {"type": "string", "enum": ["turn_on", "turn_off", "toggle", "lock", "unlock", "open_cover", "close_cover"]}
            },
            "required": ["entity_id", "action"]
        }
    },
    {
        "name": "set_light",
        "description": "Turn a light on and optionally set brightness and/or color temperature.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id":      {"type": "string"},
                "brightness_pct": {"type": "number", "description": "Brightness 0–100"},
                "color_temp_k":   {"type": "number", "description": "Color temperature in Kelvin 2700–6500"},
                "rgb_color":      {"type": "array", "items": {"type": "number"}, "description": "[R,G,B] each 0–255"}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "set_climate",
        "description": "Set a thermostat's temperature target and/or HVAC mode.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id":  {"type": "string"},
                "temperature": {"type": "number", "description": "Target temperature"},
                "hvac_mode":  {"type": "string", "enum": ["heat", "cool", "auto", "heat_cool", "off"]}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "set_humidifier",
        "description": "Control a humidifier — turn it on/off, set target humidity %, or set a mode.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "description": "Humidifier entity ID"},
                "action":    {"type": "string", "enum": ["turn_on", "turn_off"], "description": "Optional: power on or off"},
                "humidity":  {"type": "number", "description": "Target humidity percentage 30–80"},
                "mode":      {"type": "string", "description": "Humidifier mode e.g. auto, sleep, low, medium, high"}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "run_scene",
        "description": "Activate a Home Assistant scene (e.g. movie time, good night, wake up).",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "description": "Scene entity ID, e.g. scene.movie_time"}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "get_sensor",
        "description": "Read the current value of a sensor (temperature, humidity, air quality, etc.).",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "description": "Sensor entity ID"}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "get_weather",
        "description": "Get current outdoor weather conditions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "lat": {"type": "number", "description": "Latitude (optional, defaults to last known)"},
                "lon": {"type": "number", "description": "Longitude (optional)"}
            }
        }
    },
    {
        "name": "restart_home_assistant",
        "description": "Restart the Home Assistant container. All smart home control stops for a minute or two. Use this only when the person explicitly asks for a restart, never on your own to fix a failed action. The person has to confirm it.",
        "input_schema": {"type": "object", "properties": {}}
    }
]
