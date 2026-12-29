"""What happened at home, and undoing it (admin only)."""
from flask import Blueprint, jsonify, request

from ..services import device_control

bp = Blueprint("history", __name__, url_prefix="/api/history")

MAX_HOURS = 24


@bp.get("")
def recent():
    hours = request.args.get("hours", MAX_HOURS, type=int)
    return jsonify(device_control.recent(max(1, min(hours, MAX_HOURS))))


@bp.post("/<entry_id>/undo")
def undo(entry_id):
    try:
        return jsonify({"message": device_control.undo(entry_id)})
    except device_control.CannotUndo as e:
        return jsonify({"error": str(e)}), 409
    except Exception as e:
        return jsonify({"error": str(e)}), 502
