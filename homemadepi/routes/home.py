"""The home as a whole: modes, the floor plan's layout, and suggested routines."""
from flask import Blueprint, jsonify, request

from ..services import home_assistant, modes, suggestions
from ..storage import load_json, save_json

bp = Blueprint("home", __name__, url_prefix="/api/home")

FLOOR_PLAN_FILE = "floor_plan"
MAX_ROOMS, COLUMNS, MAX_ROWS = 60, 12, 100


# ── Modes ─────────────────────────────────────────────────────────────────────
@bp.get("/modes")
def list_modes():
    return jsonify(modes.overview())


@bp.put("/modes/<mode>")
def save_mode(mode):
    body = request.get_json(silent=True) or {}
    try:
        modes.save(mode, body.get("actions"), body.get("choices"))
    except modes.ModeError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(modes.overview())


@bp.post("/modes/<mode>/use")
def use_mode(mode):
    try:
        return jsonify(modes.use(mode))
    except modes.ModeError as e:
        return jsonify({"error": str(e)}), 404


# ── Floor plan ────────────────────────────────────────────────────────────────
def _is_box(box) -> bool:
    if not isinstance(box, dict) or set(box) != {"x", "y", "w", "h"} or not all(type(value) is int for value in box.values()):
        return False
    return box["x"] >= 0 and box["y"] >= 0 and box["w"] > 0 and box["h"] > 0 \
        and box["x"] + box["w"] <= COLUMNS and box["y"] + box["h"] <= MAX_ROWS


@bp.get("/floor-plan")
def get_floor_plan():
    return jsonify(load_json(FLOOR_PLAN_FILE) or {})


@bp.put("/floor-plan")
def save_floor_plan():
    rooms = request.get_json(silent=True)
    if not isinstance(rooms, dict) or len(rooms) > MAX_ROOMS or not all(len(name) <= 100 and _is_box(box) for name, box in rooms.items()):
        return jsonify({"error": "That layout can't be saved."}), 400
    save_json(FLOOR_PLAN_FILE, rooms)
    return jsonify({"success": True})


# ── Suggested routines ────────────────────────────────────────────────────────
@bp.get("/suggestions")
def list_suggestions():
    return jsonify(suggestions.suggestions() if home_assistant.is_configured() else [])


@bp.post("/suggestions/dismiss")
def dismiss_suggestion():
    suggestions.dismiss(str((request.get_json(silent=True) or {}).get("key") or ""))
    return jsonify({"success": True})
