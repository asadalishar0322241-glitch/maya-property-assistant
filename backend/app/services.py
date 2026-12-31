import logging
import secrets
import threading
import time
from datetime import timedelta

from sqlalchemy import and_, delete, func, or_, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from .config import MARKET, SESSION_TTL_HOURS
from .db import Base, engine
from .models import Property, RateEvent, VisitorSession, utcnow
from .schemas import PropertyFilters, PropertyIn
from .seed import seed

log = logging.getLogger("maya")

PURGE_INTERVAL_SECONDS = 600
_ready_lock = threading.Lock()
_ready = False
_last_purge: float | None = None


class ConflictError(Exception):
    pass


def prepare_database() -> None:
    """Create tables and samples on an instance's first request."""
    global _ready
    if _ready:
        return
    with _ready_lock:
        if _ready:
            return
        with engine.begin() as connection:
            if connection.dialect.name == "postgresql":
                # Several serverless instances can start at once; only one may seed.
                connection.execute(text("SELECT pg_advisory_xact_lock(727201)"))
            Base.metadata.create_all(connection)
            with Session(bind=connection) as db:
                seed(db)
        _ready = True


def cleanup_if_due(db: Session) -> None:
    """24-hour cleanup, run by incoming requests: at most every 10 minutes per instance."""
    global _last_purge
    now = time.monotonic()
    if _last_purge is not None and now - _last_purge < PURGE_INTERVAL_SECONDS:
        return
    try:
        purge_expired(db)
        _last_purge = now
    except SQLAlchemyError:
        db.rollback()  # never fail a visitor's request over housekeeping
        log.exception("Session cleanup failed")


def _cutoff():
    return utcnow() - timedelta(hours=SESSION_TTL_HOURS)


def purge_expired(db: Session) -> int:
    """Deleting a session cascades to everything that visitor created."""
    count = db.execute(delete(VisitorSession).where(VisitorSession.created_at < _cutoff())).rowcount
    db.execute(delete(RateEvent).where(RateEvent.created_at < _cutoff()))
    db.commit()
    if count:
        log.info("Purged %d expired sessions", count)
    return count


def create_session(db: Session) -> str:
    session_id = secrets.token_urlsafe(32)
    db.add(VisitorSession(id=session_id))
    db.commit()
    return session_id


def active_session(db: Session, session_id: str | None) -> str | None:
    """Unknown and expired IDs count as no session."""
    if not session_id:
        return None
    row = db.get(VisitorSession, session_id)
    return row.id if row and row.created_at >= _cutoff() else None


def visible_properties(session_id: str | None):
    """Samples plus this visitor's own rows; their edits and deletions replace samples."""
    sample = Property.session_id.is_(None)
    if session_id is None:
        return select(Property).where(sample)
    replaced = select(Property.base_id).where(Property.session_id == session_id, Property.base_id.is_not(None))
    return select(Property).where(
        Property.is_deleted.is_(False),
        or_(Property.session_id == session_id, and_(sample, Property.id.not_in(replaced))),
    )


def search_properties(db: Session, session_id: str | None, f: PropertyFilters) -> list[Property]:
    query = visible_properties(session_id)
    if f.area:
        query = query.where(func.lower(Property.area) == f.area.strip().lower())
    if f.property_type:
        query = query.where(func.lower(Property.property_type) == f.property_type.strip().lower())
    if f.listing_type:
        query = query.where(Property.listing_type == f.listing_type)
    if f.min_price is not None:
        query = query.where(Property.price >= f.min_price)
    if f.max_price is not None:
        query = query.where(Property.price <= f.max_price)
    if f.bedrooms is not None:
        query = query.where(Property.bedrooms == f.bedrooms)
    if f.bathrooms is not None:
        query = query.where(Property.bathrooms >= f.bathrooms)
    order = (Property.available.desc(), Property.price, Property.id)
    return list(db.scalars(query.order_by(*order)))


def get_property(db: Session, session_id: str | None, property_id: int) -> Property | None:
    public_id = func.coalesce(Property.base_id, Property.id)
    return db.scalars(visible_properties(session_id).where(public_id == property_id)).first()


