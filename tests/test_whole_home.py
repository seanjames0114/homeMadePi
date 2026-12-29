"""Modes, floor plan layout, suggested routines, phone alerts, routine editing and remote access."""
import base64
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from test_home import admin, app, home  # noqa: F401  (the same small fake home)

from homemadepi import auth, config
from homemadepi.services import alerts, approved_devices, push, remote_access, suggestions


def action(service, entity_id, **data):
    return {"action": service, "target": {"entity_id": entity_id}, "data": data}


# ── Modes ─────────────────────────────────────────────────────────────────────
def test_a_mode_sets_every_device_and_reports_failures(admin, home):
    home.states["switch.oven"] = ("unavailable", {"friendly_name": "Oven"}, "Kitchen")
    actions = [action("light.turn_off", "light.lamp"), action("switch.turn_off", "switch.oven"), action("lock.lock", "lock.bedroom")]
    assert admin.put("/api/home/modes/away", json={"actions": actions, "choices": [{"device": "x"}]}).status_code == 200
    reply = admin.post("/api/home/modes/away/use", headers={"X-Person": "Alex"}).json
    assert sorted(service for service, _ in home.did) == ["light/turn_off", "lock/lock"]
    assert reply["changed"] == 2 and "Oven isn't responding" in reply["failed"][0]
    overview = admin.get("/api/home/modes").json
    assert overview["current"] == "away" and [mode["ready"] for mode in overview["modes"]] == [False, True, False]
    mine = [entry for entry in admin.get("/api/history").json if entry["source"] == "Away mode"]
    assert len(mine) == 2 and {entry["who"] for entry in mine} == {"Alex"}


def test_steps_for_one_device_keep_their_order(admin, home):
    steps = [action("humidifier.turn_on", "humidifier.h"), action("humidifier.set_humidity", "humidifier.h", humidity=50)]
    admin.put("/api/home/modes/night", json={"actions": steps, "choices": []})
    admin.post("/api/home/modes/night/use")
    assert [service for service, _ in home.did] == ["humidifier/turn_on", "humidifier/set_humidity"]


@pytest.mark.parametrize("mode, actions, status", [
    ("party", [], 400), ("away", "x", 400), ("away", [{"action": "light.turn_off"}], 400),
    ("away", [{"action": "../x", "target": {"entity_id": "light.a"}}], 400),
])
def test_bad_modes_are_refused(admin, mode, actions, status):
    assert admin.put(f"/api/home/modes/{mode}", json={"actions": actions, "choices": []}).status_code == status


def test_only_admins_change_the_home(app, sign_in):
    guest = sign_in(app, "guest")
    assert guest.get("/api/home/modes").status_code == 200
    for method, path in [("post", "/api/home/modes/away/use"), ("put", "/api/home/floor-plan"), ("get", "/api/alerts"),
                         ("post", "/api/alerts/devices"), ("get", "/api/home/suggestions"), ("get", "/api/setup/remote-access")]:
        assert getattr(guest, method)(path, json={} if method != "get" else None).status_code == 403, path


# ── Floor plan ────────────────────────────────────────────────────────────────
def test_floor_plan_is_saved_and_checked(admin):
    plan = {"Bedroom": {"x": 0, "y": 0, "w": 6, "h": 4}}
    assert admin.get("/api/home/floor-plan").json == {}
    assert admin.put("/api/home/floor-plan", json=plan).status_code == 200
    assert admin.get("/api/home/floor-plan").json == plan
    for bad in ({"x": 8, "y": 0, "w": 6, "h": 4}, {"x": 0, "y": 0, "w": "6", "h": 4}, {"x": 0, "y": -1, "w": 1, "h": 1}, {}):
        assert admin.put("/api/home/floor-plan", json={"Bedroom": bad}).status_code == 400


