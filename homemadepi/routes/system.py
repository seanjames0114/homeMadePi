"""CPU, memory, disk and temperature."""
from flask import Blueprint, jsonify

from ..services import system

bp = Blueprint("system", __name__, url_prefix="/api/system")


@bp.get("")
def stats():
    return jsonify(system.get_stats())
