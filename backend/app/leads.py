"""Leads, viewing requests and the dashboard. Every query is limited to one session."""
from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import services
from .config import MARKET
from .models import Customer, Lead, LeadStatus, Property, ViewingRequest, utcnow
from .schemas import ContactIn, DashboardOut, EnquiryIn, LeadOut, PropertyFilters, ViewingIn, ViewingOut


class BookingError(Exception):
    pass


def score(lead: Lead, has_contact: bool, has_viewing: bool) -> tuple[str, str]:
    """Fixed rules on what the visitor did. Nothing about who they are."""
    facts = [label for present, label in (
        (has_viewing, "requested a viewing"),
        (has_contact, "shared contact details"),
        (lead.budget, "gave a budget"),
        (lead.preferred_area or lead.property_id, "named an area or property"),
        (lead.intent, "said rent or buy"),
        (lead.needs_human, "asked for a person"),
    ) if present]
    if has_viewing or (has_contact and lead.budget and (lead.preferred_area or lead.property_id)):
        level = "Hot"
    elif len(facts) >= 2:
        level = "Warm"
    else:
        level = "Cold"
    reason = ", ".join(facts) if facts else "no preferences or contact details yet"
    return level, reason.capitalize()


def _rescore(db: Session, lead: Lead) -> None:
    viewing = lead.customer_id and db.scalar(select(ViewingRequest.id).where(
        ViewingRequest.customer_id == lead.customer_id, ViewingRequest.status != "Cancelled").limit(1))
    lead.temperature, lead.temperature_reason = score(lead, bool(lead.customer_id), bool(viewing))


def _latest(db: Session, session_id: str) -> Lead | None:
    return db.scalars(select(Lead).where(Lead.session_id == session_id).order_by(Lead.id.desc())).first()


def _new_lead(db: Session, session_id: str) -> Lead:
    lead = Lead(session_id=session_id, needs_human=False)
    db.add(lead)
    return lead


def _for_contact(db: Session, session_id: str, data: ContactIn) -> Lead:
    """One lead per phone number; details complete the anonymous lead started in chat."""
    customer = db.scalars(select(Customer).where(
        Customer.session_id == session_id, Customer.phone == data.phone)).first()
    lead = None
    if customer:
        lead = db.scalars(select(Lead).where(Lead.customer_id == customer.id)).first()
        customer.name, customer.email = data.name, data.email or customer.email
    else:
        customer = Customer(session_id=session_id, name=data.name, phone=data.phone, email=data.email)
        db.add(customer)
        db.flush()
    if not lead:
        lead = db.scalars(select(Lead).where(Lead.session_id == session_id, Lead.customer_id.is_(None))).first()
        lead = lead or _new_lead(db, session_id)
        lead.customer_id = customer.id
    return lead


def _interest(lead: Lead, listing: Property) -> None:
    lead.property_id = listing.public_id
    lead.preferred_area = listing.area
    lead.intent = listing.listing_type


def _save(db: Session, lead: Lead) -> Lead:
    db.flush()
    _rescore(db, lead)
    db.commit()
    return lead


def record(db: Session, session_id: str, needs_human: bool = False, **preferences) -> Lead:
    """Called after each chat reply."""
    lead = _latest(db, session_id) or _new_lead(db, session_id)
    for name, value in preferences.items():
        setattr(lead, name, value)
    lead.needs_human = lead.needs_human or needs_human
    return _save(db, lead)


def add_contact(db: Session, session_id: str, data: ContactIn) -> Lead:
    return _save(db, _for_contact(db, session_id, data))


def enquiry(db: Session, session_id: str, data: EnquiryIn, listing: Property | None) -> Lead:
    lead = _for_contact(db, session_id, data)
    lead.needs_human, lead.requirements = True, data.message
    if listing:
        _interest(lead, listing)
    return _save(db, lead)


def request_viewing(db: Session, session_id: str, data: ViewingIn, listing: Property) -> None:
    local_now = utcnow() + timedelta(hours=MARKET["utc_offset_hours"])
    when = datetime.combine(data.date, time.fromisoformat(data.time))
    if when <= local_now:
        raise BookingError("Choose a date and time in the future.")
    if data.date > local_now.date() + timedelta(days=MARKET["viewing_days_ahead"]):
        raise BookingError(f"Choose a date within {MARKET['viewing_days_ahead']} days.")
    if not listing.available:
        raise BookingError("This property is not available for viewings.")
    taken = db.scalar(select(ViewingRequest.id).where(
        ViewingRequest.session_id == session_id, ViewingRequest.status != "Cancelled",
        ViewingRequest.preferred_date == data.date, ViewingRequest.preferred_time == when.time()).limit(1))
    if taken:
        raise BookingError("You already have a viewing request at that date and time.")
    lead = _for_contact(db, session_id, data)
    _interest(lead, listing)
    # A cancelled request for the same slot is reused, so it can be requested again.
    viewing = db.scalars(select(ViewingRequest).where(
        ViewingRequest.session_id == session_id, ViewingRequest.property_id == listing.public_id,
        ViewingRequest.preferred_date == data.date, ViewingRequest.preferred_time == when.time())).first()
    if viewing:
        viewing.status, viewing.customer_id = "Requested", lead.customer_id
    else:
        db.add(ViewingRequest(session_id=session_id, customer_id=lead.customer_id, property_id=listing.public_id,
                              preferred_date=data.date, preferred_time=when.time()))
    try:
        _save(db, lead)
    except IntegrityError:  # the same request arriving twice at once
        db.rollback()
        raise BookingError("You already have a viewing request at that date and time.")


