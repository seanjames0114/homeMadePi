"""The Settings page, the first visit, and who gets in from outside the home."""
import json
import os
import time
from urllib.parse import parse_qs, urlparse

import pytest
from dotenv import dotenv_values

from homemadepi import auth, server
from homemadepi.services import approved_devices, remote_access, settings, spotify

ADDRESS = "https://pi.t.ts.net"
NAMES = [name for names in settings.GROUPS.values() for name in names] + ["ADMIN_PASSWORD", "SECRET_KEY", "HA_TOKEN", "HOME_ASSISTANT_URL", "HUE_USERNAME"]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in NAMES:
        monkeypatch.setenv(name, "")  # put back afterwards
    monkeypatch.setattr("homemadepi.routes.auth.time.sleep", lambda seconds: None)
    monkeypatch.setattr(remote_access, "status", lambda: {"state": "ready", "url": ADDRESS})
    approved_devices._code.clear()


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def admin(app, sign_in):
    return sign_in(app)


def save(client, group, **values):
    return client.put(f"/api/setup/settings/{group}", json=values)


# ── Settings ──────────────────────────────────────────────────────────────────
def test_a_key_is_checked_saved_and_never_shown_again(admin, app, outgoing, tmp_path):
    key = "sk-ant-api03-abcdef_123456"
    outgoing.reply = (401, b"{}")
    assert "rejected" in save(admin, "assistant", ANTHROPIC_API_KEY=key).json["error"]
    assert app.config["ANTHROPIC_API_KEY"] == "" and not (tmp_path / ".env").exists()
    outgoing.reply = (200, b"{}")
    reply = save(admin, "assistant", ANTHROPIC_API_KEY=f" {key} ")
    assert reply.json["groups"]["assistant"]["ready"] and key not in reply.text + admin.get("/api/setup/settings").text
    assert app.config["ANTHROPIC_API_KEY"] == dotenv_values(tmp_path / ".env")["ANTHROPIC_API_KEY"] == key
    assert all("/messages" not in call.url for call in outgoing.calls)  # no tokens used
    assert not admin.delete("/api/setup/settings/assistant").json["groups"]["assistant"]["ready"]
    assert app.config["ANTHROPIC_API_KEY"] == ""


def test_a_blank_secret_keeps_the_saved_one(admin, app):
    save(admin, "pihole", PIHOLE_HOST="pi.hole/admin/", PIHOLE_API_TOKEN="secret one")
    save(admin, "pihole", PIHOLE_HOST="http://192.168.1.2", PIHOLE_API_TOKEN="")
    assert (app.config["PIHOLE_HOST"], app.config["PIHOLE_API_TOKEN"]) == ("http://192.168.1.2", "secret one")


@pytest.mark.parametrize("password", ["it's a #1 \"pass\" $HOME", "  spaces  ", "ünïcode-påss", "a=b;c&d|e`f`"])
def test_odd_passwords_survive_a_restart(admin, app, tmp_path, password):
    assert admin.post("/api/setup/password", json={"current": "admin-password", "new": password}).status_code == 200
    assert app.config["ADMIN_PASSWORD"] == password == dotenv_values(tmp_path / ".env", encoding="utf-8")["ADMIN_PASSWORD"]


@pytest.mark.parametrize("group, values", [
    ("assistant", {"ANTHROPIC_API_KEY": "nope"}), ("calendar", {"ICAL_URL": "file:///etc/passwd"}), ("spotify", {"SPOTIFY_CLIENT_ID": "x"}),
    ("pihole", {"PIHOLE_HOST": "http://a b", "PIHOLE_API_TOKEN": "x"}), ("pihole", {"PIHOLE_HOST": "http://a", "PIHOLE_API_TOKEN": "x\nADMIN_PASSWORD=y"}),
    ("hue", {"HUE_BRIDGE_IP": "evil.example/"}), ("kasa", {"KASA_HOSTS": "a"}), ("guests", {"GUEST_PASSWORD": "short"}),
    ("guests", {"GUEST_PASSWORD": "admin-password"}), ("guests", {"GUEST_PASSWORD": "abc${HA_TOKEN}"}), ("nothing", {}),
])
def test_bad_settings_are_not_saved(admin, tmp_path, group, values):
    reply = save(admin, group, **values)
    assert reply.status_code == 400 and " " in reply.json["error"]
    assert not (tmp_path / ".env").exists()


