"""Creating guest passes (admin only), and signing in with one."""
import segno
from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for

from .. import auth, telemetry
from ..services import guest_passes

bp = Blueprint("passes", __name__)


@bp.get("/api/passes")
def list_passes():
    return jsonify(guest_passes.list_passes())


@bp.post("/api/passes")
def create():
    body = request.get_json(silent=True) or {}
    name, rooms, hours = str(body.get("name") or "").strip()[:40], body.get("rooms"), body.get("hours")
    if not name:
        return jsonify({"error": "Who is the pass for?"}), 400
    if not isinstance(rooms, list) or not rooms or not all(isinstance(room, str) and room for room in rooms):
        return jsonify({"error": "Choose at least one room."}), 400
    if not isinstance(hours, (int, float)) or not 0 < hours <= guest_passes.MAX_HOURS:
        return jsonify({"error": "Choose how long the pass lasts."}), 400
    created, token = guest_passes.create(name, rooms, hours, body.get("doors") is True)
    host = request.host
    if host.endswith(".ts.net"):  # the private address, which a guest's phone can't open
        host = f"localhost:{current_app.config['PORT']}"
    link = f"http://{guest_passes.reachable_host(host)}{url_for('passes.enter', token=token)}"
    qr = segno.make(link, error="m").svg_inline(scale=5, border=2, dark="#1A1310", light="#FFFFFF")
    return jsonify({"id": created["id"], "link": link, "qr": qr})


@bp.delete("/api/passes/<pass_id>")
def revoke(pass_id):
    guest_passes.revoke(pass_id)
    return jsonify({"success": True})


@bp.get("/pass/<token>")
def enter(token):
    ip = auth.visitor_ip()
    found = None if auth.is_locked_out(ip) else guest_passes.find_by_token(token)
    if not found:
        auth.record_failure(ip)
        telemetry.record("login", "failed", ok=0, page="Guest pass")
        return render_template("login.html", error="This guest pass has ended. Ask for a new one.",
                               guest_enabled=False), 403
    if session.get("role") != "admin":  # an admin trying out the link stays an admin
        session.clear()
        session.update(role="pass", pass_id=found["id"], name=found["name"])
        session.permanent = True
        telemetry.record("login", "success", page="Guest pass")
    return redirect(url_for("pages.index"))
