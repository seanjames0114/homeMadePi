"""Actions the assistant wants to take that wait for the person to press Confirm.

Pressing the button runs the exact action that was shown. Claude is not asked again, so it
costs nothing and can't turn into something else.
"""
import secrets
import threading
import time
from dataclasses import dataclass, field

from .. import home_assistant

EXPIRE_SECS = 300
_CAREFUL_TOOLS = {"set_climate", "restart_home_assistant"}
_CAREFUL_DOMAINS = {"lock", "cover", "climate", "alarm_control_panel", "valve", "siren"}
_VERBS = {"open_cover": "Open", "close_cover": "Close"}


@dataclass
class Pending:
    name: str
    args: dict
    text: str
    chat_id: str
    created: float = field(default_factory=time.time)


_pending: dict[str, Pending] = {}
_lock = threading.Lock()


def is_needed(name: str, args: dict) -> bool:
    return name in _CAREFUL_TOOLS or home_assistant.domain_of(str(args.get("entity_id", ""))) in _CAREFUL_DOMAINS


def describe(name: str, args: dict) -> str:
    if name == "restart_home_assistant":
        return "Restart Home Assistant (smart home control stops for a minute or two)"
    state = home_assistant.get_state(args["entity_id"])
    if not state:
        raise ValueError(f"Entity not found: {args['entity_id']}")
    device = state.get("attributes", {}).get("friendly_name") or args["entity_id"]
    if name == "set_climate":
        changes = [f"to {args['temperature']}°"] if "temperature" in args else []
        changes += [f"to {args['hvac_mode'].replace('_', ' ')} mode"] if "hvac_mode" in args else []
        return f"Set {device} {' and '.join(changes)}"
    action = args.get("action", "change")
    return f"{_VERBS.get(action) or action.replace('_', ' ').capitalize()} {device}"


def add(name: str, args: dict, chat_id: str) -> dict:
    """Hold an action back. Returns what the browser needs to show the button."""
    action = Pending(name, dict(args), describe(name, args), chat_id)
    key = secrets.token_urlsafe(12)
    with _lock:
        for old in [k for k, pending in _pending.items() if time.time() - pending.created > EXPIRE_SECS]:
            del _pending[old]
        _pending[key] = action
    return {"id": key, "text": action.text}


def take(key: str) -> Pending | None:
    """The action, once only, or None if it expired."""
    with _lock:
        action = _pending.pop(key, None)
    return action if action and time.time() - action.created <= EXPIRE_SECS else None
