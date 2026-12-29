"""Kasa smart plugs, for homes without Home Assistant."""
from flask import Blueprint, jsonify, request

from ..services import kasa_plugs

bp = Blueprint("kasa", __name__, url_prefix="/api/plugs")


@bp.get("")
def plugs():
    if not kasa_plugs.AVAILABLE:
        return jsonify({"available": False, "error": "Run: pip install python-kasa"})
    try:
        return jsonify({"available": True, "devices": kasa_plugs.list_plugs()})
    except Exception as e:
        return jsonify({"available": False, "error": str(e)})


@bp.post("/<path:ip>/toggle")
def toggle(ip):
    if not kasa_plugs.AVAILABLE:
        return jsonify({"error": "python-kasa not installed"}), 500
    body = request.get_json() or {}
    try:
        kasa_plugs.switch_plug(ip, bool(body.get("on", True)))
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"success": True})
