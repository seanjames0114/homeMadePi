"""Web routes, one blueprint per area. They check the request and hand the work to services."""
from flask import Flask

from . import (
    alerts,
    auth,
    calendar,
    chat,
    devices,
    history,
    home,
    home_assistant,
    hue,
    insights,
    kasa,
    lists,
    network,
    pages,
    passes,
    pihole,
    setup,
    spotify,
    system,
    weather,
)

_MODULES = (alerts, auth, calendar, chat, devices, history, home, home_assistant, hue, insights, kasa, lists, network,
            pages, passes, pihole, setup, spotify, system, weather)


def register_routes(app: Flask) -> None:
    for module in _MODULES:
        app.register_blueprint(module.bp)
