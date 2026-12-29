"""Who is using the dashboard right now, for the history."""
from urllib.parse import unquote

from flask import has_request_context, request, session

MAX_NAME_CHARS = 40


def current_person() -> str:
    """A guest pass has a fixed name. Others choose their own in the browser, so it is a label, not proof."""
    if not has_request_context():
        return "Someone"
    if session.get("role") == "pass":
        return session.get("name") or "Guest"
    chosen = unquote(request.headers.get("X-Person", "")).strip()[:MAX_NAME_CHARS]
    return chosen or "Someone"
