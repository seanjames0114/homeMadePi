"""Connecting Home Assistant and the Settings page (admin only)."""
from flask import Blueprint, current_app, jsonify, request, session

from .. import auth
from ..config import own_secret_key

from ..services import remote_access, settings
from ..services import setup as service

bp = Blueprint("setup", __name__, url_prefix="/api/setup")


@bp.errorhandler(service.SetupError)
def explain(e):
    return jsonify({"error": str(e)}), 400


@bp.get("/settings")
def show_settings():
    return jsonify(settings.overview())


@bp.put("/settings/<group>")
def save_settings(group):
    settings.save(current_app._get_current_object(), group, request.get_json(silent=True) or {})
    return jsonify(settings.overview())


@bp.delete("/settings/<group>")
def clear_settings(group):
    settings.clear(current_app._get_current_object(), group)
    return jsonify(settings.overview())


@bp.post("/password")
def change_password():
    """Also signs out every other device, in case one was the reason for the change."""
    body, app, ip = request.get_json(silent=True) or {}, current_app._get_current_object(), auth.visitor_ip()
    if auth.is_locked_out(ip):
        raise service.SetupError("Too many attempts. Try again in a few minutes.")
    if not auth.password_matches(str(body.get("current") or ""), app.config["ADMIN_PASSWORD"]):
        auth.record_failure(ip)
        raise service.SetupError("Your current password isn't right.")
    password = str(body.get("new") or "")
    settings.check_password(password)
    if password == app.config["GUEST_PASSWORD"]:
        raise service.SetupError("That is the guest password. Choose a different one.")
    # The key in .env would be read again after a restart, so clear it and let the app use its own.
    service.save_values(app, {"ADMIN_PASSWORD": password, "SECRET_KEY": ""})
    app.config["SECRET_KEY"] = own_secret_key(app.config["DATA_DIR"], new=True)
    session.modified = True  # sign this device's cookie again, so it stays signed in
    return jsonify({"success": True})


@bp.get("/remote-access")
def remote():
    return jsonify(remote_access.status())


@bp.get("/home-assistant")
def find():
    return jsonify({"url": service.find_home_assistant()})


@bp.post("/home-assistant")
def connect():
    body = request.get_json(silent=True) or {}
    service.connect(current_app._get_current_object(), str(body.get("url") or ""), str(body.get("token") or ""))
    return jsonify({"success": True})
