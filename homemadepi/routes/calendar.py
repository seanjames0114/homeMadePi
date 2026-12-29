"""Upcoming calendar events."""
from flask import Blueprint, current_app, jsonify

from .. import telemetry
from ..services import calendar_feed

bp = Blueprint("calendar", __name__, url_prefix="/api/calendar")


@bp.get("")
def events():
    if not current_app.config["ICAL_URL"]:
        return jsonify({"available": False, "reason": "no_url"})
    if not calendar_feed.AVAILABLE:
        return jsonify({"available": False, "reason": "install_required"})
    try:
        return jsonify({"available": True, "events": calendar_feed.upcoming_events()})
    except Exception as e:
        telemetry.error("Calendar", f"Could not read the calendar: {e}", e)
        return jsonify({"available": False, "error": str(e)})
