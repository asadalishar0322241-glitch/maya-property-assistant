"""A typed year is read, a named unavailable listing is answered, and an old area is not carried over."""
from app import booking
from test_chat import model, new_session, say, text, tool_call  # noqa: F401  (model is a fixture)


def test_past_year_is_rejected_and_an_accepted_date_is_repeated_in_full(client, model):
    sid = new_session(client)
    say(client, sid, "Book a viewing for Marina View Studio")
    refused = say(client, sid, "1 January 2020").json()["reply"]
    assert "1 January 2020 is in the past" in refused and "Which day" in refused
    day = booking.today() + booking.timedelta(days=9)
    accepted = say(client, sid, f"{day.day} {day:%B %Y}").json()["reply"]
    assert accepted.startswith(f"{booking.full_date(day)}. What time?")


def test_named_unavailable_listing_offers_similar_homes(client, model):
    body = say(client, new_session(client), "Is the Executive Two-Bed in Business Bay available?").json()
    assert body["reply"].startswith("Executive Two-Bed, Business Bay is currently unavailable.")
    assert 1 <= len(body["properties"]) <= 2
    assert all(p["listing_type"] == "sale" and p["available"] for p in body["properties"])


def test_new_search_without_an_area_covers_all_areas(client, model):
    sid = new_session(client)
    say(client, sid, "Book a viewing for Marina View Studio")
    say(client, sid, "cancel")
    # The model still passes the old area; it must be ignored.
    model.replies = [tool_call(area="Dubai Marina", listing_type="sale", max_price=1_000_000), text("One home.")]
    body = say(client, sid, "Show me homes to buy under 1 million").json()
    assert [p["title"] for p in body["properties"]] == ["Business Bay Investor Studio"]
