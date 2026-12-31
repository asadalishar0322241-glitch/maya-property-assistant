"""Every visitor-owned row carries session_id and is removed with its session."""
import enum
from datetime import date, datetime, time, timezone

from sqlalchemy import JSON, CheckConstraint, Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def utcnow() -> datetime:
    """Naive UTC, so SQLite and PostgreSQL compare the same way."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def session_fk(nullable: bool = False) -> Mapped[str]:
    return mapped_column(ForeignKey("visitor_sessions.id", ondelete="CASCADE"), index=True, nullable=nullable)


class LeadStatus(str, enum.Enum):
    NEW = "New"
    CONTACTED = "Contacted"
    QUALIFIED = "Qualified"
    VIEWING_SCHEDULED = "Viewing Scheduled"
    CONVERTED = "Converted"
    LOST = "Lost"


class VisitorSession(Base):
    __tablename__ = "visitor_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class Property(Base):
    """session_id NULL = shared sample. A session row with base_id is that
    visitor's private edit (or deletion) of a sample."""

    __tablename__ = "properties"
    __table_args__ = (
        CheckConstraint("price > 0"),
        CheckConstraint("bedrooms >= 0 AND bathrooms >= 0 AND size_sqft > 0"),
        UniqueConstraint("session_id", "base_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str | None] = session_fk(nullable=True)
    base_id: Mapped[int | None] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"))
    is_deleted: Mapped[bool] = mapped_column(default=False)
    title: Mapped[str] = mapped_column(String(160))
    property_type: Mapped[str] = mapped_column(String(40))
    listing_type: Mapped[str] = mapped_column(String(10), index=True)
    area: Mapped[str] = mapped_column(String(80), index=True)
    price: Mapped[int] = mapped_column(index=True)
    bedrooms: Mapped[int]
    bathrooms: Mapped[int]
    size_sqft: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    available: Mapped[bool] = mapped_column(default=True)
    images: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    @property
    def public_id(self) -> int:
        """Stays the same after a visitor edits a sample."""
        return self.base_id or self.id


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = session_fk()
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = session_fk()
    # Empty until the visitor shares contact details.
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    property_id: Mapped[int | None] = mapped_column(ForeignKey("properties.id", ondelete="SET NULL"))
    preferred_area: Mapped[str | None] = mapped_column(String(80))
    budget: Mapped[int | None]
    intent: Mapped[str | None] = mapped_column(String(10))  # rent | sale
    requirements: Mapped[str | None] = mapped_column(Text)
    status: Mapped[LeadStatus] = mapped_column(Enum(LeadStatus), default=LeadStatus.NEW)
    temperature: Mapped[str | None] = mapped_column(String(10))  # Hot | Warm | Cold
    temperature_reason: Mapped[str | None] = mapped_column(String(300))
    needs_human: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = session_fk()
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ViewingRequest(Base):
    __tablename__ = "viewing_requests"
    __table_args__ = (UniqueConstraint("session_id", "property_id", "preferred_date", "preferred_time"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = session_fk()
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"))
    preferred_date: Mapped[date]
    preferred_time: Mapped[time]
    status: Mapped[str] = mapped_column(String(20), default="Requested")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class RateEvent(Base):
    """One row per limited action. In the database because serverless instances share no memory."""

    __tablename__ = "rate_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class BookingDraft(Base):
    """A viewing request being collected in the chat, one question at a time."""

    __tablename__ = "booking_drafts"
    session_id: Mapped[str] = mapped_column(ForeignKey("visitor_sessions.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