def allow(db: Session, limits: list[tuple[str, int, int]]) -> bool:
    """limits = [(key, max_events, window_seconds)]. Records the action if every limit has room."""
    if db.get_bind().dialect.name == "postgresql":
        # Without this, simultaneous requests all count before any of them is recorded.
        db.execute(text("SELECT pg_advisory_xact_lock(727202)"))
    now = utcnow()
    for key, maximum, window in limits:
        used = db.scalar(select(func.count()).select_from(RateEvent).where(
            RateEvent.key == key, RateEvent.created_at >= now - timedelta(seconds=window)))
        if used >= maximum:
            return False
    db.add_all(RateEvent(key=key) for key in {key for key, _, _ in limits})
    db.commit()
    return True


MAX_ADDED_PROPERTIES = 10


def add_property(db: Session, session_id: str, data: PropertyIn) -> Property | None:
    added = db.scalar(select(func.count()).select_from(Property).where(
        Property.session_id == session_id, Property.base_id.is_(None)))
    if added >= MAX_ADDED_PROPERTIES:
        return None
    # No uploads (serverless has no disk): new listings reuse a sample photo.
    row = Property(**data.model_dump(), session_id=session_id, images=[f"/images/property-{added % 12 + 1:02}.jpg"])
    db.add(row)
    db.commit()
    return row


def change_property(db: Session, session_id: str, visible: Property, changes: dict) -> Property:
    """Edit or delete. A shared sample gets a private copy first."""
    row = visible
    if row.session_id != session_id:
        fields = {c.name: getattr(row, c.name) for c in Property.__table__.columns
                  if c.name not in ("id", "session_id", "base_id", "created_at", "updated_at")}
        row = Property(**fields, session_id=session_id, base_id=visible.id)
        db.add(row)
    for name, value in changes.items():
        setattr(row, name, value)
    try:
        db.commit()
    except IntegrityError:  # two first edits of one sample at the same moment
        db.rollback()
        raise ConflictError("This property was just changed. Please try again.")
    return row


def closest_properties(db: Session, session_id: str, f: PropertyFilters, count: int = 2) -> list[tuple[Property, list[str]]]:
    """The nearest available listings when nothing matches, each with how it differs.
    Rent is never offered to a buyer, or the other way round."""
    found = []
    for p in search_properties(db, session_id, PropertyFilters(listing_type=f.listing_type)):
        if not p.available:
            continue
        gap, differs = 0.0, []
        if f.max_price is not None and p.price > f.max_price:
            gap += (p.price - f.max_price) / max(f.max_price, 1)
            differs.append(f"{MARKET['currency']} {p.price - f.max_price:,} over your budget")
        if f.min_price is not None and p.price < f.min_price:
            gap += (f.min_price - p.price) / f.min_price
            differs.append(f"{MARKET['currency']} {f.min_price - p.price:,} under your minimum")
        if f.area and p.area.lower() != f.area.strip().lower():
            gap += 0.6
            differs.append(f"in {p.area}, not {f.area}")
        if f.bedrooms is not None and p.bedrooms != f.bedrooms:
            gap += 0.5 * abs(p.bedrooms - f.bedrooms)
            have = "a studio" if p.bedrooms == 0 else f"{p.bedrooms} bedroom{'s' if p.bedrooms > 1 else ''}"
            differs.append(f"{have}, not {'a studio' if f.bedrooms == 0 else f.bedrooms}")
        if f.bathrooms is not None and p.bathrooms < f.bathrooms:
            gap += 0.3 * (f.bathrooms - p.bathrooms)
            differs.append(f"{p.bathrooms} bathrooms, you asked for {f.bathrooms}")
        if f.property_type and p.property_type.lower() != f.property_type.strip().lower():
            gap += 0.5
            differs.append(f"{p.property_type.lower()}, not {f.property_type.lower()}")
        if differs:
            found.append((gap, p.price, p, differs))
    return [(p, differs) for _, _, p, differs in sorted(found, key=lambda x: x[:2])[:count]]
