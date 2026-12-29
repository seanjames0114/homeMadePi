"""Spotify sign-in (admin only) and playback."""
from flask import Blueprint, jsonify, redirect, request

from .. import telemetry
from ..services import spotify

bp = Blueprint("spotify", __name__, url_prefix="/api/spotify")


@bp.get("/auth")
def start_sign_in():
    return redirect(spotify.start_sign_in(request.host_url))


@bp.get("/callback")
def finish_sign_in():
    code, home = request.args.get("code"), spotify.end_sign_in(request.args.get("state"))
    if not code or not home:
        reason = request.args.get("error") or "the sign-in took too long, or didn't start from the dashboard"
        telemetry.error("Spotify", f"Sign-in failed: {reason}")
        return redirect(f"{home or '/'}?error=spotify_auth_failed#media")
    spotify.connect(code)
    return redirect(f"{home}#media")


@bp.get("/current")
def current():
    token = spotify.access_token()
    if not token:
        return jsonify({"authenticated": False})
    return jsonify({"authenticated": True, **spotify.current_playback(token)})


@bp.post("/control")
def control():
    token = spotify.access_token()
    if not token:
        return jsonify({"error": "Not authenticated"}), 401
    body = request.get_json() or {}
    try:
        spotify.control(token, body.get("action"), body.get("value"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"success": True})
