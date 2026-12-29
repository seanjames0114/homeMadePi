"""Who may see and change what: password checks, login throttling and role rules."""
import hmac
import time

from flask import Flask, g, jsonify, redirect, request, session, url_for

from .services import approved_devices, guest_passes, spotify

ROLES = ("admin", "guest")
PUBLIC_ENDPOINTS = {"auth.login", "passes.enter", "static", "alerts.service_worker", "devices.approve"}
# Someone with a guest pass can use these and nothing else. What they see and control is
# limited further, to the rooms on the pass, in routes/home_assistant.py.
PASS_ENDPOINTS = {"pages.index", "auth.logout", "home_assistant.states", "home_assistant.call_service"}
GUEST_WRITE_PATHS = {"/api/spotify/control", "/api/telemetry"}
ADMIN_ONLY_GET_PATHS = {"/api/spotify/auth", "/api/spotify/callback", "/api/insights", "/api/ha/status",
                        "/api/history", "/api/passes", "/api/setup/home-assistant", "/api/setup/remote-access",
                        "/api/setup/settings", "/api/devices",
                        "/api/alerts", "/api/home/suggestions"}

OUTSIDE = "homemadepi.outside"  # set by server.py on requests from the internet
MAX_FAILURES = 5
LOCKOUT_SECS = 300

_login_failures: dict[str, tuple[int, float]] = {}  # ip -> (count, time of the first one)


def visitor_ip() -> str:
    return request.remote_addr or "?"  # server.py makes sure this is the real one


def is_outside() -> bool:
    """Whether this came from the internet. The name is a second check, in case the address is ever
    pointed at the home entrance by mistake."""
    return bool(request.environ.get(OUTSIDE)) or request.host.split(":")[0].endswith(".ts.net")


def _is_spotify_reply() -> bool:
    """Spotify sends the browser back to the outside address, even if the sign-in began at home. The reply
    carries a secret that only the browser that started it knows, and it works once."""
    return request.endpoint == "spotify.finish_sign_in" and spotify.is_waiting(request.args.get("state"))


def _require_approved_device():
    if not is_outside() or request.endpoint in ("devices.approve", "static") or _is_spotify_reply():
        return None
    if approved_devices.is_approved(request.cookies.get(approved_devices.COOKIE)):
        return None
    g.turned_away = True
    if request.path.startswith("/api/"):
        return jsonify({"error": "device_not_approved"}), 403
    return redirect(url_for("devices.approve"))


def _add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if is_outside():
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


def is_locked_out(ip: str) -> bool:
    count, since = _login_failures.get(ip, (0, 0))
    if time.time() - since > LOCKOUT_SECS:
        clear_failures(ip)
        return False
    return count >= MAX_FAILURES


def record_failure(ip: str) -> None:
    if len(_login_failures) > 1000:  # don't let a flood of strangers use up the memory
        for old in [other for other, (_, since) in _login_failures.items() if time.time() - since > LOCKOUT_SECS]:
            del _login_failures[old]
    count, since = _login_failures.get(ip, (0, time.time()))
    if time.time() - since > LOCKOUT_SECS:
        count, since = 0, time.time()
    _login_failures[ip] = (count + 1, since)


def clear_failures(ip: str) -> None:
    _login_failures.pop(ip, None)


def password_matches(given: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


def _require_login():
    if request.endpoint in PUBLIC_ENDPOINTS or _is_spotify_reply():
        return None
    role = session.get("role")
    if role == "pass":
        g.guest_pass = guest_passes.get(session.get("pass_id"))
        if g.guest_pass:
            return None if request.endpoint in PASS_ENDPOINTS else (jsonify({"error": "not_on_your_pass"}), 403)
        session.clear()  # expired or revoked
    if role not in ROLES:
        if request.path.startswith("/api/"):
            return jsonify({"error": "login_required"}), 401
        return redirect(url_for("auth.login"))
    if role == "guest":
        is_write = request.method not in ("GET", "HEAD", "OPTIONS")
        if (is_write and request.path not in GUEST_WRITE_PATHS) or request.path in ADMIN_ONLY_GET_PATHS:
            return jsonify({"error": "admin_only"}), 403
    return None


def install(app: Flask) -> None:
    app.before_request(_require_approved_device)
    app.before_request(_require_login)
    app.after_request(_add_security_headers)
