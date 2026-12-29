"""HomeMade Pi: a self-hosted smart home dashboard."""
import mimetypes
from pathlib import Path

from flask import Flask

from . import auth, telemetry
from .config import load_config, own_secret_key
from .routes import register_routes


def create_app(overrides: dict | None = None) -> Flask:
    """Build the app from environment variables, with optional overrides (used by the tests)."""
    # Browsers refuse JavaScript modules served as text/plain, which is what some
    # Windows machines have registered for .js files.
    mimetypes.add_type("text/javascript", ".js")

    app = Flask(__name__)
    app.config.from_mapping(load_config())
    app.config.update(overrides or {})
    Path(app.config["DATA_DIR"]).mkdir(parents=True, exist_ok=True)
    app.config["SECRET_KEY"] = app.config["SECRET_KEY"] or own_secret_key(app.config["DATA_DIR"])

    telemetry.install(app)  # first, so requests turned away by auth are timed too
    auth.install(app)
    register_routes(app)
    return app
