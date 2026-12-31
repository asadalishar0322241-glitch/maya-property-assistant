"""Viewing requests inside the chat. Plain code, no model: the name and phone typed here
are never sent to the AI provider."""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from . import leads, services
from .config import MARKET
from .models import BookingDraft, utcnow
from .schemas import PropertyFilters, PropertyOut, ViewingIn

WORD = MARKET["viewing_word"]
STEPS = ("property_id", "date", "time", "name", "phone")
HIDDEN = "(contact detail)"

_WANTS = re.compile(
    rf"\b(book|schedule|arrange|request|set up)\b.{{0,40}}\b({WORD}|visit|tour)\b"
    rf"|\b(want|like|love)\b.{{0,20}}\b(to )?(view|visit|see (it|this|that)|a {WORD})\b"
    rf"|\bcan i (view|visit)\b", re.I)
_CANCEL = re.compile(r"^\W*(cancel|stop|never ?mind|forget it|no thanks?)\b|\bcancel (the |my )?(viewing|booking|request)", re.I)
_QUESTION = re.compile(r"^\W*(what|how|which|where|why|who|is|are|do|does|show|tell|any|find|search)\b", re.I)
_PHONE = re.compile(r"\+?\d[\d ()-]{5,18}\d")
_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_YEAR = r"(?:,? (20\d\d)\b)?"
_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {_MONTH}\b{_YEAR}")
_MONTH_DAY = re.compile(rf"\b{_MONTH} (\d{{1,2}})(?:st|nd|rd|th)?\b{_YEAR}")
_NUMERIC = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d\d)\b")
# Words many listings share; a listing counts as named by any other word of its title, or by all of them.
_COMMON = {"one", "two", "three", "four", "bed", "apartment", "townhouse", "studio", "side", "walk",
           *(w for a in MARKET["areas"] for w in a.lower().split())}
_NOT_NAMES = {"yes", "no", "ok", "okay", "sure", "thanks", "thank", "hello", "hi", "please", "what", "maybe"}


@dataclass
class Turn:
    """reply=None means: let Maya answer, then repeat `ask`."""
    reply: str | None = None
    ask: str = ""
    cards: list[PropertyOut] = field(default_factory=list)
    stored: str | None = None  # what to keep in chat history instead of the message


def wants_viewing(text: str) -> bool:
    return bool(_WANTS.search(text))


def cancels(text: str) -> bool:
    return bool(_CANCEL.search(text))


def today() -> date:
    return (utcnow() + timedelta(hours=MARKET["utc_offset_hours"])).date()


def phone_in(text: str) -> str | None:
    found = _PHONE.search(_ISO.sub(" ", text))
    return found.group().strip() if found and sum(c.isdigit() for c in found.group()) >= 7 else None


def parse_date(text: str) -> date | None:
    low, now = text.lower(), today()
    try:
        if found := _ISO.search(low):
            return date(*map(int, found.groups()))
        if "day after tomorrow" in low:
            return now + timedelta(days=2)
        if re.search(r"\btomorrow\b", low):
            return now + timedelta(days=1)
        if re.search(r"\btoday\b", low):
            return now
        for number, name in enumerate(_DAYS):
            if re.search(rf"\b{name}\b", low):
                return now + timedelta(days=(number - now.weekday()) % 7 or 7)
        if found := _NUMERIC.search(low):
            day, month, year = map(int, found.groups())
            return date(year, month, day)  # day first, as written in the UAE
        day = month = year = None
        if found := _DAY_MONTH.search(low):
            day, month, year = found.groups()
        elif found := _MONTH_DAY.search(low):
            month, day, year = found.groups()
        if day:
            chosen = date(int(year or now.year), _MONTHS.index(month[:3]) + 1, int(day))
            # A year the visitor typed is kept, even when it is in the past.
            return chosen if year or chosen >= now else chosen.replace(year=now.year + 1)
    except ValueError:  # e.g. 31 February
        return None
    return None