def set_lead_status(db: Session, session_id: str, lead_id: int, status: LeadStatus) -> bool:
    lead = db.get(Lead, lead_id)
    if not lead or lead.session_id != session_id:
        return False
    lead.status = status
    db.commit()
    return True


def set_viewing_status(db: Session, session_id: str, viewing_id: int, status: str) -> bool:
    viewing = db.get(ViewingRequest, viewing_id)
    if not viewing or viewing.session_id != session_id:
        return False
    if viewing.status == "Cancelled" and status != "Cancelled":
        raise BookingError("This request was cancelled. Send a new viewing request instead.")
    viewing.status = status
    lead = db.scalars(select(Lead).where(Lead.customer_id == viewing.customer_id)).first()
    if lead:
        if status == "Confirmed":
            lead.status = LeadStatus.VIEWING_SCHEDULED
        db.flush()
        _rescore(db, lead)
    db.commit()
    return True


# Illustrations so the dashboard is not empty. Never stored.
# name, property id, area, budget, intent, shared contact, requested viewing, asked for a person, status
SAMPLE_LEADS = [
    ("Sample Renter One", 4, "JVC", 80_000, "rent", True, True, False, LeadStatus.VIEWING_SCHEDULED),
    ("Sample Buyer Two", 11, "Downtown", 3_000_000, "sale", True, False, False, LeadStatus.QUALIFIED),
    ("Sample Renter Three", None, "Business Bay", 100_000, "rent", False, False, False, LeadStatus.CONTACTED),
    ("Sample Buyer Four", None, "Dubai Marina", None, "sale", False, False, True, LeadStatus.NEW),
    ("Sample Visitor Five", None, None, None, "rent", False, False, False, LeadStatus.NEW),
]


def sample_leads(titles: dict[int, str]) -> list[LeadOut]:
    out = []
    for number, (name, property_id, area, budget, intent, contact, viewing, human, status) in enumerate(SAMPLE_LEADS, 1):
        facts = Lead(property_id=property_id, preferred_area=area, budget=budget, intent=intent, needs_human=human)
        temperature, reason = score(facts, contact, viewing)
        out.append(LeadOut(
            id=-number, name=name, phone=f"050 000 000{number}" if contact else None, email=None,
            property_id=property_id if property_id in titles else None, property_title=titles.get(property_id),
            preferred_area=area, budget=budget, intent=intent, requirements=None, status=status,
            temperature=temperature, temperature_reason=reason, needs_human=human,
            created_at=utcnow(), sample=True))
    return out


def dashboard(db: Session, session_id: str) -> DashboardOut:
    listings = services.search_properties(db, session_id, PropertyFilters())
    titles = {p.public_id: p.title for p in listings}
    customers = {c.id: c for c in db.scalars(select(Customer).where(Customer.session_id == session_id))}
    leads = []
    for lead in db.scalars(select(Lead).where(Lead.session_id == session_id).order_by(Lead.id.desc())):
        person = customers.get(lead.customer_id)
        fields = {name: getattr(lead, name) for name in (
            "id", "property_id", "preferred_area", "budget", "intent", "requirements", "status",
            "temperature", "temperature_reason", "needs_human", "created_at")}
        leads.append(LeadOut(
            **fields, name=person and person.name, phone=person and person.phone, email=person and person.email,
            property_title=titles.get(lead.property_id, "Removed property") if lead.property_id else None))
    viewings = [ViewingOut(
        id=v.id, name=customers[v.customer_id].name, phone=customers[v.customer_id].phone,
        property_id=v.property_id, property_title=titles.get(v.property_id, "Removed property"),
        date=v.preferred_date, time=v.preferred_time.strftime("%H:%M"), status=v.status,
    ) for v in db.scalars(select(ViewingRequest).where(ViewingRequest.session_id == session_id)
                          .order_by(ViewingRequest.preferred_date, ViewingRequest.preferred_time))]
    samples = sample_leads(titles)
    everyone = leads + samples  # the lead counters include the samples, and the page says so
    stats = {
        "properties": len(listings),
        "leads": len(everyone),
        "new_enquiries": sum(lead.status == LeadStatus.NEW for lead in everyone),
        "qualified": sum(lead.status == LeadStatus.QUALIFIED for lead in everyone),
        "viewings": sum(v.status != "Cancelled" for v in viewings),
    }
    return DashboardOut(stats=stats, leads=everyone, viewings=viewings)
