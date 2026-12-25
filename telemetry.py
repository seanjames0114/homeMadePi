"""Local usage and error tracking for the dashboard (a small, self-hosted App Insights).

Everything goes into one SQLite table in data/insights.db and never leaves this machine.
Outgoing HTTP calls made with `requests` are recorded automatically by install().
Chat text, form input and request bodies are never recorded, and any secret found in
.env is replaced with [hidden] before a message is stored.
"""
import atexit
import logging
import os
import queue
import re
import sqlite3
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import requests
from flask import g, has_request_context, jsonify, request, session
from werkzeug.exceptions import HTTPException

RETENTION_DAYS = int(os.environ.get("INSIGHTS_RETENTION_DAYS") or 30)
FLUSH_SECS = 5
AI_SERVICE = "Claude AI"

# USD per million tokens: (input, output), then the rates for prompts over 100K tokens.
# Update these if you change the chat model or prices change.
AI_PRICES = {"claude-haiku-5-5": ((0.10, 0.50), (0.50, 2.50))}

_COLUMNS = ("ts", "kind", "name", "service", "ok", "status", "ms", "message", "detail",
            "page", "role", "visitor", "tokens_in", "tokens_out", "cost")
_CLIENT_KINDS = {"click", "page", "page_time", "js_error"}
_UNTRACKED_PATHS = ("/static/", "/api/telemetry", "/api/insights", "/favicon.ico")
_QUIET_PATHS = {"/api/system"}  # polled constantly; only failures are worth keeping
_NOT_SET_UP = re.compile(r"not set|not configured|not installed", re.I)

_queue: queue.Queue = queue.Queue(maxsize=20000)
_db_lock = threading.Lock()
_db_path = None
_secrets: list = []
_hosts: dict = {}


# ── Recording ─────────────────────────────────────────────────────────────────
def scrub(text, limit=500):
    """Remove secrets and URL query strings from anything that will be stored."""
    if text is None:
        return None
    text = str(text)
    for secret in _secrets:
        text = text.replace(secret, "[hidden]")
    text = re.sub(r"\?[^\s'\")<>]*=[^\s'\")<>]*", "?[hidden]", text)
    return text[:limit]


def record(kind, name=None, **fields):
    row = dict.fromkeys(_COLUMNS)
    row.update(ts=time.time(), kind=kind, name=scrub(name, 160), ok=1)
    if has_request_context():
        row["role"] = session.get("role")
    row.update(fields)
    row["message"] = scrub(row["message"])
    row["detail"] = scrub(row["detail"], 6000)
    try:
        _queue.put_nowait(tuple(row[c] for c in _COLUMNS))
    except queue.Full:
        pass  # never let tracking slow down or break the dashboard


def error(service, message, exc=None, detail=None, name=None, status=None):
    """Log an error. An exception that was already logged is not logged twice."""
    if exc is not None:
        if getattr(exc, "_insights_seen", False):
            return
        try:
            exc._insights_seen = True
        except Exception:
            pass
        detail = detail or "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-6000:]
    if name is None and has_request_context():
        name = f"{request.method} {request.url_rule.rule if request.url_rule else 'unknown address'}"
    if has_request_context():
        g.insights_error = True
    record("error", name, service=service, ok=0, status=status, message=message, detail=detail)


@contextmanager
def track(service, name):
    """Time a call to a service that isn't reached through `requests`."""
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:
        record("dependency", name, service=service, ok=0, ms=(time.perf_counter() - start) * 1000)
        error(service, f"{name} failed: {type(exc).__name__}: {exc}", exc)
        raise
    record("dependency", name, service=service, ms=(time.perf_counter() - start) * 1000)


def ai_usage(model, usage):
    """Tokens and estimated cost of one call. Cached input is billed at 0.1x, saving it at 1.25x."""
    read = getattr(usage, "cache_read_input_tokens", 0) or 0
    write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    tokens_in, cost = usage.input_tokens + read + write, None
    if model in AI_PRICES:
        rate_in, rate_out = AI_PRICES[model][1 if tokens_in > 100_000 else 0]
        cost = ((usage.input_tokens + read * 0.1 + write * 1.25) * rate_in + usage.output_tokens * rate_out) / 1_000_000
    return {"tokens_in": tokens_in, "tokens_out": usage.output_tokens, "cost": cost}


