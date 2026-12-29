"""Collects usage events from the browser, and reports on them (admin only)."""
from flask import Blueprint, jsonify, request

from .. import telemetry

bp = Blueprint("insights", __name__, url_prefix="/api")

MAX_BODY_BYTES = 64_000
MAX_EVENTS = 50
REPORT_DAYS = (1, 7, 30)

_CLIENT_KINDS = {"click", "page", "page_time", "js_error"}
_MAX_PAGE_TIME_MS = 86_400_000


@bp.post("/telemetry")
def collect():
    if (request.content_length or 0) > MAX_BODY_BYTES:
        return jsonify({"error": "Too large"}), 413
    body = request.get_json(silent=True)
    if isinstance(body, dict) and isinstance(body.get("events"), list):
        visitor = str(body.get("visitor") or "")[:40]
        for event in body["events"][:MAX_EVENTS]:
            if isinstance(event, dict) and event.get("kind") in _CLIENT_KINDS:
                _record_client_event(event, visitor)
    return "", 204


def _record_client_event(event: dict, visitor: str) -> None:
    page = str(event.get("page") or "")[:40]
    name = str(event.get("name") or "")[:160]
    if event["kind"] == "js_error":
        telemetry.record("error", f"Page: {page}", service="Browser", ok=0, page=page, visitor=visitor,
                         message=name, detail=str(event.get("detail") or "")[:6000])
        return
    ms = event.get("ms")
    ms = min(ms, _MAX_PAGE_TIME_MS) if isinstance(ms, (int, float)) and ms > 0 else None
    telemetry.record(event["kind"], name, page=page, visitor=visitor, ms=ms)


@bp.get("/insights")
def report():
    days = request.args.get("days", 1, type=int)
    return jsonify(telemetry.build_report(days if days in REPORT_DAYS else 1))