def test_a_calendar_link_is_checked(admin, app, outgoing):
    outgoing.reply = (200, b"<html>")
    assert save(admin, "calendar", ICAL_URL="https://c.test/x").status_code == 400
    outgoing.reply = (200, b"BEGIN:VCALENDAR")
    assert save(admin, "calendar", ICAL_URL="webcal://c.test/secret.ics").status_code == 200
    assert app.config["ICAL_URL"] == "https://c.test/secret.ics"


def test_changing_the_password_signs_out_everyone_else(admin, app, sign_in):
    other = sign_in(app)
    assert admin.post("/api/setup/password", json={"current": "wrong", "new": "long enough"}).status_code == 400
    assert other.get("/api/setup/settings").status_code == 200
    assert admin.post("/api/setup/password", json={"current": "admin-password", "new": "long enough"}).status_code == 200
    assert admin.post("/api/setup/password", json={"current": "long enough", "new": "x"}).status_code == 400  # still signed in here
    assert other.get("/api/setup/settings").status_code == 401


def test_guests_cannot_see_or_change_settings(app, sign_in):
    guest = sign_in(app, "guest")
    assert guest.get("/api/setup/settings").status_code == guest.get("/api/devices").status_code == 403
    assert save(guest, "guests", GUEST_PASSWORD="new-password").status_code == 403
    assert guest.post("/api/setup/password", json={}).status_code == guest.post("/api/devices/code").status_code == 403


def test_the_first_visit_chooses_a_password(make_app, tmp_path):
    app = make_app(ADMIN_PASSWORD="")
    client = app.test_client()
    assert b"Choose a password" in client.get("/login").data
    assert b"match" in client.post("/login", data={"password": "long enough", "again": "other"}).data
    assert client.post("/login", data={"password": "long enough", "again": "long enough"}).headers["Location"] == "/"
    assert client.get("/api/setup/settings").status_code == 200
    stranger = app.test_client()
    assert stranger.post("/login", data={"password": "another one", "again": "another one"}).status_code == 200
    assert app.config["ADMIN_PASSWORD"] == "long enough"


def test_the_apps_own_key_survives_a_restart(make_app, sign_in):
    first, second = make_app(SECRET_KEY=""), make_app(SECRET_KEY="")
    assert first.config["SECRET_KEY"] == second.config["SECRET_KEY"] != ""


# ── From outside ──────────────────────────────────────────────────────────────
class Outside:
    """A browser somewhere on the internet."""

    def __init__(self, app):
        self.client = app.test_client()
        self.extra = {"base_url": ADDRESS, "environ_overrides": {auth.OUTSIDE: True}}

    def __getattr__(self, method):
        return lambda path, **kwargs: getattr(self.client, method)(path, **{**self.extra, **kwargs})


def test_strangers_see_nothing_but_the_approval_page(app):
    stranger = Outside(app)
    for rule in app.url_map.iter_rules():
        path = rule.rule.replace("<path:filename>", "css/login.css")
        path = "/".join("1" if part.startswith("<") else part for part in path.split("/"))
        if path in ("/approve", "/static/css/login.css"):
            continue
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            reply = stranger.open(path, method=method, json={})
            assert reply.status_code == (403 if path.startswith("/api/") else 302), f"{method} {path}"
            assert path.startswith("/api/") or reply.headers["Location"] == "/approve"
    assert stranger.get("/approve").status_code == 200


def test_the_right_password_is_not_enough(app):
    stranger = Outside(app)
    assert stranger.post("/login", data={"password": "admin-password"}).headers["Location"] == "/approve"


def test_an_approved_phone_still_needs_the_password(admin, app):
    made = admin.post("/api/devices/code").json
    assert "<svg" in made["qr"]
    phone = Outside(app)
    assert phone.post("/approve", data={"code": "AAAA-AAAA"}).status_code == 403
    reply = phone.post("/approve", data={"code": made["code"].lower().replace("-", " ")}, headers={"User-Agent": "Mozilla (iPhone)"})
    cookie = reply.headers["Set-Cookie"]
    assert reply.status_code == 302 and all(flag in cookie for flag in ("Secure", "HttpOnly", "SameSite=Lax"))
    assert phone.get("/api/devices").status_code == 401
    phone.post("/login", data={"password": "admin-password"})
    listed = phone.get("/api/devices").json
    assert listed["at_home"] is False and listed["devices"][0]["name"] == "iPhone" and "token" not in json.dumps(listed)
    assert phone.post("/api/devices/code").status_code == 403  # only from home
    admin.delete(f"/api/devices/{listed['devices'][0]['id']}")
    assert phone.get("/api/devices").json == {"error": "device_not_approved"}  # shut out at once


