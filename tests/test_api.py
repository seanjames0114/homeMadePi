import json
from datetime import datetime

import pytest

from homemadepi.services import calendar_feed, network


def test_list_items_can_be_added_ticked_and_deleted(admin):
    admin.post("/api/list/todo", json={"text": " milk "})
    item = admin.get("/api/list/todo").json["items"][0]
    assert (item["text"], item["done"]) == ("milk", False)

    admin.patch(f"/api/list/todo/{item['id']}", json={"done": True})
    assert admin.get("/api/list/todo").json["items"][0]["done"] is True

    admin.delete(f"/api/list/todo/{item['id']}")
    assert admin.get("/api/list/todo").json["items"] == []


def test_unknown_list_is_refused(admin):
    assert admin.get("/api/list/secrets").status_code == 400


@pytest.mark.parametrize("host, valid", [("192.168.1.1", True), ("pi.hole", True), ("-f", False), ("a; rm", False)])
def test_uptime_hosts_must_be_plain_addresses(host, valid):
    assert network.is_valid_host(host) is valid


def test_home_assistant_states_hide_internal_entities(make_app, sign_in, outgoing):
    outgoing.reply = (200, json.dumps([{"entity_id": "light.a", "state": "on"}, {"entity_id": "sun.sun"}]).encode())
    states = sign_in(make_app(HA_TOKEN="token")).get("/api/ha/states").json
    assert [state["entity_id"] for state in states] == ["light.a"]


def test_devices_show_everything_and_software_does_not(make_app, sign_in, outgoing):
    lamp = {"id": "1", "name": "Lamp", "area": "Office", "service": False}
    sun = {"id": "2", "name": "Sun", "area": None, "service": True}
    devices = {"light.lamp": lamp, "newthing.lamp": lamp, "sensor.sun_dawn": sun, "light.hue_room": sun}

    def reply(request):
        if request.url.endswith("/template"):
            return 200, json.dumps(devices).encode()
        return 200, json.dumps([{"entity_id": name, "state": "on"} for name in [*devices, "scene.movie", "sun.sun"]]).encode()

    outgoing.reply = reply
    states = sign_in(make_app(HA_TOKEN="token")).get("/api/ha/states").json
    assert {state["entity_id"]: state["device"] for state in states} == {
        "light.lamp": lamp, "newthing.lamp": lamp, "light.hue_room": sun, "scene.movie": None}


def test_home_assistant_service_call(make_app, sign_in, outgoing):
    client = sign_in(make_app(HA_TOKEN="token"))
    client.post("/api/ha/service", json={"domain": "light", "service": "turn_on", "data": {"entity_id": "light.a"}})
    request = outgoing.calls[-1]
    assert request.url == "http://ha.test/api/services/light/turn_on"
    assert request.headers["Authorization"] == "Bearer token"
    assert json.loads(request.body) == {"entity_id": "light.a"}


def test_calendar_keeps_only_the_next_two_weeks():
    def event(summary, day):
        return f"BEGIN:VEVENT\r\nUID:{summary}\r\nSUMMARY:{summary}\r\nDTSTART;VALUE=DATE:{day}\r\nEND:VEVENT\r\n"

    feed = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\n" + event("later", "20260109") + event("today", "20260105")
            + event("past", "20260104") + event("too far", "20260201") + "END:VCALENDAR\r\n")
    events = calendar_feed.parse_events(feed.encode(), datetime(2026, 1, 5, 12))
    assert [e["summary"] for e in events] == ["today", "later"]


def test_api_errors_are_json(admin):
    response = admin.get("/api/nothing-here")
    assert response.status_code == 404 and "error" in response.json