# ── Suggested routines ────────────────────────────────────────────────────────
def night(days_ago, hour, minute, state, entity="light.lamp", **more):
    when = (datetime.now().astimezone() - timedelta(days=days_ago)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return {"entity_id": entity, "name": "Lamp", "state": state, "when": when.isoformat(), **more}


def habit_rows(times, **more):
    return [row for day, (hour, minute) in enumerate(times, start=1) for row in (night(day, 12, 0, "on", **more), night(day, hour, minute, "off", **more))]


def in_order(rows):
    return sorted(rows, key=lambda row: row["when"])


def test_a_habit_is_noticed():
    found = suggestions.find_habits(in_order(habit_rows([(22, 5), (22, 20), (21, 55), (22, 10), (22, 15)])))
    off = next(habit for habit in found if habit["state"] == "off")
    assert (off["service"], off["at"], off["days_done"], off["days_total"]) == ("light.turn_off", "22:15", 5, 5)


def test_a_habit_around_midnight_is_noticed():
    rows = []
    for day, (hour, minute) in enumerate([(23, 50), (0, 5), (23, 55), (0, 10), (23, 45)]):
        rows += [night(day * 2 + 2, 12, 0, "on"), night(day * 2 + (1 if hour == 0 else 2), hour, minute, "off")]
    off = [habit for habit in suggestions.find_habits(in_order(rows)) if habit["state"] == "off"]
    assert off and off[0]["at"] in ("23:45", "00:00")


@pytest.mark.parametrize("rows", [
    habit_rows([(8, 0), (12, 30), (17, 0), (20, 0), (23, 0)]),  # no pattern in when it goes off
    habit_rows([(22, 5), (22, 20)]),  # too few days
    habit_rows([(22, 5), (22, 20), (21, 55), (22, 10), (22, 15)], context_domain="automation"),  # already a routine
])
def test_other_things_are_not_habits(rows):
    assert not [habit for habit in suggestions.find_habits(in_order(rows)) if habit["state"] == "off"]


def test_unlocking_is_never_suggested():
    rows = [row for day in range(1, 7) for row in (night(day, 8, 0, "unlocked", "lock.d"), night(day, 22, 0, "locked", "lock.d"))]
    assert {habit["service"] for habit in suggestions.find_habits(in_order(rows))} == {"lock.lock"}


def test_suggestions_can_be_dismissed(admin, home):
    suggestions.clear_cache()
    home.logbook = in_order(habit_rows([(22, 5), (22, 20), (21, 55), (22, 10), (22, 15)]))
    found = admin.get("/api/home/suggestions").json
    assert found
    for habit in found:
        admin.post("/api/home/suggestions/dismiss", json={"key": habit["key"]})
    assert admin.get("/api/home/suggestions").json == []
    suggestions.clear_cache()


# ── Phone alerts ──────────────────────────────────────────────────────────────
def subscription(endpoint="https://web.push.apple.com/secret-token"):
    public = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    encode = lambda data: base64.urlsafe_b64encode(data).rstrip(b"=").decode()  # noqa: E731
    return {"endpoint": endpoint, "keys": {"p256dh": encode(public), "auth": encode(b"0123456789abcdef")}}


def sign_up(client, **kwargs):
    return client.post("/api/alerts/devices", json={"name": "My phone", "subscription": subscription(**kwargs)})


def test_signing_up_and_sending_a_test(admin, outgoing, home):
    device_id = sign_up(admin).json["id"]
    listed = admin.get("/api/alerts").json
    assert listed["devices"][0]["name"] == "My phone" and "secret-token" not in json.dumps(listed)
    outgoing.reply = (201, b"")
    assert admin.post(f"/api/alerts/devices/{device_id}/test").status_code == 200
    sent = outgoing.calls[-1]
    assert sent.url == "https://web.push.apple.com/secret-token" and b"Alerts are on" not in sent.body  # encrypted
    assert sent.headers["authorization"].startswith("vapid t=")
    outgoing.reply = (410, b"")  # the phone has unsubscribed
    assert admin.post(f"/api/alerts/devices/{device_id}/test").status_code == 502
    assert admin.get("/api/alerts").json["devices"] == []


@pytest.mark.parametrize("endpoint", ["http://web.push.apple.com/x", "https://192.168.1.1/x", "https://evil-push.apple.com.example/x",
                                      "https://notpush.apple.com/x"])
def test_alerts_only_go_to_real_push_services(admin, endpoint):
    assert sign_up(admin, endpoint=endpoint).status_code == 400


@pytest.fixture
def watch(app, monkeypatch, home):
    """Runs a check at a given minute, and lists the titles sent."""
    sent, clock = [], SimpleNamespace(now=datetime(2026, 6, 1, 12, 0).timestamp())
    monkeypatch.setattr(push, "list_devices", lambda: [{"id": "1"}])
    monkeypatch.setattr(push, "send", lambda title, body, **options: sent.append(title) or 1)
    monkeypatch.setattr(alerts, "time", SimpleNamespace(time=lambda: clock.now))
    watcher = alerts.Watcher()

    def run(minutes, start=clock.now):
        clock.now = start + minutes * 60
        sent.clear()
        with app.app_context():
            watcher.check()
        return list(sent)

    return run


def test_offline_devices_alert_once_and_only_after_a_while(watch, home):
    home.states["switch.oven"] = ("unavailable", {"friendly_name": "Oven"}, "Kitchen")
    assert [watch(minute) for minute in (0, 5, 11, 12)] == [[], [], ["Oven: not responding"], []]
    home.states["switch.oven"] = ("off", {"friendly_name": "Oven"}, "Kitchen")
    watch(13), watch(24)  # back for more than ten minutes
    home.states["switch.oven"] = ("unavailable", {"friendly_name": "Oven"}, "Kitchen")
    assert [watch(25), watch(36)] == [[], ["Oven: not responding"]]


def test_ordinary_alerts_wait_for_morning_but_danger_does_not(watch, home):
    home.states["binary_sensor.w"] = ("on", {"friendly_name": "Low water", "device_class": "problem"}, "Bedroom")
    late = 11 * 60  # 11 PM
    assert [watch(late), watch(late + 2)] == [[], []]
    home.states["binary_sensor.s"] = ("on", {"friendly_name": "Smoke alarm", "device_class": "smoke"}, "Hall")
    assert watch(late + 3) == ["Smoke alarm: smoke detected"]
    assert len(watch(19 * 60 + 1)) == 1  # 7 AM


def test_open_doors_alert_at_once_when_away(watch, home, app, admin):
    home.states["lock.bedroom"] = ("unlocked", {"friendly_name": "Bedroom Door"}, "Bedroom")
    assert watch(0) == []
    admin.post("/api/home/modes/away/use")
    assert watch(1) == ["Bedroom Door: unlocked while you are away"]


def test_an_outage_is_one_alert_and_forgets_nothing(watch, home, outgoing):
    home.states["switch.oven"] = ("unavailable", {"friendly_name": "Oven"}, "Kitchen")
    watch(0), watch(11)
    outgoing.reply = (502, b"")
    assert [watch(12), watch(18), watch(19)] == [[], ["Your devices can't be reached"], []]
    outgoing.reply = home
    assert [watch(40), watch(41)] == [[], []]


def test_alert_kinds_can_be_switched_off(watch, home, admin):
    assert admin.put("/api/alerts", json={"kinds": {"offline": False, "x": True}, "quiet_from": 99}).json["settings"]["quiet_from"] == 22
    home.states["switch.oven"] = ("unavailable", {"friendly_name": "Oven"}, "Kitchen")
    assert [watch(0), watch(30)] == [[], []]


def test_nothing_is_checked_without_a_phone(app, home, outgoing):
    with app.app_context():
        alerts.Watcher().check()
    assert outgoing.calls == []


# ── Editing routines ──────────────────────────────────────────────────────────
def test_a_routine_made_here_can_be_edited(admin, home, outgoing):
    sent = {"name": "N", "trigger": [{"trigger": "time", "at": "07:00:00"}], "condition": [], "action": [], "draft": {"name": "N"}}
    routine_id = admin.post("/api/ha/automations/create", json=sent).json["id"]
    home.states["automation.n"] = ("on", {"friendly_name": "N", "id": routine_id}, None)
    assert admin.get("/api/ha/automations").json[0]["can_edit"] is True
    saved = json.loads(next(call.body for call in outgoing.calls if "config/automation" in call.url))
    outgoing.reply = (200, json.dumps({**saved, "id": routine_id}).encode())
    assert admin.get(f"/api/ha/automations/{routine_id}").json == {"name": "N"}
    outgoing.reply = (200, json.dumps({**saved, "actions": [{"action": "light.turn_on"}]}).encode())
    assert admin.get(f"/api/ha/automations/{routine_id}").status_code == 409
    assert admin.get("/api/ha/automations/other").status_code == 404


# ── Away from home ────────────────────────────────────────────────────────────
def test_only_this_machine_may_name_the_visitor(app):
    seen = lambda ip: app.test_request_context(environ_base={"REMOTE_ADDR": ip}, headers={"X-Forwarded-For": "1.1.1.1, 100.64.0.9"})  # noqa: E731
    with seen("192.168.1.50"):
        assert auth.visitor_ip() == "192.168.1.50"


def test_guest_links_stay_on_the_home_network(app, monkeypatch):
    monkeypatch.setattr(approved_devices, "is_approved", lambda token: True)
    away = "https://pi.tail1234.ts.net"
    client = app.test_client()
    with client.session_transaction(base_url=away) as session:
        session["role"] = "admin"
    body = {"name": "Jamie", "rooms": ["Bedroom"], "hours": 4}
    link = client.post("/api/passes", json=body, base_url=away).json["link"]
    assert link.startswith("http://") and ".ts.net" not in link and ":5000/pass/" in link


@pytest.mark.parametrize("network, shared, expected", [
    ({"BackendState": "NeedsLogin"}, {}, {"state": "signed_out"}),
    ({"BackendState": "Running", "Self": {"DNSName": "pi.t.ts.net."}}, {}, {"state": "not_shared"}),
    # Pointed at the home entrance, which would skip the check for approved devices
    ({"BackendState": "Running", "Self": {"DNSName": "pi.t.ts.net."}}, {"Web": {"pi.t.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:5000"}}}},
                                                                        "AllowFunnel": {"pi.t.ts.net:443": True}}, {"state": "not_shared"}),
    ({"BackendState": "Running", "Self": {"DNSName": "pi.t.ts.net."}}, {"Web": {"pi.t.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:5001"}}}}, "AllowFunnel": {"pi.t.ts.net:443": True}}, {"state": "ready", "url": "https://pi.t.ts.net"}),
])
def test_remote_access_status(app, monkeypatch, network, shared, expected):
    monkeypatch.setattr(remote_access.shutil, "which", lambda name: "/usr/bin/tailscale")
    monkeypatch.setattr(remote_access, "_ask", lambda *args: network if args == ("status",) else shared)
    with app.app_context():
        assert remote_access.status() == expected


def test_wall_and_service_worker(admin, app):
    assert admin.get("/wall").status_code == 200
    assert app.test_client().get("/wall").status_code == 302
    worker = app.test_client().get("/sw.js")
    assert worker.status_code == 200 and "javascript" in worker.content_type


def test_the_example_secret_key_is_never_used(monkeypatch):
    # Earlier versions of .env.example had this one, so copies of it are still around
    monkeypatch.setenv("SECRET_KEY", config.EXAMPLE_SECRET_KEY)
    assert config.load_config()["SECRET_KEY"] == ""
    monkeypatch.setenv("SECRET_KEY", "my-own")
    assert config.load_config()["SECRET_KEY"] == "my-own"
