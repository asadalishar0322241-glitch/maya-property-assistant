import hashlib
import logging
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from . import booking, chat, leads, services
from .config import CORS_ORIGINS, DAY, HOUR, MINUTE, ON_VERCEL, SESSION_TTL_HOURS
from .db import get_db
from .schemas import (MAX_ID, ChatIn, ChatMessage, ChatOut, ContactIn, DashboardOut, EnquiryIn, LeadUpdate, PropertyFilters,
                      PropertyIn, PropertyOut, SessionOut, ViewingIn, ViewingUpdate)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("maya")


app = FastAPI(title="Maya AI Property Assistant (demo)")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Session-ID"],
)


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"  # visitor data must never be cached
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong. Please try again."})


@app.exception_handler(services.ConflictError)
async def conflict(request: Request, exc: services.ConflictError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


def request_db(db: Annotated[Session, Depends(get_db)]) -> Session:
    # Serverless has no startup job or background worker: requests do the housekeeping.
    services.prepare_database()
    services.cleanup_if_due(db)
    return db


Db = Annotated[Session, Depends(request_db)]


def session_id(db: Db, x_session_id: Annotated[str | None, Header(max_length=64)] = None) -> str | None:
    return services.active_session(db, x_session_id)


Visitor = Annotated[str | None, Depends(session_id)]


def required_session(visitor: Visitor) -> str:
    if not visitor:
        raise HTTPException(401, "Your session has expired")
    return visitor


Member = Annotated[str, Depends(required_session)]


def client_key(request: Request) -> str:
    """Hashed address for rate limits. Only Vercel's forwarding header is trusted."""
    forwarded = request.headers.get("x-forwarded-for") if ON_VERCEL else None
    address = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "")
    return hashlib.sha256(address.encode()).hexdigest()[:32]


Client = Annotated[str, Depends(client_key)]
# An unknown id is a 404; one too big for the database is rejected before it gets there.
PathId = Annotated[int, Path(ge=-MAX_ID, le=MAX_ID)]


def limit(db: Session, *limits: tuple[str, int, int]) -> None:
    if not services.allow(db, list(limits)):
        raise HTTPException(429, "Too many requests. Please wait a little and try again.")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/session", response_model=SessionOut, status_code=201)
def new_session(db: Db, client: Client):
    limit(db, (f"session:{client}", 30, HOUR))
    return SessionOut(session_id=services.create_session(db), expires_in_hours=SESSION_TTL_HOURS)


@app.get("/api/properties", response_model=list[PropertyOut])
def list_properties(filters: Annotated[PropertyFilters, Query()], db: Db, visitor: Visitor):
    return services.search_properties(db, visitor, filters)


@app.get("/api/properties/{property_id}", response_model=PropertyOut)
def property_details(property_id: PathId, db: Db, visitor: Visitor):
    found = services.get_property(db, visitor, property_id)
    if not found:
        raise HTTPException(404, "Property not found")
    return found


@app.post("/api/chat", response_model=ChatOut)
def send_message(body: ChatIn, db: Db, visitor: Member, client: Client):
    # The last limit protects the free AI quota from everyone combined.
    # Answering a viewing request's questions is quick typing, so it gets more room per minute.
    per_minute = 15 if booking.active(db, visitor) else 8
    limit(db, (f"chat:{visitor[:32]}", per_minute, MINUTE), (f"chat:{visitor[:32]}", 60, DAY),
          (f"chat-ip:{client}", 100, DAY), ("chat:all", 500, DAY))
    return chat.respond(db, visitor, body.message)


@app.get("/api/chat/history", response_model=list[ChatMessage])
def chat_history(db: Db, visitor: Member):
    return chat.history(db, visitor)


def listing_or_404(db: Session, visitor: str, property_id: int):
    found = services.get_property(db, visitor, property_id)
    if not found:
        raise HTTPException(404, "Property not found")
    return found


@app.post("/api/enquiries", status_code=201)
def create_enquiry(body: EnquiryIn, db: Db, visitor: Member, client: Client):
    limit(db, (f"enquiry:{client}", 10, HOUR))
    listing = None if body.property_id is None else listing_or_404(db, visitor, body.property_id)
    leads.enquiry(db, visitor, body, listing)
    return {"message": "Your enquiry is saved and marked for human follow-up. "
                       "This is a demo, so no agent has been contacted."}


@app.post("/api/lead/contact", status_code=201)
def add_contact(body: ContactIn, db: Db, visitor: Member, client: Client):
    limit(db, (f"enquiry:{client}", 10, HOUR))
    lead = leads.add_contact(db, visitor, body)
    return {"lead_id": lead.id, "message": "Your details are saved."}


@app.post("/api/viewings", status_code=201)
def request_viewing(body: ViewingIn, db: Db, visitor: Member, client: Client):
    limit(db, (f"viewing:{client}", 10, HOUR))
    listing = listing_or_404(db, visitor, body.property_id)
    try:
        leads.request_viewing(db, visitor, body, listing)
    except leads.BookingError as error:
        raise HTTPException(409, str(error))
    return {"message": "Your viewing request is saved. It is not confirmed yet, "
                       "and this is a demo, so no agent has been contacted."}


@app.get("/api/dashboard", response_model=DashboardOut)
def dashboard(db: Db, visitor: Member):
    return leads.dashboard(db, visitor)


@app.patch("/api/leads/{lead_id}", status_code=204)
def update_lead(lead_id: PathId, body: LeadUpdate, db: Db, visitor: Member):
    if not leads.set_lead_status(db, visitor, lead_id, body.status):
        raise HTTPException(404, "Lead not found")


@app.patch("/api/viewings/{viewing_id}", status_code=204)
def update_viewing(viewing_id: PathId, body: ViewingUpdate, db: Db, visitor: Member):
    try:
        found = leads.set_viewing_status(db, visitor, viewing_id, body.status)
    except leads.BookingError as error:
        raise HTTPException(409, str(error))
    if not found:
        raise HTTPException(404, "Viewing not found")


# Property changes are private to the visitor's session; the shared samples are never modified.
@app.post("/api/properties", response_model=PropertyOut, status_code=201)
def add_property(body: PropertyIn, db: Db, visitor: Member, client: Client):
    limit(db, (f"edit:{client}", 60, HOUR))
    created = services.add_property(db, visitor, body)
    if not created:
        raise HTTPException(409, "You have reached the limit of added properties for this demo")
    return created


@app.put("/api/properties/{property_id}", response_model=PropertyOut)
def edit_property(property_id: PathId, body: PropertyIn, db: Db, visitor: Member, client: Client):
    limit(db, (f"edit:{client}", 60, HOUR))
    return services.change_property(db, visitor, listing_or_404(db, visitor, property_id), body.model_dump())


@app.delete("/api/properties/{property_id}", status_code=204)
def delete_property(property_id: PathId, db: Db, visitor: Member, client: Client):
    limit(db, (f"edit:{client}", 60, HOUR))
    services.change_property(db, visitor, listing_or_404(db, visitor, property_id), {"is_deleted": True})
