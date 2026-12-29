"""Watches the home and sends an alert when something needs attention. Uses no AI.

It checks once a minute, only while a phone is signed up, and writes to disk only when something
changes, to go easy on a Raspberry Pi and its SD card.
"""
import threading
import time
from datetime import datetime

import requests
from flask import Flask

from .. import telemetry
from ..storage import load_json, save_json
from . import home_assistant, modes, push

SETTINGS_FILE, SENT_FILE = "alerts", "alerts_sent"
CHECK_SECS = 60
FORGET_SECS = 600  # how long a problem must be gone before it can alert again
LOW_BATTERY = 15
MAX_SEPARATE = 2  # more new problems than this become one alert

# How long each kind must last first, so a blip or someone carrying in groceries stays quiet.
KINDS = {"danger": 0, "care": 60, "offline": 600, "door": 900, "hub": 300}
DEFAULTS = {"kinds": {kind: True for kind in KINDS}, "quiet": True, "quiet_from": 22, "quiet_to": 7}

_DANGER = {"smoke": "Smoke detected", "gas": "Gas detected", "carbon_monoxide": "Carbon monoxide detected",
           "moisture": "Water leak", "safety": "Safety alarm"}
_CARE = {"problem", "battery", "tamper"}
_DOOR_SENSORS = {"door", "garage_door", "opening"}
_DOOR_COVERS = {"garage", "door", "gate"}
_MAIN_DOMAINS = ("climate", "humidifier", "light", "fan", "cover", "lock", "media_player", "vacuum", "switch")


# ── Settings ──────────────────────────────────────────────────────────────────
def settings() -> dict:
    saved = load_json(SETTINGS_FILE) or {}
    return {**DEFAULTS, **saved, "kinds": {**DEFAULTS["kinds"], **saved.get("kinds", {})}}


def save_settings(changes: dict) -> dict:
    current = settings()
    kinds = changes.get("kinds") if isinstance(changes.get("kinds"), dict) else {}
    current["kinds"].update({kind: bool(on) for kind, on in kinds.items() if kind in KINDS})
    if "quiet" in changes:
        current["quiet"] = bool(changes["quiet"])
    for key in ("quiet_from", "quiet_to"):
        if type(changes.get(key)) is int and 0 <= changes[key] <= 23:
            current[key] = changes[key]
    save_json(SETTINGS_FILE, current)
    return current


def _is_quiet(options: dict, hour: int) -> bool:
    start, end = options["quiet_from"], options["quiet_to"]
    if not options["quiet"] or start == end:
        return False
    return start <= hour < end if start < end else hour >= start or hour < end


# ── Finding problems ──────────────────────────────────────────────────────────
def find_problems(states: list[dict], away: bool = False) -> dict[str, dict]:
    """Everything wrong right now, by a key that stays the same while it lasts."""
    problems, groups = {}, {}
    for state in states:
        device = state.get("device")
        if device and not device["service"]:
            groups.setdefault(device["id"], []).append(state)
        problem = _problem_with(state, away)
        if problem:
            problems[state["entity_id"]] = problem
    for device_id, entities in groups.items():
        main = next((e for domain in _MAIN_DOMAINS for e in entities if home_assistant.domain_of(e["entity_id"]) == domain), None)
        if main["state"] == "unavailable" if main else all(e["state"] == "unavailable" for e in entities):
            problems[f"{device_id}:offline"] = _problem("offline", entities[0], "Not responding", "Check that it is plugged in and on Wi-Fi.")
    return problems


def _problem(kind: str, state: dict, title: str, advice: str) -> dict:
    device = state.get("device") or {}
    name = device.get("name") or state["attributes"].get("friendly_name") or state["entity_id"]
    return {"kind": kind, "title": f"{name}: {title[0].lower()}{title[1:]}", "body": " · ".join(filter(None, [device.get("area"), advice])),
            "urgent": kind == "danger"}


