"""What a message asks to search for, and the reply about what was found. Plain code, so
buy is never searched as rent and nothing is claimed that the results do not show."""
import re

from .config import MARKET
from .schemas import PropertyFilters, PropertyOut

_SALE = re.compile(r"\b(buy|buying|purchas\w*|for sale|to own)\b", re.I)
_RENT = re.compile(r"\b(rent|rents|rental|rentals|renting|lease|leasing)\b", re.I)
_MAX = re.compile(r"\b(?:under|below|less than|up to|max(?:imum)?(?: of)?|budget(?: of| is)?)\s*(?:aed|dhs?)?\s*"
                  r"(\d[\d,]*(?:\.\d+)?|(?:a|one)(?= million))\s*(k|m|million|thousand)?\b", re.I)
_BEDS = re.compile(r"\b(\d|one|two|three|four)[\s-]*(?:bed(?:room)?s?|br)\b", re.I)
_TYPES = {"studio": "Studio", "villa": "Villa", "townhouse": "Townhouse", "apartment": "Apartment", "flat": "Apartment"}
_CUE = re.compile(r"\b(show|find|search|list|looking|see|any|want|need|have|got)\b", re.I)
# A question about buying or renting, not a request to see homes.
_ABOUT = re.compile(r"\b(how|why|when|can i|could i|do i|fees?|deposit|process|cheques?|mortgage|visa|legal|"
                    r"contract|guarantee|invest(?!or)\w*)\b", re.I)
# Questions about what a home has; only the model can answer those from the descriptions.
FEATURES = re.compile(r"\b(parking|pool|gym|balcony|terrace|garden|furnished|pets?|views?|metro|concierge)\b", re.I)


def areas_in(text: str) -> list[str]:
    return [a for a in MARKET["areas"] if re.search(rf"\b({a}|{a.split()[-1]})\b", text, re.I)]


def stated(text: str) -> dict:
    """The filters the message states outright."""
    found: dict = {}
    sale, rent = bool(_SALE.search(text)), bool(_RENT.search(text))
    if sale != rent:
        found["listing_type"] = "sale" if sale else "rent"
    if price := _MAX.search(text):
        number, unit = price.groups()
        scale = {"k": 1_000, "thousand": 1_000, "m": 1_000_000, "million": 1_000_000}
        amount = float("1" if number[0].isalpha() else number.replace(",", "")) * scale.get((unit or "").lower(), 1)
        if 1_000 <= amount <= 1_000_000_000:
            found["max_price"] = round(amount)
    if beds := _BEDS.search(text):
        word = beds.group(1).lower()
        found["bedrooms"] = int(word) if word.isdigit() else ("one", "two", "three", "four").index(word) + 1
    if len(named := areas_in(text)) == 1:
        found["area"] = named[0]
    kinds = {kind for word, kind in _TYPES.items() if re.search(rf"\b{word}s?\b", text, re.I)}
    if len(kinds) == 1 and (kind := kinds.pop()) in MARKET["property_types"]:
        found["property_type"] = kind
    return found


def direct(text: str) -> PropertyFilters | None:
    """A plain request to see homes, which needs no model at all."""
    found = stated(text)
    if _ABOUT.search(text) or FEATURES.search(text) or not ({"listing_type", "max_price"} & found.keys()):
        return None
    if len(found) == 1 and not _CUE.search(text):
        return None
    return PropertyFilters(**found)


def found_reply(filters: PropertyFilters, listings: list[PropertyOut]) -> str:
    count, currency = len(listings), MARKET["currency"]
    words = [f"I found {count}", "home" if count == 1 else "homes"]
    if filters.bedrooms == 0:
        words.insert(1, "studio")
    elif filters.bedrooms is not None:
        words.append(f"with {filters.bedrooms} bedroom" + ("" if filters.bedrooms == 1 else "s"))
    if filters.listing_type:
        words.append("for sale" if filters.listing_type == "sale" else "to rent")
    if filters.area:
        words.append(f"in {filters.area}")
    if filters.max_price is not None:
        words.append(f"up to {currency} {filters.max_price:,}")
    lines = [" ".join(words) + ":"]
    lines += [f"• {p.title}, {currency} {p.price:,}" + (" a year" if p.listing_type == "rent" else "")
              for p in listings[:6]]
    if count > 6:
        lines.append(f"And {count - 6} more on the Properties page.")
    return "\n".join(lines)
