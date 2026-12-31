import datetime
from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from .config import MARKET, MAX_MESSAGE_CHARS
from .models import LeadStatus

ListingType = Literal["rent", "sale"]
MAX_ID = 2**31 - 1  # the database's integer limit
RowId = Annotated[int, Field(ge=1, le=MAX_ID)]


def _reject_nul(values):
    """PostgreSQL cannot store NUL characters; refuse them instead of failing later."""
    if isinstance(values, dict) and any(isinstance(v, str) and "\x00" in v for v in values.values()):
        raise ValueError("Text contains characters that are not allowed")
    return values


class PropertyFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area: str | None = Field(None, max_length=80)
    listing_type: ListingType | None = None
    property_type: str | None = Field(None, max_length=40)
    min_price: int | None = Field(None, ge=0, le=1_000_000_000)
    max_price: int | None = Field(None, ge=0, le=1_000_000_000)
    bedrooms: int | None = Field(None, ge=0, le=20, description="Exact count; 0 = studio")
    bathrooms: int | None = Field(None, ge=0, le=20, description="At least this many")

    _no_nul = model_validator(mode="before")(_reject_nul)

    @model_validator(mode="after")
    def price_range(self):
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("min_price cannot be greater than max_price")
        return self


class PropertyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(validation_alias=AliasChoices("public_id", "id"))
    title: str
    property_type: str
    listing_type: ListingType
    area: str
    price: int
    bedrooms: int
    bathrooms: int
    size_sqft: int
    description: str
    available: bool
    images: list[str]


class SessionOut(BaseModel):
    session_id: str
    expires_in_hours: int


class Trimmed(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    _no_nul = model_validator(mode="before")(_reject_nul)


class ChatIn(Trimmed):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ChatOut(BaseModel):
    reply: str
    available: bool = True
    properties: list[PropertyOut] = []
    lead_id: int | None = None


class ChatMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    role: str
    content: str


class ContactIn(Trimmed):
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(pattern=r"^\+?[0-9 ()-]{7,20}$")
    email: str | None = Field(None, max_length=254)

    @field_validator("phone")
    @classmethod
    def enough_digits(cls, value):
        if sum(c.isdigit() for c in value) < 7:
            raise ValueError("Enter a phone number with at least 7 digits")
        return value

    @field_validator("email")
    @classmethod
    def optional_email(cls, value):
        if not value:
            return None
        local, _, domain = value.partition("@")
        if not local or "." not in domain or " " in value:
            raise ValueError("Enter a valid email address or leave it empty")
        return value


class EnquiryIn(ContactIn):
    message: str = Field(min_length=2, max_length=MAX_MESSAGE_CHARS)
    property_id: RowId | None = None


class ViewingIn(ContactIn):
    property_id: RowId
    date: datetime.date
    time: str

    @field_validator("time")
    @classmethod
    def offered_time(cls, value):
        if value not in MARKET["viewing_times"]:
            raise ValueError("Choose one of the offered times")
        return value


class PropertyIn(Trimmed):
    title: str = Field(min_length=3, max_length=160)
    property_type: str
    listing_type: ListingType
    area: str
    price: int = Field(gt=0, le=1_000_000_000)
    bedrooms: int = Field(ge=0, le=20)
    bathrooms: int = Field(ge=0, le=20)
    size_sqft: int = Field(gt=0, le=100_000)
    description: str = Field(min_length=10, max_length=1000)
    available: bool = True

    @field_validator("area")
    @classmethod
    def known_area(cls, value):
        if value not in MARKET["areas"]:
            raise ValueError("Unknown area")
        return value

    @field_validator("property_type")
    @classmethod
    def known_type(cls, value):
        if value not in MARKET["property_types"]:
            raise ValueError("Unknown property type")
        return value


class LeadUpdate(Trimmed):
    status: LeadStatus


class ViewingUpdate(Trimmed):
    status: Literal["Requested", "Confirmed", "Cancelled"]


class LeadOut(BaseModel):
    id: int
    name: str | None
    phone: str | None
    email: str | None
    property_id: int | None
    property_title: str | None
    preferred_area: str | None
    budget: int | None
    intent: str | None
    requirements: str | None
    status: LeadStatus
    temperature: str
    temperature_reason: str
    needs_human: bool
    created_at: datetime.datetime
    sample: bool = False


class ViewingOut(BaseModel):
    id: int
    name: str
    phone: str
    property_id: int
    property_title: str
    date: datetime.date
    time: str
    status: str


class DashboardOut(BaseModel):
    stats: dict[str, int]
    leads: list[LeadOut]
    viewings: list[ViewingOut]
