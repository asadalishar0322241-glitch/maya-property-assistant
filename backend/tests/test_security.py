from concurrent.futures import ThreadPoolExecutor

import pytest

from app import chat, services
from app.db import SessionLocal, engine
from test_chat import model, new_session, say, text, tool_call  # noqa: F401  (model is a fixture)

HUGE = 10**20
CONTACT = {"name": "Sample Visitor", "phone": "050 000 0000"}


def send(client, sid, method, path, body=None):
    return client.request(method, path, headers={"X-Session-ID": sid}, json=body)


@pytest.mark.parametrize("method, path, body", [
    ("GET", f"/api/properties/{HUGE}", None),
    ("DELETE", f"/api/properties/{HUGE}", None),
    ("PATCH", f"/api/leads/{HUGE}", {"status": "Lost"}),
    ("PATCH", f"/api/viewings/{HUGE}", {"status": "Cancelled"}),
    ("POST", "/api/enquiries", {**CONTACT, "message": "Hello", "property_id": HUGE}),
    ("POST", "/api/viewings", {**CONTACT, "property_id": HUGE, "date": "2030-01-01", "time": "10:00"}),
    ("POST", "/api/lead/contact", {**CONTACT, "name": "Bad\x00name"}),
    ("POST", "/api/lead/contact", {**CONTACT, "phone": "- - - - -"}),
    ("GET", "/api/properties?area=%00", None),
    ("POST", "/api/chat", {"message": "hi\x00"}),
])
def test_hostile_input_is_refused_not_a_crash(client, method, path, body):
    assert send(client, new_session(client), method, path, body).status_code == 422


def test_absurd_figures_and_ids_from_the_chat_do_not_crash(client, model):
    model.replies = [tool_call("get_property", property_id=HUGE), text("9" * 400)]
    assert say(client, new_session(client), "9" * 400).status_code == 200


def test_api_responses_are_never_cached(client):
    response = client.get("/api/properties")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_errors_reveal_nothing(client, monkeypatch):
    def boom(*args):
        raise RuntimeError("secret-detail")

    monkeypatch.setattr(services, "search_properties", boom)
    client.__dict__["_transport"].raise_server_exceptions = False
    response = client.get("/api/properties")
    assert response.status_code == 500 and "secret-detail" not in response.text


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs PostgreSQL")
def test_rate_limit_holds_under_simultaneous_requests(client):
    def attempt(_):
        with SessionLocal() as db:
            return services.allow(db, [("burst", 3, 60)])

    with ThreadPoolExecutor(10) as pool:
        assert sum(pool.map(attempt, range(10))) == 3
