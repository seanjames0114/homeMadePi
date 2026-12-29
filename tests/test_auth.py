import pytest

from homemadepi import auth


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr("homemadepi.routes.auth.time.sleep", lambda seconds: None)


def test_signed_out_visitors_are_turned_away(make_app):
    client = make_app().test_client()
    assert client.get("/").headers["Location"] == "/login"
    response = client.get("/api/list/todo")
    assert (response.status_code, response.json) == (401, {"error": "login_required"})


@pytest.mark.parametrize("password, role", [("admin-password", "admin"), ("guest-password", "guest")])
def test_password_decides_the_role(make_app, password, role):
    client = make_app().test_client()
    assert client.post("/login", data={"password": password}).headers["Location"] == "/"
    with client.session_transaction() as session:
        assert session["role"] == role


def test_blank_guest_password_does_not_let_anyone_in(make_app):
    client = make_app(GUEST_PASSWORD="").test_client()
    assert client.post("/login", data={"password": ""}).status_code == 200
    assert client.get("/").status_code == 302


def test_too_many_failures_lock_out_even_the_right_password(make_app):
    client = make_app().test_client()
    for _ in range(auth.MAX_FAILURES):
        client.post("/login", data={"password": "wrong"})
    assert b"Too many attempts" in client.post("/login", data={"password": "admin-password"}).data


def test_guests_can_look_but_not_change_things(make_app, sign_in):
    guest = sign_in(make_app(), "guest")
    assert guest.get("/api/list/todo").status_code == 200
    assert guest.post("/api/list/todo", json={"text": "milk"}).status_code == 403
    assert guest.get("/api/insights").status_code == 403
    assert guest.post("/api/spotify/control", json={"action": "play"}).status_code == 401  # allowed, but not connected
