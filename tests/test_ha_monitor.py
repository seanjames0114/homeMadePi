import subprocess
import threading

import pytest
import requests

from homemadepi.services import ha_monitor
from homemadepi.services.assistant.tools import run_tool

RUNNING = '{"state":"running","started_at":"2026-01-05T10:00:00Z","last_auto_restart":null}'


@pytest.fixture
def docker(monkeypatch):
    """Stands in for the control command. Set `status` to what it prints; `ran` lists the actions."""
    class Docker:
        ran: list = []
        status = (0, RUNNING, "")
        restart = (0, "", "")

    fake = Docker()
    fake.ran = []

    def run(command, **kwargs):
        fake.ran.append(command[0])
        return subprocess.CompletedProcess(command, *getattr(fake, command[0]))

    monkeypatch.setattr(ha_monitor, "_control_command", lambda action: [action])
    monkeypatch.setattr(ha_monitor.subprocess, "run", run)
    return fake


@pytest.fixture
def app(make_app, docker):
    return make_app(HA_TOKEN="token")


def wait_for_restart():
    for thread in threading.enumerate():
        if "_run_restart" in thread.name:
            thread.join(5)


@pytest.mark.parametrize("code, state", [(200, "up"), (401, "token_rejected"), (500, "down")])
def test_health_follows_home_assistants_answer(app, outgoing, code, state):
    outgoing.reply = (code, b"{}")
    with app.app_context():
        assert ha_monitor.check_health()["state"] == state


def test_health_when_unreachable(app, monkeypatch):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", refuse)
    with app.app_context():
        assert ha_monitor.check_health()["state"] == "down"


@pytest.mark.parametrize("stderr, state", [("Error: No such container: homeassistant", "missing"),
                                           ("permission denied", "unavailable")])
def test_container_problems_disable_the_restart(app, docker, stderr, state):
    docker.status = (1, "", stderr)
    with app.app_context():
        status = ha_monitor.container_status()
    assert (status["state"], status["can_restart"]) == (state, False)


def test_docker_is_left_alone_when_home_assistant_is_elsewhere(make_app, monkeypatch):
    monkeypatch.setattr(ha_monitor.shutil, "which", lambda name: name)
    with make_app(HOME_ASSISTANT_URL="http://192.168.1.9:8123").app_context():
        assert ha_monitor._control_command("restart") is None
    with make_app(HOME_ASSISTANT_URL="http://localhost:8123").app_context():
        assert ha_monitor._control_command("restart")[1] == "restart"


def test_only_admins_see_status_and_restart(app, sign_in, docker):
    guest, admin = sign_in(app, "guest"), sign_in(app)
    assert guest.get("/api/ha/status").status_code == guest.post("/api/ha/restart").status_code == 403
    assert "restart" not in docker.ran
    assert admin.get("/api/ha/status").json["container"]["state"] == "running"
    assert admin.post("/api/ha/restart").json["started"] is True
    wait_for_restart()
    assert docker.ran.count("restart") == 1
    names = [event["name"] for event in admin.get("/api/insights").json["activity"]]
    assert {"Restart requested", "Container restarted"} <= set(names)


def test_failed_restart_is_logged_and_can_be_retried(app, sign_in, docker):
    docker.restart = (1, "", "docker broke")
    admin = sign_in(app)
    for _ in range(2):
        assert admin.post("/api/ha/restart").json["started"] is True
        wait_for_restart()
    assert "docker broke" in admin.get("/api/insights").json["errors"][0]["message"]


def test_a_second_restart_is_refused_while_one_runs(app, docker):
    with app.app_context(), ha_monitor._restart_lock:
        assert "error" in run_tool("restart_home_assistant", {})
    assert "restart" not in docker.ran


def test_monitor_logs_changes_once(app, sign_in, docker, outgoing):
    docker.status = (0, RUNNING.replace("null", "1"), "")  # too old to be in the report
    monitor = ha_monitor.Monitor()
    with app.app_context():
        for code in (200, 200, 500, 500, 200):
            outgoing.reply = (code, b"{}")
            monitor.check()
    report = sign_in(app).get("/api/insights").json
    names = sorted(event["name"] for event in report["activity"])
    assert names == ["Connected", "Connected", "Container running", "Not responding"]
    assert report["totals"]["errors"] == 1


def test_automatic_restart_is_copied_to_insights_once(app, sign_in, docker):
    now = int(ha_monitor.time.time())
    docker.status = (0, RUNNING.replace("null", str(now)), "")
    with app.app_context():
        for _ in range(2):
            ha_monitor.Monitor().check()  # a new monitor each time, as after a dashboard restart
    names = [event["name"] for event in sign_in(app).get("/api/insights").json["activity"]]
    assert names.count(ha_monitor.AUTO_RESTART_EVENT) == 1


def test_failed_actions_are_not_reported_as_done(app, sign_in, outgoing):
    outgoing.reply = (500, b"oops")
    client = sign_in(app)
    with app.app_context():
        assert "error" in run_tool("control_device", {"entity_id": "light.a", "action": "turn_on"})
        assert "error" in run_tool("get_devices", {})
    body = {"domain": "light", "service": "turn_on", "data": {"entity_id": "light.a"}}
    assert client.post("/api/ha/service", json=body).status_code == 503
    assert client.post("/api/ha/automations/toggle", json={"entity_id": "automation.a"}).status_code == 502
    assert client.post("/api/ha/automations/delete", json={"automation_id": "a"}).status_code == 502
    actions = [event for event in client.get("/api/insights").json["activity"] if event["kind"] == "action"]
    assert {event["source"] for event in actions} == {"AI assistant", "Dashboard"}
    assert not any(event["ok"] for event in actions)


def test_services_on_one_machine_are_told_apart(make_app, sign_in):
    client = sign_in(make_app(HA_TOKEN="token", HOME_ASSISTANT_URL="http://localhost:8123",
                              PIHOLE_HOST="http://localhost", PIHOLE_API_TOKEN="password"))
    client.get("/api/ha/states")
    client.get("/api/pihole/status")
    calls = {row["service"] for row in client.get("/api/insights").json["services"]}
    assert {"Home Assistant", "Pi-hole"} <= calls
