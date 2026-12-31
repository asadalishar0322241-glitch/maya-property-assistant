from datetime import timedelta

import pytest
from sqlalchemy import select

from app import chat, leads, models, services
from test_chat import model, new_session, say, text, tool_call  # noqa: F401  (model is a fixture)

DETAILS = {"name": "Sample Visitor", "phone": "050 000 0000"}
PROPERTY = {"title": "My test home", "property_type": "Villa", "listing_type": "rent", "area": "JVC",
            "price": 150000, "bedrooms": 3, "bathrooms": 3, "size_sqft": 2000, "description": "A made-up test villa."}


def call(client, sid, method, path, **body):
    return client.request(method, path, headers={"X-Session-ID": sid}, json=body or None)


def day(offset):
    return (models.utcnow() + timedelta(hours=4, days=offset)).date().isoformat()


def view(client, sid, **change):
    return call(client, sid, "POST", "/api/viewings",
                **{**DETAILS, "property_id": 4, "date": day(3), "time": "10:00", **change})


def board(client, sid):
    return call(client, sid, "GET", "/api/dashboard").json()


def test_chat_creates_a_lead_that_warms_up(client, model):
    sid = new_session(client)
    model.replies = [text("Hello."), tool_call(area="JVC", listing_type="rent", max_price=100000), text("Found some.")]
    first = say(client, sid, "Hi").json()["lead_id"]
    assert board(client, sid)["leads"][0]["temperature"] == "Cold"
    assert say(client, sid, "Rent in JVC up to 100,000").json()["lead_id"] == first
    lead = board(client, sid)["leads"][0]
    assert (lead["preferred_area"], lead["budget"], lead["intent"], lead["temperature"]) == ("JVC", 100000, "rent", "Warm")

    assert call(client, sid, "POST", "/api/lead/contact", **DETAILS).json()["lead_id"] == first
    lead = board(client, sid)["leads"][0]
    assert lead["name"] == "Sample Visitor" and lead["temperature"] == "Hot"
    assert "budget" in lead["temperature_reason"].lower()


def test_handover_is_marked_and_honest(client, model):
    sid = new_session(client)
    model.replies = [tool_call("request_human", reason="legal question"), text("That needs a person.")]
    reply = say(client, sid, "Can you check my contract?").json()["reply"]
    assert chat.HANDOVER in reply and "no agent has been contacted" in reply
    assert board(client, sid)["leads"][0]["needs_human"] is True


def test_viewing_request_is_saved_not_confirmed(client):
    sid = new_session(client)
    response = view(client, sid)
    assert response.status_code == 201 and "not confirmed" in response.json()["message"]
    data = board(client, sid)
    assert data["viewings"][0]["status"] == "Requested" and data["stats"]["viewings"] == 1
    assert data["leads"][0]["temperature"] == "Hot" and data["leads"][0]["status"] == "New"

    viewing = data["viewings"][0]["id"]
    assert call(client, sid, "PATCH", f"/api/viewings/{viewing}", status="Confirmed").status_code == 204
    assert board(client, sid)["leads"][0]["status"] == "Viewing Scheduled"


@pytest.mark.parametrize("change, code", [
    ({"date": "2000-01-01"}, 409), ({"date": "2999-01-01"}, 409), ({"date": "soon"}, 422),
    ({"time": "03:00"}, 422), ({"property_id": 9}, 409), ({"property_id": 999}, 404), ({"phone": "x"}, 422),
])
def test_invalid_viewings_rejected(client, change, code):
    sid = new_session(client)
    assert view(client, sid, **change).status_code == code
    assert board(client, sid)["viewings"] == []


def test_duplicate_slot_rejected_until_cancelled(client):
    sid = new_session(client)
    assert view(client, sid).status_code == 201
    assert view(client, sid).status_code == 409
    assert view(client, sid, property_id=5).status_code == 409
    viewing = board(client, sid)["viewings"][0]["id"]
    call(client, sid, "PATCH", f"/api/viewings/{viewing}", status="Cancelled")
    assert call(client, sid, "PATCH", f"/api/viewings/{viewing}", status="Confirmed").status_code == 409
    assert view(client, sid).status_code == 201
    assert [v["status"] for v in board(client, sid)["viewings"]] == ["Requested"]


def test_other_visitors_see_and_change_nothing(client):
    a, b = new_session(client), new_session(client)
    view(client, a)
    data = board(client, a)
    lead, viewing = data["leads"][0]["id"], data["viewings"][0]["id"]
    other = board(client, b)
    assert all(x["sample"] for x in other["leads"]) and other["viewings"] == []
    assert call(client, b, "PATCH", f"/api/leads/{lead}", status="Lost").status_code == 404
    assert call(client, b, "PATCH", f"/api/viewings/{viewing}", status="Cancelled").status_code == 404
    assert call(client, "made-up", "GET", "/api/dashboard").status_code == 401
    assert call(client, a, "PATCH", f"/api/leads/{lead}", status="Qualified").status_code == 204
    assert board(client, a)["stats"]["qualified"] == 2  # theirs plus one sample
    assert call(client, a, "PATCH", f"/api/leads/{lead}", status="Nonsense").status_code == 422


def test_property_changes_are_private(client):
    a, b = new_session(client), new_session(client)
    added = call(client, a, "POST", "/api/properties", **PROPERTY)
    assert added.status_code == 201
    own = added.json()["id"]
    for _ in range(2):  # second edit updates the same private copy
        assert call(client, a, "PUT", "/api/properties/1", **PROPERTY).json()["id"] == 1
    assert call(client, a, "DELETE", "/api/properties/2").status_code == 204
    assert call(client, a, "DELETE", "/api/properties/1").status_code == 204

    mine = {p["id"] for p in call(client, a, "GET", "/api/properties").json()}
    theirs = call(client, b, "GET", "/api/properties").json()
    assert mine == set(range(3, 13)) | {own}
    assert len(theirs) == 12 and all(p["title"] != "My test home" for p in theirs)
    assert call(client, b, "PUT", f"/api/properties/{own}", **PROPERTY).status_code == 404
    assert call(client, b, "DELETE", f"/api/properties/{own}").status_code == 404


@pytest.mark.parametrize("change", [{"price": 0}, {"area": "Atlantis"}, {"title": "x"}, {"session_id": "someone"}])
def test_bad_property_rejected(client, change):
    assert call(client, new_session(client), "POST", "/api/properties", **{**PROPERTY, **change}).status_code == 422


def test_expiry_removes_leads_viewings_and_edits(client, db):
    sid = new_session(client)
    view(client, sid)
    call(client, sid, "PUT", "/api/properties/4", **PROPERTY)
    db.get(models.VisitorSession, sid).created_at = models.utcnow() - timedelta(hours=25)
    db.commit()
    services.purge_expired(db)
    for table in (models.Lead, models.Customer, models.ViewingRequest):
        assert db.scalars(select(table)).all() == []
    assert len(db.scalars(select(models.Property)).all()) == 12


def test_score_levels():
    assert leads.score(models.Lead(needs_human=False), False, False)[0] == "Cold"
    assert leads.score(models.Lead(needs_human=False, budget=1, intent="rent"), False, False)[0] == "Warm"
    assert leads.score(models.Lead(needs_human=False), True, True)[0] == "Hot"
