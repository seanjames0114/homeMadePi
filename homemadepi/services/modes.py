"""Home, Away and Night: one tap sets several devices at once."""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from flask import copy_current_request_context

from ..storage import load_json, save_json
from . import device_control
from .people import current_person

MODES_FILE = "modes"
NAMES = {"home": "Home", "away": "Away", "night": "Night"}
MAX_ACTIONS = 60
_SERVICE = re.compile(r"[a-z_]+\.[a-z0-9_]+")

_lock = threading.Lock()


class ModeError(Exception):
    """The mode can't be saved or used, with a message for the person."""


def _load() -> dict:
    return load_json(MODES_FILE) or {"current": "home", "modes": {}}


def current() -> str:
    return _load()["current"]


def overview() -> dict:
    saved = _load()
    return {"current": saved["current"], "modes": [
        {"id": mode, "name": name, "ready": mode in saved["modes"], "choices": saved["modes"].get(mode, {}).get("choices", [])}
        for mode, name in NAMES.items()]}


def save(mode: str, actions, choices) -> None:
    """`actions` are in Home Assistant's format. `choices` are what the editor needs to show them again."""
    if mode not in NAMES:
        raise ModeError("There is no such mode.")
    if not isinstance(actions, list) or not isinstance(choices, list) or max(len(actions), len(choices)) > MAX_ACTIONS:
        raise ModeError("That is too much for one mode.")
    for action in actions:
        target = action.get("target") if isinstance(action, dict) else None
        if not isinstance(target, dict) or not isinstance(target.get("entity_id"), str) \
                or not _SERVICE.fullmatch(str(action.get("action"))) or not isinstance(action.get("data", {}), dict):
            raise ModeError("One of the choices isn't complete.")
    with _lock:
        saved = _load()
        saved["modes"][mode] = {"actions": actions, "choices": choices}
        save_json(MODES_FILE, saved)


def use(mode: str) -> dict:
    """Switch to a mode. Devices that fail don't stop the others."""
    if mode not in NAMES:
        raise ModeError("There is no such mode.")
    with _lock:
        saved = _load()
        actions = saved["modes"].get(mode, {}).get("actions", [])
        save_json(MODES_FILE, {**saved, "current": mode, "changed": time.time(), "who": current_person()})

    # One device at a time gets its actions in order, but different devices don't wait for each other.
    by_device: dict[str, list] = {}
    for action in actions:
        by_device.setdefault(action["target"]["entity_id"], []).append(action)

    def run(steps: list[dict]) -> str | None:
        try:
            for step in steps:
                domain, service = step["action"].split(".")
                device_control.control(domain, service, {**step.get("data", {}), "entity_id": step["target"]["entity_id"]},
                                       source=f"{NAMES[mode]} mode")
        except Exception as exc:
            return str(exc)
        return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        # Each thread needs its own copy of the request, which says who is doing this.
        results = [pool.submit(copy_current_request_context(run), steps) for steps in by_device.values()]
    failed = [message for message in (result.result() for result in results) if message]
    return {"current": mode, "changed": len(by_device) - len(failed), "failed": failed}
