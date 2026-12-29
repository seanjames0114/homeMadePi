"""Spots things people do at the same time most days, and offers to make them a routine. Uses no AI."""
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import requests

from ..storage import load_json, save_json
from . import home_assistant

DISMISSED_FILE = "suggestions_dismissed"
DAYS_BACK = 10  # Home Assistant keeps this much by default
MIN_DAYS = 4
MIN_SHARE = 0.6  # of the days there is history for
WINDOW_MINS = 45  # how close together the times have to be
MAX_PER_DAY = 3  # a device that switches more often is running itself
MAX_SHOWN = 3
DISMISS_SECS = 60 * 24 * 3600
CACHE_SECS = 6 * 3600  # reading ten days of history is slow on a Pi

_DOMAINS = {"light", "switch", "fan", "humidifier", "input_boolean", "media_player", "lock"}
_SERVICES = {"on": "turn_on", "off": "turn_off", "locked": "lock"}  # never offers to unlock on its own
_DAY_IDS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY_MINS = 24 * 60

_cache: dict = {}


def suggestions() -> list[dict]:
    if time.time() - _cache.get("ts", 0) > CACHE_SECS:
        since = datetime.now(timezone.utc) - timedelta(days=DAYS_BACK)
        try:
            rows = home_assistant.get_logbook(since, until=datetime.now(timezone.utc), timeout=30)
        except (home_assistant.HomeAssistantError, requests.RequestException, ValueError):
            return []
        _cache.update(ts=time.time(), found=find_habits(rows))
    hidden = _dismissed()
    return [habit for habit in _cache["found"] if habit["key"] not in hidden][:MAX_SHOWN]


def _dismissed() -> dict:
    return {key: ts for key, ts in (load_json(DISMISSED_FILE) or {}).items() if time.time() - ts < DISMISS_SECS}


def dismiss(key: str) -> None:
    save_json(DISMISSED_FILE, {**_dismissed(), key[:200]: time.time()})


def clear_cache() -> None:
    _cache.clear()


def find_habits(rows: list[dict]) -> list[dict]:
    events, last, names, days_seen = defaultdict(list), {}, {}, set()
    for row in rows:
        entity_id, state = row.get("entity_id") or "", row.get("state")
        if home_assistant.domain_of(entity_id) not in _DOMAINS or not state:
            continue
        previous, last[entity_id] = last.get(entity_id), state
        when = datetime.fromisoformat(row["when"]).astimezone()
        days_seen.add(when.date())
        came_back = previous in ("unavailable", "unknown")
        if state == previous or came_back or state not in _SERVICES or row.get("context_domain") in ("automation", "script"):
            continue
        names[entity_id] = row.get("name") or entity_id
        events[entity_id, state].append(when)
    habits = [_habit(entity_id, state, times, len(days_seen), names[entity_id]) for (entity_id, state), times in events.items()]
    return sorted(filter(None, habits), key=lambda habit: -habit["days_done"])


def _habit(entity_id: str, state: str, times: list[datetime], total_days: int, name: str) -> dict | None:
    if len(times) > MAX_PER_DAY * total_days:
        return None
    minutes = [(when.hour * 60 + when.minute, when) for when in times]
    # Try a window starting at each time, going past midnight if needed, and keep the busiest.
    best = max(([((minute - start) % _DAY_MINS, when) for minute, when in minutes if (minute - start) % _DAY_MINS <= WINDOW_MINS]
                for start, _ in minutes), key=lambda found: len({when.date() for _, when in found}))
    dates = {when.date() for _, when in best}
    if len(dates) < MIN_DAYS or len(dates) < MIN_SHARE * total_days:
        return None
    offsets = sorted(best, key=lambda item: item[0])
    middle = offsets[len(offsets) // 2][1]
    at = round((middle.hour * 60 + middle.minute) / 15) * 15 % _DAY_MINS
    weekdays_only = all(date.weekday() < 5 for date in dates) and total_days >= 7
    return {"key": f"{entity_id}>{state}", "entity_id": entity_id, "name": name, "state": state,
            "service": f"{home_assistant.domain_of(entity_id)}.{_SERVICES[state]}", "at": f"{at // 60:02}:{at % 60:02}",
            "days": list(_DAY_IDS[:5] if weekdays_only else _DAY_IDS), "days_done": len(dates), "days_total": total_days}
