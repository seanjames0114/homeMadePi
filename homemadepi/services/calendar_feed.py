"""Upcoming events from an iCal feed (Google, iCloud, Outlook and others)."""
from datetime import date, datetime, timedelta

import requests
from flask import current_app

try:
    from icalendar import Calendar
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

DAYS_AHEAD = 14
MAX_EVENTS = 30


def upcoming_events() -> list[dict]:
    response = requests.get(current_app.config["ICAL_URL"], timeout=10)
    return parse_events(response.content, datetime.now())


def parse_events(feed: bytes, now: datetime) -> list[dict]:
    limit = now + timedelta(days=DAYS_AHEAD)
    events = []
    for component in Calendar.from_ical(feed).walk():
        start = component.get("DTSTART")
        if component.name != "VEVENT" or not start:
            continue
        when = start.dt
        all_day = isinstance(when, date) and not isinstance(when, datetime)
        if all_day:
            when = datetime(when.year, when.month, when.day)
        elif when.tzinfo:
            when = when.astimezone().replace(tzinfo=None)  # to the Pi's local time
        upcoming = when.date() >= now.date() if all_day else when >= now
        if upcoming and when <= limit:
            events.append({
                "summary": str(component.get("SUMMARY", "Untitled")),
                "start": when.isoformat(),
                "all_day": all_day,
                "location": str(component.get("LOCATION", "")),
            })
    events.sort(key=lambda event: event["start"])
    return events[:MAX_EVENTS]
