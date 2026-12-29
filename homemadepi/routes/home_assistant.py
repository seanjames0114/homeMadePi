"""Home Assistant devices and automations (called "routines" in the dashboard)."""
import uuid

from flask import Blueprint, g, jsonify, request

from ..services import device_control, guest_passes, ha_monitor, home_assistant
from ..storage import load_json, save_json

bp = Blueprint("home_assistant", __name__, url_prefix="/api/ha")

_TIMEOUT_SECS = 6
_DRAFTS_FILE = "routines"


# ── Devices ───────────────────────────────────────────────────────────────────
@bp.get("/states")
def states():
    if not home_assistant.is_configured():
        return jsonify({"error": "no_token"})
    try:
        guest_pass = g.get("guest_pass")
        return jsonify([{
            "entity_id": state["entity_id"],
            "state": state.get("state"),
            "attributes": state.get("attributes", {}),
            "last_changed": state.get("last_changed"),
            "device": state["device"],
        } for state in home_assistant.get_visible_states(timeout=_TIMEOUT_SECS)
            if not guest_pass or guest_passes.can_see(guest_pass, state)])
    except Exception as e:
        return jsonify({"error": str(e)}), 503


@bp.post("/service")
def call_service():
    if not home_assistant.is_configured():
        return jsonify({"error": "no_token"}), 401
    body = request.json or {}
    domain, service, data = body.get("domain", ""), body.get("service", ""), body.get("data") or {}
    if not domain or not service:
        return jsonify({"error": "missing domain or service"}), 400
    try:
        guest_pass = g.get("guest_pass")
        if guest_pass and not guest_passes.can_control(guest_pass, domain, service, data):
            return jsonify({"error": "not_on_your_pass"}), 403
        device_control.control(domain, service, data, source="Guest pass" if guest_pass else "Dashboard",
                               timeout=_TIMEOUT_SECS)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 503


# ── Status and restart (admin only) ───────────────────────────────────────────
@bp.get("/status")
def status():
    return jsonify(ha_monitor.full_status())


@bp.post("/restart")
def restart():
    return jsonify(ha_monitor.restart("Dashboard"))


# ── Automations ───────────────────────────────────────────────────────────────
def _not_configured():
    return jsonify({"error": "Home Assistant is not configured. Connect it on the Settings page."}), 503


def _confirmed(change, automation_id: str):
    try:
        change(automation_id)
    except Exception as e:
        return jsonify({"error": str(e)}), 502
    return jsonify({"ok": True})


@bp.get("/automations")
def automations():
    if not home_assistant.is_configured():
        return _not_configured()
    found = home_assistant.list_automations()
    if found is None:
        return jsonify({"error": "HA error"}), 502
    drafts = _drafts()
    return jsonify([{**automation, "can_edit": automation["id"] in drafts} for automation in found])


def _drafts() -> dict:
    return load_json(_DRAFTS_FILE) or {}


@bp.get("/automations/<automation_id>")
def edit_automation(automation_id):
    """The filled-in form of a routine made here."""
    saved = _drafts().get(automation_id)
    if not saved:
        return jsonify({"error": "This routine was made in Home Assistant, so edit it there."}), 404
    try:
        now = home_assistant.get_automation(automation_id)
    except Exception as e:
        return jsonify({"error": str(e)}), 502
    if any(now.get(key) != value for key, value in saved["automation"].items()):
        return jsonify({"error": "This routine was changed in Home Assistant, so edit it there."}), 409
    return jsonify(saved["draft"])


@bp.post("/automations/toggle")
def toggle_automation():
    if not home_assistant.is_configured():
        return _not_configured()
    return _confirmed(home_assistant.toggle_automation, request.json.get("entity_id"))


@bp.post("/automations/delete")
def delete_automation():
    if not home_assistant.is_configured():
        return _not_configured()
    automation_id = request.json.get("automation_id")
    reply = _confirmed(home_assistant.delete_automation, automation_id)
    if automation_id in _drafts():
        save_json(_DRAFTS_FILE, {key: saved for key, saved in _drafts().items() if key != automation_id})
    return reply


@bp.post("/automations/create")
def create_automation():
    if not home_assistant.is_configured():
        return _not_configured()
    body = request.json or {}
    automation_id = body.get("id") or str(uuid.uuid4())
    automation = {
        "alias": body.get("name", "New Routine"),
        "triggers": body.get("trigger", []),
        "conditions": body.get("condition", []),
        "actions": body.get("action", []),
    }
    try:
        home_assistant.save_automation(automation_id, automation)
    except Exception as e:
        return jsonify({"error": str(e)}), 502
    if isinstance(body.get("draft"), dict):  # the form as it was filled in, for editing later
        save_json(_DRAFTS_FILE, {**_drafts(), automation_id: {"draft": body["draft"], "automation": automation}})
    return jsonify({"ok": True, "id": automation_id})