def ai_call(create, **kwargs):
    """Run client.messages.create and record its model, tokens, cost and duration."""
    model, start = kwargs.get("model"), time.perf_counter()
    try:
        response = create(**kwargs)
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        record("ai", model, service=AI_SERVICE, ok=0, status=status, ms=(time.perf_counter() - start) * 1000)
        error(AI_SERVICE, getattr(exc, "message", None) or f"{type(exc).__name__}: {exc}", exc, status=status)
        raise
    record("ai", model, service=AI_SERVICE, ms=(time.perf_counter() - start) * 1000,
           **ai_usage(model, response.usage))
    return response


# ── Automatic capture ─────────────────────────────────────────────────────────
def _service_for(host):
    if host in _hosts:
        return _hosts[host]
    if host.endswith("spotify.com"):
        return "Spotify"
    if host.endswith("open-meteo.com"):
        return "Weather"
    return host or "Unknown"


def _patch_requests():
    original = requests.Session.request
    if getattr(original, "_insights", False):
        return

    def tracked(self, method, url, *args, **kwargs):
        parsed = urlparse(str(url))
        service = _service_for(parsed.hostname or "")
        # The calendar address is itself a secret, so its path is never stored.
        path = "" if service == "Calendar" else parsed.path
        name, start = f"{method.upper()} {path}".strip(), time.perf_counter()
        # Pi-hole has a default address, so without a token it simply isn't set up.
        optional = service == "Pi-hole" and not os.environ.get("PIHOLE_API_TOKEN")
        try:
            resp = original(self, method, url, *args, **kwargs)
        except requests.RequestException as exc:
            if optional:
                exc._insights_seen = True
                raise
            record("dependency", name, service=service, ok=0, ms=(time.perf_counter() - start) * 1000)
            reason = ("timed out" if isinstance(exc, requests.Timeout)
                      else "could not be reached" if isinstance(exc, requests.ConnectionError)
                      else f"failed ({type(exc).__name__})")
            error(service, f"{service} {reason}", exc)
            raise
        # Expected replies while working out the Pi-hole version and signing in.
        probing = service == "Pi-hole" and (resp.status_code == 404 or
                                            (resp.status_code == 401 and path != "/api/auth"))
        ok = resp.status_code < 400 or probing
        if ok or not optional:
            record("dependency", name, service=service, ok=int(ok), status=resp.status_code,
                   ms=(time.perf_counter() - start) * 1000)
        if not ok and not optional:
            error(service, f"{service} returned {resp.status_code} {resp.reason or ''}".strip(),
                  detail=f"{name}\n\n{resp.text[:1500]}", status=resp.status_code)
        return resp

    tracked._insights = True
    requests.Session.request = tracked


class _LogHandler(logging.Handler):
    """Copies warnings and errors from Flask's own log, including crashes."""
    def emit(self, rec):
        try:
            if has_request_context() and g.get("insights_error") and not rec.exc_info:
                return
            exc = rec.exc_info[1] if rec.exc_info else None
            message = f"{type(exc).__name__}: {exc}" if exc else rec.getMessage()
            error("Dashboard", message, exc)
        except Exception:
            pass


