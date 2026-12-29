"""Ad blocker statistics and on/off switch."""
from flask import Blueprint, jsonify, request

from .. import telemetry
from ..services import pihole

bp = Blueprint("pihole", __name__, url_prefix="/api/pihole")


@bp.get("/status")
def status():
    try:
        return jsonify(pihole.get_status())
    except Exception as e:
        telemetry.error("Pi-hole", f"Could not read status: {e}", e)
        return jsonify({"available": False, "reason": "unreachable"})


@bp.post("/toggle")
def toggle():
    action = (request.get_json() or {}).get("action")
    if action not in ("enable", "disable"):
        return jsonify({"error": "Invalid action"}), 400
    try:
        response = pihole.set_blocking(action == "enable")
    except Exception as e:
        return jsonify({"error": str(e)}), 502
    if response.status_code != 200:
        return jsonify({"error": f"Pi-hole returned {response.status_code}"}), 502
    return jsonify({"success": True})
