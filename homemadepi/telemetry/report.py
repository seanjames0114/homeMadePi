"""The numbers behind the Insights page."""
from datetime import datetime, timedelta

from . import store


def last_event_time(service: str, name: str) -> float:
    """When this event was last recorded, or 0 if never."""
    store.flush()
    with store.connect() as db:
        return db.execute("SELECT MAX(ts) FROM events WHERE service=? AND name=?", (service, name)).fetchone()[0] or 0


def build_report(days: int) -> dict:
    """Everything the Insights page shows: hourly for one day, daily for longer periods."""
    store.flush()
    now = datetime.now()
    if days == 1:
        size, count = 3600, 24
        start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    else:
        size, count = 86400, days
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    since = start.timestamp()

    with store.connect() as db:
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
            "days": days, "retention_days": store.retention_days(), "totals": totals, "series": series,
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
            "activity": rows("""
                SELECT ts, kind, name, service, ok, message, page AS source, role FROM events
                WHERE ts >= ? AND kind IN ('status', 'action', 'login') ORDER BY ts DESC LIMIT 100"""),
            # SQLite takes the other columns from the row holding MAX(ts): the latest occurrence.
            "errors": rows("""
                SELECT service, message, name, status, detail, COUNT(*) AS count,
                       MIN(ts) AS first_ts, MAX(ts) AS last_ts
                FROM events WHERE ts >= ? AND kind='error'
                GROUP BY service, message, name ORDER BY last_ts DESC LIMIT 100"""),
        }
