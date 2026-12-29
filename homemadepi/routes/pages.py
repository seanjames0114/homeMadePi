"""The dashboard page itself."""
from flask import Blueprint, current_app, g, render_template, session

from ..services import home_assistant, hue, kasa_plugs
from ..services.assistant import agent

bp = Blueprint("pages", __name__)


@bp.get("/")
def index():
    if g.get("guest_pass"):
        return render_template("guest.html", guest_pass=g.guest_pass)
    return render_template("index.html", client_config=_client_config())


@bp.get("/wall")
def wall():
    """A big, always-on screen for a tablet on the wall."""
    return render_template("wall.html", client_config=_client_config())


def _client_config() -> dict:
    """What the browser needs to know about the setup. Sent to every visitor, so no secrets here."""
    return {
        "isAdmin": session.get("role") == "admin",
        "aiConfigured": agent.is_configured(),
        "haConfigured": home_assistant.is_configured(),
        "hueConfigured": hue.is_configured(),
        "kasaAvailable": kasa_plugs.AVAILABLE,
        "spotifyConfigured": bool(current_app.config["SPOTIFY_CLIENT_ID"] and current_app.config["SPOTIFY_CLIENT_SECRET"]),
    }
