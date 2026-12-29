"""History and undo, guest passes, assistant confirmations and first-time setup, against a small fake home."""
import json
import re
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as Block

import anthropic
import pytest
import requests

from homemadepi.services import device_control, guest_passes
from homemadepi.services.assistant import confirmations


class Home:
    """A pretend Home Assistant. `did` lists the services it was asked to run."""

    def __init__(self):
        self.did, self.logbook = [], []
        self.states = {
            "light.lamp": ("on", {"friendly_name": "Lamp", "brightness": 128}, "Bedroom"),
            "humidifier.h": ("on", {"friendly_name": "Humidifier", "humidity": 45, "mode": "auto"}, "Bedroom"),
            "lock.bedroom": ("locked", {"friendly_name": "Bedroom Door"}, "Bedroom"),
            "button.reset": ("unknown", {"friendly_name": "Factory Reset"}, "Bedroom"),
            "switch.oven": ("off", {"friendly_name": "Oven"}, "Kitchen"),
            "climate.t": ("heat", {"friendly_name": "Thermostat", "temperature": 68}, None),
        }

    def state(self, entity_id):
        state, attributes, _ = self.states[entity_id]
        return {"entity_id": entity_id, "state": state, "attributes": attributes}

    def __call__(self, request):
        path = request.url.split("/api/", 1)[1]
        if path == "states":
            result = [self.state(entity_id) for entity_id in self.states]
        elif path == "template":
            result = {entity_id: {"id": entity_id, "name": attributes["friendly_name"], "area": area, "service": False}
                      for entity_id, (_, attributes, area) in self.states.items()}
        elif path.startswith("states/"):
            entity_id = path.split("/")[1]
            if entity_id not in self.states:
                return 404, b"{}"
            result = self.state(entity_id)
        elif path.startswith("logbook/"):
            result = self.logbook
        elif path.startswith("services/"):
            self.did.append((path.removeprefix("services/"), json.loads(request.body)))
            result = []
        else:
            result = {}
        return 200, json.dumps(result).encode()


@pytest.fixture
def home(outgoing):
    outgoing.reply = Home()
    return outgoing.reply


@pytest.fixture
def app(make_app, home):
    return make_app(HA_TOKEN="token", ANTHROPIC_API_KEY="key")


@pytest.fixture
def admin(app, sign_in):
    return sign_in(app)


def use(client, domain, service, **data):
    return client.post("/api/ha/service", json={"domain": domain, "service": service, "data": data},
                       headers={"X-Person": "Alex%20B"})


# ── History ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("domain, service, data, undone_by", [
    ("light", "turn_off", {"entity_id": "light.lamp"}, ("light/turn_on", {"entity_id": "light.lamp", "brightness_pct": 50})),
    ("switch", "turn_on", {"entity_id": "switch.oven"}, ("switch/turn_off", {"entity_id": "switch.oven"})),
    ("humidifier", "set_humidity", {"entity_id": "humidifier.h", "humidity": 60}, ("humidifier/set_humidity", {"entity_id": "humidifier.h", "humidity": 45})),
    ("climate", "set_temperature", {"entity_id": "climate.t", "temperature": 72}, ("climate/set_temperature", {"entity_id": "climate.t", "temperature": 68})),
    ("lock", "unlock", {"entity_id": "lock.bedroom"}, ("lock/lock", {"entity_id": "lock.bedroom"})),
])
def test_undo_puts_a_device_back(admin, home, domain, service, data, undone_by):
    use(admin, domain, service, **data)
    change = admin.get("/api/history").json[0]
    assert (change["who"], change["can_undo"]) == ("Alex B", True)
    assert admin.post(f"/api/history/{change['id']}/undo").status_code == 200
    assert home.did[-1] == undone_by
    assert admin.post(f"/api/history/{change['id']}/undo").status_code == 409


def test_an_offline_device_is_never_reported_as_changed(admin, home):
    home.states["switch.oven"] = ("unavailable", {"friendly_name": "Oven"}, "Kitchen")
    reply = use(admin, "switch", "turn_on", entity_id="switch.oven")
    assert reply.status_code == 503 and "Oven isn't responding" in reply.json["error"]
    assert home.did == []


