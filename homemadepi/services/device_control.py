"""Changes devices and remembers what they were like before, so a change can be explained and undone."""
import threading
import time
import uuid
from datetime import datetime, timezone

import requests

from .. import telemetry
from ..storage import load_json, save_json
from . import home_assistant
from .people import current_person

HISTORY_FILE = "history"
MAX_ENTRIES = 300
MERGE_SECS = 60   # dragging a slider is one change, not ten
MATCH_SECS = 15   # how far apart our record and Home Assistant's can be for the same change

_lock = threading.Lock()

_ON_OFF = {"switch", "input_boolean", "fan", "humidifier", "light"}
_LOGGED_DOMAINS = _ON_OFF | {"climate", "lock", "cover", "media_player", "vacuum"}
_SETTINGS = (("brightness_pct", "Brightness set to {}%"), ("temperature", "Set to {}°"), ("humidity", "Humidity set to {}%"),
             ("value", "Set to {}"), ("option", "Set to {}"), ("mode", "Mode set to {}"), ("hvac_mode", "Mode set to {}"))
_SERVICE_TEXT = {"turn_on": "Turned on", "turn_off": "Turned off", "toggle": "Switched", "lock": "Locked",
                 "unlock": "Unlocked", "open_cover": "Opened", "close_cover": "Closed", "press": "Pressed"}
_STATE_TEXT = {"on": "Turned on", "off": "Turned off", "locked": "Locked", "unlocked": "Unlocked", "open": "Opened",
               "closed": "Closed", "playing": "Started playing", "paused": "Paused"}


class CannotUndo(Exception):
    """The change can't be undone, with a message for the person."""


# ── Making a change ───────────────────────────────────────────────────────────
def control(domain: str, service: str, data: dict, source: str = "Dashboard", timeout: int = 8) -> None:
    """Run a Home Assistant service and add it to the history. Raises an error if it fails."""
    entity_id = data.get("entity_id")
    before = _read_state(entity_id)
    name = (before or {}).get("attributes", {}).get("friendly_name") or str(entity_id or domain)
    _call(name, before, domain, service, data, timeout=timeout, source=source)
    undo_call = _undo_call(domain, service, before)
    if undo_call == [domain, service, data]:
        undo_call = None  # it was already like that
    _remember({"entity_id": entity_id, "service": f"{domain}.{service}", "name": name, "source": source,
               "text": describe(domain, service, data), "undo": undo_call})


def _call(name: str, before: dict | None, domain: str, service: str, data: dict, source: str, timeout: int = 8) -> None:
    """Call the service. If it fails, the error says why in plain words."""
    if before and before.get("state") == "unavailable":
        # Home Assistant skips these but still answers "OK", which would look like it worked.
        message = f"{name} isn't responding, so nothing was changed. Check that it is plugged in and on Wi-Fi."
        telemetry.record("action", f"{domain}.{service} {before['entity_id']}", service="Home Assistant", ok=0,
                         page=source, message=message)
        raise home_assistant.HomeAssistantError(message)
    try:
        home_assistant.call_service(domain, service, data, timeout=timeout, source=source)
    except requests.ConnectionError as exc:
        raise home_assistant.HomeAssistantError("Home Assistant can't be reached.") from exc
    except requests.Timeout as exc:
        raise home_assistant.HomeAssistantError(f"{name} didn't answer in time. It may be offline.") from exc
    except home_assistant.ServiceFailed as exc:
        raise home_assistant.HomeAssistantError(f"{name} didn't accept that.") from exc


def _read_state(entity_id) -> dict | None:
    if not isinstance(entity_id, str):
        return None
    try:
        state = home_assistant.get_state(entity_id)
    except (home_assistant.HomeAssistantError, requests.RequestException, ValueError):
        return None
    return state if isinstance(state, dict) else None


def describe(domain: str, service: str, data: dict) -> str:
    if domain == "scene":
        return "Activated"
    for key, text in _SETTINGS:
        if data.get(key) is not None:
            return text.format(data[key])
    return _SERVICE_TEXT.get(service, service.replace("_", " ").capitalize())


