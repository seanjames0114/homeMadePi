"""Shared fixtures. Tests never read .env, touch data/ or contact a real service."""
import pytest
import requests

from homemadepi import auth, create_app


@pytest.fixture
def make_app(tmp_path):
    def build(**overrides):
        settings = {
            "TESTING": True,
            "DATA_DIR": tmp_path,
            "ENV_FILE": tmp_path / ".env",
            "INSIGHTS_DB": "",
            "ADMIN_PASSWORD": "admin-password",
            "GUEST_PASSWORD": "guest-password",
            "HA_TOKEN": "",
            "HOME_ASSISTANT_URL": "http://ha.test",
            "ANTHROPIC_API_KEY": "",
            "ICAL_URL": "",
        }
        return create_app({**settings, **overrides})

    auth._login_failures.clear()
    return build


@pytest.fixture
def sign_in():
    def client_for(app, role="admin"):
        client = app.test_client()
        with client.session_transaction() as session:
            session["role"] = role
        return client

    return client_for


@pytest.fixture
def admin(make_app, sign_in):
    return sign_in(make_app())


@pytest.fixture(autouse=True)
def outgoing(monkeypatch):
    """Answers every outgoing HTTP call. Set `reply` to choose the answer, or a function of the request; `calls` lists what was sent."""
    class Outgoing:
        calls: list = []
        reply = (200, b"[]")

    fake = Outgoing()
    fake.calls = []

    def send(adapter, request, **kwargs):
        fake.calls.append(request)
        response = requests.Response()
        response.status_code, response._content = fake.reply(request) if callable(fake.reply) else fake.reply
        response.url, response.request = request.url, request
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return fake