@pytest.mark.parametrize("problem, text", [
    ((500, b"Server got itself in trouble"), "Oven didn't accept that."),
    (requests.ReadTimeout("HTTPConnectionPool"), "Oven didn't answer in time. It may be offline."),
    (requests.ConnectionError("HTTPConnectionPool"), "Home Assistant can't be reached."),
])
def test_failures_are_explained_in_plain_words(admin, home, outgoing, problem, text):
    def reply(request):
        if "/services/" not in request.url:
            return home(request)
        if isinstance(problem, Exception):
            raise problem
        return problem

    outgoing.reply = reply
    assert use(admin, "switch", "turn_on", entity_id="switch.oven").json["error"] == text


def test_a_change_that_changed_nothing_has_no_undo(admin):
    use(admin, "humidifier", "turn_on", entity_id="humidifier.h")
    assert admin.get("/api/history").json[0]["can_undo"] is False


def test_repeated_adjustments_are_one_change(admin, home):
    use(admin, "humidifier", "set_humidity", entity_id="humidifier.h", humidity=50)
    home.states["humidifier.h"][1]["humidity"] = 50
    use(admin, "humidifier", "set_humidity", entity_id="humidifier.h", humidity=55)
    (change,) = admin.get("/api/history").json
    assert change["text"] == "Humidity set to 55%"
    admin.post(f"/api/history/{change['id']}/undo")
    assert home.did[-1][1]["humidity"] == 45


def test_changes_from_elsewhere_are_explained_once(admin, home):
    use(admin, "humidifier", "turn_off", entity_id="humidifier.h")
    now = datetime.now(timezone.utc)

    def row(minutes, state, **more):
        return {"entity_id": "humidifier.h", "name": "Humidifier", "state": state,
                "when": (now - timedelta(minutes=minutes)).isoformat(), **more}

    home.logbook = [row(30, "on", context_domain="automation", context_name="Evening"), row(20, "off"),
                    row(10, "on", context_user_id="u"), row(0, "off", context_user_id="u"),  # the last is ours
                    {"entity_id": "sensor.sun", "name": "Sun", "state": "1", "when": now.isoformat()}]
    assert [change["who"] for change in admin.get("/api/history").json] == [
        "Alex B", "Someone, using Home Assistant", "By itself, or at the device", "Routine: Evening"]


def test_history_is_for_admins(app, sign_in):
    assert sign_in(app, "guest").get("/api/history").status_code == 403


# ── Guest passes ──────────────────────────────────────────────────────────────
@pytest.fixture
def give_pass(app, admin):
    """Creates a pass and returns the client of someone who opened its link."""
    def give(**options):
        reply = admin.post("/api/passes", json={"name": "Jamie", "rooms": ["Bedroom"], "hours": 4, **options}).json
        assert "<svg" in reply["qr"]
        client = app.test_client()
        client.pass_id = reply["id"]
        client.token = reply["link"].rsplit("/", 1)[1]
        assert client.get(f"/pass/{client.token}").status_code == 302
        return client
    return give


def test_a_guest_sees_and_controls_only_their_rooms(give_pass, home, admin):
    guest = give_pass()
    assert "Jamie" in guest.get("/").get_data(as_text=True)
    assert {state["entity_id"] for state in guest.get("/api/ha/states").json} == {"light.lamp", "humidifier.h"}
    assert use(guest, "light", "turn_off", entity_id="light.lamp").status_code == 200
    change = admin.get("/api/history").json[0]
    assert (change["who"], change["source"]) == ("Jamie", "Guest pass")  # not the name the browser claimed


@pytest.mark.parametrize("domain, service, data", [
    ("switch", "turn_on", {"entity_id": "switch.oven"}),                          # another room
    ("lock", "unlock", {"entity_id": "lock.bedroom"}),                            # a door
    ("button", "press", {"entity_id": "button.reset"}),
    ("homeassistant", "turn_on", {"entity_id": "light.lamp"}),                    # a service that reaches anything
    ("light", "turn_on", {"entity_id": "switch.oven"}),
    ("light", "turn_on", {"entity_id": ["light.lamp", "switch.oven"]}),
    ("light", "turn_on", {"entity_id": "light.lamp", "area_id": "kitchen"}),      # aiming at a whole room
    ("light", "turn_on", {"entity_id": "all"}),
    ("light", "turn_on", {}),
    ("light", "../../config", {"entity_id": "light.lamp"}),
])
def test_a_guest_cannot_reach_anything_else(give_pass, home, domain, service, data):
    guest = give_pass()
    assert guest.post("/api/ha/service", json={"domain": domain, "service": service, "data": data}).status_code == 403
    assert home.did == []


