"""Signing in and out."""
import time

from flask import Blueprint, current_app, redirect, render_template, request, session, url_for

from .. import auth, telemetry
from ..services import settings
from ..services.setup import SetupError, save_values

bp = Blueprint("auth", __name__)


def _role_for(password: str) -> str | None:
    if auth.password_matches(password, current_app.config["ADMIN_PASSWORD"]):
        return "admin"
    if auth.password_matches(password, current_app.config["GUEST_PASSWORD"]):
        return "guest"
    return None


@bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("role") in auth.ROLES:
        return redirect(url_for("pages.index"))
    error = None
    if not current_app.config["ADMIN_PASSWORD"]:
        return _choose_first_password()
    if request.method == "POST":
        ip = auth.visitor_ip()
        if auth.is_locked_out(ip):
            error = "Too many attempts. Try again in a few minutes."
        else:
            role = _role_for(request.form.get("password", ""))
            if role:
                auth.clear_failures(ip)
                _sign_in(role)
                return redirect(url_for("pages.index"))
            auth.record_failure(ip)
            telemetry.record("login", "failed", ok=0)
            time.sleep(0.5)  # slows down guessing
            error = "Wrong password. Try again."
    return render_template("login.html", error=error, guest_enabled=bool(current_app.config["GUEST_PASSWORD"]))


def _choose_first_password():
    """The very first visit, before there is a password. Only possible at home."""
    if auth.is_outside():
        return render_template("login.html", error="Finish setting up at home first.", guest_enabled=False), 403
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        try:
            settings.check_password(password)
            if password != request.form.get("again"):
                raise SetupError("Those didn't match. Type the same password twice.")
            save_values(current_app._get_current_object(), {"ADMIN_PASSWORD": password})
        except SetupError as e:
            error = str(e)
        else:
            _sign_in("admin")
            return redirect(url_for("pages.index"))
    return render_template("login.html", error=error, first_visit=True)


def _sign_in(role: str) -> None:
    session.clear()
    session["role"] = role
    session.permanent = True
    telemetry.record("login", "success")


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