def test_codes_run_out(admin, app, monkeypatch):
    code = admin.post("/api/devices/code").json["code"]
    assert [Outside(app).post("/approve", data={"code": code}).status_code for _ in range(4)] == [302, 302, 302, 403]
    auth._login_failures.clear()
    code = admin.post("/api/devices/code").json["code"]
    later = time.time() + approved_devices.CODE_SECS + 1
    monkeypatch.setattr(approved_devices.time, "time", lambda: later)
    assert Outside(app).post("/approve", data={"code": code}).status_code == 403


def test_guessing_codes_is_stopped(admin, app):
    code = admin.post("/api/devices/code").json["code"]
    stranger = Outside(app)
    assert [stranger.post("/approve", data={"code": "x"}).status_code for _ in range(6)] == [403] * 5 + [429]
    for number in range(approved_devices.MAX_WRONG):  # many addresses at once
        Outside(app).post("/approve", data={"code": "x"}, environ_overrides={auth.OUTSIDE: True, "REMOTE_ADDR": f"9.9.9.{number}"})
    assert Outside(app).post("/approve", data={"code": code}, environ_overrides={auth.OUTSIDE: True, "REMOTE_ADDR": "8.8.8.8"}).status_code == 403


def test_the_outside_entrance_marks_every_request(app):
    seen = {}
    marked = server.outside_entrance(lambda environ, start_response: seen.update(environ) or [])
    marked({}, None)
    assert seen[auth.OUTSIDE] is True
    # Even if the address is pointed at the home entrance by mistake
    assert app.test_client().get("/login", base_url=ADDRESS).headers["Location"] == "/approve"


def test_nobody_outside_can_choose_the_first_password(make_app):
    app = make_app(ADMIN_PASSWORD="")
    code = approved_devices.new_code()
    phone = Outside(app)
    phone.post("/approve", data={"code": code})
    assert phone.post("/login", data={"password": "long enough", "again": "long enough"}).status_code == 403
    assert app.config["ADMIN_PASSWORD"] == "" and not os.environ["ADMIN_PASSWORD"]


def test_spotify_returns_through_the_outside_address_once(admin, app, outgoing):
    outgoing.reply = (200, b'{"access_token": "a", "refresh_token": "r", "expires_in": 3600}')
    page = admin.get("/api/spotify/auth").headers["Location"]
    asked = parse_qs(urlparse(page).query)
    assert asked["redirect_uri"] == [f"{ADDRESS}/api/spotify/callback"]
    reply = {"code": "c", "state": asked["state"][0]}
    laptop = Outside(app)  # at home, but Spotify sends it to the outside address, where it isn't approved
    assert laptop.get("/api/spotify/callback", query_string={**reply, "state": "guess"}).status_code == 403
    assert laptop.get("/api/spotify/callback", query_string=reply).headers["Location"] == "http://localhost/#media"
    with app.app_context():
        assert spotify.access_token() == "a"
    assert laptop.get("/api/spotify/callback", query_string=reply).status_code == 403


def test_choosing_a_town_moves_the_weather(admin, app, outgoing):
    places = [{"name": "Springfield", "admin1": state, "country": "United States", "country_code": "US", "latitude": lat, "longitude": -89.6}
              for state, lat in (("Missouri", 37.2), ("Illinois", 39.8))]
    outgoing.reply = (200, json.dumps({"results": places}).encode())
    saved = save(admin, "weather", HOME_PLACE="springfield, illinois").json["groups"]["weather"]
    assert saved["fields"]["HOME_PLACE"]["value"] == "Springfield, Illinois, United States" and app.config["LATITUDE"] == "39.8"
    assert admin.get("/api/weather").json["place"] and "latitude=39.8" in outgoing.calls[-1].url
    assert save(admin, "weather", HOME_PLACE="Springfield, France").status_code == 400
    admin.delete("/api/setup/settings/weather")
    assert (app.config["HOME_PLACE"], app.config["LATITUDE"]) == ("", "40.7128")


def test_pairing_hue_saves_its_key(admin, app, outgoing):
    assert not save(admin, "hue", HUE_BRIDGE_IP="192.168.1.20").json["groups"]["hue"]["ready"]
    outgoing.reply = (200, b'[{"success": {"username": "hue-key"}}]')
    assert admin.post("/api/lights/hue/register").json == {"success": True}
    page = admin.get("/api/setup/settings")
    assert page.json["groups"]["hue"]["ready"] and "hue-key" not in page.text