def full_date(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def parse_time(text: str, bare: bool = False) -> str | None:
    """`bare` also accepts a lone number, for when a time was just asked for."""
    for written in (_ISO, _NUMERIC, _DAY_MONTH, _MONTH_DAY):  # a day number is not a time
        text = written.sub(" ", text.lower())
    for hour, minute, half in re.findall(r"(?<![\d-])(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?![\d-])", text.lower()):
        if not (half or minute or bare):
            continue
        hour = int(hour)
        if half:
            hour = hour % 12 + (12 if half == "pm" else 0)
        elif hour < 8:
            hour += 12  # "3" means the afternoon
        if hour < 24:
            return f"{hour:02}:{minute or '00'}"
    return None


def parse_name(text: str) -> str | None:
    name = re.sub(r"^\s*(my name is|i am|i'm|it's|it is|this is|name:)\s+", "", text.replace("’", "'"), flags=re.I)
    name = name.strip(" .!,")
    words = name.split()
    if not (1 <= len(words) <= 4 and 2 <= len(name) <= 60) or words[0].lower() in _NOT_NAMES:
        return None
    return name if all(c.isalpha() or c in " .'-" for c in name) else None


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - {"in", "near", "the", "a", "for", "of"}


def match_property(db: Session, session_id: str, text: str):
    """The one listing whose title the message clearly names."""
    said = _words(text)
    scored = sorted(((len(_words(p.title) & said), p) for p in
                     services.search_properties(db, session_id, PropertyFilters())), key=lambda x: -x[0])
    if scored and scored[0][0] >= 2 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1]
    return None


def unavailable(db: Session, session_id: str, text: str) -> tuple[str, list[PropertyOut]] | None:
    """For a named listing that is off the market: says so and offers up to two like it."""
    listing = match_property(db, session_id, text)
    if not listing or listing.available:
        return None
    title, said = _words(listing.title), _words(text)
    if not (said & (title - _COMMON) or title <= said):
        return None  # "two bed in Business Bay" is a search, not this listing
    similar = sorted(
        (p for p in services.search_properties(db, session_id, PropertyFilters(listing_type=listing.listing_type))
         if p.available),
        key=lambda p: (p.property_type != listing.property_type, abs(p.bedrooms - listing.bedrooms),
                       p.area != listing.area, abs(p.price - listing.price)))[:2]
    period = " a year" if listing.listing_type == "rent" else ""
    lines = [f"{listing.title} is currently unavailable."]
    if similar:
        lines.append("Similar " + ("home" if len(similar) == 1 else "homes") + f" for {listing.listing_type}:")
        lines += [f"• {p.title}, {MARKET['currency']} {p.price:,}{period}" for p in similar]
    return "\n".join(lines), [PropertyOut.model_validate(p) for p in similar]


def _date_problem(chosen: date) -> str | None:
    if chosen < today():
        return f"{full_date(chosen)} is in the past. Please choose a future date."
    if chosen > today() + timedelta(days=MARKET["viewing_days_ahead"]):
        return f"Please choose a day within {MARKET['viewing_days_ahead']} days."
    return None


def _time_problem(data: dict) -> str | None:
    if data["time"] not in MARKET["viewing_times"]:
        return f"{WORD.capitalize()}s start on the hour from {MARKET['viewing_times'][0]} to {MARKET['viewing_times'][-1]}."
    now = utcnow() + timedelta(hours=MARKET["utc_offset_hours"])
    if datetime.combine(date.fromisoformat(data["date"]), time.fromisoformat(data["time"])) <= now:
        return "That time has passed."
    return None


def _fill(db: Session, session_id: str, data: dict, text: str, bare_time: bool = False) -> list[str]:
    """Takes the property, day and time the message mentions. Returns what was wrong."""
    problems = []
    listing = match_property(db, session_id, text)
    if listing:
        if listing.available:
            data["property_id"] = listing.public_id
        elif off := unavailable(db, session_id, text):
            problems.append(off[0] + "\n")
    if chosen := parse_date(text):
        if problem := _date_problem(chosen):
            problems.append(problem)
        else:
            data["date"] = chosen.isoformat()
    if found := parse_time(text, bare_time):
        data["time"] = found
    if data.get("time") and data.get("date"):
        if problem := _time_problem(data):
            problems.append(problem)
            del data["time"]
    return problems


def _missing(data: dict) -> str | None:
    return next((step for step in STEPS if step not in data), None)


def _heard(before: dict, data: dict) -> list[str]:
    """Repeats a newly accepted day in full, so a wrong one is noticed before going on."""
    if "date" not in data or data["date"] == before.get("date"):
        return []
    return [f"{full_date(date.fromisoformat(data['date']))}."]


