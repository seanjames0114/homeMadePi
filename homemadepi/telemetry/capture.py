"""Records the requests the dashboard answers, and the errors in Flask's own log."""
import logging
import re
import time

from flask import Flask, g, has_request_context, jsonify, request
from werkzeug.exceptions import HTTPException

from .recorder import elapsed_ms, error, record, request_name

_UNTRACKED_PATHS = ("/static/", "/api/telemetry", "/api/insights", "/favicon.ico")
_QUIET_PATHS = {"/api/system"}  # polled constantly; only failures are worth keeping
_NOT_SET_UP = re.compile(r"not set|not configured|not installed", re.I)


def install(app: Flask) -> None:
    # Apps share one logger, so don't add a second handler if another app was made first.
    if not any(isinstance(handler, _LogHandler) for handler in app.logger.handlers):
        app.logger.addHandler(_LogHandler(logging.WARNING))
    app.before_request(_start_timer)
    app.after_request(_record_request)
    app.register_error_handler(HTTPException, _api_errors_as_json)


class _LogHandler(logging.Handler):
    """Copies warnings and errors from Flask's own log, including crashes."""

    def emit(self, rec: logging.LogRecord) -> None:
        try:
            if has_request_context() and g.get("insights_error") and not rec.exc_info:
                return
            exc = rec.exc_info[1] if rec.exc_info else None
            message = f"{type(exc).__name__}: {exc}" if exc else rec.getMessage()
            error("Dashboard", message, exc)
        except Exception:
            pass  # logging must never cause an error of its own


def _start_timer() -> None:
    g.insights_start = time.perf_counter()


def _record_request(response):
    if request.path.startswith(_UNTRACKED_PATHS) or g.get("turned_away"):  # strangers and bots would fill the log
        return response
    message = None
    if response.status_code >= 400 and response.is_json:
        body = response.get_json(silent=True)
        message = body.get("error") if isinstance(body, dict) else None
    not_set_up = bool(message and _NOT_SET_UP.search(str(message)))
    failed = response.status_code >= 400 and not not_set_up and message != "login_required"
    if request.path in _QUIET_PATHS and not failed:
        return response
    start = g.get("insights_start")
    record("request", request_name(), service="Dashboard", ok=int(not failed), status=response.status_code,
           ms=elapsed_ms(start) if start else None)
    if failed and not g.get("insights_error"):
        error("Dashboard", message or response.status, status=response.status_code)
    return response


def _api_errors_as_json(exc: HTTPException):
    # The page expects JSON from /api/, so never answer it with an HTML error page.
    if request.path.startswith("/api/") and (exc.code or 500) >= 400:
        text = ("Something went wrong on the server. See Insights for details."
                if exc.code == 500 else exc.description)
        return jsonify({"error": text}), exc.code
    return exc
