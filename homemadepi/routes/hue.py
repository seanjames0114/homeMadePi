"""Philips Hue lights, for homes without Home Assistant."""
from flask import Blueprint, current_app, jsonify, request

from ..services import hue
from ..services.setup import save_values

bp = Blueprint("hue", __name__, url_prefix="/api/lights/hue")


@bp.get("")
def lights():
    if not hue.is_configured():
        return jsonify({"available": False, "reason": "not_configured"})
    return jsonify(hue.list_lights())


@bp.put("/<light_id>")
def control_light(light_id):
    if not hue.is_configured():
        return jsonify({"error": "Not configured"}), 400
    body = request.get_json() or {}
    try:
        hue.set_light(light_id, on=body.get("on"), brightness=body.get("brightness"))
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"success": True})


@bp.post("/register")
def register():
    if not current_app.config["HUE_BRIDGE_IP"]:
        return jsonify({"error": "Add the bridge's address on the Settings page first"}), 400
    try:
        reply = hue.register()
        if isinstance(reply, list):
            if reply[0].get("success"):
                save_values(current_app._get_current_object(), {"HUE_USERNAME": reply[0]["success"]["username"]})
                return jsonify({"success": True})
            if reply[0].get("error"):
                return jsonify({"error": reply[0]["error"]["description"]}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"error": "Unknown error"}), 500