def question(db: Session, session_id: str, data: dict) -> str:
    step = _missing(data)
    if step == "property_id":
        return "Which property would you like to view? Type its name, or ask me to search."
    if step == "date":
        return "Which day suits you? For example: tomorrow, Friday or 12 January."
    if step == "time":
        return f"What time? From {MARKET['viewing_times'][0]} to {MARKET['viewing_times'][-1]}, on the hour."
    if step == "name":
        return f"What name should I put on the request? {MARKET['sample_details_hint']}."
    return f"And a phone number? {MARKET['sample_details_hint']}, for example 050 000 0000."


def active(db: Session, session_id: str) -> BookingDraft | None:
    return db.get(BookingDraft, session_id)


def _save(db: Session, session_id: str, data: dict) -> None:
    draft = active(db, session_id)
    if draft:
        draft.data = dict(data)
    else:
        db.add(BookingDraft(session_id=session_id, data=dict(data)))
    db.commit()


def start(db: Session, session_id: str, text: str, property_id: int | None = None) -> Turn:
    data: dict = {}
    if property_id:
        found = services.get_property(db, session_id, property_id)
        if found and found.available:
            data["property_id"] = found.public_id
    problems = _fill(db, session_id, data, text)
    _save(db, session_id, data)
    note = "Sure, let's request a viewing. Say \"cancel\" to stop."
    return Turn(reply=" ".join([note, *problems, *_heard(before={}, data=data), question(db, session_id, data)]),
                stored=_PHONE.sub(HIDDEN, text) if phone_in(text) else None)


def answer(db: Session, session_id: str, text: str) -> Turn:
    """The next message while a request is being collected."""
    draft = active(db, session_id)
    data = dict(draft.data)
    step = _missing(data)
    ask = question(db, session_id, data)
    if _CANCEL.search(text):
        db.delete(draft)
        db.commit()
        return Turn(reply="Okay, I've stopped the viewing request. Nothing was saved.")

    phone = phone_in(text)
    private = bool(phone) or bool(re.search(r"\bmy (name|number|phone)\b", text, re.I))
    asking = not private and (text.rstrip().endswith("?") or bool(_QUESTION.search(text)))
    if asking and not (step in ("date", "time") and len(text.split()) <= 3):
        return Turn(ask=ask)

    if step == "name":
        name = parse_name(text)
        if not name:
            return Turn(reply=f"Please type just your name. {ask}", stored=HIDDEN)
        data["name"] = name
        _save(db, session_id, data)
        return Turn(reply=question(db, session_id, data), stored=HIDDEN)

    if step == "phone":
        if not phone or not _PHONE.fullmatch(phone) or len(phone) > 20:
            return Turn(reply=f"That doesn't look like a phone number. {ask}", stored=HIDDEN)
        data["phone"] = phone
        return _finish(db, session_id, data)

    before = dict(data)
    problems = _fill(db, session_id, data, text, bare_time=step == "time")
    if data == before and not problems:
        # Something else was said: Maya answers it, unless it holds contact details.
        return Turn(reply=ask, stored=HIDDEN) if private else Turn(ask=ask)
    _save(db, session_id, data)
    if not _missing(data):  # only after a slot was refused: name and phone are already known
        return _finish(db, session_id, data)
    return Turn(reply=" ".join([*problems, *_heard(before, data), question(db, session_id, data)]))


def _finish(db: Session, session_id: str, data: dict) -> Turn:
    listing = services.get_property(db, session_id, data["property_id"])
    try:
        if not listing:
            raise leads.BookingError("That property is no longer listed.")
        request = ViewingIn(**data)
        leads.request_viewing(db, session_id, request, listing)
    except leads.BookingError as error:
        keep = {k: v for k, v in data.items() if k in ("name", "phone", "property_id")}
        if not listing or not listing.available:
            keep.pop("property_id", None)
        _save(db, session_id, keep)
        return Turn(reply=f"{error} {question(db, session_id, keep)}", stored=HIDDEN)
    draft = active(db, session_id)
    if draft:
        db.delete(draft)
        db.commit()
    return Turn(reply=f"Your {WORD} request for {listing.title} on {full_date(request.date)} at {request.time} is saved. "
                      "It is a request, not a confirmed booking, and this is a demo, so no agent has been contacted.",
                stored=HIDDEN)