def test_doors_can_be_included(give_pass, home):
    assert use(give_pass(doors=True), "lock", "unlock", entity_id="lock.bedroom").status_code == 200


def test_every_other_address_is_closed_to_guests(give_pass, app):
    guest = give_pass()
    allowed = {"/", "/api/ha/states", "/logout", "/login", "/api/ha/service", "/sw.js", "/approve"}
    for rule in app.url_map.iter_rules():
        path = re.sub(r"<[^>]+>", "1", rule.rule)
        if path in allowed or path.startswith(("/static", "/pass/")):
            continue
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            assert guest.open(path, method=method, json={}).status_code == 403, f"{method} {path}"


def test_a_pass_stops_when_it_ends_or_is_revoked(give_pass, admin, monkeypatch):
    revoked, expired = give_pass(), give_pass()
    admin.delete(f"/api/passes/{revoked.pass_id}")
    assert revoked.get("/api/ha/states").status_code == 401
    assert revoked.get(f"/pass/{revoked.token}").status_code == 403
    later = time.time() + 5 * 3600
    monkeypatch.setattr(guest_passes.time, "time", lambda: later)
    assert expired.get("/api/ha/states").status_code == 401


def test_only_admins_make_passes_and_the_token_is_not_kept(give_pass, admin, app, sign_in, tmp_path):
    guest = give_pass()
    assert guest.token not in (tmp_path / "guest_passes.json").read_text()
    assert "token_hash" not in admin.get("/api/passes").json[0]
    body = {"name": "x", "rooms": ["Kitchen"], "hours": 1}
    assert sign_in(app, "guest").post("/api/passes", json=body).status_code == 403
    assert guest.post("/api/passes", json=body).status_code == 403
    assert admin.post("/api/passes", json={**body, "hours": 10_000}).status_code == 400
    assert admin.post("/api/passes", json={**body, "rooms": []}).status_code == 400


def test_guessing_pass_links_gets_locked_out(give_pass, app):
    guest = give_pass()
    stranger = app.test_client()
    for _ in range(5):
        assert stranger.get("/pass/guess").status_code == 403
    assert stranger.get(f"/pass/{guest.token}").status_code == 403


# ── The assistant asks first ──────────────────────────────────────────────────
@pytest.fixture
def ask(admin, monkeypatch):
    """ask(tool, args): Claude uses the tool and then replies. `ask.sent` is what Claude was given."""
    def run(name, args):
        usage = Block(input_tokens=1, output_tokens=1)
        steps = iter([Block(stop_reason="tool_use", usage=usage, content=[Block(type="tool_use", id="1", name=name, input=args)]),
                      Block(stop_reason="end_turn", usage=usage, content=[Block(type="text", text="ok")])])

        def create(**kwargs):
            run.sent = json.dumps(kwargs["messages"], default=str)
            return next(steps)

        monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: Block(messages=Block(create=create)))
        return admin.post("/api/chat", json={"message": "please", "chat_id": "home"}).json
    return run


def test_important_actions_wait_for_confirm_and_run_once(ask, admin, home):
    reply = ask("control_device", {"entity_id": "lock.bedroom", "action": "unlock"})
    (action,) = reply["confirmations"]
    assert action["text"] == "Unlock Bedroom Door"
    assert home.did == [] and "NOT done yet" in ask.sent
    assert admin.post(f"/api/chat/confirm/{action['id']}").status_code == 200
    assert home.did == [("lock/unlock", {"entity_id": "lock.bedroom"})]
    assert admin.post(f"/api/chat/confirm/{action['id']}").status_code == 410
    ask("control_device", {"entity_id": "light.lamp", "action": "turn_off"})
    assert "The person confirmed: Unlock Bedroom Door. Result: done" in ask.sent


def test_everyday_actions_do_not_wait(ask, home):
    assert ask("control_device", {"entity_id": "light.lamp", "action": "turn_off"})["confirmations"] == []
    assert home.did == [("light/turn_off", {"entity_id": "light.lamp"})]


@pytest.mark.parametrize("name, args, text", [
    ("set_climate", {"entity_id": "climate.t", "temperature": 72}, "Set Thermostat to 72°"),
    ("restart_home_assistant", {}, "Restart Home Assistant"),
])
def test_confirmations_say_what_will_happen(ask, home, name, args, text):
    assert ask(name, args)["confirmations"][0]["text"].startswith(text)
    assert home.did == []


