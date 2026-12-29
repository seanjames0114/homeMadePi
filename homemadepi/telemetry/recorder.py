"""Records events and errors, with secrets removed."""
import os
import re
import time
import traceback
from contextlib import contextmanager
from urllib.parse import urlparse

from flask import g, has_request_context, request, session

from . import store

_SECRET_NAMES = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|USERNAME|CLIENT_ID")
_MIN_SECRET_LENGTH = 6

_secrets: list[str] = []


def load_secrets(calendar_url: str) -> None:
    """Find the values that must never be stored. The calendar's address is itself a secret."""
    found = {value for name, value in os.environ.items() if _SECRET_NAMES.search(name)}
    if calendar_url:
        found |= {calendar_url, urlparse(calendar_url).path}
    # Longest first, so a secret that contains another one is hidden completely.
    _secrets[:] = sorted((s for s in found if len(s) >= _MIN_SECRET_LENGTH), key=len, reverse=True)


def scrub(text, limit: int = 500) -> str | None:
    """Remove secrets and URL query strings from anything that will be stored."""
    if text is None:
        return None
    text = str(text)
    for secret in _secrets:
        text = text.replace(secret, "[hidden]")
    text = re.sub(r"\?[^\s'\")<>]*=[^\s'\")<>]*", "?[hidden]", text)
    return text[:limit]


def request_name() -> str:
    """The current request as "GET /api/list/<name>", without the actual values."""
    return f"{request.method} {request.url_rule.rule if request.url_rule else 'unknown address'}"


def record(kind: str, name: str | None = None, **fields) -> None:
    row = dict.fromkeys(store.COLUMNS)
    row.update(ts=time.time(), kind=kind, name=scrub(name, 160), ok=1)
    if has_request_context():
        row["role"] = session.get("role")
    row.update(fields)
    row["message"] = scrub(row["message"])
    row["detail"] = scrub(row["detail"], 6000)
    store.enqueue(row)


def error(service: str, message: str, exc: BaseException | None = None, detail: str | None = None,
          name: str | None = None, status: int | None = None) -> None:
    """Log an error. An exception that was already logged is not logged twice."""
    if exc is not None:
        if getattr(exc, "_insights_seen", False):
            return
        mark_seen(exc)
        detail = detail or "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-6000:]
    if has_request_context():
        name = name or request_name()
        g.insights_error = True
    record("error", name, service=service, ok=0, status=status, message=message, detail=detail)


def mark_seen(exc: BaseException) -> None:
    """Keep an exception out of the error log from now on."""
    try:
        exc._insights_seen = True
    except AttributeError:
        pass  # some exception types don't accept new attributes


@contextmanager
def track(service: str, name: str):
    """Time a call to a service that isn't reached through `requests`."""
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:
        record("dependency", name, service=service, ok=0, ms=elapsed_ms(start))
        error(service, f"{name} failed: {type(exc).__name__}: {exc}", exc)
        raise
    record("dependency", name, service=service, ms=elapsed_ms(start))


def elapsed_ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000
