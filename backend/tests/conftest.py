import os

# Set before the app is imported so tests never touch backend/.env's database or AI key.
# TEST_DATABASE_URL runs the same tests on a throwaway PostgreSQL database (every table is dropped).
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "sqlite://")
os.environ["LLM_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app import services
from app.db import Base, SessionLocal, engine
from app.main import app


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    services._ready, services._last_purge = False, None  # behave like a cold start
    services.prepare_database()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s
