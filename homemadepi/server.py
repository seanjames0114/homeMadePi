"""Runs the dashboard. There are two entrances: one for the home network, and one for visitors from outside.

The outside entrance only listens inside this machine. Tailscale Funnel passes internet visitors to it, and
everything that arrives there is marked, so auth.py can insist on an approved device. Each entrance has its own
workers, so strangers can't slow the dashboard down at home.
"""
import threading

from flask import Flask
from waitress import create_server

from . import telemetry
from .auth import OUTSIDE


def outside_entrance(app: Flask):
    def marked(environ, start_response):
        environ[OUTSIDE] = True
        return app(environ, start_response)
    return marked


def run(app: Flask) -> None:
    try:
        # Only the program on this machine is trusted to say who the visitor is.
        outside = create_server(outside_entrance(app), host="127.0.0.1", port=app.config["OUTSIDE_PORT"], threads=4, ident=None,
                                trusted_proxy="127.0.0.1", trusted_proxy_count=1, max_request_body_size=1_000_000,
                                trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"})
        threading.Thread(target=outside.run, name="outside", daemon=True).start()
    except OSError as exc:  # the port is taken. The home side still works
        with app.app_context():
            telemetry.error("Dashboard", f"Access away from home could not start: {exc}", exc)
    print(f"The dashboard is running at http://localhost:{app.config['PORT']}", flush=True)
    create_server(app, host="0.0.0.0", port=app.config["PORT"], threads=8, ident=None).run()