def _undo_call(domain: str, service: str, before: dict | None) -> list | None:
    """The call that puts the device back, or None if that isn't possible."""
    if not before or before.get("state") in (None, "unknown", "unavailable"):
        return None
    state, attributes, target = before["state"], before.get("attributes", {}), {"entity_id": before["entity_id"]}

    settings = {"set_humidity": ("humidity", attributes.get("humidity")), "set_mode": ("mode", attributes.get("mode")),
                "set_temperature": ("temperature", attributes.get("temperature")), "set_hvac_mode": ("hvac_mode", state),
                "select_option": ("option", state)}
    if service in settings:
        field, value = settings[service]
        return None if value is None else [domain, service, {**target, field: value}]
    if service == "set_value":
        return [domain, service, {**target, "value": float(state)}]
    if domain == "light" and state == "on" and attributes.get("brightness"):
        return [domain, "turn_on", {**target, "brightness_pct": round(attributes["brightness"] / 255 * 100)}]
    if domain in _ON_OFF and state in ("on", "off"):
        return [domain, f"turn_{state}", target]
    if domain == "lock" and state in ("locked", "unlocked"):
        return [domain, "lock" if state == "locked" else "unlock", target]
    if domain == "cover" and state in ("open", "closed"):
        return [domain, "open_cover" if state == "open" else "close_cover", target]
    return None


# ── History ───────────────────────────────────────────────────────────────────
def _remember(entry: dict) -> None:
    entry = {"id": uuid.uuid4().hex[:12], "ts": time.time(), "who": current_person(), "undone": False, **entry}
    with _lock:
        entries = load_json(HISTORY_FILE)
        last = entries[-1] if entries else None
        is_same_change = (last and (".set_" in entry["service"] or entry["text"].startswith("Brightness"))
                          and not last["undone"] and entry["ts"] - last["ts"] < MERGE_SECS
                          and all(last[key] == entry[key] for key in ("entity_id", "service", "who", "source")))
        if is_same_change:
            entry["undo"] = last["undo"]  # back to before the first of them
            entries.pop()
        save_json(HISTORY_FILE, [*entries, entry][-MAX_ENTRIES:])


def undo(entry_id: str) -> str:
    """Put a device back to how it was before the change. Returns what was done."""
    entry = next((e for e in load_json(HISTORY_FILE) if e["id"] == entry_id), None)
    if not entry or not entry["undo"]:
        raise CannotUndo("That change can't be undone.")
    if entry["undone"]:
        raise CannotUndo("That was already undone.")
    domain, service, data = entry["undo"]
    _call(entry["name"], _read_state(entry["entity_id"]), domain, service, data, source="Undo")
    with _lock:
        entries = load_json(HISTORY_FILE)
        for saved in entries:
            if saved["id"] == entry_id:
                saved["undone"] = True
        save_json(HISTORY_FILE, entries)
    text = describe(domain, service, data)
    _remember({"entity_id": entry["entity_id"], "service": "undo", "name": entry["name"], "source": "Undo",
               "text": text, "undo": None})
    return f"{entry['name']}: {text[0].lower()}{text[1:]}"


def recent(hours: int) -> list[dict]:
    """Changes made here and everywhere else, newest first."""
    since = time.time() - hours * 3600
    ours = [entry for entry in load_json(HISTORY_FILE) if entry["ts"] >= since]
    changes = [{"id": e["id"], "ts": e["ts"], "name": e["name"], "text": e["text"], "who": e["who"], "source": e["source"],
                "can_undo": bool(e["undo"]) and not e["undone"], "undone": e["undone"],
                "careful": bool(e["undo"]) and e["undo"][0] in ("lock", "cover")} for e in ours]
    changes += _changes_elsewhere(since, ours)
    return sorted(changes, key=lambda change: change["ts"], reverse=True)


def _changes_elsewhere(since: float, ours: list[dict]) -> list[dict]:
    try:
        rows = home_assistant.get_logbook(datetime.fromtimestamp(since, timezone.utc))
    except (home_assistant.HomeAssistantError, requests.RequestException, ValueError):
        return []  # our own records are still worth showing
    changes, last_state = [], {}
    for row in rows if isinstance(rows, list) else []:
        entity_id, state = row.get("entity_id") or "", row.get("state")
        if home_assistant.domain_of(entity_id) not in _LOGGED_DOMAINS or state in (None, "unknown", "unavailable"):
            continue
        if last_state.get(entity_id) == state:
            continue
        last_state[entity_id] = state
        ts = datetime.fromisoformat(row["when"]).timestamp()
        by_someone = bool(row.get("context_user_id"))
        if by_someone and any(e["entity_id"] == entity_id and abs(e["ts"] - ts) <= MATCH_SECS for e in ours):
            continue  # already in our own records, with a name and an undo
        if row.get("context_domain") == "automation":
            who = f"Routine: {row.get('context_name') or 'unnamed'}"
        else:
            who = "Someone, using Home Assistant" if by_someone else "By itself, or at the device"
        changes.append({"id": None, "ts": ts, "name": row.get("name") or entity_id, "who": who, "source": None,
                        "text": _STATE_TEXT.get(state, f"Changed to {state.replace('_', ' ')}"),
                        "can_undo": False, "undone": False, "careful": False})
    return changes
