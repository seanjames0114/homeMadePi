"""Approving phones and computers to use the dashboard away from home."""
import segno
from flask import Blueprint, jsonify, redirect, render_template, request, url_for

from .. import auth, telemetry
from ..services import approved_devices, remote_access

bp = Blueprint("devices", __name__)


@bp.get("/api/devices")
def list_devices():
    return jsonify({"at_home": not auth.is_outside(), "devices": approved_devices.list_devices()})


@bp.post("/api/devices/code")
def new_code():
    if auth.is_outside():  # so a borrowed phone can't let in others
        return jsonify({"error": "New phones can only be approved on your home Wi-Fi."}), 403
    address = remote_access.address()
    if not address:
        return jsonify({"error": "Access away from home isn't set up yet."}), 409
    code = approved_devices.new_code()
    qr = segno.make(f"{address}{url_for('devices.approve', code=code)}", error="m").svg_inline(
        omitsize=True, border=2, dark="#1A1310", light="#FFFFFF")
    return jsonify({"code": code, "qr": qr, "minutes": approved_devices.CODE_SECS // 60})


@bp.delete("/api/devices/<device_id>")
def remove(device_id):
    approved_devices.remove(device_id)
    return jsonify({"success": True})


@bp.route("/approve", methods=["GET", "POST"])
def approve():
    """The only page an unknown device can open from outside."""
    if not auth.is_outside() or approved_devices.is_approved(request.cookies.get(approved_devices.COOKIE)):
        return redirect(url_for("pages.index"))
    if request.method == "GET":
        return render_template("approve.html", code=request.args.get("code", "")[:9], error=None)
    ip = auth.visitor_ip()
    if auth.is_locked_out(ip):
        return render_template("approve.html", code="", error="Too many attempts. Try again in a few minutes."), 429
    name = approved_devices.describe(request.user_agent.string)
    token = approved_devices.approve(request.form.get("code", ""), name)
    if not token:
        auth.record_failure(ip)
        return render_template("approve.html", code="", error="That code is wrong or has run out. Make a new one at home."), 403
    telemetry.record("login", "device approved", message=name)
    response = redirect(url_for("pages.index"))
    response.set_cookie(approved_devices.COOKIE, token, max_age=approved_devices.COOKIE_SECS, secure=True, httponly=True, samesite="Lax")
    return response
