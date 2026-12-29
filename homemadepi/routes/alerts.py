"""Phone alerts (admin only): signing up a device, choosing what to hear about, and a test."""
from flask import Blueprint, current_app, jsonify, request

from ..services import alerts, push

bp = Blueprint("alerts", __name__)


def _overview():
    return jsonify({"key": push.public_key(), "devices": push.list_devices(), "settings": alerts.settings()})


@bp.get("/api/alerts")
def show():
    return _overview()


@bp.put("/api/alerts")
def change():
    alerts.save_settings(request.get_json(silent=True) or {})
    return _overview()


@bp.post("/api/alerts/devices")
def add():
    body = request.get_json(silent=True) or {}
    subscription = body.get("subscription")
    try:
        device_id = push.add_device(subscription if isinstance(subscription, dict) else {}, str(body.get("name") or "").strip())
    except push.PushError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"id": device_id})


@bp.delete("/api/alerts/devices/<device_id>")
def remove(device_id):
    push.remove_device(device_id)
    return jsonify({"success": True})


@bp.post("/api/alerts/devices/<device_id>/test")
def test(device_id):
    if not push.send("Alerts are on", "You'll hear from your home when something needs attention.", only=device_id):
        return jsonify({"error": "The alert could not be sent. Turn alerts off and on again on that device."}), 502
    return jsonify({"success": True})


@bp.get("/sw.js")
def service_worker():
    """Served from the top level, because a service worker only covers the folder it comes from."""
    response = current_app.send_static_file("js/service-worker.js")
    response.headers["Cache-Control"] = "no-cache"
    return response
