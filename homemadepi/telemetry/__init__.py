"""Local usage and error tracking for the dashboard (a small, self-hosted App Insights).

Everything goes into one SQLite table in data/insights.db and never leaves this machine.
Outgoing HTTP calls made with `requests` are recorded automatically by install().
Chat text, form input and request bodies are never recorded, and any secret found in
.env is replaced with [hidden] before a message is stored.
"""
from pathlib import Path

from flask import Flask

from . import capture, outgoing, recorder, store
from .ai import ai_call, ai_usage
from .outgoing import untracked_request
from .recorder import error, record, track
from .report import build_report, last_event_time

__all__ = ["ai_call", "ai_usage", "build_report", "error", "install", "last_event_time", "record", "settings_changed", "track",
           "untracked_request"]


def settings_changed(config) -> None:
    """Use new addresses and secrets without a restart."""
    recorder.load_secrets(config["ICAL_URL"])
    outgoing.install(config)


def install(app: Flask) -> None:
    recorder.load_secrets(app.config["ICAL_URL"])
    outgoing.install(app.config)
    store.open_database(app.config["INSIGHTS_DB"] or Path(app.config["DATA_DIR"]) / "insights.db",
                        app.config["INSIGHTS_RETENTION_DAYS"])
    capture.install(app)
