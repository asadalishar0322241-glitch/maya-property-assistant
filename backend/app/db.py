from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from .config import database_url


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    options: dict = {}
    if url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
        if url == "sqlite://":  # in-memory, used by tests
            options["poolclass"] = StaticPool
    else:
        # Neon's pooler (PgBouncer) does the pooling and does not keep prepared statements.
        options["poolclass"] = NullPool
        options["connect_args"] = {"prepare_threshold": None, "connect_timeout": 10}
    # hide_parameters keeps names and phone numbers out of error logs.
    engine = create_engine(url, hide_parameters=True, **options)
    if url.startswith("sqlite"):
        # SQLite ignores foreign keys (and cascades) unless asked.
        event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    return engine


engine = make_engine(database_url())
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as db:
        yield db