def test_confirmations_expire_and_are_for_admins(ask, admin, app, sign_in, home, monkeypatch):
    key = ask("set_climate", {"entity_id": "climate.t", "temperature": 72})["confirmations"][0]["id"]
    assert sign_in(app, "guest").post(f"/api/chat/confirm/{key}").status_code == 403
    later = time.time() + confirmations.EXPIRE_SECS + 1
    monkeypatch.setattr(confirmations.time, "time", lambda: later)
    assert admin.post(f"/api/chat/confirm/{key}").status_code == 410
    assert home.did == []


# ── Routines ──────────────────────────────────────────────────────────────────
def test_routines_can_be_deleted_by_the_id_home_assistant_uses(admin, home, outgoing):
    home.states["automation.night"] = ("on", {"friendly_name": "Night", "id": "abc-1"}, None)
    routine = admin.get("/api/ha/automations").json[0]
    assert (routine["id"], routine["entity_id"]) == ("abc-1", "automation.night")
    assert admin.post("/api/ha/automations/delete", json={"automation_id": routine["id"]}).status_code == 200
    assert outgoing.calls[-1].method == "DELETE" and outgoing.calls[-1].url.endswith("/config/abc-1")


def test_a_refused_routine_says_why(admin, home, outgoing):
    sent = {"name": "N", "trigger": [{"trigger": "time", "at": "07:00:00"}], "condition": [{"condition": "time", "weekday": ["mon"]}], "action": []}
    assert admin.post("/api/ha/automations/create", json=sent).status_code == 200
    saved = json.loads(outgoing.calls[-1].body)
    assert saved == {"alias": "N", "triggers": sent["trigger"], "conditions": sent["condition"], "actions": []}
    outgoing.reply = (400, b'{"message": "Message malformed: bad time"}')
    reply = admin.post("/api/ha/automations/create", json=sent)
    assert reply.status_code == 502 and "bad time" in reply.json["error"]


# ── First-time setup ──────────────────────────────────────────────────────────
@pytest.fixture
def clean_environment(monkeypatch):
    monkeypatch.setenv("HA_TOKEN", "")
    monkeypatch.setenv("HOME_ASSISTANT_URL", "")


def test_connecting_saves_and_works_at_once(make_app, sign_in, home, tmp_path, clean_environment):
    (tmp_path / ".env").write_text("# mine\nADMIN_PASSWORD=keep\nHA_TOKEN=\n")
    app = make_app()
    client = sign_in(app)
    assert client.get("/api/ha/states").json == {"error": "no_token"}
    token = "abc.DEF-123_" * 3
    assert client.post("/api/setup/home-assistant", json={"url": "http://home.test:8123/", "token": f" {token}\n"}).status_code == 200
    assert len(client.get("/api/ha/states").json) == len(home.states)
    saved = (tmp_path / ".env").read_text()
    assert "# mine\nADMIN_PASSWORD=keep\n" in saved
    assert f"HA_TOKEN={token}\n" in saved and "HOME_ASSISTANT_URL=http://home.test:8123" in saved
    assert sign_in(app, "guest").post("/api/setup/home-assistant", json={}).status_code == 403


@pytest.mark.parametrize("url, token, status", [
    ("http://home.test", "a" * 30, 401),
    ("http://home.test\nADMIN_PASSWORD=x", "a" * 30, 200),
    ("http://home.test", "a" * 30 + "\nADMIN_PASSWORD=x", 200),
    ("file:///etc", "a" * 30, 200),
])
def test_bad_details_are_not_saved(make_app, sign_in, outgoing, tmp_path, clean_environment, url, token, status):
    outgoing.reply = (status, b"{}")
    reply = sign_in(make_app()).post("/api/setup/home-assistant", json={"url": url, "token": token})
    assert reply.status_code == 400 and " " in reply.json["error"]
    assert not (tmp_path / ".env").exists()


def test_history_file_does_not_grow_forever(app, monkeypatch):
    monkeypatch.setattr(device_control, "MAX_ENTRIES", 3)
    with app.app_context():
        for _ in range(5):
            device_control.control("light", "turn_off", {"entity_id": "light.lamp"})
        assert len(device_control.load_json(device_control.HISTORY_FILE)) == 3
