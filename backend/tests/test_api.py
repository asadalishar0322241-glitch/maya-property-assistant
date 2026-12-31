import runpy
from datetime import date, time, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import config, models, services
from app.db import make_engine
from app.main import app
from app.config import MARKET


def new_session(client) -> str:
    return client.post("/api/session").json()["session_id"]


def search(client, sid=None, **params):
    headers = {"X-Session-ID": sid} if sid else {}
    return client.get("/api/properties", params=params, headers=headers)


def test_twelve_samples_with_both_listing_types(client):
    rows = search(client).json()
    assert len(rows) == 12
    assert {r["listing_type"] for r in rows} == {"rent", "sale"}
    assert {r["area"] for r in rows} == set(MARKET["areas"])


@pytest.mark.parametrize("params, check", [
    ({"area": "dubai marina"}, lambda r: r["area"] == "Dubai Marina"),
    ({"listing_type": "rent", "max_price": 100_000}, lambda r: r["listing_type"] == "rent" and r["price"] <= 100_000),
    ({"min_price": 2_000_000}, lambda r: r["price"] >= 2_000_000),
    ({"property_type": "studio"}, lambda r: r["property_type"] == "Studio"),
    ({"bedrooms": 2}, lambda r: r["bedrooms"] == 2),
    ({"bedrooms": 0}, lambda r: r["bedrooms"] == 0),
    ({"bathrooms": 4}, lambda r: r["bathrooms"] >= 4),
])
def test_filters(client, params, check):
    rows = search(client, **params).json()
    assert rows and all(check(r) for r in rows)


def test_no_match_is_empty_list(client):
    assert search(client, area="Nowhere").json() == []
    assert search(client, area="' OR 1=1 --").json() == []


@pytest.mark.parametrize("params", [
    {"min_price": -1}, {"min_price": 10, "max_price": 5}, {"listing_type": "lease"},
    {"bedrooms": "two"}, {"unknown": 1},
])
def test_bad_filters_rejected(client, params):
    assert search(client, **params).status_code == 422


def test_property_details_and_404(client):
    assert client.get("/api/properties/1").json()["id"] == 1
    assert client.get("/api/properties/999").status_code == 404


def test_session_changes_stay_private(client, db):
    a, b = new_session(client), new_session(client)
    sample = db.get(models.Property, 1)
    fields = {c.name: getattr(sample, c.name) for c in models.Property.__table__.columns
              if c.name not in ("id", "session_id", "base_id", "created_at", "updated_at")}
    db.add(models.Property(**{**fields, "title": "A's edit"}, session_id=a, base_id=1))
    db.add(models.Property(**{**fields, "is_deleted": True}, session_id=a, base_id=2))
    own = models.Property(**{**fields, "title": "A's new home"}, session_id=a)
    db.add(own)
    db.commit()

    a_rows = {r["id"]: r["title"] for r in search(client, a).json()}
    assert a_rows[1] == "A's edit" and 2 not in a_rows and a_rows[own.id] == "A's new home"
    assert len(a_rows) == 12
    for other in (b, None, "made-up-id"):
        titles = [r["title"] for r in search(client, other).json()]
        assert len(titles) == 12 and not any(t.startswith("A's") for t in titles)
    assert client.get(f"/api/properties/{own.id}", headers={"X-Session-ID": b}).status_code == 404
    assert client.get("/api/properties/2", headers={"X-Session-ID": a}).status_code == 404


def test_expired_session_data_is_deleted(client, db):
    sid = new_session(client)
    customer = models.Customer(session_id=sid, name="Sample Person", phone="0500000000")
    db.add(customer)
    db.flush()
    chat = models.Conversation(session_id=sid, customer_id=customer.id)
    db.add(chat)
    db.flush()
    db.add_all([
        models.Message(conversation_id=chat.id, role="user", content="hi"),
        models.Lead(session_id=sid, customer_id=customer.id, property_id=1),
        models.ViewingRequest(session_id=sid, customer_id=customer.id, property_id=1,
                              preferred_date=date.today(), preferred_time=time(10)),
    ])
    db.get(models.VisitorSession, sid).created_at = models.utcnow() - timedelta(hours=25)
    db.commit()

    assert services.active_session(db, sid) is None
    assert services.purge_expired(db) == 1
    for model in (models.Customer, models.Conversation, models.Message, models.Lead, models.ViewingRequest):
        assert db.scalar(select(func.count()).select_from(model)) == 0
    assert len(search(client).json()) == 12


def test_foreign_keys_enforced(client, db):
    db.add(models.Customer(session_id="missing", name="x", phone="1"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_request_runs_cleanup(client, db):
    sid = new_session(client)
    db.get(models.VisitorSession, sid).created_at = models.utcnow() - timedelta(hours=25)
    db.commit()
    services._last_purge = None
    assert search(client).status_code == 200
    db.expire_all()
    assert db.get(models.VisitorSession, sid) is None


def test_cold_start_seeds_once(client):
    services._ready = False
    assert len(search(client).json()) == 12


@pytest.mark.parametrize("url", [
    "", "sqlite:///maya.db", "postgresql://u:p@ep-x-123.eu-central-1.aws.neon.tech/db",
])
def test_vercel_refuses_sqlite_and_unpooled_neon(monkeypatch, url):
    monkeypatch.setattr(config, "ON_VERCEL", True)
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(RuntimeError):
        config.database_url()


def test_vercel_accepts_neon_pooled_url(monkeypatch):
    monkeypatch.setattr(config, "ON_VERCEL", True)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@ep-x-123-pooler.eu-central-1.aws.neon.tech/db?sslmode=require")
    url = config.database_url()
    assert url.startswith("postgresql+psycopg://")
    assert type(make_engine(url).pool).__name__ == "NullPool"


def test_vercel_entry_point_exports_the_app():
    path = config.BACKEND_DIR.parent / "api" / "index.py"
    assert runpy.run_path(str(path))["app"] is app
