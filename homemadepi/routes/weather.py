"""Weather for a location, or for home if none is given."""
from flask import Blueprint, current_app, jsonify, request

from ..services import weather

bp = Blueprint("weather", __name__, url_prefix="/api/weather")


@bp.get("")
def forecast():
    try:
        data = weather.fetch_forecast(request.args.get("lat", current_app.config["LATITUDE"]),
                                      request.args.get("lon", current_app.config["LONGITUDE"]))
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    if data is None:
        return jsonify({"error": "Failed"}), 500
    return jsonify({"success": True, "data": data, "place": current_app.config["HOME_PLACE"]})