def install(app, db_path: Path):
    global _db_path
    _db_path = Path(os.environ.get("INSIGHTS_DB") or db_path)

    for key, value in os.environ.items():
        if re.search(r"KEY|TOKEN|SECRET|PASSWORD|USERNAME|CLIENT_ID", key) and len(value) >= 6:
            _secrets.append(value)
    ical = os.environ.get("ICAL_URL", "")
    if ical:
        _secrets.extend(s for s in (ical, urlparse(ical).path) if len(s) >= 6)
        _hosts[urlparse(ical).hostname or ""] = "Calendar"
    _secrets.sort(key=len, reverse=True)
    _hosts[urlparse(os.environ.get("PIHOLE_HOST") or "http://pi.hole").hostname or ""] = "Pi-hole"
    _hosts[urlparse(os.environ.get("HOME_ASSISTANT_URL")
                    or "http://homeassistant.local:8123").hostname or ""] = "Home Assistant"
    if os.environ.get("HUE_BRIDGE_IP"):
        _hosts[os.environ["HUE_BRIDGE_IP"]] = "Philips Hue"

    with _connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(f"CREATE TABLE IF NOT EXISTS events ({', '.join(_COLUMNS)})")
        db.execute("CREATE INDEX IF NOT EXISTS events_kind_ts ON events (kind, ts)")

    _patch_requests()
    app.logger.addHandler(_LogHandler(logging.WARNING))

    @app.before_request
    def _start_timer():
        g.insights_start = time.perf_counter()

    @app.after_request
    def _record_request(resp):
        path = request.path
        if path.startswith(_UNTRACKED_PATHS):
            return resp
        message = None
        if resp.status_code >= 400 and resp.is_json:
            body = resp.get_json(silent=True)
            message = body.get("error") if isinstance(body, dict) else None
        not_set_up = bool(message and _NOT_SET_UP.search(str(message)))
        failed = resp.status_code >= 400 and not not_set_up and message != "login_required"
        if path in _QUIET_PATHS and not failed:
            return resp
        name = f"{request.method} {request.url_rule.rule if request.url_rule else 'unknown address'}"
        start = g.get("insights_start")
        record("request", name, service="Dashboard", ok=int(not failed), status=resp.status_code,
               ms=(time.perf_counter() - start) * 1000 if start else None)
        if failed and not g.get("insights_error"):
            error("Dashboard", message or f"{resp.status}", status=resp.status_code)
        return resp

    @app.errorhandler(HTTPException)
    def _api_errors_as_json(exc):
        # The page expects JSON from /api/, so never answer it with an HTML error page.
        if request.path.startswith("/api/") and (exc.code or 500) >= 400:
            text = ("Something went wrong on the server. See Insights for details."
                    if exc.code == 500 else exc.description)
            return jsonify({"error": text}), exc.code
        return exc

    @app.route("/api/telemetry", methods=["POST"])
    def collect_telemetry():
        if (request.content_length or 0) > 64_000:
            return jsonify({"error": "Too large"}), 413
        body = request.get_json(silent=True)
        events = body.get("events") if isinstance(body, dict) else None
        visitor = str(body.get("visitor") or "")[:40] if isinstance(body, dict) else ""
        for e in (events if isinstance(events, list) else [])[:50]:
            if not isinstance(e, dict) or e.get("kind") not in _CLIENT_KINDS:
                continue
            page = str(e.get("page") or "")[:40]
            name = str(e.get("name") or "")[:160]
            if e["kind"] == "js_error":
                record("error", f"Page: {page}", service="Browser", ok=0, page=page, visitor=visitor,
                       message=name, detail=str(e.get("detail") or "")[:6000])
                continue
            ms = e.get("ms")
            ms = min(ms, 86_400_000) if isinstance(ms, (int, float)) and ms > 0 else None
            record(e["kind"], name, page=page, visitor=visitor, ms=ms)
        return "", 204

    @app.route("/api/insights")
    def insights():
        days = request.args.get("days", 1, type=int)
        return jsonify(report(days if days in (1, 7, 30) else 1))

    threading.Thread(target=_writer, name="insights", daemon=True).start()
    atexit.register(flush)