def _problem_with(state: dict, away: bool) -> dict | None:
    domain, attributes, value = home_assistant.domain_of(state["entity_id"]), state.get("attributes", {}), state.get("state")
    sensor = attributes.get("device_class")
    if domain == "binary_sensor" and value == "on":
        if sensor in _DANGER:
            return _problem("danger", state, _DANGER[sensor], "Check this right away.")
        if sensor in _CARE:
            return _problem("care", state, _label(state) or "Needs attention", _advice(_label(state), sensor))
    if domain == "sensor" and sensor == "battery" and _number(value) is not None and _number(value) <= LOW_BATTERY:
        return _problem("care", state, f"Low battery ({_number(value):g}%)", "Replace or charge it soon.")
    is_open = (domain == "binary_sensor" and value == "on" and sensor in _DOOR_SENSORS) or (domain == "lock" and value == "unlocked") \
        or (domain == "cover" and value == "open" and sensor in _DOOR_COVERS)
    if not is_open:
        return None
    what = "Unlocked" if domain == "lock" else "Open"
    if away:
        return {**_problem("door", state, f"{what} while you are away", "Check that this was meant to happen."), "urgent": True}
    return _problem("door", state, f"Still {what.lower()}", "It has been like this for a while.")


def _label(state: dict) -> str:
    """ "Low water" for "Humidifier Low water"."""
    name, device = state["attributes"].get("friendly_name") or "", (state.get("device") or {}).get("name") or ""
    return name[len(device):].strip() if device and name.lower().startswith(device.lower()) else name


def _advice(label: str, sensor: str) -> str:
    text = label.lower()
    if "water" in text and "lift" not in text:
        return "Refill the tank. It may not run until you do."
    if "tank" in text:
        return "Put the water tank back in place."
    if "battery" in text or sensor == "battery":
        return "Replace or charge it soon."
    return "Clean or replace the filter." if "filter" in text else "Check the device."


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ── Watching ──────────────────────────────────────────────────────────────────
class Watcher:
    def __init__(self) -> None:
        self._since: dict[str, float] = {}  # when each problem was first seen
        self._gone: dict[str, float] = {}  # when an alerted problem was last seen to be over

    def check(self) -> None:
        if not push.list_devices():
            return
        now, away = time.time(), modes.current() == "away"
        try:
            problems = find_problems(home_assistant.get_visible_states(tracked=False), away)
            reachable = True
        except (home_assistant.HomeAssistantError, requests.RequestException, ValueError):
            problems, reachable = {"hub": {"kind": "hub", "title": "Your devices can't be reached", "urgent": False,
                                           "body": "Home Assistant isn't answering. Open Insights to restart it."}}, False
        sent = before = set(load_json(SENT_FILE))
        # While Home Assistant is down, nothing is known about the other problems, so leave them alone.
        sent = self._forget_solved(sent, problems, now, reachable)
        new = self._ready(problems, sent, now, away)
        if new and self._send(list(new.values())):
            sent = sent | set(new)
        if sent != before:
            save_json(SENT_FILE, sorted(sent))

    def _forget_solved(self, sent: set, problems: dict, now: float, reachable: bool) -> set:
        if reachable:
            self._since = {key: ts for key, ts in self._since.items() if key in problems}
        self._gone = {key: ts for key, ts in self._gone.items() if key not in problems}
        solved = set()
        for key in sent - set(problems):
            if (reachable or key == "hub") and now - self._gone.setdefault(key, now) >= FORGET_SECS:
                solved.add(key)
        return sent - solved

    def _ready(self, problems: dict, sent: set, now: float, away: bool) -> dict:
        options, ready = settings(), {}
        quiet = _is_quiet(options, datetime.fromtimestamp(now).hour)
        for key, problem in problems.items():
            wait = 0 if problem["urgent"] else KINDS[problem["kind"]]
            if now - self._since.setdefault(key, now) < wait or key in sent:
                continue
            if options["kinds"][problem["kind"]] and (problem["urgent"] or not quiet):  # quiet ones wait for morning
                ready[key] = problem
        return ready

    @staticmethod
    def _send(new: list[dict]) -> bool:
        if len(new) > MAX_SEPARATE and not any(problem["urgent"] for problem in new):
            return push.send(f"{len(new)} things need attention", "\n".join(problem["title"] for problem in new[:6])) > 0
        delivered = [push.send(problem["title"], problem["body"], tag=problem["title"], urgent=problem["urgent"]) for problem in new]
        return any(delivered)


def start(app: Flask) -> None:
    """Check in the background for as long as the dashboard runs."""
    watcher = Watcher()

    def loop() -> None:
        while True:
            try:
                with app.app_context():
                    if home_assistant.is_configured():
                        watcher.check()
            except Exception as exc:
                telemetry.error("Dashboard", f"Alert check crashed: {exc}", exc)
            time.sleep(CHECK_SECS)

    threading.Thread(target=loop, name="alerts", daemon=True).start()