# ── Storage ───────────────────────────────────────────────────────────────────
@contextmanager
def _connect():
    db = sqlite3.connect(_db_path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def flush():
    with _db_lock:
        rows = []
        while True:
            try:
                rows.append(_queue.get_nowait())
            except queue.Empty:
                break
        if rows:
            with _connect() as db:
                db.executemany(f"INSERT INTO events VALUES ({','.join('?' * len(_COLUMNS))})", rows)


def _writer():
    next_cleanup = 0
    while True:
        try:
            flush()
            if time.time() > next_cleanup:
                next_cleanup = time.time() + 3600
                with _db_lock, _connect() as db:
                    db.execute("DELETE FROM events WHERE ts < ?", (time.time() - RETENTION_DAYS * 86400,))
        except Exception as exc:
            print(f"Insights could not save: {exc}")
        time.sleep(FLUSH_SECS)


# ── Report ────────────────────────────────────────────────────────────────────
def report(days):
    flush()
    now = datetime.now()
    if days == 1:
        size, count = 3600, 24
        start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    else:
        size, count = 86400, days
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    since = start.timestamp()

    with _connect() as db:
        def rows(sql, *args):
            return [dict(r) for r in db.execute(sql, (since, *args))]

        totals = rows("""
            SELECT COALESCE(SUM(kind='page'), 0) AS views, COALESCE(SUM(kind='click'), 0) AS clicks,
                   COALESCE(SUM(kind='error'), 0) AS errors, COALESCE(SUM(kind='request'), 0) AS requests,
                   COALESCE(SUM(kind='ai'), 0) AS ai_calls, COALESCE(SUM(tokens_in), 0) AS tokens_in,
                   COALESCE(SUM(tokens_out), 0) AS tokens_out, COALESCE(SUM(cost), 0) AS cost,
                   COUNT(DISTINCT NULLIF(visitor, '')) AS browsers
            FROM events WHERE ts >= ?""")[0]

        series = [{"ts": since + i * size, "activity": 0, "errors": 0, "cost": 0} for i in range(count)]
        for r in db.execute("""
                SELECT CAST((ts - ?) / ? AS INTEGER) AS slot, SUM(kind IN ('page', 'click')) AS activity,
                       SUM(kind='error') AS errors, COALESCE(SUM(cost), 0) AS cost
                FROM events WHERE ts >= ? GROUP BY slot""", (since, size, since)):
            series[min(r["slot"], count - 1)].update(
                activity=r["activity"], errors=r["errors"], cost=r["cost"])

        return {
            "days": days, "retention_days": RETENTION_DAYS, "totals": totals, "series": series,
            "services": rows("""
                SELECT service, COUNT(*) AS calls, SUM(ok=0) AS failures, AVG(ms) AS avg_ms,
                       MAX(ts) AS last_ts, MAX(CASE WHEN ok=0 THEN ts END) AS last_failure,
                       MAX(CASE WHEN ok=1 THEN ts END) AS last_success
                FROM events WHERE ts >= ? AND kind IN ('dependency', 'ai', 'request')
                GROUP BY service ORDER BY service"""),
            "pages": rows("""
                SELECT name, SUM(kind='page') AS views, COALESCE(SUM(CASE WHEN kind='page_time' THEN ms END), 0) AS ms
                FROM events WHERE ts >= ? AND kind IN ('page', 'page_time')
                GROUP BY name ORDER BY views DESC LIMIT 12"""),
            "clicks": rows("""
                SELECT name, page, COUNT(*) AS count FROM events WHERE ts >= ? AND kind='click'
                GROUP BY name, page ORDER BY count DESC LIMIT 15"""),
            "endpoints": rows("""
                SELECT name, COUNT(*) AS count, SUM(ok=0) AS failures, AVG(ms) AS avg_ms, MAX(ms) AS max_ms
                FROM events WHERE ts >= ? AND kind='request' GROUP BY name ORDER BY avg_ms DESC LIMIT 12"""),
            "models": rows("""
                SELECT name, COUNT(*) AS calls, SUM(ok=0) AS failures, COALESCE(SUM(tokens_in), 0) AS tokens_in,
                       COALESCE(SUM(tokens_out), 0) AS tokens_out, SUM(cost) AS cost, AVG(ms) AS avg_ms
                FROM events WHERE ts >= ? AND kind='ai' GROUP BY name ORDER BY calls DESC"""),
            "tools": rows("""
                SELECT name, COUNT(*) AS count, SUM(ok=0) AS failures FROM events
                WHERE ts >= ? AND kind='tool' GROUP BY name ORDER BY count DESC"""),
            "logins": rows("""
                SELECT name, COUNT(*) AS count FROM events WHERE ts >= ? AND kind='login' GROUP BY name"""),
            # SQLite takes the other columns from the row holding MAX(ts): the latest occurrence.
            "errors": rows("""
                SELECT service, message, name, status, detail, COUNT(*) AS count,
                       MIN(ts) AS first_ts, MAX(ts) AS last_ts
                FROM events WHERE ts >= ? AND kind='error'
                GROUP BY service, message, name ORDER BY last_ts DESC LIMIT 100"""),
        }
